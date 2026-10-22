"""
Модуль для загрузки конфигурации из YAML файла
"""

import yaml
from dataclasses import dataclass
from pathlib import Path


@dataclass
class YaDiskConfig:
    url: str
    download_dir: str
    timeout: int
    download_timeout: int


@dataclass
class BrowserConfig:
    type: str = "chromium"
    headless: bool = True
    slow_mo: int = 100
    auth_state_file: str = "./auth/yandex_state.json"


@dataclass
class LoggingConfig:
    level: str
    log_file: str
    rotation: str
    retention: str


@dataclass
class ExtractConfig:
    enabled: bool
    extract_dir: str | None
    delete_archive: bool


@dataclass
class Config:
    yadisk: YaDiskConfig
    browser: BrowserConfig
    logging: LoggingConfig
    extract: ExtractConfig


def load_config(config_path: str) -> Config:
    path = Path(config_path)

    if not path.exists():
        raise FileNotFoundError(f"Файл конфигурации не найден: {config_path}")

    with open(path, 'r', encoding='utf-8') as f:
        data = yaml.safe_load(f)

    yadisk_config = YaDiskConfig(
        url=data['yadisk']['url'],
        download_dir=data['yadisk']['download_dir'],
        timeout=data['yadisk']['timeout'],
        download_timeout=data['yadisk']['download_timeout']
    )

    browser_data = data.get('browser', {})
    browser_config = BrowserConfig(
        type=browser_data.get('type', 'chromium'),
        headless=browser_data.get('headless', True),
        slow_mo=browser_data.get('slow_mo', 100),
        auth_state_file=browser_data.get('auth_state_file', './auth/yandex_state.json')
    )

    logging_config = LoggingConfig(
        level=data['logging']['level'],
        log_file=data['logging']['log_file'],
        rotation=data['logging']['rotation'],
        retention=data['logging']['retention']
    )

    # Загружаем настройки распаковки (опционально)
    extract_data = data.get('extract', {})
    extract_config = ExtractConfig(
        enabled=extract_data.get('enabled', True),
        extract_dir=extract_data.get('extract_dir'),
        delete_archive=extract_data.get('delete_archive', False)
    )

    return Config(
        yadisk=yadisk_config,
        browser=browser_config,
        logging=logging_config,
        extract=extract_config
    )