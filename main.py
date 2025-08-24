# -*- coding: utf-8 -*-
"""
ASP re-dl checker (Playwright + Telegram)
- переключает язык на русский
- выбирает: домен, услугу, филиал
- ищет свободные даты до DEADLINE
- шлёт уведомления в Telegram (через requests, без тяжелых зависимостей)

Переменные окружения (на Render или локально через .env):
  TELEGRAM_TOKEN   - токен бота от @BotFather
  CHAT_ID          - ваш chat_id (узнать у @userinfobot)
  DEADLINE         - необязательно, крайняя дата, формат YYYY-MM-DD (по умолчанию 2025-09-15)
  CHECK_EVERY_SEC  - необязательно, интервал проверки в секундах (по умолчанию 600)
  DOMAIN_LABEL     - необязательно, по умолчанию "Экзамен для выпускников РМ"
  OFFICE_LABEL     - необязательно, по умолчанию "DECA Chișinău Sălci milor 28"
  SERVICES         - необязательно, список через запятую:
                     "Категория B коробка автомат,Практический в срочном порядке категория B автомат"
  TARGET_URL       - необязательно, по умолчанию "https://re-dl.asp.gov.md/"
"""

import os
import re
import time
import json
import logging
import datetime as dt
from typing import List, Dict, Set

import requests
from playwright.sync_api import sync_playwright, TimeoutError as PlaywrightTimeoutError

URL = os.getenv("TARGET_URL", "https://re-dl.asp.gov.md/")
DEADLINE_STR = os.getenv("DEADLINE", "2025-09-15")
try:
    DEADLINE = dt.date.fromisoformat(DEADLINE_STR)
except Exception:
    DEADLINE = dt.date(2025, 9, 15)

CHECK_EVERY_SEC = int(os.getenv("CHECK_EVERY_SEC", "600"))
DOMAIN_LABEL = os.getenv("DOMAIN_LABEL", "Экзамен для выпускников РМ")
OFFICE_LABEL = os.getenv("OFFICE_LABEL", "DECA Chișinău Sălci milor 28")

SERVICES_DEFAULT = "Категория B коробка автомат,Практический в срочном порядке категория B автомат"
SERVICES = [s.strip() for s in os.getenv("SERVICES", SERVICES_DEFAULT).split(",") if s.strip()]

TELEGRAM_TOKEN = os.getenv("TELEGRAM_TOKEN", "").strip()
CHAT_ID = os.getenv("CHAT_ID", "").strip()
SEEN_FILE = os.getenv("SEEN_FILE", "seen.json")  # чтобы не спамить повторно

logging.basicConfig(level=logging.INFO, format="%(asctime)s | %(levelname)s | %(message)s")
log = logging.getLogger("asp-checker")

def telegram_send(text: str) -> None:
    if not TELEGRAM_TOKEN or not CHAT_ID:
        log.warning("Telegram не настроен: задайте TELEGRAM_TOKEN и CHAT_ID")
        return
    url = f"https://api.telegram.org/bot{TELEGRAM_TOKEN}/sendMessage"
    try:
        requests.post(url, data={"chat_id": CHAT_ID, "text": text}, timeout=20)
    except Exception as e:
        log.error(f"Ошибка отправки в Telegram: {e}")

def load_seen() -> Dict[str, Set[str]]:
    if not os.path.exists(SEEN_FILE):
        return {}
    try:
        with open(SEEN_FILE, "r", encoding="utf-8") as f:
            raw = json.load(f)
        return {k: set(v) for k, v in raw.items()}
    except Exception:
        return {}

def save_seen(seen: Dict[str, Set[str]]) -> None:
    data = {k: sorted(list(v)) for k, v in seen.items()}
    with open(SEEN_FILE, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)

def pick_option(page, selector: str, label: str):
    # пытаемся выбрать по тексту метки
    page.wait_for_selector(selector, timeout=15000)
    page.select_option(selector, label=label)

def try_click_ru(page):
    # пробуем найти переключатель языка "Рус" / "RU" / "RUS"
    for expr in [
        "//a[contains(., 'Рус')]",
        "//a[contains(., 'RUS')]",
        "//a[contains(., 'RU')]",
        "text=Рус",
        "text=RUS",
        "text=RU"
    ]:
        try:
            el = page.locator(expr)
            if el.count() > 0:
                el.first.click(timeout=2000)
                page.wait_for_timeout(500)
                return True
        except Exception:
            pass
    return False

def extract_dates(page) -> List[str]:
    dates: List[str] = []

    # Часто даты помечены как .available-day с атрибутом data-date
    try:
        loc = page.locator(".available-day")
        count = loc.count()
        for i in range(count):
            node = loc.nth(i)
            try:
                d = node.get_attribute("data-date")
                if d:
                    dates.append(d)
            except Exception:
                pass
    except Exception:
        pass

    # fallback: ищем любые data-date
    if not dates:
        try:
            loc = page.locator("[data-date]")
            count = loc.count()
            for i in range(count):
                node = loc.nth(i)
                d = node.get_attribute("data-date")
                if d:
                    dates.append(d)
        except Exception:
            pass

    # фильтр по DEADLINE и сортировка
    kept = []
    for s in dates:
        try:
            y, m, d = [int(x) for x in s.split("-")]
            date_obj = dt.date(y, m, d)
            if date_obj <= DEADLINE:
                kept.append(s)
        except Exception:
            continue

    return sorted(set(kept))

def check_once(pw):
    """Одна проверка по всем услугам. Возвращает словарь service -> список дат."""
    results = {}
    browser = pw.chromium.launch(headless=True)
    context = browser.new_context()
    page = context.new_page()

    try:
        for service in SERVICES:
            try:
                page.goto(URL, wait_until="load", timeout=45000)
            except PlaywrightTimeoutError:
                log.warning("Таймаут загрузки главной страницы")
                continue

            # язык
            try_click_ru(page)

            # домен
            pick_option(page, "#DomainId", DOMAIN_LABEL)
            page.wait_for_timeout(500)

            # услуга
            pick_option(page, "#ServiceId", service)
            page.wait_for_timeout(300)

            # филиал
            pick_option(page, "#OfficeId", OFFICE_LABEL)
            page.wait_for_timeout(800)

            # ждём подгрузки календаря / слотов
            page.wait_for_timeout(2000)

            slots = extract_dates(page)
            results[service] = slots

    finally:
        context.close()
        browser.close()

    return results

def main_loop():
    seen = load_seen()
    with sync_playwright() as pw:
        while True:
            try:
                data = check_once(pw)
            except Exception as e:
                log.error(f"Ошибка проверки: {e}")
                time.sleep(15)
                continue

            for service, dates in data.items():
                if not dates:
                    log.info(f"Нет мест для: {service}")
                    continue

                # не шлём дубликаты
                already = seen.get(service, set())
                new_dates = [d for d in dates if d not in already]
                if new_dates:
                    telegram_send(f"📅 Свободные места ({service}): {', '.join(new_dates)} (до {DEADLINE.isoformat()})")
                    seen.setdefault(service, set()).update(new_dates)
                    save_seen(seen)
                else:
                    log.info(f"Даты есть, но уже отправлялись: {service} -> {dates}")

            time.sleep(CHECK_EVERY_SEC)

if __name__ == "__main__":
    main_loop()
