# Закладки PDF

Програма для Android: шукає PDF, додає закладки за розміром шрифту й об'єднує файли.

- `core.py` — обробка PDF, `main.py` — вікно на Kivy
- APK: **Actions → Build APK → останній запуск → Artifacts → pdfbookmarks-apk**
- Запуск на комп'ютері: `pip install -r requirements.txt && python main.py`
- Тести: `python -m unittest discover -s tests`

APK підписано тестовим ключем. Якщо кеш GitHub Actions очистився, нова збірка матиме
інший ключ: перед встановленням видаліть стару версію програми.
