"""
Загрузчик для Google Drive
"""
import re
import os
import time
import shutil
from pathlib import Path
from playwright.sync_api import sync_playwright, TimeoutError as PlaywrightTimeout
from loguru import logger
from src.config import Config
from src.services.base import BaseDownloader


class GoogleDriveService(BaseDownloader):
    def get_name(self) -> str:
        return "Google Drive"
    
    def can_handle(self, url: str) -> bool:
        url_lower = url.lower()
        return "drive.google.com" in url_lower
    
    def download(self) -> list[Path]:
        downloaded_files = []
        self._prepare_download_dir()
        
        folder_id = self._extract_folder_id(self.config.yadisk.url)
        if not folder_id:
            raise ValueError(f"Не удалось извлечь ID папки из ссылки: {self.config.yadisk.url}")
        
        logger.info(f"Google Drive folder ID: {folder_id}")
        
        # Try gdown first (works well for public folders/files)
        try:
            import gdown
            logger.info("Пробуем скачать через gdown")
            # gdown can download folders
            url = self.config.yadisk.url
            output = self.download_dir
            try:
                gdown.download_folder(url=url, output=str(output), quiet=False, use_cookies=False)
            except Exception as e:
                logger.warning(f"gdown.download_folder не удался: {e}, пробуем gdown.download")
                try:
                    gdown.download(url=url, output=str(output / "downloaded"), quiet=False)
                except Exception as e2:
                    logger.warning(f"gdown.download не удался: {e2}")
        except Exception as e:
            logger.warning(f"gdown недоступен: {e}")
        
        # Find downloaded files
        files = []
        for item in self.download_dir.iterdir():
            if item.is_file() and item.name not in ('debug_screenshot_gdrive.png',):
                files.append(item)
            elif item.is_dir():
                for sub in item.rglob('*'):
                    if sub.is_file() and sub.name not in ('debug_screenshot_gdrive.png',):
                        files.append(sub)
        
        if files:
            # Move files to root of download_dir if in subdirs
            result = []
            for f in files:
                if f.parent != self.download_dir:
                    target = self.download_dir / f.name
                    # avoid collision
                    if target.exists() and target != f:
                        base, ext = target.stem, target.suffix
                        i = 1
                        while (self.download_dir / f"{base}_{i}{ext}").exists():
                            i += 1
                        target = self.download_dir / f"{base}_{i}{ext}"
                    try:
                        shutil.move(str(f), str(target))
                    except Exception:
                        shutil.copy2(str(f), str(target))
                    result.append(target)
                else:
                    result.append(f)
            # cleanup empty dirs
            for item in self.download_dir.iterdir():
                if item.is_dir():
                    try:
                        shutil.rmtree(item)
                    except Exception:
                        pass
            return result
        
        # Fallback to playwright if gdown didn't work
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
                
                context = browser.new_context(**context_args)
                page = context.new_page()
                
                logger.info(f"Открытие страницы: {self.config.yadisk.url}")
                page.goto(self.config.yadisk.url, timeout=self.config.yadisk.timeout * 1000)
                page.wait_for_load_state('domcontentloaded', timeout=self.config.yadisk.timeout * 1000)
                time.sleep(8)
                
                debug_screenshot = self.download_dir / "debug_screenshot_gdrive.png"
                page.screenshot(path=str(debug_screenshot))
                logger.debug(f"Скриншот страницы сохранен: {debug_screenshot}")
                
                downloaded_files = self._download_from_page(page, context)
                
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
    
    def _extract_folder_id(self, url: str) -> str | None:
        patterns = [
            r'/folders/([a-zA-Z0-9_-]+)',
            r'id=([a-zA-Z0-9_-]+)',
        ]
        for pattern in patterns:
            match = re.search(pattern, url)
            if match:
                return match.group(1)
        return None
    
    def _prepare_download_dir(self):
        if self.download_dir.exists():
            for item in self.download_dir.iterdir():
                if item.is_dir():
                    shutil.rmtree(item, ignore_errors=True)
                else:
                    item.unlink(missing_ok=True)
        self.download_dir.mkdir(parents=True, exist_ok=True)
    
    def _download_from_page(self, page, context) -> list[Path]:
        downloaded_files = []
        
        try:
            # Попробуем найти все файлы через разные селекторы
            files_info = page.evaluate('''() => {
                const files = [];
                // Различные селекторы для Google Drive
                const selectors = [
                    'div[role="row"][data-id]',
                    'div[aria-label][data-target="doc"]',
                    'c-wiz div[role="listitem"]',
                    '.a-U-J',
                ];
                
                for (let sel of selectors) {
                    const items = document.querySelectorAll(sel);
                    items.forEach(item => {
                        const dataId = item.getAttribute('data-id');
                        const ariaLabel = item.getAttribute('aria-label');
                        if (dataId && !dataId.includes('folder')) {
                            // Попробуем найти название
                            const nameEl = item.querySelector('[role="gridcell"] span') || 
                                          item.querySelector('.KL4NAf') ||
                                          item.querySelector('[data-tooltip]');
                            const name = nameEl?.textContent || ariaLabel || dataId;
                            if (name && name.trim()) {
                                files.push({id: dataId, name: name.trim()});
                            }
                        }
                    });
                    if (files.length > 0) break;
                }
                return files;
            }''')
            
            if files_info and len(files_info) > 0:
                logger.info(f"Найдено файлов в Google Drive: {len(files_info)}")
                for i, file_info in enumerate(files_info, 1):
                    try:
                        file_id = file_info['id']
                        name = file_info['name']
                        # Убираем лишние символы из имени
                        safe_name = re.sub(r'[<>:"/\\|?*]', '_', name)
                        dest_path = self.download_dir / safe_name
                        download_url = f"https://drive.google.com/uc?export=download&id={file_id}"
                        logger.info(f"[{i}/{len(files_info)}] Скачивание: {safe_name}")
                        response = page.request.get(download_url, timeout=600000)
                        if response.status == 200:
                            content = response.body()
                            with open(dest_path, 'wb') as f:
                                f.write(content)
                            downloaded_files.append(dest_path)
                            logger.info(f"Файл скачан: {dest_path} ({len(content)/1024/1024:.2f} MB)")
                        else:
                            logger.warning(f"Статус {response.status} при скачивании {name}")
                    except Exception as e:
                        logger.error(f"Ошибка при скачивании файла: {e}")
                        continue
                return downloaded_files
            else:
                logger.warning("Файлы не найдены. Попробуем альтернативный способ...")
                # Альтернативный подход - искать ссылки на файлы
                file_links = page.evaluate('''() => {
                    const links = [];
                    document.querySelectorAll('a[href*="/file/d/"]').forEach(a => {
                        const href = a.href;
                        const match = href.match(/\\/file\\/d\\/([a-zA-Z0-9_-]+)/);
                        if (match) {
                            links.push({id: match[1], href: href, text: a.textContent});
                        }
                    });
                    return links;
                }''')
                if file_links:
                    logger.info(f"Найдено ссылок на файлы: {len(file_links)}")
                    for i, link_info in enumerate(file_links, 1):
                        try:
                            file_id = link_info['id']
                            name = link_info['text'].strip() or f"file_{file_id}"
                            safe_name = re.sub(r'[<>:"/\\|?*]', '_', name)
                            dest_path = self.download_dir / safe_name
                            download_url = f"https://drive.google.com/uc?export=download&id={file_id}"
                            logger.info(f"[{i}/{len(file_links)}] Скачивание: {safe_name}")
                            response = page.request.get(download_url, timeout=600000)
                            if response.status == 200:
                                content = response.body()
                                with open(dest_path, 'wb') as f:
                                    f.write(content)
                                downloaded_files.append(dest_path)
                                logger.info(f"Файл скачан: {dest_path}")
                        except Exception as e:
                            logger.error(f"Ошибка: {e}")
                            continue
                    return downloaded_files
        except Exception as e:
            logger.error(f"Ошибка при парсинге Google Drive: {e}")
        
        logger.warning("Не удалось автоматически скачать файлы с Google Drive.")
        return downloaded_files
