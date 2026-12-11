# Cloud Downloader (Universal)

Универсальный загрузчик файлов и папок с различных облачных хранилищ. 
Поддерживает Яндекс.Диск, Google Drive, Cloud.mail.ru.

Публичные ссылки Яндекс.Диска скачиваются через официальное API (без авторизации
и без риска попасть на страницу входа). Браузер Playwright используется как
фолбэк — например, для приватных ссылок, Google Drive и Cloud.mail.ru.

## Поддерживаемые сервисы

- **Яндекс.Диск** (`disk.yandex.ru`, `yadi.sk`) - полная поддержка, как и раньше
- **Google Drive** (`drive.google.com`) - поддержка публичных папок и файлов
- **Cloud.mail.ru** (`cloud.mail.ru`) - поддержка публичных ссылок

## Требования

- Python 3.12+
- [uv](https://docs.astral.sh/uv/) (рекомендуется) или обычный `venv`
- Утилита `unar` — нужна только для распаковки RAR / 7z / tar и т.п.
  (ZIP распаковывается встроенными средствами Python)

## Установка

```bash
# 1. Зависимости Python
uv sync

# 2. Браузеры Playwright (ОБЯЗАТЕЛЬНО)
uv run playwright install chromium
```

## Запуск

```bash
# CLI-режим: ссылка и папка аргументами (автоматически определит сервис)
uv run main.py "https://disk.yandex.ru/d/..." ./downloads
uv run main.py "https://drive.google.com/drive/folders/..." ./downloads
uv run main.py "https://cloud.mail.ru/public/..." ./downloads

# Стандартный режим: URL и папка берутся из config.yaml
uv run main.py

# Интерактивная авторизация (для приватных ссылок Яндекс.Диска)
uv run main.py --login
```

## Тестовые ссылки

Для тестирования:
- Google Drive: https://drive.google.com/drive/folders/1ZBS8zx8jBtyFVJYSnB9cU1RxTnGi1SIn?usp=share_link
- Cloud.mail.ru: https://cloud.mail.ru/public/3E7r/GM2RqTnkZ

## Конфигурация (`config.yaml`)

```yaml
yadisk:
  url: "https://disk.yandex.ru/..."  # ссылка на любое поддерживаемое хранилище
  download_dir: "./downloads"        # куда сохранять
  timeout: 60
  download_timeout: 600

browser:
  type: "chromium"
  headless: true
  slow_mo: 100
  auth_state_file: "./auth/yandex_state.json"

logging:
  level: "INFO"
  log_file: "./logs/downloader.log"
  rotation: "10 MB"
  retention: "7 days"

extract:
  enabled: true
  extract_dir: null
  delete_archive: false
```

## Структура проекта

```
main.py                # точка входа, CLI
config.yaml            # настройки
src/
├── service_manager.py # выбор загрузчика по URL
├── config.py           # загрузка конфигурации
├── auth.py             # интерактивная авторизация
├── extractor.py        # распаковка архивов
├── logger.py           # настройка loguru
└── services/
    ├── base.py         # базовый класс
    ├── yadisk.py       # Яндекс.Диск
    ├── gdrive.py       # Google Drive
    └── mailru.py       # Cloud.mail.ru
```
