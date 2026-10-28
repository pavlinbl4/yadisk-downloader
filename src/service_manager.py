"""
Менеджер для выбора подходящего загрузчика в зависимости от URL
"""
from loguru import logger
from src.config import Config
from src.services.yadisk import YaDiskService
from src.services.gdrive import GoogleDriveService
from src.services.mailru import MailRuCloudService


class ServiceManager:
    def __init__(self, config: Config):
        self.config = config
        self.services = [
            YaDiskService(config),
            GoogleDriveService(config),
            MailRuCloudService(config),
        ]
    
    def get_service(self, url: str):
        """Выбрать подходящий сервис для загрузки"""
        for service in self.services:
            if service.can_handle(url):
                logger.info(f"Выбран сервис: {service.get_name()}")
                return service
        raise ValueError(f"Не найден подходящий загрузчик для URL: {url}")
    
    def download(self, url: str = None) -> list:
        """Скачать файлы используя подходящий сервис"""
        target_url = url or self.config.yadisk.url
        service = self.get_service(target_url)
        # Обновляем URL в конфиге для совместимости
        self.config.yadisk.url = target_url
        return service.download()
