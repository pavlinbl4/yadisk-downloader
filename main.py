#!/usr/bin/env python3
"""
Точка входа для загрузчика Яндекс.Диска.
"""
import sys
import argparse
from pathlib import Path
from src.config import load_config
from src.logger import setup_logger
from src.downloader import YaDiskDownloader
from src.auth import interactive_login  # <-- Импортируем модуль авторизации


def main():
    """Основная функция приложения"""
    parser = argparse.ArgumentParser(description="Загрузчик файлов с Яндекс.Диска")
    parser.add_argument("url", nargs="?", help="Ссылка на Яндекс.Диск")
    parser.add_argument("output_dir", nargs="?", help="Директория для сохранения файлов")
    # НОВЫЙ АРГУМЕНТ
    parser.add_argument("--login", action="store_true",
                        help="Запустить интерактивную авторизацию для сохранения сессии")

    args = parser.parse_args()

    # Загружаем базовый конфиг
    try:
        config = load_config('config.yaml')
    except Exception as e:
        print(f"Ошибка загрузки конфигурации: {e}")
        sys.exit(1)

    logger = setup_logger(config.logging)

    # РЕЖИМ 0: Интерактивная авторизация
    if args.login:
        try:
            interactive_login(config)
            sys.exit(0)
        except Exception as e:
            logger.error(f"Ошибка при авторизации: {e}")
            sys.exit(1)

    # Режим 1: CLI — переданы URL и output_dir
    if args.url and args.output_dir:
        try:
            # Переопределяем URL и output_dir из аргументов
            config.yadisk.url = args.url
            config.yadisk.download_dir = args.output_dir
            logger.info(f"Запуск загрузчика Яндекс.Диска (CLI режим)")
            logger.info(f"URL: {args.url}")
            logger.info(f"Output dir: {args.output_dir}")

            downloader = YaDiskDownloader(config)
            downloaded_files = downloader.download()

            if downloaded_files:
                for file_path in downloaded_files:
                    print(file_path)
            logger.info(f"Скачивание завершено. Файлов: {len(downloaded_files)}")
            sys.exit(0)
        except Exception as e:
            logger.error(f"Ошибка при скачивании: {e}")
            sys.exit(1)

    # Режим 2: Стандартный — читает всё из config.yaml
    else:
        logger.info("Запуск загрузчика Яндекс.Диска")
        try:
            downloader = YaDiskDownloader(config)
            downloaded_files = downloader.download()

            if downloaded_files:
                for file_path in downloaded_files:
                    print(file_path)
            logger.info("Скачивание завершено успешно")
            sys.exit(0)
        except Exception as e:
            logger.error(f"Ошибка при скачивании: {e}")
            sys.exit(1)


if __name__ == "__main__":
    main()