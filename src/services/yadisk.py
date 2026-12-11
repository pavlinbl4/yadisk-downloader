"""
Загрузчик для Яндекс.Диска
"""
import json
import time
import shutil
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from playwright.sync_api import sync_playwright, TimeoutError as PlaywrightTimeout
from loguru import logger
from src.config import Config
from src.extractor import ArchiveExtractor
from src.services.base import BaseDownloader

# Публичный API Яндекс.Диска (работает по публичным ссылкам без авторизации)
PUBLIC_RESOURCES_API = "https://cloud-api.yandex.net/v1/disk/public/resources"
PUBLIC_DOWNLOAD_API = "https://cloud-api.yandex.net/v1/disk/public/resources/download"

# Запасной список расширений изображений, если API не вернул media_type/mime_type
IMAGE_EXTENSIONS = {
    ".jpg", ".jpeg", ".png", ".gif", ".bmp", ".webp", ".tiff", ".tif",
    ".heic", ".heif", ".raw", ".cr2", ".nef", ".arw", ".dng", ".svg", ".ico",
}


class YaDiskService(BaseDownloader):
    def get_name(self) -> str:
        return "Yandex Disk"
    
    def can_handle(self, url: str) -> bool:
        url_lower = url.lower()
        return (
            "disk.yandex.ru" in url_lower
            or "disk.360.yandex.ru" in url_lower
            or "yadi.sk" in url_lower
            or "cloud-api.yandex.net" in url_lower
        )
    
    def download(self) -> list[Path]:
        self._prepare_download_dir()

        # Публичные ссылки Яндекс.Диска надёжнее скачивать через официальный
        # API: он не требует авторизации и не упирается в антибот-редирект
        # браузера на passport.yandex.ru. Браузер оставляем как фолбэк для
        # приватных ссылок / нестандартных случаев.
        try:
            return self._download_via_public_api()
        except Exception as e:
            logger.warning(
                f"Не удалось скачать по публичной ссылке через API Яндекс.Диска: {e}. "
                "Пробуем через браузер."
            )

        return self._download_with_browser()

    def _download_via_public_api(self) -> list[Path]:
        logger.info("Получение списка файлов через публичный API Яндекс.Диска...")
        items = self._list_public_items_api()
        logger.info(f"Найдено файлов по публичной ссылке: {len(items)}")

        downloaded: list[Path] = []
        for index, item in enumerate(items, start=1):
            name = item.get("name", f"file_{index}")
            try:
                dest_path = self._resolve_dest_path(item)
                logger.info(f"[{index}/{len(items)}] Скачивание: {dest_path}")
                href = self._fetch_download_href_api(item.get("path", "/"))
                if not href:
                    logger.error(f"Не удалось получить ссылку на файл: {name}")
                    continue
                self._stream_to_file(href, dest_path)
                size_mb = dest_path.stat().st_size / 1024 / 1024
                logger.info(f"Файл скачан: {dest_path} ({size_mb:.2f} MB)")

                if self.config.extract.enabled and dest_path.suffix.lower() in {
                    '.zip', '.rar', '.7z', '.tar', '.gz', '.tgz',
                    '.bz2', '.tbz2', '.xz', '.txz', '.cbr', '.cbz',
                }:
                    extracted_files = self._extract_archive(dest_path)
                    if extracted_files:
                        downloaded.extend(extracted_files)
                        continue

                downloaded.append(dest_path)
            except Exception as e:
                logger.error(f"Ошибка при скачивании файла {name}: {e}")

        logger.info(
            f"Скачивание через API завершено. Успешно: {len(downloaded)} из {len(items)}"
        )
        if items and not downloaded:
            raise Exception("не удалось скачать ни одного файла по публичной ссылке")
        return downloaded

    def _download_with_browser(self) -> list[Path]:
        downloaded_files = []
        with sync_playwright() as p:
            browser_type = getattr(p, self.config.browser.type)
            browser = browser_type.launch(
                headless=self.config.browser.headless,
                slow_mo=self.config.browser.slow_mo
            )
            
            try:
                context_args = {
                    'accept_downloads': True,
                    'viewport': {'width': 1920, 'height': 1080}
                }
                
                state_file = Path(self.config.browser.auth_state_file)
                if state_file.exists():
                    context_args['storage_state'] = str(state_file)
                    logger.info(f"Загружено состояние авторизации из: {state_file}")
                else:
                    logger.warning(
                        f"Файл авторизации не найден: {state_file}. "
                        "Попытка скачивания без авторизации."
                    )
                
                context = browser.new_context(**context_args)
                page = context.new_page()
                
                logger.info(f"Открытие страницы: {self.config.yadisk.url}")
                page.goto(self.config.yadisk.url, timeout=self.config.yadisk.timeout * 1000)
                
                logger.info("Ожидание загрузки страницы...")
                page.wait_for_load_state('domcontentloaded', timeout=self.config.yadisk.timeout * 1000)
                
                time.sleep(3)
                
                if "passport.yandex.ru" in page.url:
                    logger.error(
                        "Сессия авторизации истекла или недействительна. "
                        "Яндекс перенаправил на страницу входа."
                    )
                    logger.error(
                        "Запустите скрипт с флагом --login для повторной авторизации: "
                        "python main.py --login"
                    )
                    raise Exception("Требуется повторная авторизация (сессия истекла)")
                
                debug_screenshot = self.download_dir / "debug_screenshot.png"
                page.screenshot(path=str(debug_screenshot))
                logger.debug(f"Скриншот страницы сохранен: {debug_screenshot}")
                
                download_button = self._find_download_button(page)
                if download_button:
                    logger.info("Кнопка 'Скачать всё' найдена")
                    
                    with page.expect_download(timeout=self.config.yadisk.download_timeout * 1000) as download_info:
                        download_button.click()
                        logger.info("Клик по кнопке 'Скачать всё' выполнен")
                    
                    download = download_info.value
                    file_path = self.download_dir / download.suggested_filename
                    download.save_as(str(file_path))
                    logger.info(f"Файл успешно скачан: {file_path}")
                    logger.info(f"Размер файла: {file_path.stat().st_size / 1024 / 1024:.2f} MB")
                    
                    if self.config.extract.enabled:
                        extracted_files = self._extract_archive(file_path)
                        if extracted_files:
                            downloaded_files.extend(extracted_files)
                        else:
                            downloaded_files.append(file_path)
                    else:
                        downloaded_files.append(file_path)
                else:
                    logger.warning(
                        "Кнопка 'Скачать всё'/'Скачать' не найдена на странице. "
                        "Переходим к поштучному скачиванию файлов через API Яндекс.Диска."
                    )
                    downloaded_files.extend(self._download_individually(context))
                
            except PlaywrightTimeout as e:
                logger.error(f"Таймаут при работе с браузером: {e}")
                raise
            except Exception as e:
                logger.error(f"Ошибка при скачивании: {e}")
                raise
            finally:
                browser.close()
                logger.info("Браузер закрыт")
        
        return downloaded_files
    
    def _prepare_download_dir(self):
        # Не очищаем папку: в неё могут быть скачаны вложения из письма,
        # а также файлы из других облачных ссылок.
        self.download_dir.mkdir(parents=True, exist_ok=True)
        debug_screenshot = self.download_dir / "debug_screenshot.png"
        debug_screenshot.unlink(missing_ok=True)
    
    def _list_public_items_api(self, path: str = "/") -> list[dict]:
        """Рекурсивно получает список файлов по публичной ссылке через API."""
        files: list[dict] = []
        offset = 0
        limit = 200

        while True:
            params = {
                "public_key": self.config.yadisk.url,
                "path": path,
                "limit": limit,
                "offset": offset,
            }
            url = f"{PUBLIC_RESOURCES_API}?{urllib.parse.urlencode(params)}"
            data = self._api_get_json_http(url)

            embedded = data.get("_embedded")
            if not embedded:
                if data.get("type") == "file":
                    files.append(data)
                break

            for item in embedded.get("items", []):
                if item.get("type") == "dir":
                    files.extend(self._list_public_items_api(item.get("path", "/")))
                elif item.get("type") == "file":
                    files.append(item)

            total = embedded.get("total", 0)
            offset += limit
            if offset >= total:
                break

        return files

    def _fetch_download_href_api(self, path: str) -> str | None:
        params = {
            "public_key": self.config.yadisk.url,
            "path": path,
        }
        url = f"{PUBLIC_DOWNLOAD_API}?{urllib.parse.urlencode(params)}"
        data = self._api_get_json_http(url)
        return data.get("href")

    def _api_get_json_http(self, url: str) -> dict:
        request = urllib.request.Request(
            url,
            headers={
                "User-Agent": (
                    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
                    "(KHTML, like Gecko) Chrome/120.0 Safari/537.36"
                )
            },
        )
        try:
            with urllib.request.urlopen(request, timeout=self.config.yadisk.timeout) as response:
                payload = response.read()
        except urllib.error.HTTPError as e:
            body = e.read()[:300].decode("utf-8", errors="replace")
            raise Exception(f"API Яндекс.Диска вернул {e.code}: {body}") from e
        return json.loads(payload.decode("utf-8"))

    def _find_download_button(self, page):
        selectors = [
            'div.Orb-Button-Label:has-text("Скачать всё")',
            'div.Orb-Button-Label:text("Скачать всё")',
            'span.Orb-Button-Text:has-text("Скачать всё")',
            'div.Orb-Button-Content:has-text("Скачать всё")',
            'button:has-text("Скачать всё")',
            'a:has-text("Скачать всё")',
            '[data-testid="download-all-button"]',
            '.Orb-Button:has-text("Скачать всё")',
            'text=Скачать всё',
            'div.Orb-Button-Label:has-text("Скачать")',
            'div.Orb-Button-Label:text("Скачать")',
            'button:has-text("Скачать")',
            'a:has-text("Скачать")',
            '[data-testid="download-button"]',
            'text=Скачать',
        ]
        
        for selector in selectors:
            try:
                logger.debug(f"Попытка найти кнопку по селектору: {selector}")
                element = page.locator(selector).first
                element.wait_for(state='visible', timeout=10000)
                if element.is_visible():
                    logger.debug(f"Кнопка найдена по селектору: {selector}")
                    return element
            except Exception as e:
                logger.debug(f"Селектор {selector} не сработал: {e}")
                continue
        
        try:
            logger.debug("Попытка найти все элементы с текстом 'Скачать всё'")
            elements = page.get_by_text("Скачать всё", exact=False).all()
            if elements:
                for elem in elements:
                    if elem.is_visible():
                        return elem
        except Exception as e:
            logger.debug(f"Поиск по тексту не сработал: {e}")
        
        try:
            logger.debug("Попытка найти элементы с текстом 'Скачать' (точное совпадение)")
            elements = page.get_by_text("Скачать", exact=True).all()
            if elements:
                for elem in elements:
                    if elem.is_visible():
                        logger.debug("Кнопка 'Скачать' найдена")
                        return elem
        except Exception as e:
            logger.debug(f"Поиск 'Скачать' не сработал: {e}")
        
        return None
    
    def _download_individually(self, context) -> list[Path]:
        logger.info("Получение списка изображений по публичной ссылке через API...")
        items = self._list_public_items(context)
        logger.info(f"Найдено изображений для скачивания: {len(items)}")
        
        if not items:
            logger.warning("Изображений по ссылке не найдено — скачивать нечего.")
            return []
        
        downloaded: list[Path] = []
        for index, item in enumerate(items, start=1):
            name = item.get("name", f"file_{index}")
            try:
                dest_path = self._resolve_dest_path(item)
                logger.info(f"[{index}/{len(items)}] Скачивание: {dest_path.relative_to(self.download_dir)}")
                href = self._fetch_download_href(context, item.get("path", "/"))
                if not href:
                    logger.error(f"Не удалось получить ссылку на файл: {name}")
                    continue
                self._stream_to_file(href, dest_path)
                size_mb = dest_path.stat().st_size / 1024 / 1024
                logger.info(f"Файл скачан: {dest_path} ({size_mb:.2f} MB)")
                downloaded.append(dest_path)
            except Exception as e:
                logger.error(f"Ошибка при скачивании файла {name}: {e}")
                continue
        
        logger.info(f"Поштучное скачивание завершено. Успешно: {len(downloaded)} из {len(items)}")
        return downloaded
    
    def _list_public_items(self, context, path: str = "/") -> list[dict]:
        files: list[dict] = []
        offset = 0
        limit = 200
        
        while True:
            params = {
                "public_key": self.config.yadisk.url,
                "path": path,
                "limit": limit,
                "offset": offset,
            }
            url = f"{PUBLIC_RESOURCES_API}?{urllib.parse.urlencode(params)}"
            data = self._api_get_json(context, url)
            
            embedded = data.get("_embedded")
            if not embedded:
                if data.get("type") == "file" and self._is_image(data):
                    files.append(data)
                return files
            
            for item in embedded.get("items", []):
                if item.get("type") == "dir":
                    files.extend(self._list_public_items(context, item.get("path", "/")))
                elif item.get("type") == "file":
                    if self._is_image(item):
                        files.append(item)
                    else:
                        logger.debug(f"Пропускаем (не изображение): {item.get('path', item.get('name'))}")
            
            total = embedded.get("total", 0)
            offset += limit
            if offset >= total:
                break
        
        return files
    
    def _is_image(self, item: dict) -> bool:
        if item.get("media_type") == "image":
            return True
        mime_type = str(item.get("mime_type", "")).lower()
        if mime_type.startswith("image/"):
            return True
        suffix = Path(item.get("name", "")).suffix.lower()
        return suffix in IMAGE_EXTENSIONS
    
    def _fetch_download_href(self, context, path: str) -> str | None:
        params = {
            "public_key": self.config.yadisk.url,
            "path": path,
        }
        url = f"{PUBLIC_DOWNLOAD_API}?{urllib.parse.urlencode(params)}"
        data = self._api_get_json(context, url)
        return data.get("href")
    
    def _api_get_json(self, context, url: str) -> dict:
        response = context.request.get(url)
        if response.status != 200:
            raise Exception(
                f"API Яндекс.Диска вернул {response.status}: {response.text()[:300]}"
            )
        return json.loads(response.text())
    
    def _resolve_dest_path(self, item: dict) -> Path:
        rel = str(item.get("path", "")).lstrip("/")
        if not rel or rel.endswith("/"):
            rel = item.get("name", "file")
        
        dest_path = self.download_dir / rel
        
        base = self.download_dir.resolve()
        resolved = dest_path.resolve()
        if resolved != base and base not in resolved.parents:
            dest_path = self.download_dir / item.get("name", "file")
        
        dest_path.parent.mkdir(parents=True, exist_ok=True)
        return dest_path
    
    def _stream_to_file(self, href: str, dest_path: Path) -> None:
        request = urllib.request.Request(
            href,
            headers={
                "User-Agent": (
                    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
                    "(KHTML, like Gecko) Chrome/120.0 Safari/537.36"
                )
            },
        )
        with urllib.request.urlopen(request, timeout=self.config.yadisk.download_timeout) as response, \
                open(dest_path, "wb") as out_file:
            shutil.copyfileobj(response, out_file, length=1024 * 256)
    
    def _extract_archive(self, archive_path: Path) -> list[Path]:
        logger.info("Начинаем распаковку архива...")
        extract_dir = None
        if self.config.extract.extract_dir:
            extract_dir = Path(self.config.extract.extract_dir)
        
        extractor = ArchiveExtractor(
            extract_dir=extract_dir,
            delete_archive=self.config.extract.delete_archive
        )
        result = extractor.extract(archive_path)
        
        if result:
            logger.info(f"Архив успешно распакован в: {result}")
            extracted_files = []
            result_path = Path(result)
            for file_path in result_path.rglob('*'):
                if file_path.is_file() and file_path != archive_path and file_path.name != 'debug_screenshot.png':
                    extracted_files.append(file_path)
                    logger.debug(f"Извлечён файл: {file_path}")
            return extracted_files
        else:
            logger.warning("Не удалось распаковать архив")
            return []
