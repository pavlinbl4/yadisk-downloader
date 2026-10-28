"""
Базовый класс для загрузчиков облачных хранилищ
"""
from pathlib import Path
from abc import ABC, abstractmethod
from src.config import Config


class BaseDownloader(ABC):
    """Базовый класс для всех загрузчиков"""
    
    def __init__(self, config: Config):
        self.config = config
        self.download_dir = Path(config.yadisk.download_dir)
        self.download_dir.mkdir(parents=True, exist_ok=True)
    
    @abstractmethod
    def can_handle(self, url: str) -> bool:
        """Проверяет, может ли загрузчик обработать данный URL"""
        pass
    
    @abstractmethod
    def download(self) -> list[Path]:
        """Скачивает файлы"""
        pass
    
    @abstractmethod
    def get_name(self) -> str:
        """Название сервиса"""
        pass
