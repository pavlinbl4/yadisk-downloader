"""
Загрузчик для Cloud.mail.ru
"""
import re
import json
import time
import shutil
from pathlib import Path
from playwright.sync_api import sync_playwright, TimeoutError as PlaywrightTimeout
from loguru import logger
from src.config import Config
from src.services.base import BaseDownloader


class MailRuCloudService(BaseDownloader):
    def get_name(self) -> str:
        return "Mail.ru Cloud"
    
    def can_handle(self, url: str) -> bool:
        url_lower = url.lower()
        return "cloud.mail.ru" in url_lower
    
    def download(self) -> list[Path]:
        downloaded_files = []
        self._prepare_download_dir()
        
        logger.info(f"Mail.ru Cloud URL: {self.config.yadisk.url}")
        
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
                time.sleep(5)
                
                debug_screenshot = self.download_dir / "debug_screenshot_mailru.png"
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
            # Попробуем найти кнопку "Скачать все" или "Скачать"
            download_button = None
            selectors = [
                'button:has-text("Скачать всё")',
                'button:has-text("Скачать все")',
                '[data-testid="download-all"]',
                '.b-button__text:has-text("Скачать")',
                'button:has-text("Скачать")',
            ]
            
            for selector in selectors:
                try:
                    element = page.locator(selector).first
                    element.wait_for(state='visible', timeout=3000)
                    if element.is_visible():
                        download_button = element
                        break
                except:
                    continue
            
            if download_button:
                logger.info("Найдена кнопка скачивания на Cloud.mail.ru")
                try:
                    with page.expect_download(timeout=600000) as download_info:
                        download_button.click()
                        logger.info("Клик по кнопке скачивания выполнен")
                    download = download_info.value
                    file_path = self.download_dir / download.suggested_filename
                    download.save_as(str(file_path))
                    logger.info(f"Файл успешно скачан: {file_path}")
                    downloaded_files.append(file_path)
                    return downloaded_files
                except Exception as e:
                    logger.warning(f"Не удалось скачать через кнопку: {e}")
            
            # Если кнопка не найдена, попробуем найти файлы
            files_info = page.evaluate('''() => {
                const files = [];
                // Попробуем различные селекторы
                const items = document.querySelectorAll('[data-id], .item, .file-item, tr[data-item-id]');
                items.forEach(item => {
                    const nameEl = item.querySelector('.name, .item__name, [title]');
                    const name = nameEl?.textContent?.trim() || nameEl?.getAttribute('title') || '';
                    if (name && name.length > 0 && !name.includes('Папка')) {
                        files.push({name: name, element: true});
                    }
                });
                return files;
            }''')
            
            if files_info and len(files_info) > 0:
                logger.info(f"Найдено элементов: {len(files_info)}")
                # Для mail.ru часто нужно нажимать на каждый файл
                logger.warning("Для поштучного скачивания с Cloud.mail.ru требуется более сложная логика. Попробуйте скачать через браузер.")
            else:
                logger.warning("Файлы не найдены на странице. Возможно, требуется авторизация или структура страницы изменилась.")
                
        except Exception as e:
            logger.error(f"Ошибка при скачивании с Cloud.mail.ru: {e}")
            raise
        
        return downloaded_files
