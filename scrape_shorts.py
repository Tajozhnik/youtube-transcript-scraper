"""
Парсер расшифровок YouTube (Shorts и/или обычные видео) с канала.

Используется как библиотека из gui.py, либо запускается напрямую
для CLI-режима (с настройками по умолчанию).
"""

from __future__ import annotations

import json
import os
import re
import sys
import tempfile
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Iterable

from yt_dlp import YoutubeDL

BASE_DIR = Path(__file__).parent
TRANSCRIPTS_FILE = BASE_DIR / "transcripts.txt"
STATE_FILE = BASE_DIR / "processed.json"
DEFAULT_COOKIES_FILE = BASE_DIR / "cookies.txt"


# ---------- VTT parsing ---------------------------------------------------

_TS_LINE = re.compile(r"\d{2}:\d{2}:\d{2}\.\d{3}\s*-->")
_TAG = re.compile(r"<[^>]+>")


def parse_vtt(vtt_text: str) -> str:
    """Извлекает чистый текст из WebVTT, убирает дубли (типичные для авто-субтитров)."""
    lines: list[str] = []
    for raw in vtt_text.splitlines():
        line = raw.strip()
        if not line:
            continue
        if line.startswith("WEBVTT"):
            continue
        if line.startswith(("Kind:", "Language:", "NOTE", "STYLE")):
            continue
        if _TS_LINE.search(line):
            continue
        if line.isdigit():
            continue
        clean = _TAG.sub("", line).strip()
        if not clean:
            continue
        if lines and lines[-1] == clean:
            continue
        lines.append(clean)

    deduped: list[str] = []
    for line in lines:
        if deduped and (line.startswith(deduped[-1]) or deduped[-1].endswith(line)):
            if len(line) > len(deduped[-1]):
                deduped[-1] = line
            continue
        deduped.append(line)

    return "\n".join(deduped).strip()


# ---------- State ---------------------------------------------------------


def load_state(path: Path = STATE_FILE) -> dict:
    if path.exists():
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            data.setdefault("processed", [])
            data.setdefault("failed", {})
            return data
        except json.JSONDecodeError:
            pass
    return {"processed": [], "failed": {}}


def save_state(state: dict, path: Path = STATE_FILE) -> None:
    path.write_text(
        json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8"
    )


# ---------- yt-dlp options -----------------------------------------------


def _base_ydl_opts(cookies_file: Path | None = None) -> dict:
    opts: dict = {
        "quiet": True,
        "no_warnings": True,
        "ignoreerrors": True,
        # Включаем Node.js как JS runtime для решения YouTube challenge
        "js_runtimes": {"node": {}},
    }
    if cookies_file and Path(cookies_file).exists():
        opts["cookiefile"] = str(cookies_file)
    return opts


# ---------- Channel URL helpers ------------------------------------------


def normalize_channel_url(url: str) -> str:
    """Убирает /shorts, /videos, query-string и trailing slash."""
    url = url.strip()
    url = re.sub(r"\?.*$", "", url)
    url = re.sub(r"/(shorts|videos|featured|streams|community|playlists)/?$", "", url)
    return url.rstrip("/")


def build_section_urls(channel_url: str, *, shorts: bool, videos: bool) -> list[tuple[str, str]]:
    """Возвращает список (тип, url) для запрашиваемых разделов канала."""
    base = normalize_channel_url(channel_url)
    sections: list[tuple[str, str]] = []
    if shorts:
        sections.append(("shorts", f"{base}/shorts"))
    if videos:
        sections.append(("videos", f"{base}/videos"))
    return sections


# ---------- Video list ---------------------------------------------------


def fetch_video_list(
    channel_url: str,
    *,
    shorts: bool = True,
    videos: bool = False,
    cookies_file: Path | None = None,
    log: Callable[[str], None] = print,
) -> list[dict]:
    """Возвращает список dict'ов с id, title, kind для всех видео указанных разделов."""
    ydl_opts = _base_ydl_opts(cookies_file) | {
        "skip_download": True,
        "extract_flat": "in_playlist",
    }

    sections = build_section_urls(channel_url, shorts=shorts, videos=videos)
    if not sections:
        return []

    seen: set[str] = set()
    result: list[dict] = []

    def _add(entry: dict, kind: str) -> None:
        if not entry:
            return
        vid = entry.get("id")
        if not vid or vid in seen:
            return
        seen.add(vid)
        result.append({"id": vid, "title": entry.get("title", ""), "kind": kind})

    for kind, url in sections:
        log(f"[*] Получаем список ({kind}): {url}")
        try:
            with YoutubeDL(ydl_opts) as ydl:
                info = ydl.extract_info(url, download=False)
        except Exception as e:  # noqa: BLE001
            log(f"[!] Ошибка получения списка {kind}: {e}")
            continue
        if not info:
            log(f"[!] Пустой ответ для {kind}")
            continue
        entries: Iterable[dict] = info.get("entries") or []
        added = 0
        for e in entries:
            if not e:
                continue
            if e.get("_type") == "playlist" and e.get("entries"):
                for sub in e["entries"]:
                    before = len(seen)
                    _add(sub, kind)
                    if len(seen) > before:
                        added += 1
            else:
                before = len(seen)
                _add(e, kind)
                if len(seen) > before:
                    added += 1
        log(f"[*] {kind}: найдено {added}")

    log(f"[*] Всего видео: {len(result)}")
    return result


# ---------- Subtitles ----------------------------------------------------


def download_subtitles(
    video_id: str,
    work_dir: Path,
    *,
    cookies_file: Path | None = None,
) -> tuple[str, str] | None:
    """Скачивает субтитры (ручные или авто). Возвращает (lang, текст) или None."""
    out_template = str(work_dir / "%(id)s.%(ext)s")
    url = f"https://www.youtube.com/watch?v={video_id}"

    opts = _base_ydl_opts(cookies_file) | {
        "skip_download": True,
        "writesubtitles": True,
        "writeautomaticsub": True,
        "subtitlesformat": "vtt",
        "subtitleslangs": ["en-orig", "en", "en-US", "en-GB", "a.en"],
        "outtmpl": out_template,
    }

    info = None
    try:
        with YoutubeDL(opts) as ydl:
            info = ydl.extract_info(url, download=True)
    except Exception:  # noqa: BLE001
        info = None

    vtt_files = list(work_dir.glob(f"{video_id}*.vtt"))

    if not vtt_files and info:
        # fallback: попросить любой доступный язык
        subs = info.get("subtitles") or {}
        autos = info.get("automatic_captions") or {}
        any_lang = next(iter(subs.keys()), None) or next(iter(autos.keys()), None)
        if any_lang:
            opts2 = dict(opts)
            opts2["subtitleslangs"] = [any_lang]
            try:
                with YoutubeDL(opts2) as ydl:
                    ydl.extract_info(url, download=True)
            except Exception:  # noqa: BLE001
                pass
            vtt_files = list(work_dir.glob(f"{video_id}*.vtt"))

    if not vtt_files:
        return None

    vtt_path = vtt_files[0]
    lang = vtt_path.stem.split(".", 1)[1] if "." in vtt_path.stem else "unknown"
    text = parse_vtt(vtt_path.read_text(encoding="utf-8", errors="replace"))
    return lang, text


# ---------- Output -------------------------------------------------------


def append_transcript(
    video: dict, lang: str, text: str, output_file: Path = TRANSCRIPTS_FILE
) -> None:
    kind = video.get("kind", "video")
    if kind == "shorts":
        full_url = f"https://www.youtube.com/shorts/{video['id']}"
    else:
        full_url = f"https://www.youtube.com/watch?v={video['id']}"

    header = (
        f"\n{'=' * 70}\n"
        f"VIDEO ID: {video['id']}\n"
        f"KIND:     {kind}\n"
        f"TITLE:    {video.get('title', '')}\n"
        f"URL:      {full_url}\n"
        f"LANG:     {lang}\n"
        f"{'=' * 70}\n"
    )
    with output_file.open("a", encoding="utf-8") as f:
        f.write(header)
        f.write(text)
        f.write("\n")


# ---------- Orchestration -------------------------------------------------


@dataclass
class ScrapeStats:
    total: int = 0
    pending: int = 0
    done: int = 0  # успешно сохранены в этом запуске
    failed: int = 0  # не удалось в этом запуске
    already: int = 0  # были обработаны раньше


@dataclass
class ScrapeOptions:
    channel_url: str
    shorts: bool = True
    videos: bool = False
    cookies_file: Path | None = None
    output_file: Path = TRANSCRIPTS_FILE
    state_file: Path = STATE_FILE


def scrape(
    options: ScrapeOptions,
    *,
    on_log: Callable[[str], None] = print,
    on_progress: Callable[[int, int, str], None] | None = None,
    cancel_event: threading.Event | None = None,
) -> ScrapeStats:
    """Скачивает расшифровки. Возвращает статистику.

    on_progress(done, total, message) — вызывается после каждого видео.
    cancel_event — если установлен, обработка прервётся.
    """
    stats = ScrapeStats()
    state = load_state(options.state_file)
    processed_ids: set[str] = set(state["processed"])
    failed: dict = state["failed"]

    videos = fetch_video_list(
        options.channel_url,
        shorts=options.shorts,
        videos=options.videos,
        cookies_file=options.cookies_file,
        log=on_log,
    )
    stats.total = len(videos)
    if not videos:
        on_log("[!] Не удалось получить ни одного видео")
        return stats

    pending = [v for v in videos if v["id"] not in processed_ids]
    stats.already = stats.total - len(pending)
    stats.pending = len(pending)
    on_log(
        f"[*] Уже обработано: {stats.already}, к обработке: {stats.pending}"
    )

    options.output_file.touch(exist_ok=True)

    with tempfile.TemporaryDirectory(prefix="yt_subs_", dir=str(BASE_DIR)) as tmp:
        work_dir = Path(tmp)

        for i, video in enumerate(pending, 1):
            if cancel_event is not None and cancel_event.is_set():
                on_log("[!] Прервано пользователем")
                break

            vid = video["id"]
            title = video.get("title", "")
            on_log(f"[{i}/{len(pending)}] {vid}  {title[:60]}")

            for f in work_dir.glob(f"{vid}*"):
                try:
                    f.unlink()
                except OSError:
                    pass

            try:
                result = download_subtitles(
                    vid, work_dir, cookies_file=options.cookies_file
                )
                if not result or not result[1].strip():
                    on_log("    [-] Субтитров нет / видео недоступно")
                    failed[vid] = "no_subtitles"
                    processed_ids.add(vid)
                    state["processed"] = sorted(processed_ids)
                    state["failed"] = failed
                    save_state(state, options.state_file)
                    stats.failed += 1
                else:
                    lang, text = result
                    append_transcript(video, lang, text, options.output_file)
                    processed_ids.add(vid)
                    state["processed"] = sorted(processed_ids)
                    failed.pop(vid, None)
                    state["failed"] = failed
                    save_state(state, options.state_file)
                    on_log(f"    [+] [{lang}] сохранено ({len(text)} символов)")
                    stats.done += 1
            except Exception as e:  # noqa: BLE001
                on_log(f"    [-] Ошибка: {e}")
                failed[vid] = f"error: {e}"
                state["failed"] = failed
                save_state(state, options.state_file)
                stats.failed += 1
                time.sleep(1)

            if on_progress:
                on_progress(stats.already + stats.done + stats.failed, stats.total, title)

    on_log(f"\n[*] Готово. Сохранено в этом запуске: {stats.done}, "
           f"ошибок: {stats.failed}, всего обработано: {len(processed_ids)}")
    return stats


# ---------- CLI ----------------------------------------------------------


def main() -> int:
    import argparse

    parser = argparse.ArgumentParser(
        description="Парсер расшифровок YouTube (Shorts/обычные видео) с канала."
    )
    parser.add_argument(
        "channel",
        nargs="?",
        default="https://www.youtube.com/@Schoolofhardknocksshortz",
        help="URL канала или @handle (по умолчанию пример из README).",
    )
    parser.add_argument(
        "--shorts", action="store_true", default=True, help="Парсить Shorts (по умолчанию)."
    )
    parser.add_argument(
        "--no-shorts", dest="shorts", action="store_false", help="Не парсить Shorts."
    )
    parser.add_argument(
        "--videos", action="store_true", default=False, help="Парсить обычные видео."
    )
    parser.add_argument(
        "--cookies",
        default=str(DEFAULT_COOKIES_FILE),
        help="Путь к cookies.txt (Netscape format).",
    )
    parser.add_argument(
        "--output",
        default=str(TRANSCRIPTS_FILE),
        help="Куда сохранять расшифровки.",
    )
    parser.add_argument(
        "--state",
        default=str(STATE_FILE),
        help="Файл состояния (processed.json).",
    )
    args = parser.parse_args()

    cookies_path = Path(args.cookies)
    options = ScrapeOptions(
        channel_url=args.channel,
        shorts=args.shorts,
        videos=args.videos,
        cookies_file=cookies_path if cookies_path.exists() else None,
        output_file=Path(args.output),
        state_file=Path(args.state),
    )
    try:
        scrape(options)
    except KeyboardInterrupt:
        print("\n[!] Прервано")
        return 130
    return 0


if __name__ == "__main__":
    sys.exit(main())
