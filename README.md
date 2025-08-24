# ASP Exam Checker (Render)

Мониторинг свободных мест на https://re-dl.asp.gov.md/ и уведомления в Telegram.

## Быстрый запуск (Render.com)

1) **Создайте Telegram-бота**
   - Откройте @BotFather → `/newbot` → получите `TELEGRAM_TOKEN`.
   - Напишите своему боту любое сообщение.
   - Узнайте `CHAT_ID` у @userinfobot.

2) **Скачайте этот проект** и загрузите в новый репозиторий GitHub.

3) **Render → New + → Blueprint** → укажите ссылку на ваш репозиторий.
   Render увидит `render.yaml` и создаст Worker-сервис.

4) **Environment Variables** (в настройках сервиса на Render):
   - `TELEGRAM_TOKEN` = токен вашего бота
   - `CHAT_ID` = ваш chat_id
   - (опционально) `DEADLINE` = `2025-09-15`
   - (опционально) `CHECK_EVERY_SEC` = `600`
   - (опционально) `DOMAIN_LABEL` = `Экзамен для выпускников РМ`
   - (опционально) `OFFICE_LABEL` = `DECA Chișinău Sălci milor 28`
   - (опционально) `SERVICES` = `Категория B коробка автомат,Практический в срочном порядке категория B автомат`

5) **Deploy.** Посмотрите логи — должно появиться `"Нет мест для: ..."` или сообщение об отправке в Telegram при наличии слотов.

## Локальный запуск

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
playwright install
export TELEGRAM_TOKEN=... CHAT_ID=...
python main.py
```

## Как это работает
- Скрипт каждые `CHECK_EVERY_SEC` секунд заходит на страницу, переключает сайт на **русский**, выбирает заданные поля формы и пытается найти доступные даты (до `DEADLINE`).
- Новые даты отправляются в Telegram. Повторы не спамятся (хранятся в `seen.json`).

Если Render ругается на зависимости браузера, это решает команда в `render.yaml`:
`playwright install --with-deps`.
