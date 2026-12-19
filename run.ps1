# Запуск локально (Windows)
# 1) Настройте .env (скопируйте из .env.example)
Copy-Item .env.example .env
# 2) Первый запуск: создание venv и установка зависимостей
.\setup.ps1
# 3) Включить сервер (без учёта .env — загрузка .env происходит автоматически)
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
