"""
Основной модуль для скачивания файлов с Яндекс.Диска
"""
import json
import time
import shutil
import urllib.parse
import urllib.request
from pathlib import Path
from playwright.sync_api import sync_playwright, TimeoutError as PlaywrightTimeout
from loguru import logger
from src.config import Config
from src.extractor import ArchiveExtractor

# Публичный API Яндекс.Диска (работает по публичным ссылкам без авторизации)
PUBLIC_RESOURCES_API = "https://cloud-api.yandex.net/v1/disk/public/resources"
PUBLIC_DOWNLOAD_API = "https://cloud-api.yandex.net/v1/disk/public/resources/download"

# Запасной список расширений изображений, если API не вернул media_type/mime_type
IMAGE_EXTENSIONS = {
    ".jpg", ".jpeg", ".png", ".gif", ".bmp", ".webp", ".tiff", ".tif",
    ".heic", ".heif", ".raw", ".cr2", ".nef", ".arw", ".dng", ".svg", ".ico",
}


class YaDiskDownloader:
    def __init__(self, config: Config):
        self.config = config
        self.download_dir = Path(config.yadisk.download_dir)
        self.download_dir.mkdir(parents=True, exist_ok=True)
        logger.info(f"Директория для скачивания: {self.download_dir.absolute()}")

    def download(self) -> list[Path]:
        """
        Скачивает файлы с Яндекс.Диска.
        :return: Список путей к скачанным (и распакованным) файлам.
        """
        downloaded_files = []
        self._prepare_download_dir()

        with sync_playwright() as p:
            browser_type = getattr(p, self.config.browser.type)
            browser = browser_type.launch(
                headless=self.config.browser.headless,
                slow_mo=self.config.browser.slow_mo
            )

            try:
                # Подготавливаем аргументы для контекста браузера
                context_args = {
                    'accept_downloads': True,
                    'viewport': {'width': 1920, 'height': 1080}
                }

                # Проверяем наличие сохранённой сессии авторизации
                state_file = Path(self.config.browser.auth_state_file)
                if state_file.exists():
                    context_args['storage_state'] = str(state_file)
                    logger.info(f"Загружено состояние авторизации из: {state_file}")
                else:
                    logger.warning(
                        f"Файл авторизации не найден: {state_file}. "
                        "Попытка скачивания без авторизации."
                    )

                # Создаём контекст с подгруженными куками (если есть)
                context = browser.new_context(**context_args)
                page = context.new_page()

                logger.info(f"Открытие страницы: {self.config.yadisk.url}")
                page.goto(self.config.yadisk.url, timeout=self.config.yadisk.timeout * 1000)

                logger.info("Ожидание загрузки страницы...")
                page.wait_for_load_state('domcontentloaded', timeout=self.config.yadisk.timeout * 1000)

                # Дополнительная пауза для полной отрисовки
                time.sleep(3)

                # Проверка: не перекинуло ли нас на страницу логина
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

                    # Распаковка архива
                    if self.config.extract.enabled:
                        extracted_files = self._extract_archive(file_path)
                        if extracted_files:
                            downloaded_files.extend(extracted_files)
                        else:
                            # Если распаковка не удалась, добавляем сам архив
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
        """
        Очищает директорию загрузки перед скачиванием,
        чтобы в обработку не попадали файлы от предыдущих запусков.
        """
        if self.download_dir.exists():
            for item in self.download_dir.iterdir():
                if item.is_dir():
                    shutil.rmtree(item, ignore_errors=True)
                else:
                    item.unlink(missing_ok=True)
        self.download_dir.mkdir(parents=True, exist_ok=True)

    def _find_download_button(self, page):
        # Улучшенные селекторы на основе предоставленного HTML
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
            # Отдельный файл: кнопка называется просто «Скачать»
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
                # Ждем появления элемента с таймаутом
                element.wait_for(state='visible', timeout=10000)
                if element.is_visible():
                    logger.debug(f"Кнопка найдена по селектору: {selector}")
                    return element
            except Exception as e:
                logger.debug(f"Селектор {selector} не сработал: {e}")
                continue

        # Если не нашли, пробуем найти все элементы с текстом "Скачать всё"
        try:
            logger.debug("Попытка найти все элементы с текстом 'Скачать всё'")
            elements = page.get_by_text("Скачать всё", exact=False).all()
            if elements:
                logger.debug(f"Найдено {len(elements)} элементов с текстом 'Скачать всё'")
                # Возвращаем первый видимый элемент
                for elem in elements:
                    if elem.is_visible():
                        return elem
        except Exception as e:
            logger.debug(f"Поиск по тексту не сработал: {e}")

        # Одиночный файл: кнопка называется просто «Скачать»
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

    # ------------------------------------------------------------------
    # Поштучное скачивание (когда на странице нет кнопки «Скачать всё»)
    # ------------------------------------------------------------------

    def _download_individually(self, context) -> list[Path]:
        """
        Скачать все файлы публичной ссылки по одному через публичный API Яндекс.Диска.
        Используется, когда на странице нет кнопки «Скачать всё»/«Скачать».

        :param context: контекст браузера Playwright (используется для запросов к API)
        :return: список путей к скачанным файлам.
        """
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
        """
        Рекурсивно получить список изображений по публичной ссылке.

        Папки обходятся вглубь: внутри любой найденной папки изображения
        тоже подбираются и добавляются в результат.

        :param context: контекст браузера Playwright
        :param path: путь внутри публичного ресурса
        :return: список элементов-файлов, являющихся изображениями
        """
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
                # Публичная ссылка ведёт на один конкретный файл
                if data.get("type") == "file" and self._is_image(data):
                    files.append(data)
                return files

            for item in embedded.get("items", []):
                if item.get("type") == "dir":
                    # Папку обходим в любом случае — внутри могут быть изображения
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
        """
        Определить, является ли файл изображением.

        Определяется по media_type из API (image), по mime_type и,
        как запасной вариант, по расширению файла.
        """
        if item.get("media_type") == "image":
            return True

        mime_type = str(item.get("mime_type", "")).lower()
        if mime_type.startswith("image/"):
            return True

        suffix = Path(item.get("name", "")).suffix.lower()
        return suffix in IMAGE_EXTENSIONS

    def _fetch_download_href(self, context, path: str) -> str | None:
        """Получить прямую ссылку на скачивание конкретного файла публичной ссылки."""
        params = {
            "public_key": self.config.yadisk.url,
            "path": path,
        }
        url = f"{PUBLIC_DOWNLOAD_API}?{urllib.parse.urlencode(params)}"
        data = self._api_get_json(context, url)
        return data.get("href")

    def _api_get_json(self, context, url: str) -> dict:
        """Выполнить GET-запрос к API через контекст браузера и вернуть JSON."""
        response = context.request.get(url)
        if response.status != 200:
            raise Exception(
                f"API Яндекс.Диска вернул {response.status}: {response.text()[:300]}"
            )
        return json.loads(response.text())

    def _resolve_dest_path(self, item: dict) -> Path:
        """
        Определить путь для сохранения файла внутри директории загрузки,
        сохраняя структуру вложенных папок.
        """
        rel = str(item.get("path", "")).lstrip("/")
        if not rel or rel.endswith("/"):
            rel = item.get("name", "file")

        dest_path = self.download_dir / rel

        # Защита от выхода за пределы директории загрузки
        base = self.download_dir.resolve()
        resolved = dest_path.resolve()
        if resolved != base and base not in resolved.parents:
            dest_path = self.download_dir / item.get("name", "file")

        dest_path.parent.mkdir(parents=True, exist_ok=True)
        return dest_path

    def _stream_to_file(self, href: str, dest_path: Path) -> None:
        """Скачать файл по прямой ссылке и сохранить его на диск (потоком)."""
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
        """
        Распаковать скачанный архив и вернуть список извлечённых файлов.
        """
        logger.info("Начинаем распаковку архива...")

        # Определяем папку для распаковки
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
            # Собираем все файлы из распакованной директории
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