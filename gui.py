"""
GUI для парсера расшифровок YouTube. Современная тёмная тема на customtkinter.

Запуск: python gui.py
"""

from __future__ import annotations

import os
import queue
import subprocess
import threading
from pathlib import Path
from tkinter import filedialog, messagebox

import customtkinter as ctk

from scrape_shorts import (
    BASE_DIR,
    DEFAULT_COOKIES_FILE,
    STATE_FILE,
    TRANSCRIPTS_FILE,
    ScrapeOptions,
    scrape,
)


# ---------- Theme ----------
ctk.set_appearance_mode("dark")
ctk.set_default_color_theme("blue")

ACCENT = "#3a7bd5"
ACCENT_HOVER = "#2d62ad"
DANGER = "#c0392b"
DANGER_HOVER = "#962d22"
MUTED = "#6c7783"
SURFACE = "#1f2733"
SURFACE_HI = "#27313f"
TEXT_DIM = "#a0acba"


class ScraperGUI:
    def __init__(self, root: ctk.CTk) -> None:
        self.root = root
        root.title("YouTube Transcript Scraper")
        root.geometry("900x720")
        root.minsize(780, 600)

        self.cancel_event = threading.Event()
        self.worker: threading.Thread | None = None
        self.log_queue: queue.Queue[tuple[str, object]] = queue.Queue()

        self._build_ui()
        self._poll_log_queue()

    # ---------- UI ----------

    def _build_ui(self) -> None:
        root = self.root
        root.grid_columnconfigure(0, weight=1)
        root.grid_rowconfigure(2, weight=1)

        # ---- Header ----
        header = ctk.CTkFrame(root, corner_radius=0, fg_color=SURFACE)
        header.grid(row=0, column=0, sticky="ew")
        header.grid_columnconfigure(1, weight=1)

        title = ctk.CTkLabel(
            header,
            text="📺  YouTube Transcript Scraper",
            font=ctk.CTkFont(size=22, weight="bold"),
        )
        title.grid(row=0, column=0, padx=20, pady=(16, 4), sticky="w")

        subtitle = ctk.CTkLabel(
            header,
            text="Скачивает оригинальные субтитры со всех видео канала, поддерживает резюм.",
            text_color=TEXT_DIM,
            font=ctk.CTkFont(size=12),
        )
        subtitle.grid(row=1, column=0, padx=20, pady=(0, 16), sticky="w")

        # ---- Settings card ----
        card = ctk.CTkFrame(root, corner_radius=14, fg_color=SURFACE_HI)
        card.grid(row=1, column=0, padx=20, pady=(16, 8), sticky="ew")
        card.grid_columnconfigure(1, weight=1)

        # Channel URL
        self._row_label(card, 0, "URL канала")
        self.channel_var = ctk.StringVar(
            value="https://www.youtube.com/@Schoolofhardknocksshortz"
        )
        channel_entry = ctk.CTkEntry(
            card,
            textvariable=self.channel_var,
            height=36,
            placeholder_text="https://www.youtube.com/@channelname",
        )
        channel_entry.grid(row=0, column=1, columnspan=2, padx=(0, 16), pady=8, sticky="ew")

        # Cookies
        self._row_label(card, 1, "cookies.txt")
        self.cookies_var = ctk.StringVar(
            value=str(DEFAULT_COOKIES_FILE) if DEFAULT_COOKIES_FILE.exists() else ""
        )
        ctk.CTkEntry(
            card,
            textvariable=self.cookies_var,
            height=36,
            placeholder_text="Путь к cookies.txt (Netscape format)",
        ).grid(row=1, column=1, padx=0, pady=8, sticky="ew")
        ctk.CTkButton(
            card, text="Выбрать", width=90, height=36, command=self._pick_cookies
        ).grid(row=1, column=2, padx=(8, 16), pady=8)

        # Output
        self._row_label(card, 2, "Файл расшифровок")
        self.output_var = ctk.StringVar(value=str(TRANSCRIPTS_FILE))
        ctk.CTkEntry(
            card, textvariable=self.output_var, height=36
        ).grid(row=2, column=1, padx=0, pady=8, sticky="ew")
        ctk.CTkButton(
            card, text="Выбрать", width=90, height=36, command=self._pick_output
        ).grid(row=2, column=2, padx=(8, 16), pady=8)

        # Checkboxes row
        cb_row = ctk.CTkFrame(card, fg_color="transparent")
        cb_row.grid(row=3, column=0, columnspan=3, padx=16, pady=(12, 16), sticky="w")

        ctk.CTkLabel(
            cb_row,
            text="Что парсить:",
            font=ctk.CTkFont(size=13, weight="bold"),
            text_color=TEXT_DIM,
        ).pack(side="left", padx=(0, 16))

        self.shorts_var = ctk.BooleanVar(value=True)
        self.videos_var = ctk.BooleanVar(value=False)

        ctk.CTkCheckBox(
            cb_row, text="Shorts", variable=self.shorts_var,
            font=ctk.CTkFont(size=13),
        ).pack(side="left", padx=8)
        ctk.CTkCheckBox(
            cb_row, text="Standard videos", variable=self.videos_var,
            font=ctk.CTkFont(size=13),
        ).pack(side="left", padx=8)

        # ---- Action bar ----
        actions = ctk.CTkFrame(root, fg_color="transparent")
        actions.grid(row=2, column=0, padx=20, pady=8, sticky="ew")
        actions.grid_columnconfigure(4, weight=1)

        self.start_btn = ctk.CTkButton(
            actions,
            text="▶  Старт",
            command=self._start,
            fg_color=ACCENT,
            hover_color=ACCENT_HOVER,
            height=40,
            width=130,
            font=ctk.CTkFont(size=14, weight="bold"),
        )
        self.start_btn.grid(row=0, column=0, padx=(0, 8))

        self.stop_btn = ctk.CTkButton(
            actions,
            text="■  Стоп",
            command=self._stop,
            fg_color=DANGER,
            hover_color=DANGER_HOVER,
            height=40,
            width=110,
            font=ctk.CTkFont(size=14, weight="bold"),
            state="disabled",
        )
        self.stop_btn.grid(row=0, column=1, padx=8)

        ctk.CTkButton(
            actions,
            text="📂 Папка",
            command=self._open_folder,
            height=40,
            width=110,
            fg_color="transparent",
            border_width=1,
            border_color=MUTED,
            text_color="white",
            hover_color=SURFACE_HI,
        ).grid(row=0, column=2, padx=8)

        ctk.CTkButton(
            actions,
            text="🗑 Сбросить прогресс",
            command=self._reset_state,
            height=40,
            width=170,
            fg_color="transparent",
            border_width=1,
            border_color=MUTED,
            text_color="white",
            hover_color=SURFACE_HI,
        ).grid(row=0, column=3, padx=8)

        # ---- Progress card ----
        prog_card = ctk.CTkFrame(root, corner_radius=14, fg_color=SURFACE_HI)
        prog_card.grid(row=3, column=0, padx=20, pady=8, sticky="ew")
        prog_card.grid_columnconfigure(0, weight=1)

        self.progress = ctk.CTkProgressBar(prog_card, height=14, corner_radius=7)
        self.progress.set(0)
        self.progress.grid(row=0, column=0, padx=16, pady=(16, 8), sticky="ew")

        status_row = ctk.CTkFrame(prog_card, fg_color="transparent")
        status_row.grid(row=1, column=0, padx=16, pady=(0, 14), sticky="ew")
        status_row.grid_columnconfigure(0, weight=1)

        self.status_var = ctk.StringVar(value="Готов к работе")
        ctk.CTkLabel(
            status_row,
            textvariable=self.status_var,
            anchor="w",
            font=ctk.CTkFont(size=12),
            text_color=TEXT_DIM,
        ).grid(row=0, column=0, sticky="ew")

        self.counter_var = ctk.StringVar(value="0 / 0")
        ctk.CTkLabel(
            status_row,
            textvariable=self.counter_var,
            anchor="e",
            font=ctk.CTkFont(size=12, weight="bold"),
        ).grid(row=0, column=1, sticky="e")

        # ---- Log ----
        log_card = ctk.CTkFrame(root, corner_radius=14, fg_color=SURFACE_HI)
        log_card.grid(row=4, column=0, padx=20, pady=(8, 20), sticky="nsew")
        log_card.grid_columnconfigure(0, weight=1)
        log_card.grid_rowconfigure(1, weight=1)
        root.grid_rowconfigure(4, weight=1)

        ctk.CTkLabel(
            log_card,
            text="Лог",
            anchor="w",
            font=ctk.CTkFont(size=13, weight="bold"),
            text_color=TEXT_DIM,
        ).grid(row=0, column=0, padx=16, pady=(12, 4), sticky="w")

        self.log = ctk.CTkTextbox(
            log_card,
            font=ctk.CTkFont(family="Consolas", size=11),
            wrap="word",
            corner_radius=8,
            fg_color="#141a23",
        )
        self.log.grid(row=1, column=0, padx=12, pady=(0, 12), sticky="nsew")
        self.log.configure(state="disabled")

    def _row_label(self, parent, row: int, text: str) -> None:
        ctk.CTkLabel(
            parent,
            text=text,
            anchor="w",
            font=ctk.CTkFont(size=13, weight="bold"),
            text_color=TEXT_DIM,
            width=150,
        ).grid(row=row, column=0, padx=(16, 12), pady=8, sticky="w")

    # ---------- Pickers ----------

    def _pick_cookies(self) -> None:
        path = filedialog.askopenfilename(
            title="Выбрать cookies.txt",
            initialdir=str(BASE_DIR),
            filetypes=[("Cookies files", "*.txt"), ("All files", "*.*")],
        )
        if path:
            self.cookies_var.set(path)

    def _pick_output(self) -> None:
        path = filedialog.asksaveasfilename(
            title="Файл расшифровок",
            initialdir=str(BASE_DIR),
            initialfile="transcripts.txt",
            defaultextension=".txt",
            filetypes=[("Text files", "*.txt"), ("All files", "*.*")],
        )
        if path:
            self.output_var.set(path)

    def _open_folder(self) -> None:
        folder = Path(self.output_var.get() or str(TRANSCRIPTS_FILE)).parent
        target = folder if folder.exists() else BASE_DIR
        try:
            os.startfile(str(target))  # type: ignore[attr-defined]
        except AttributeError:
            subprocess.Popen(["explorer", str(target)])

    def _reset_state(self) -> None:
        if not messagebox.askyesno(
            "Сбросить прогресс",
            "Удалить processed.json? Это заставит парсер заново обработать все видео.\n"
            "Файл с расшифровками не будет удалён.",
        ):
            return
        try:
            STATE_FILE.unlink(missing_ok=True)
            self._log("[!] processed.json удалён, прогресс сброшен")
        except OSError as e:
            messagebox.showerror("Ошибка", f"Не удалось удалить: {e}")

    # ---------- Worker ----------

    def _start(self) -> None:
        if self.worker and self.worker.is_alive():
            return

        if not self.shorts_var.get() and not self.videos_var.get():
            messagebox.showwarning(
                "Внимание", "Выберите хотя бы один тип: Shorts или Standard videos"
            )
            return

        url = self.channel_var.get().strip()
        if not url:
            messagebox.showwarning("Внимание", "Укажите URL канала")
            return

        cookies = self.cookies_var.get().strip()
        cookies_path = Path(cookies) if cookies else None
        if cookies_path and not cookies_path.exists():
            if not messagebox.askyesno(
                "cookies.txt не найден",
                f"Файл {cookies_path} не существует.\n"
                "Без куки YouTube может блокировать запросы. Продолжить без куки?",
            ):
                return
            cookies_path = None

        output_path = Path(self.output_var.get().strip() or str(TRANSCRIPTS_FILE))

        options = ScrapeOptions(
            channel_url=url,
            shorts=self.shorts_var.get(),
            videos=self.videos_var.get(),
            cookies_file=cookies_path,
            output_file=output_path,
        )

        self.cancel_event.clear()
        self.start_btn.configure(state="disabled")
        self.stop_btn.configure(state="normal")
        self.progress.set(0)
        self.counter_var.set("0 / 0")
        self.status_var.set("Запуск...")
        self._clear_log()

        self.worker = threading.Thread(
            target=self._run_scrape, args=(options,), daemon=True
        )
        self.worker.start()

    def _stop(self) -> None:
        self.cancel_event.set()
        self.status_var.set("Останавливаем...")
        self.stop_btn.configure(state="disabled")

    def _run_scrape(self, options: ScrapeOptions) -> None:
        try:
            scrape(
                options,
                on_log=lambda msg: self.log_queue.put(("log", msg)),
                on_progress=lambda done, total, title: self.log_queue.put(
                    ("progress", (done, total, title))
                ),
                cancel_event=self.cancel_event,
            )
            self.log_queue.put(("done", None))
        except Exception as e:  # noqa: BLE001
            self.log_queue.put(("error", str(e)))

    # ---------- Log queue polling ----------

    def _poll_log_queue(self) -> None:
        try:
            while True:
                kind, payload = self.log_queue.get_nowait()
                if kind == "log":
                    self._log(str(payload))
                elif kind == "progress":
                    done, total, title = payload  # type: ignore[misc]
                    self._set_progress(done, total, title)
                elif kind == "done":
                    self._on_finished(success=True)
                elif kind == "error":
                    self._log(f"[ОШИБКА] {payload}")
                    self._on_finished(success=False)
        except queue.Empty:
            pass
        self.root.after(100, self._poll_log_queue)

    def _log(self, msg: str) -> None:
        self.log.configure(state="normal")
        self.log.insert("end", msg + "\n")
        self.log.see("end")
        self.log.configure(state="disabled")

    def _clear_log(self) -> None:
        self.log.configure(state="normal")
        self.log.delete("1.0", "end")
        self.log.configure(state="disabled")

    def _set_progress(self, done: int, total: int, title: str) -> None:
        if total <= 0:
            return
        self.progress.set(done / total)
        self.counter_var.set(f"{done} / {total}")
        short = (title[:60] + "…") if len(title) > 61 else title
        self.status_var.set(f"📥  {short}" if short else f"{done} / {total}")

    def _on_finished(self, success: bool) -> None:
        self.start_btn.configure(state="normal")
        self.stop_btn.configure(state="disabled")
        if success:
            if self.cancel_event.is_set():
                self.status_var.set("⏸  Остановлено")
            else:
                self.status_var.set("✅  Готово")
                self.progress.set(1)
        else:
            self.status_var.set("❌  Ошибка (см. лог)")


def main() -> None:
    root = ctk.CTk()
    ScraperGUI(root)
    root.mainloop()


if __name__ == "__main__":
    main()
