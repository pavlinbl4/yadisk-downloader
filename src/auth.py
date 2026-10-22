"""
Модуль для интерактивной авторизации и сохранения сессии Яндекс.Паспорта
"""
from pathlib import Path
from playwright.sync_api import sync_playwright
from loguru import logger


def interactive_login(config):
    """
    Открывает браузер для ручной авторизации и сохраняет состояние сессии.
    """
    state_file = Path(config.browser.auth_state_file)
    state_file.parent.mkdir(parents=True, exist_ok=True)

    logger.info("Запуск интерактивной авторизации...")
    logger.info("Откроется браузер. Пожалуйста, войдите в аккаунт Яндекс.")
    logger.info("После успешного входа и попадания на главную страницу Яндекс.Диска, нажмите Enter в терминале.")

    with sync_playwright() as p:
        # Запускаем браузер в видимом режиме (headless=False)
        browser = p.chromium.launch(headless=False, slow_mo=100)
        context = browser.new_context()
        page = context.new_page()

        # Переходим на страницу авторизации
        page.goto("https://passport.yandex.ru/auth?origin=disk&_openstat=disk3%3Bmain")

        # Ждем ввода пользователя
        input(">>> Нажмите Enter, когда успешно авторизуетесь и увидите содержимое диска...")

        # Сохраняем состояние (cookies, localStorage)
        context.storage_state(path=str(state_file))
        logger.success(f"Сессия успешно сохранена в: {state_file}")

        browser.close()