# -*- coding: utf-8 -*-
"""
dry Jukebox v5.0 - Python rewrite of the VB6 jukebox (4.10 frmMain)
Tech: CustomTkinter + pygame.mixer + mutagen
Design based on dry4.vbp frmMain.frm (dark theme, file list, playlist, cover).
Only MP3 playback. Fully Unicode-capable (Cyrillic, CJK).
"""
import os
import sys
import configparser
from pathlib import Path

import pygame
from mutagen.mp3 import MP3
from mutagen.id3 import ID3, APIC

import tkinter as tk
from tkinter import filedialog

import customtkinter as ctk

# ---------------------------------------------------------------------------

APP_VERSION = "5.0"
APP_TITLE = "dry Jukebox v5.0"

COLOR_BG      = "#0a0a0a"
COLOR_PANEL   = "#161616"
COLOR_PANEL2  = "#1e1e1e"
COLOR_CARD    = "#242424"
COLOR_BORDER  = "#2c2c2c"
COLOR_TEXT    = "#e8e8e8"
COLOR_DIM     = "#9a9a9a"
COLOR_ACCENT  = "#3d8bfd"
COLOR_ACCENT2 = "#ff4d4d"
COLOR_GREEN   = "#3ddc84"
COLOR_YELLOW  = "#ffd24d"

MP3_EXT = ".mp3"


def read_settings(path: Path) -> dict:
    cfg = configparser.ConfigParser()
    cfg.optionxform = str
    base = {
        "music":  str(Path("C:/demo music")),
        "mp3":    "0",
        "credit": "0",
        "cherga": "0",
        "nominal": "2",
        "volume": "99",
        "up": "112", "down": "113", "enter": "13", "back": "8", "moneta": "116",
    }
    if path.exists():
        try:
            cfg.read(path, encoding="cp1251")
        except Exception:
            try:
                cfg.read(path, encoding="utf-8")
            except Exception:
                pass
    def sec(key, default):
        try:
            return cfg.get(key, "value", default) if key in ("credit", "cherga") else default
        except Exception:
            return default
    def sec2(section, key, default):
        try:
            return cfg.get(section, key)
        except Exception:
            return default
    base["music"]  = sec2("music", "path", base["music"])
    base["mp3"]    = sec2("tarif", "MP3", base["mp3"])
    base["credit"] = sec2("credit", "value", base["credit"])
    base["cherga"] = sec2("cherga", "value", base["cherga"])
    base["nominal"] = sec2("nominal", "monety", base["nominal"])
    base["volume"] = sec2("volume", "osnovnoy", base["volume"])
    base["impulsX"] = sec2("tarif", "impulsX", base.get("impulsX", "1"))
    return base


def write_settings(path: Path, music, credit, cherga, kassa):
    """Persist balance state (mirror of the original saveparametr)."""
    try:
        cfg = configparser.ConfigParser()
        cfg.optionxform = str
        cfg.read(path, encoding="cp1251")
    except Exception:
        cfg = configparser.ConfigParser()
        cfg.optionxform = str
        cfg["music"] = {}
        cfg["credit"] = {}
        cfg["cherga"] = {}
        cfg["kassa"] = {}
    cfg.setdefault("music", {})["path"] = str(music)
    cfg.setdefault("credit", {})["value"] = str(int(credit))
    cfg.setdefault("cherga", {})["value"] = str(int(cherga))
    cfg.setdefault("kassa", {})["nezbivaemyj pokaznyk(GRV)"] = str(int(kassa))
    try:
        with open(path, "w", encoding="cp1251") as f:
            cfg.write(f)
    except Exception:
        pass


def intval(s, default=0):
    try:
        return int(float(str(s).strip()))
    except Exception:
        return default


def seconds_to_time(seconds):
    seconds = max(0, int(seconds))
    m, s = divmod(seconds, 60)
    h, m = divmod(m, 60)
    if h:
        return f"{h}:{m:02d}:{s:02d}"
    return f"{m}:{s:02d}"


def read_mp3(path: str):
    """Return (title, artist, cover_bytes) for an MP3 file."""
    title, artist, cover = None, None, None
    try:
        mp3 = MP3(path)
    except Exception:
        return path.stem, "", None
    try:
        tags = mp3.tags
    except Exception:
        tags = None
    if tags is not None:
        title = tags.get("TIT2")
        artist = tags.get("TPE1")
        if title is not None:
            title = str(title)
        if artist is not None:
            artist = str(artist)
        for key, val in tags.items():
            if isinstance(val, APIC):
                cover = val.data
                break
    if not title:
        title = Path(path).stem
    if not artist:
        artist = ""
    return title, artist, cover


# ---------------------------------------------------------------------------

class Jukebox5:
    def __init__(self, app, settings_path: Path):
        self.app = app
        self.settings_path = settings_path
        self.ini = read_settings(settings_path)

        self.music_path = Path(self.ini["music"])
        self.current_path = self.music_path if self.music_path.exists() else Path.cwd()

        self.playlist = []
        self.current_index = 0
        self.current_selected = None

        self.credit = intval(self.ini["credit"], 0)
        self.cherga = intval(self.ini["cherga"], 0)
        self.kassa = 0  # accumulated coins (каса)
        try:
            cfg = configparser.ConfigParser()
            cfg.optionxform = str
            cfg.read(settings_path, encoding="cp1251")
            self.kassa = intval(cfg.get("kassa", "nezbivaemyj pokaznyk(GRV)", "0"), 0)
        except Exception:
            pass
        self.mp3_tarif = max(0, intval(self.ini["mp3"], 0))
        self.nominal = max(0, intval(self.ini["nominal"], 2))
        self.impulsX = max(1, intval(self.ini.get("impulsX", "1"), 1))
        self.bonus_series = 0
        self.bonus_every = 3      # підряд кредитів для бонусу
        self.bonus_amount = 1
        self.volume = max(0, min(100, intval(self.ini["volume"], 99)))

        self.playing = False
        self.paused = False

        pygame.mixer.init(frequency=44100, size=-16, channels=2, buffer=1024)

        self.file_rows = []
        self._last_duration = 0.0
        self._last_pos = 0.0
        self._seek_dragging = False
        self._cover_image = None

        self._build_ui()
        self._bind_keys()
        self._navigate(self.music_path)
        self._poll()

    # --------------------------------------------------------------- UI

    def _build_ui(self):
        self.app.geometry("1280x800")
        self.app.minsize(940, 620)
        self.app.configure(fg_color=COLOR_BG)

        # top bar
        self.topbar = ctk.CTkFrame(self.app, fg_color=COLOR_PANEL, corner_radius=0)
        self.topbar.pack(fill="x")
        ctk.CTkLabel(self.topbar, text=APP_TITLE, text_color=COLOR_TEXT,
                     font=("Segoe UI", 15, "bold")).pack(side="left", padx=16, pady=8)
        self.status_lbl = ctk.CTkLabel(self.topbar, text="", text_color=COLOR_DIM,
                                       font=("Segoe UI", 13))
        self.status_lbl.pack(side="right", padx=16)

        # nav bar
        self.navbar = ctk.CTkFrame(self.app, fg_color=COLOR_PANEL, corner_radius=0)
        self.navbar.pack(fill="x", pady=(8, 0))
        self.path_entry = ctk.CTkEntry(self.navbar, fg_color=COLOR_PANEL2,
                                       border_color=COLOR_BORDER, height=34,
                                       font=("Consolas", 13))
        self.path_entry.pack(side="left", fill="x", expand=True, padx=(14, 6), ipady=2)
        self.path_entry.bind("<Return>", self._on_path_enter)

        def nav_btn(text, cmd, color):
            return ctk.CTkButton(self.navbar, text=text, command=cmd, width=90, height=34,
                                 fg_color=color, hover_color="#2f6fd8", text_color="#ffffff",
                                 font=("Segoe UI", 13, "bold"))
        self.btn_back = nav_btn("Назад", self._go_up, COLOR_ACCENT)
        self.btn_refresh = nav_btn("Оновити", self._refresh, COLOR_PANEL2)
        self.btn_choose = nav_btn("Папка", self._choose_folder, COLOR_PANEL2)
        self.btn_choose.pack(side="right", padx=4, pady=6)
        self.btn_refresh.pack(side="right", padx=4)
        self.btn_back.pack(side="right", padx=4)

        # main area
        self.main = ctk.CTkFrame(self.app, fg_color=COLOR_BG, corner_radius=0)
        self.main.pack(fill="both", expand=True, padx=14, pady=10)
        self.main.grid_columnconfigure(0, weight=3)
        self.main.grid_columnconfigure(1, weight=4)
        self.main.grid_rowconfigure(0, weight=1)

        # left file box
        self.filebox = ctk.CTkFrame(self.main, fg_color=COLOR_PANEL, corner_radius=8)
        self.filebox.grid(row=0, column=0, sticky="nsew", padx=(0, 7))
        self.filebox.grid_columnconfigure(0, weight=1)
        self.filebox.grid_rowconfigure(1, weight=1)
        ctk.CTkLabel(self.filebox, text="MP3 файли і папки",
                     font=("Segoe UI", 13, "bold"), text_color=COLOR_DIM
                     ).grid(row=0, column=0, sticky="w", padx=10, pady=(8, 2))
        self.file_list = ctk.CTkTextbox(self.filebox, fg_color=COLOR_PANEL2,
                                        border_width=1, border_color=COLOR_BORDER,
                                        font=("Consolas", 14), text_color=COLOR_TEXT,
                                        wrap="none")
        self.file_list.grid(row=1, column=0, sticky="nsew", padx=6, pady=6)
        self.file_list.configure(state="disabled")
        self.file_list.bind("<Button-1>", self._on_file_click)
        self.file_list.bind("<Double-Button-1>", self._on_file_double)
        self.info_log = ctk.CTkLabel(self.filebox, text="", text_color=COLOR_DIM,
                                     font=("Segoe UI", 12), wraplength=380,
                                     justify="left", anchor="w")
        self.info_log.grid(row=2, column=0, sticky="ew", padx=10, pady=(4, 8))

        # right playlist
        self.playbox = ctk.CTkFrame(self.main, fg_color=COLOR_PANEL, corner_radius=8)
        self.playbox.grid(row=0, column=1, sticky="nsew", padx=(7, 0))
        self.playbox.grid_columnconfigure(0, weight=1)
        self.playbox.grid_rowconfigure(1, weight=1)

        header = ctk.CTkFrame(self.playbox, fg_color="transparent")
        header.grid(row=0, column=0, sticky="ew", padx=10, pady=(8, 2))
        header.grid_columnconfigure(1, weight=1)
        ctk.CTkLabel(header, text="Плейлист", font=("Segoe UI", 13, "bold"),
                     text_color=COLOR_DIM).grid(row=0, column=0, sticky="w")
        self.balance_lbl = ctk.CTkLabel(header, text="", font=("Segoe UI", 13, "bold"),
                                        text_color=COLOR_YELLOW)
        self.balance_lbl.grid(row=0, column=1, sticky="e")

        self.play_list = ctk.CTkTextbox(self.playbox, fg_color=COLOR_PANEL2,
                                        border_width=1, border_color=COLOR_BORDER,
                                        font=("Consolas", 14), text_color=COLOR_TEXT,
                                        wrap="none")
        self.play_list.grid(row=1, column=0, sticky="nsew", padx=6, pady=6)
        self.play_list.configure(state="disabled")
        self.play_list.bind("<Double-Button-1>", self._on_play_double)

        # bottom controls
        self.bottombar = ctk.CTkFrame(self.app, fg_color=COLOR_PANEL, corner_radius=8)
        self.bottombar.pack(fill="x", padx=14, pady=(0, 12))
        self.bottombar.grid_columnconfigure(1, weight=1)

        self.cover_lbl = ctk.CTkLabel(self.bottombar, text="♪", width=120, height=120,
                                      fg_color=COLOR_PANEL2, corner_radius=8,
                                      font=("Segoe UI", 48), text_color=COLOR_ACCENT)
        self.cover_lbl.grid(row=0, column=0, padx=10, pady=8)

        mid = ctk.CTkFrame(self.bottombar, fg_color="transparent")
        mid.grid(row=0, column=1, sticky="nsew", padx=8)
        mid.grid_columnconfigure(0, weight=1)
        self.now_title = ctk.CTkLabel(mid, text="—", text_color=COLOR_TEXT,
                                      font=("Segoe UI", 16, "bold"), anchor="w")
        self.now_title.grid(row=0, column=0, sticky="ew")
        self.now_artist = ctk.CTkLabel(mid, text="", text_color=COLOR_DIM,
                                       font=("Segoe UI", 13), anchor="w")
        self.now_artist.grid(row=1, column=0, sticky="ew")
        self.progress_lbl = ctk.CTkLabel(mid, text="0:00 / 0:00", text_color=COLOR_DIM,
                                         font=("Consolas", 12), anchor="w")
        self.progress_lbl.grid(row=2, column=0, sticky="ew", pady=(2, 2))
        self.seek = ctk.CTkSlider(mid, from_=0, to=100, command=self._seek_to,
                                  fg_color=COLOR_BORDER, progress_color=COLOR_ACCENT,
                                  button_color=COLOR_ACCENT, height=14)
        self.seek.set(0)
        self.seek.grid(row=3, column=0, sticky="ew", pady=(4, 4))

        vol_row = ctk.CTkFrame(mid, fg_color="transparent")
        vol_row.grid(row=4, column=0, sticky="ew", pady=(2, 0))
        ctk.CTkLabel(vol_row, text="Гучність", text_color=COLOR_DIM,
                     font=("Segoe UI", 12)).pack(side="left")
        self.vol_slider = ctk.CTkSlider(vol_row, from_=0, to=100, command=self._on_volume,
                                        fg_color=COLOR_BORDER, progress_color=COLOR_ACCENT,
                                        button_color=COLOR_ACCENT, width=200)
        self.vol_slider.set(self.volume)
        self.vol_slider.pack(side="left", padx=8)

        controls = ctk.CTkFrame(self.bottombar, fg_color="transparent")
        controls.grid(row=0, column=2, padx=10)

        def cbtn(text, cmd, w, color=COLOR_CARD):
            return ctk.CTkButton(controls, text=text, command=cmd, width=w, height=46,
                                 fg_color=color, hover_color="#333333", text_color=COLOR_TEXT,
                                 font=("Segoe UI", 13, "bold"), corner_radius=8)
        self.btn_prev = cbtn("⏮", self._prev, 64)
        self.btn_play = cbtn("▶", self._toggle_play, 92, COLOR_ACCENT)
        self.btn_pause = cbtn("⏸", self._pause, 80)
        self.btn_next = cbtn("⏭", self._next, 64)
        self.btn_prev.grid(row=0, column=0, padx=3)
        self.btn_play.grid(row=0, column=1, padx=3)
        self.btn_pause.grid(row=0, column=2, padx=3)
        self.btn_next.grid(row=0, column=3, padx=3)

        row2 = ctk.CTkFrame(self.bottombar, fg_color="transparent")
        row2.grid(row=1, column=2, padx=10, pady=(4, 8), sticky="e")
        self.btn_coin = ctk.CTkButton(row2, text="Монета", command=self._coin_in,
                                      width=120, height=34, fg_color=COLOR_YELLOW,
                                      hover_color="#d9b13d", text_color="#0a0a0a",
                                      font=("Segoe UI", 12, "bold"))
        self.btn_coin.pack(side="left", padx=3)
        self.btn_add = ctk.CTkButton(row2, text="Додати в чергу", command=self._add_to_queue,
                                     width=140, height=34, fg_color=COLOR_GREEN,
                                     hover_color="#2faf6f", text_color="#0a0a0a",
                                     font=("Segoe UI", 12, "bold"))
        self.btn_add.pack(side="left", padx=3)
        self.btn_clear = ctk.CTkButton(row2, text="Очистити", command=self._clear_playlist,
                                       width=110, height=34, fg_color=COLOR_CARD,
                                       hover_color="#333333", text_color=COLOR_TEXT,
                                       font=("Segoe UI", 12, "bold"))
        self.btn_clear.pack(side="left", padx=3)

        self._update_balance()

    # ----------------------------------------------------------- helpers

    def _update_balance(self):
        self.balance_lbl.configure(text=f"Баланс: {self.credit}    Черга: {self.cherga}")

    def _save_params(self):
        write_settings(self.settings_path, self.music_path,
                       self.credit, self.cherga, self.kassa)

    def _dob_credit(self, n=1):
        self.credit += n
        self._update_balance()

    def _za4islenie_bonusov(self):
        self.bonus_series += 1
        if self.bonus_series >= self.bonus_every:
            self._dob_credit(self.bonus_amount)
            self.bonus_series = 0

    def _coin_in(self):
        """Coin acceptor signal (keyboard or button) -> credit the nominal."""
        for _ in range(self.impulsX):
            self.kassa += 1
            self._dob_credit(1)
            self._za4islenie_bonusov()
        self._save_params()
        self.status_lbl.configure(
            text=f"Монета: +{self.impulsX} кредит(ів). Баланс: {self.credit}",
            text_color=COLOR_GREEN)

    def _set_log(self, text):
        try:
            self.info_log.configure(text=text)
        except Exception:
            pass

    def _set_textbox(self, tb, text):
        tb.configure(state="normal")
        tb.delete("1.0", "end")
        tb.insert("1.0", text)
        tb.configure(state="disabled")

    # --------------------------------------------------------- navigation

    def _navigate(self, path_str):
        p = Path(path_str)
        if p.is_file():
            p = p.parent
        if not p.exists():
            p = self.music_path if self.music_path.exists() else Path.cwd()
        self.current_path = p
        self.path_entry.delete(0, "end")
        self.path_entry.insert(0, str(p))

        dirs, files = [], []
        try:
            for entry in sorted(p.iterdir(), key=lambda e: (not e.is_dir(), e.name.lower())):
                if entry.is_dir():
                    if not entry.name.startswith("."):
                        dirs.append(entry)
                elif entry.is_file() and entry.suffix.lower() == MP3_EXT:
                    files.append(entry)
        except PermissionError:
            pass

        self.file_rows = [None]  # index 0 = ".." (parent)
        for d in dirs:
            self.file_rows.append(d)
        for f in files:
            self.file_rows.append(f)
        self.focus_index = 0
        self._render_file_list()
        self._set_log(str(p))

    def _render_file_list(self):
        lines = []
        for i, entry in enumerate(self.file_rows):
            marker = "▶" if i == self.focus_index else " "
            if entry is None:
                lines.append(f"{marker}  ..")
            elif entry.is_dir():
                lines.append(f"{marker} [DIR]  {entry.name}")
            else:
                lines.append(f"{marker}        {entry.name}")
        self._set_textbox(self.file_list, "\n".join(lines))

    def _go_up(self):
        self._navigate(self.current_path.parent)

    def _refresh(self):
        self._navigate(self.current_path)

    def _choose_folder(self):
        d = filedialog.askdirectory(initialdir=str(self.current_path))
        if d:
            self._navigate(d)

    def _on_path_enter(self, _event=None):
        p = self.path_entry.get().strip()
        if p:
            self._navigate(p)

    def _resolve_row(self, y):
        try:
            index = int(float(self.file_list.index(f"@{0},{y}").split(".")[0])) - 1
        except Exception:
            return -1
        if 0 <= index < len(self.file_rows):
            return index
        return -1

    def _on_file_click(self, event):
        index = self._resolve_row(event.y)
        if 0 <= index < len(self.file_rows):
            self.focus_index = index
            self.current_selected = self.file_rows[index]
            self._render_file_list()
            self._update_file_info(self.current_selected)

    def _update_file_info(self, entry):
        if entry is None:
            self._set_log(str(self.current_path))
        elif entry.is_dir():
            self._set_log(entry.name)
        else:
            title, artist, _ = read_mp3(str(entry))
            self._set_log(f"{title}\n{artist}" if artist else title)

    def _activate_focused(self):
        if not (0 <= self.focus_index < len(self.file_rows)):
            return
        entry = self.file_rows[self.focus_index]
        if entry is None:
            self._go_up()
            return
        if entry.is_dir():
            self._navigate(entry)
        else:
            self.current_selected = entry
            self._add_to_queue()

    def _on_file_double(self, event):
        index = self._resolve_row(event.y)
        if index < 0:
            return
        entry = self.file_rows[index]
        if entry is None:
            self._go_up()
            return
        if entry.is_dir():
            self._navigate(entry)
        else:
            self.current_selected = entry
            self._add_to_queue()

    # ---------------------------------------------------------- playlist

    def _add_to_queue(self):
        entry = self.current_selected
        if entry is None:
            return
        if entry.is_dir():
            added = 0
            try:
                for f in sorted(entry.iterdir()):
                    if f.is_file() and f.suffix.lower() == MP3_EXT:
                        self.playlist.append(f)
                        self.cherga += 1
                        added += 1
            except PermissionError:
                pass
            if added:
                self._render_playlist()
                self._update_balance()
                self._save_params()
                if not self.playing and not self.paused:
                    self.current_index = max(0, len(self.playlist) - added)
                    self._play_item(self.current_index)
        else:
            self.playlist.append(entry)
            self.cherga += 1
            self._render_playlist()
            self._update_balance()
            self._save_params()
            if not self.playing and not self.paused:
                self.current_index = len(self.playlist) - 1
                self._play_item(self.current_index)

    def _clear_playlist(self):
        self.playlist = []
        self.cherga = 0
        self._render_playlist()
        self._update_balance()
        self._save_params()

    def _render_playlist(self):
        lines = []
        for i, p in enumerate(self.playlist, 1):
            mark = "▶" if (i - 1 == self.current_index and self.playing) else " "
            title, artist, _ = read_mp3(str(p))
            if artist:
                lines.append(f"{i:>3} {mark} {title}  —  {artist}")
            else:
                lines.append(f"{i:>3} {mark} {title}")
        self._set_textbox(self.play_list, "\n".join(lines))

    def _on_play_double(self, event):
        try:
            index = int(float(self.play_list.index(f"@{0},{event.y}").split(".")[0])) - 1
        except Exception:
            return
        if 0 <= index < len(self.playlist):
            self.current_index = index
            self._play_item(index)

    # ----------------------------------------------------------- playback

    def _play_item(self, index):
        if not (0 <= index < len(self.playlist)):
            return
        path = self.playlist[index]

        if self.mp3_tarif > 0 and self.credit < self.mp3_tarif:
            self.status_lbl.configure(text="Поповніть рахунок!", text_color=COLOR_ACCENT2)
            self.now_title.configure(text="Поповніть рахунок")
            return

        try:
            pygame.mixer.music.load(str(path))
        except pygame.error as e:
            self.status_lbl.configure(text=f"Помилка: {e}", text_color=COLOR_ACCENT2)
            return

        if self.mp3_tarif > 0:
            self.credit -= self.mp3_tarif
            self._update_balance()
            self._save_params()

        pygame.mixer.music.set_volume(self.volume / 100.0)
        pygame.mixer.music.play()
        self.playing = True
        self.paused = False
        self.current_index = index

        title, artist, cover = read_mp3(str(path))
        self.now_title.configure(text=title)
        self.now_artist.configure(text=artist)
        self.status_lbl.configure(text="Відтворення", text_color=COLOR_GREEN)

        try:
            self._last_duration = MP3(str(path)).info.length
        except Exception:
            self._last_duration = 0.0

        self._draw_cover(cover)
        self._render_playlist()
        self._update_balance()

    def _draw_cover(self, data):
        try:
            from PIL import Image as PILImage
            import io
            if not data:
                raise ValueError
            img = PILImage.open(io.BytesIO(data)).convert("RGB")
            img = img.resize((160, 160), PILImage.LANCZOS)
            self._cover_image = ctk.CTkImage(img, size=(160, 160))
            self.cover_lbl.configure(image=self._cover_image, text="")
        except Exception:
            self.cover_lbl.configure(image=None, text="♪", font=("Segoe UI", 48),
                                     text_color=COLOR_ACCENT)

    def _toggle_play(self):
        if not self.playlist:
            return
        if self.paused:
            pygame.mixer.music.unpause()
            self.paused = False
            self.playing = True
            self.status_lbl.configure(text="Відтворення", text_color=COLOR_GREEN)
        elif self.playing:
            self._pause()
        else:
            self._play_item(self.current_index)

    def _pause(self):
        if self.playing and not self.paused:
            pygame.mixer.music.pause()
            self.paused = True
            self.playing = False
            self.status_lbl.configure(text="Пауза", text_color=COLOR_YELLOW)

    def _stop(self):
        pygame.mixer.music.stop()
        self.playing = False
        self.paused = False
        self.status_lbl.configure(text="Стоп", text_color=COLOR_DIM)

    def _next(self):
        if self.playlist:
            self._play_item((self.current_index + 1) % len(self.playlist))

    def _prev(self):
        if self.playlist:
            self._play_item((self.current_index - 1) % len(self.playlist))

    def _seek_to(self, value):
        if not self.playing or self._last_duration <= 0:
            return
        self._seek_dragging = True
        pos = self._last_duration * (float(value) / 100.0)
        pygame.mixer.music.play(start=pos)
        self._seek_dragging = False

    def _on_volume(self, value):
        self.volume = int(float(value))
        pygame.mixer.music.set_volume(self.volume / 100.0)

    def _poll(self):
        if self.playing and not self.paused:
            try:
                if not pygame.mixer.music.get_busy():
                    self._auto_next()
            except Exception:
                pass
            try:
                self._last_pos = pygame.mixer.music.get_pos() / 1000.0
            except Exception:
                self._last_pos = 0
            if self._last_duration > 0:
                pct = min(100.0, (self._last_pos / self._last_duration) * 100)
                self.seek.set(pct)
                self.progress_lbl.configure(
                    text=f"{seconds_to_time(self._last_pos)} / {seconds_to_time(self._last_duration)}")
        self.app.after(300, self._poll)

    def _auto_next(self):
        if self.playlist:
            self._play_item((self.current_index + 1) % len(self.playlist))
        else:
            self.playing = False
            self.status_lbl.configure(text="Кінець", text_color=COLOR_DIM)

    # ---------------------------------------------------------------- keys

    def _bind_keys(self):
        keymap = {
            112: "up", 113: "down", 13: "enter", 8: "back", 116: "moneta",
        }
        self._code2name = {}
        for code, name in keymap.items():
            try:
                self._code2name[int(self.ini.get(name, str(code)))] = name
            except Exception:
                pass
        # 'moneta' is a special value read from settings "keyboard" section
        try:
            self._code2name[intval(self.ini.get("moneta", "116"), 116)] = "moneta"
        except Exception:
            pass
        # built-in scancodes (case: keycodes on a real kiosk board)
        self._code2name.setdefault(38, "up")      # Up arrow
        self._code2name.setdefault(40, "down")    # Down arrow
        self._code2name.setdefault(13, "enter")   # Enter
        self._code2name.setdefault(8, "back")     # Backspace
        self._code2name.setdefault(32, "home")    # Space -> music path
        self._code2name.setdefault(107, "add")    # Numpad +
        self._code2name.setdefault(187, "add")    # =
        self.app.bind("<KeyPress>", self._on_key)

    def _move_focus(self, delta):
        if not self.file_rows:
            return
        self.focus_index = max(0, min(len(self.file_rows) - 1, self.focus_index + delta))
        self.current_selected = self.file_rows[self.focus_index]
        self._render_file_list()
        self._update_file_info(self.current_selected)

    def _on_key(self, event):
        name = self._code2name.get(event.keycode)
        if name == "up":
            self._move_focus(-1)
        elif name == "down":
            self._move_focus(1)
        elif name == "enter":
            self._activate_focused()
        elif name == "back":
            self._go_up()
        elif name == "home":
            self._navigate(self.music_path)
        elif name == "add":
            if self.current_selected is not None and not self.current_selected.is_dir():
                self._add_to_queue()
        elif name == "moneta":
            self._coin_in()

    def run(self):
        self.app.mainloop()


def main():
    script_dir = Path(sys.argv[0] if getattr(sys, "frozen", False) else __file__).resolve().parent
    settings_path = script_dir / "settings.ini"
    if not settings_path.exists():
        settings_path = Path(os.environ.get("APPDATA", str(script_dir))) / "dry" / "settings.ini"

    ctk.set_appearance_mode("dark")
    ctk.set_default_color_theme("blue")
    app = ctk.CTk()
    Jukebox5(app, settings_path).run()


if __name__ == "__main__":
    main()
