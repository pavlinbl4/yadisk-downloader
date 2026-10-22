"""
Модуль для распаковки скачанных архивов
"""

import shutil
import subprocess
import zipfile
from pathlib import Path
from loguru import logger


class ArchiveExtractor:
    # Форматы, которые умеет распаковывать утилита unar (RAR и др.)
    UNAR_SUPPORTED = {
        '.rar', '.7z', '.tar', '.gz', '.tgz', '.bz2', '.tbz2',
        '.xz', '.txz', '.lha', '.lzh', '.cbr', '.cbz',
    }

    def __init__(self, extract_dir: Path | None = None, delete_archive: bool = False):
        self.extract_dir = extract_dir
        self.delete_archive = delete_archive

    def extract(self, archive_path: Path) -> Path | None:
        """
        Распаковать архив и вернуть путь к распакованной папке

        Args:
            archive_path: Путь к архиву

        Returns:
            Путь к распакованной папке или None при ошибке
        """
        if not archive_path.exists():
            logger.error(f"Архив не найден: {archive_path}")
            return None

        suffix = archive_path.suffix.lower()

        if suffix == '.zip':
            return self._extract_zip(archive_path)
        if suffix in self.UNAR_SUPPORTED:
            return self._extract_with_unar(archive_path)
        logger.warning(f"Формат {suffix} не поддерживается для автоматической распаковки")
        return None

    def _extract_with_unar(self, archive_path: Path) -> Path | None:
        """Распаковать архив с помощью утилиты unar (RAR, 7z и др.)."""
        try:
            extract_to = self.extract_dir or archive_path.parent
            extract_to.mkdir(parents=True, exist_ok=True)
            logger.info(f"Распаковка архива (unar) в: {extract_to}")

            result = subprocess.run(
                ['unar', '-o', str(extract_to), '-f', '-q', str(archive_path)],
                capture_output=True,
                text=True,
                timeout=600,
            )
            if result.returncode != 0:
                logger.error(
                    f"unar не смог распаковать {archive_path} (код {result.returncode}): "
                    f"{result.stderr.strip() or result.stdout.strip()}"
                )
                return None

            logger.info(f"Архив успешно распакован: {extract_to}")

            if self.delete_archive:
                archive_path.unlink()
                logger.info(f"Архив удален: {archive_path}")

            return extract_to

        except subprocess.TimeoutExpired:
            logger.error(f"Таймаут при распаковке архива: {archive_path}")
            return None
        except FileNotFoundError:
            logger.error("Утилита unar не найдена. Установите её: brew install unar")
            return None
        except Exception as e:
            logger.error(f"Ошибка при распаковке архива: {e}")
            return None

    def _extract_zip(self, archive_path: Path) -> Path | None:
        """Распаковать ZIP архив"""
        try:
            # Определяем папку для распаковки
            if self.extract_dir:
                # Если указана конкретная папка - используем её
                extract_to = self.extract_dir
            else:
                # По умолчанию распаковываем в ту же папку, где лежит архив
                extract_to = archive_path.parent

            extract_to.mkdir(parents=True, exist_ok=True)
            logger.info(f"Распаковка архива в: {extract_to}")

            with zipfile.ZipFile(archive_path, 'r') as zip_ref:
                # Получаем список файлов
                file_list = zip_ref.namelist()
                logger.info(f"В архиве найдено {len(file_list)} файлов/папок")

                # Распаковываем
                for file_info in zip_ref.infolist():
                    # Обрабатываем кодировку имен файлов (важно для кириллицы)
                    filename = file_info.filename

                    # Пробуем декодировать из CP437 (стандартная кодировка ZIP)
                    try:
                        decoded_filename = filename.encode('cp437').decode('utf-8')
                        file_info.filename = decoded_filename
                    except (UnicodeDecodeError, UnicodeEncodeError):
                        # Если не получилось, пробуем другие кодировки
                        try:
                            decoded_filename = filename.encode('cp437').decode('cp866')
                            file_info.filename = decoded_filename
                        except (UnicodeDecodeError, UnicodeEncodeError):
                            # Оставляем как есть
                            pass

                    zip_ref.extract(file_info, extract_to)

            logger.info(f"Архив успешно распакован: {extract_to}")

            # Удаляем архив, если нужно
            if self.delete_archive:
                archive_path.unlink()
                logger.info(f"Архив удален: {archive_path}")

            return extract_to

        except zipfile.BadZipFile:
            logger.error(f"Поврежденный ZIP архив: {archive_path}")
            return None
        except Exception as e:
            logger.error(f"Ошибка при распаковке архива: {e}")
            return None