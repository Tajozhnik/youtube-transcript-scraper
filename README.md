# YouTube Transcript Scraper

Скачивает оригинальные субтитры со всех видео YouTube-канала (Shorts и/или обычные) и складывает в один текстовый файл. Умеет в резюм — при перезапуске обрабатывает только новые видео.

Удобен для:
- сбора датасетов из публичных каналов;
- анализа контента, поиска цитат, суммаризации;
- архивации расшифровок.

## Возможности

- ✅ Парсинг Shorts и/или обычных видео (галочками).
- ✅ Современный GUI на customtkinter с прогресс-баром и логом в реальном времени.
- ✅ CLI-режим для скриптов и серверов.
- ✅ Резюм после остановки — состояние пишется в `processed.json` после каждого видео.
- ✅ Поддерживает приоритет ручных субтитров над автоматическими.
- ✅ Дедупликация повторяющихся строк в авто-субтитрах (rolling captions).
- ✅ Обход YouTube anti-bot 2026 через `cookies.txt` + Node.js + EJS.

## Скриншот

![GUI screenshot](screenshot.png)

## Системные требования

- **Python 3.10+**
- **Node.js 20+** — нужен `yt-dlp` для решения JS challenge от YouTube. Скачать: https://nodejs.org
- Cookies авторизованного аккаунта YouTube в формате Netscape (`cookies.txt`).

## Установка

```bash
git clone https://github.com/Tajozhnik/youtube-transcript-scraper.git
cd youtube-transcript-scraper
pip install -r requirements.txt
```

Проверь, что Node.js доступен:

```bash
node --version
```

## Получение cookies.txt

YouTube агрессивно блокирует анонимные запросы — без куки получить субтитры почти ничего не выйдет.

1. Открой Chrome / Edge / Firefox и залогинься на youtube.com.
2. Поставь расширение [Get cookies.txt LOCALLY](https://chromewebstore.google.com/detail/get-cookiestxt-locally/cclelndahbckbenkjhflpdbgdldlbecc).
3. На странице youtube.com нажми на иконку расширения → **Export → cookies.txt**.
4. Положи файл рядом со скриптом и переименуй в `cookies.txt`.

> ⚠️ `cookies.txt` — это твоя авторизация в Google. Никогда не коммить его в git. В `.gitignore` он уже занесён.

## Запуск GUI

```bash
python gui.py
```

1. Вставь URL канала (например, `https://www.youtube.com/@channelname`).
2. Укажи путь к `cookies.txt` (по умолчанию подхватит файл рядом со скриптом).
3. Отметь чекбоксы **Shorts** и/или **Standard videos**.
4. Жми **▶ Старт**.

Можно остановить в любой момент кнопкой **■ Стоп** — прогресс сохранится. Кнопка **Сбросить прогресс** удаляет `processed.json` и заставляет обработать всё заново (на сам файл с расшифровками не влияет).

## Запуск из консоли

```bash
# Только Shorts (по умолчанию)
python scrape_shorts.py "https://www.youtube.com/@channelname"

# Shorts + обычные видео
python scrape_shorts.py "https://www.youtube.com/@channelname" --videos

# Только обычные видео
python scrape_shorts.py "https://www.youtube.com/@channelname" --no-shorts --videos

# Свои пути к cookies / output
python scrape_shorts.py "https://www.youtube.com/@channelname" \
    --cookies ./my_cookies.txt \
    --output ./out/my_channel.txt
```

## Формат вывода

В `transcripts.txt` каждое видео идёт блоком вида:

```
======================================================================
VIDEO ID: rSbKZXx1aG8
KIND:     shorts
TITLE:    From Boxing Discipline to Rolls Royce
URL:      https://www.youtube.com/shorts/rSbKZXx1aG8
LANG:     en-orig
======================================================================
текст расшифровки
...
```

`processed.json` хранит ID всех обработанных видео и причины ошибок:

```json
{
  "processed": ["abc123", "xyz789"],
  "failed": {
    "deleted_id": "no_subtitles"
  }
}
```

## Как это работает

1. `yt-dlp` достаёт список видео канала через `extract_flat`.
2. Для каждого нового ID скачиваются `.vtt`-субтитры (приоритет: ручные `en` → автоматические).
3. Парсер VTT чистит таймкоды, теги, дубликаты строк.
4. Текст дописывается в `transcripts.txt`, ID — в `processed.json`.

YouTube требует решения JS-challenge (т.н. "n-challenge"). За это отвечает связка `yt-dlp-ejs` + Node.js — без них `yt-dlp` начиная с конца 2025 г. возвращает только превью.

## Возможные проблемы

| Симптом | Решение |
|---|---|
| `Sign in to confirm you're not a bot` | Нужен `cookies.txt`, см. раздел выше. |
| `JS Challenge Providers: node (unavailable)` | Установи Node.js 20+ и `yt-dlp-ejs` (`pip install yt-dlp-ejs`). |
| `Failed to decrypt with DPAPI` (Edge) | Используй cookies.txt, а не `--cookies-from-browser edge`. |
| `Could not copy Chrome cookie database` | Полностью закрой Chrome (включая фоновые процессы) или используй cookies.txt. |
| `Video unavailable` для отдельных видео | Видео удалено / приватное — пропускается, помечается в `failed`. |

## Юридическая часть

Тулза скачивает только публично доступные субтитры. Используй ответственно:
- уважай авторские права — расшифровки чужих видео не публикуй без разрешения автора;
- соблюдай [Terms of Service YouTube](https://www.youtube.com/static?template=terms);
- личные cookies никогда не коммить в публичный репозиторий.

## Лицензия

[MIT](LICENSE)
