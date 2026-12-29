# -*- coding: utf-8 -*-
"""Spotify Downloader: скачивание треков и альбомов Spotify (окно на tkinter поверх spotDL).

Аудио spotDL берёт с YouTube Music, а теги и обложку - из Spotify.
Результат: <Папка>/<Артист>/<Альбом>/<Номер>. <Название>.m4a

Если трек не скачался, программа выясняет причину, показывает список сбойных
треков и позволяет указать для них другой ролик YouTube.
"""

import base64
import importlib.util
import itertools
import json
import math
import os
import queue
import re
import shutil
import struct
import subprocess
import sys
import threading
import time
import tkinter as tk
import traceback
import urllib.parse
import urllib.request
import zlib
from pathlib import Path
from tkinter import filedialog, ttk
from tkinter import font as tkfont

# ---------- Цвета и шрифты (меняй здесь, если захочется другой вид) ----------
BG = "#0c0e0d"
CARD = "#151816"
FIELD = "#1d211f"
FIELD_HOVER = "#272c29"
BORDER = "#2a2f2c"
FG = "#ffffff"
MUTED = "#8a938e"
GREEN_DARK = "#0f622c"
GREEN = "#1db853"
ACCENT = "#189c46"
ERR = "#b52828"
OFF_FILL, OFF_LINE, OFF_FG = "#141715", "#212523", "#3c413e"
MONO = "Consolas"
F_BASE = F_BOLD = F_SMALL = F_HEAD = None  # задаются в init_fonts()
FONT, SEMI = "Segoe UI", ("Segoe UI", "bold")
FONT_DIR = Path(__file__).resolve().parent / "fonts"

WIN_W = 628  # ширина окна по макету
SCALE = 1.0  # масштаб экрана; выставляется при старте (125%, 150% и т.д.)


def px(n):
    """Пиксели с поправкой на масштаб экрана."""
    return int(round(n * SCALE))


def load_fonts():
    """Подключает Inter из папки fonts только для этой программы (без установки)."""
    try:
        import ctypes
        for f in FONT_DIR.glob("*.ttf"):
            ctypes.windll.gdi32.AddFontResourceExW(str(f), 0x10, 0)  # FR_PRIVATE
    except Exception:  # noqa: BLE001
        pass


def fnt(size, weight=""):
    """Шрифт макета: size в пикселях макета, weight: "", "semi" или "bold"."""
    if weight == "semi":
        return (SEMI[0], -px(size)) + SEMI[1:]
    return (FONT, -px(size), "bold") if weight else (FONT, -px(size))


def init_fonts():
    global FONT, SEMI, F_BASE, F_BOLD, F_SMALL, F_HEAD
    have = set(tkfont.families())
    if "Inter" in have:
        FONT = "Inter"
        SEMI = ("Inter SemiBold",) if "Inter SemiBold" in have else ("Inter", "bold")
    F_BASE, F_BOLD, F_SMALL, F_HEAD = fnt(13), fnt(13, "semi"), fnt(12), fnt(18, "bold")


NO_WINDOW = 0x08000000  # CREATE_NO_WINDOW: чтобы не мигало чёрное окно


def console_python():
    """python.exe для дочерних процессов.

    Когда программа запущена через pythonw.exe (без консоли), у него нет потоков
    вывода, и перехватить вывод spotDL нельзя. Поэтому подпроцессы идут через
    обычный python.exe (окно у них всё равно скрыто флагом NO_WINDOW)."""
    exe = Path(sys.executable)
    if exe.name.lower() == "pythonw.exe":
        cand = exe.with_name("python.exe")
        if cand.is_file():
            return str(cand)
    return sys.executable


PYTHON = console_python()

CONFIG_DIR = Path.home() / ".spotify_dl_gui"
CONFIG_FILE = CONFIG_DIR / "config.json"
ERRORS_FILE = CONFIG_DIR / "last_errors.txt"  # сюда spotDL пишет сбойные треки
CRASH_FILE = CONFIG_DIR / "error.log"         # сюда пишутся внутренние ошибки программы
LOCAL_DENO = Path.home() / ".spotdl" / "deno.exe"  # его ставит spotdl --download-deno
DEFAULT_CONFIG = {
    "last_dir": "",
    "client_id": "",
    "client_secret": "",
    "cookies_browser": "",
    "notify_sound": True,
    "sort_folders": True,
}

NO_BROWSER = "(не использовать)"
BROWSERS = ["firefox", "chrome", "edge", "brave", "opera", "vivaldi", "chromium"]
DIAG_LIMIT = 5  # у скольких сбойных треков проверяем причину на YouTube

DENO_CMD = "python -m spotdl --download-deno"

# ANSI-коды цвета и управления курсором, которые rich/yt-dlp пишут в вывод
ANSI_RE = re.compile(r"\x1b\[[0-?]*[ -/]*[@-~]|\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)")
FOUND_RE = re.compile(r"Found\s+(\d+)\s+songs?", re.IGNORECASE)
DOWNLOADED_RE = re.compile(r'Downloaded\s+"')
SKIPPING_RE = re.compile(r"(?:^|\s)Skipping\s")
YT_RE = re.compile(r"https?://(?:www\.|music\.|m\.)?(?:youtube\.com|youtu\.be)/[^\s\"'<>]+")
SP_TRACK_RE = re.compile(r"open\.spotify\.com/(?:intl-[a-z]+/)?track/([A-Za-z0-9]+)")
SP_URI_RE = re.compile(r"spotify:track:([A-Za-z0-9]+)")
# Ссылка или URI Spotify целиком; всё после идентификатора (?si=..., #...) отбрасывается
SP_LINK_RE = re.compile(
    r"^(?:https?://)?open\.spotify\.com/(?:intl-[a-z]{2}(?:-[A-Za-z0-9]+)?/)?"
    r"(track|album|playlist|artist)/([A-Za-z0-9]+)")
SP_URI_FULL_RE = re.compile(r"^spotify:(track|album|playlist|artist):([A-Za-z0-9]+)")
KIND_LABEL = {"track": "Трек", "album": "Альбом", "playlist": "Плейлист",
              "artist": "Исполнитель", "custom": "Свой ролик"}
KIND_WORD = {"track": "трек", "album": "альбом", "playlist": "плейлист",
             "artist": "исполнитель", "custom": "свой ролик"}
# Служебные строки spotDL, из-за которых обычная загрузка выглядела как сбой
NOISE = ("Failed to fetch secrets", "Saved errors to ")
ERR_LINE_RE = re.compile(r"(?:^|\s)([A-Za-z_]+(?:Error|Exception)):\s*(.*)$")
STAMP_RE = re.compile(r"\d{4}-\d{2}-\d{2}-\d{2}-\d{2}-\d{2}$")  # метка времени в файле ошибок
# Ошибки окружения, а не отдельных треков: в список сбойных они не попадают
IGNORED_ERRORS = {"ModuleNotFoundError", "ImportError", "SyntaxError", "FFmpegError"}

# (подстроки в нижнем регистре, подсказка, только при ненулевом коде выхода,
#  относится к отдельным трекам: тогда при наличии списка сбойных не показываем)
HINTS = [
    (("86400", "rate/request limit", "quota"),
     "Исчерпан суточный лимит Spotify. Повторять сейчас бессмысленно, попробуй завтра.",
     False, False),
    (("sign in to confirm your age",),
     "Есть трек 18+. Открой «Настройки» и выбери браузер для куки "
     "(в нём должен быть вход в YouTube).",
     False, True),
    (("ffmpeg is not installed",),
     "Не найден ffmpeg. Установи командой: python -m spotdl --download-ffmpeg",
     False, False),
    (("deno",),
     "Не найден Deno. Установи командой: " + DENO_CMD,
     True, False),  # слово «deno» бывает и в безобидных предупреждениях yt-dlp
    (("no results found", "could not find match"),
     "Трек не найден на YouTube Music. Вставь в поле ссылку в формате "
     "«YouTubeURL|SpotifyURL».",
     False, True),
]


# ---------- Настройки ----------
def load_config():
    """Читает config.json; битый или отсутствующий файл не страшен."""
    cfg = dict(DEFAULT_CONFIG)
    try:
        with open(CONFIG_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, dict):
            cfg.update(data)
    except (OSError, ValueError):
        pass
    return cfg


def save_config(cfg):
    try:
        CONFIG_DIR.mkdir(parents=True, exist_ok=True)
        with open(CONFIG_FILE, "w", encoding="utf-8") as f:
            json.dump(cfg, f, ensure_ascii=False, indent=2)
        return True
    except OSError:
        return False


def cfg_str(cfg, key):
    """Значение ключа как чистая строка (пусто = не задано)."""
    return str(cfg.get(key) or "").strip()


def cfg_bool(cfg, key, default=True):
    v = cfg.get(key, default)
    if isinstance(v, str):
        return v.strip().lower() not in ("", "0", "false", "no", "нет")
    return bool(v)


def log_crash(text):
    """Внутренние ошибки пишем в файл: без консоли их иначе не увидеть."""
    try:
        CONFIG_DIR.mkdir(parents=True, exist_ok=True)
        with open(CRASH_FILE, "a", encoding="utf-8") as f:
            f.write(time.strftime("%Y-%m-%d %H:%M:%S") + "\n" + text + "\n")
    except OSError:
        pass


# ---------- Deno ----------
def deno_available():
    return shutil.which("deno") is not None or LOCAL_DENO.is_file()


def deno_args():
    """Для прямого запуска yt-dlp: подсказать путь к Deno, который поставил spotDL."""
    if shutil.which("deno") is None and LOCAL_DENO.is_file():
        return ["--js-runtimes", "deno:" + str(LOCAL_DENO)]
    return []


# ---------- Ссылки Spotify ----------
def parse_one_spotify(text):
    """(тип, чистая ссылка) для одной ссылки или URI Spotify; (None, text) если не она."""
    t = text.strip()
    m = SP_LINK_RE.match(t) or SP_URI_FULL_RE.match(t)
    if m:
        return m.group(1), f"https://open.spotify.com/{m.group(1)}/{m.group(2)}"
    return None, text


def parse_spotify_link(text):
    """Определяет тип ссылки и срезает хвост ?si=...

    Возвращает (тип, чистая строка). Тип: track / album / playlist / artist,
    custom для связки «YouTubeURL|SpotifyURL», None если это не ссылка Spotify."""
    t = text.strip()
    if "|" in t:
        left, right = t.split("|", 1)
        left = left.strip()
        kind, clean = parse_one_spotify(right)
        if kind and YT_RE.match(left):
            return "custom", left + "|" + clean  # ссылку на ролик не трогаем: там нужен ?v=
        return None, text
    return parse_one_spotify(t)


# ---------- Разбор ошибок ----------
def explain_error(text, browser):
    """Возвращает (коротко, подробно): причина ошибки по-русски."""
    low = text.lower()

    def has(*keys):
        return any(k in low for k in keys)

    if has("confirm your age", "age-restricted", "age restricted",
           "inappropriate for some users"):
        if browser:
            return ("18+", f"Возрастное ограничение, хотя куки из «{browser}» включены. "
                    "Скорее всего, в этом браузере нет входа в YouTube с подтверждённым "
                    "возрастом (или вход сделан в другом профиле). Проверь вход "
                    "или возьми другой ролик.")
        return ("18+", "Возрастное ограничение. Открой «Настройки» и выбери браузер "
                "для куки, либо возьми другой ролик.")
    if has("not a bot"):
        return ("антибот", "YouTube просит подтвердить, что ты не бот. Выбери браузер "
                "для куки в «Настройки» (с входом в YouTube) или включи VPN.")
    if has("cookies database", "cookie database", "failed to decrypt", "could not copy"):
        return ("куки", "Не удалось прочитать куки браузера. Закрой браузер или проверь "
                "имя профиля в «Настройки».")
    if has("no results found", "could not find match", "lookuperror"):
        return ("не найден", "Трек не найден на YouTube Music. Найди его на YouTube "
                "вручную и вставь ссылку ниже.")
    if has("video unavailable", "this video is not available", "this video is unavailable",
           "private video", "has been removed", "has been terminated"):
        return ("ролик недоступен", "Ролик удалён или закрыт. Найди другой и вставь "
                "ссылку ниже.")
    if has("in your country", "geo restrict", "geo-restrict"):
        return ("регион", "Ролик заблокирован в твоём регионе. Нужен другой ролик "
                "(или VPN).")
    if has("javascript runtime", "js runtime", "deno"):
        return ("нет Deno", "Не найден Deno. Установи командой: " + DENO_CMD)
    if has("http error 429", "too many requests"):
        return ("лимит YouTube", "YouTube временно ограничил запросы. Подожди немного "
                "или включи VPN.")
    if has("requested format is not available", "unable to extract", "signature",
           "nsig", "sabr"):
        return ("yt-dlp устарел", "yt-dlp не справился с этим роликом. Обнови его "
                "командой: python -m pip install -U spotdl \"yt-dlp[default]\" "
                "(кавычки прямые, набери руками).")
    if has("timed out", "timeout", "connection", "getaddrinfo", "unable to download"):
        return ("сеть", "Нет связи с YouTube. Проверь интернет или VPN.")
    return ("ошибка", text.strip()[:240] or "Причина неизвестна.")


def diagnose_youtube(url, browser, env):
    """Прогоняет ролик через yt-dlp без скачивания и объясняет ошибку."""
    cmd = [PYTHON, "-m", "yt_dlp", "--simulate", "--no-playlist", "--no-warnings"]
    cmd += deno_args()
    if browser:
        cmd += ["--cookies-from-browser", browser]
    cmd.append(url)
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8",
                           errors="replace", env=env, stdin=subprocess.DEVNULL,
                           creationflags=NO_WINDOW, timeout=90)
    except subprocess.TimeoutExpired:
        return ("нет ответа", "Проверка ролика заняла слишком долго. Проверь интернет "
                "или VPN.")
    except OSError as e:
        return ("ошибка", f"Не удалось проверить ролик: {e}")
    if r.returncode == 0:
        return ("ролик открывается", "Ролик открывается нормально, ошибка могла быть "
                "разовой. Попробуй скачать трек ещё раз.")
    out = (r.stderr or "") + "\n" + (r.stdout or "")
    errs = [ln for ln in out.splitlines() if ln.startswith("ERROR")]
    return explain_error(errs[-1] if errs else out.strip()[-300:], browser)


def fetch_track_title(spotify_url):
    """Название трека через публичный oEmbed Spotify (без ключей). None, если не вышло."""
    try:
        req = urllib.request.Request(
            "https://open.spotify.com/oembed?url=" + urllib.parse.quote(spotify_url, safe=""),
            headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=8) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        return str(data.get("title") or "").strip() or None
    except Exception:  # noqa: BLE001
        return None


def http_get(url):
    headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
               "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/140.0 Safari/537.36"}
    try:
        req = urllib.request.Request(url, headers=headers)
        with urllib.request.urlopen(req, timeout=10) as resp:
            return resp.read()
    except Exception:  # noqa: BLE001
        # requests ставится вместе со spotDL и несёт свои сертификаты
        import requests
        r = requests.get(url, headers=headers, timeout=10)
        r.raise_for_status()
        return r.content


def parse_embed(html):
    """Название, автор, обложка и число треков со страницы встраиваемого плеера."""
    m = re.search(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', html, re.S)
    e = json.loads(m.group(1))["props"]["pageProps"]["state"]["data"]["entity"]
    artists = ", ".join(a["name"] for a in e.get("artists") or [] if a.get("name"))
    images = ((e.get("visualIdentity") or {}).get("image")
              or (e.get("coverArt") or {}).get("sources") or [])
    best = max(images, key=lambda i: i.get("maxHeight") or i.get("height") or 0,
               default={})
    return {"title": e.get("name") or e.get("title") or "",
            "artist": artists or e.get("subtitle") or "",
            "cover": best.get("url"), "count": len(e.get("trackList") or [])}


def round_cover(rgba, size, r):
    """PNG (base64) из сырых RGBA-пикселей со скруглёнными углами."""
    buf = bytearray(rgba)
    for y in range(size):
        for x in range(size):
            qx = abs(x + 0.5 - size / 2) - (size / 2 - r)
            qy = abs(y + 0.5 - size / 2) - (size / 2 - r)
            if qx > 0 and qy > 0:
                a = min(1.0, max(0.0, 0.5 - (math.hypot(qx, qy) - r)))
                buf[(y * size + x) * 4 + 3] = int(a * 255)
    rows = [bytes(buf[y * size * 4:(y + 1) * size * 4]) for y in range(size)]
    return base64.b64encode(_png(size, size, rows))


def load_cover(url, size, r):
    """Обложка (JPEG) декодируется через ffmpeg: он уже нужен для загрузки."""
    local = Path.home() / ".spotdl" / "ffmpeg.exe"
    exe = shutil.which("ffmpeg") or (str(local) if local.is_file() else None)
    if not exe or not url:
        return None
    vf = f"scale={size}:{size}:force_original_aspect_ratio=increase,crop={size}:{size}"
    out = subprocess.run(
        [exe, "-v", "error", "-i", "pipe:0", "-vf", vf, "-frames:v", "1",
         "-f", "rawvideo", "-pix_fmt", "rgba", "pipe:1"],
        input=http_get(url), capture_output=True, creationflags=NO_WINDOW, timeout=20).stdout
    return round_cover(out, size, r) if len(out) == size * size * 4 else None


def info_from_embed(kind, link, extra):
    ident = link.rsplit("/", 1)[-1]
    return parse_embed(http_get(
        f"https://open.spotify.com/embed/{kind}/{ident}").decode("utf-8"))


def info_from_spotdl(kind, link, extra):
    """Тем же путём, которым идёт загрузка: «spotdl save». Медленнее, но надёжнее."""
    if kind == "artist":
        raise ValueError("для исполнителя пропущено: слишком долго")
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    path = CONFIG_DIR / f"info_{threading.get_ident()}.spotdl"
    try:
        subprocess.run(
            [PYTHON, "-m", "spotdl", "save", link, "--save-file", str(path), *extra],
            capture_output=True, env=App._make_env(), stdin=subprocess.DEVNULL,
            creationflags=NO_WINDOW, timeout=120)
        songs = json.loads(path.read_text(encoding="utf-8"))
    finally:
        try:
            path.unlink()
        except OSError:
            pass
    one = songs[0]
    title = {"album": one.get("album_name"), "playlist": one.get("list_name")}.get(kind)
    if kind == "album":
        artist = one.get("album_artist")
    elif kind == "track":
        artist = ", ".join(one.get("artists") or [])
    else:
        artist = ""
    return {"title": title or one.get("name") or "", "artist": artist or "",
            "cover": one.get("cover_url"), "count": len(songs)}


def info_from_oembed(kind, link, extra):
    data = json.loads(http_get("https://open.spotify.com/oembed?url="
                               + urllib.parse.quote(link, safe="")))
    return {"title": data.get("title") or "", "artist": "",
            "cover": data.get("thumbnail_url"), "count": 0}


def fetch_info(kind, link, size, r, extra=()):
    """Всё для карточки: пробуем три источника по очереди. Причины сбоев в errors."""
    info, errors = None, []
    for source in (info_from_embed, info_from_spotdl, info_from_oembed):
        try:
            info = source(kind, link, list(extra))
            if info["title"]:
                break
            raise ValueError("пустой ответ")
        except Exception as e:  # noqa: BLE001
            info = None
            errors.append(f"{source.__name__[10:]}: {type(e).__name__}: {e}"[:300])
    if info is None:
        log_crash("Сведения о ссылке " + link + "\n" + "\n".join(errors))
        return {"title": "", "errors": errors}
    info["png"], info["errors"] = None, []
    try:
        info["png"] = load_cover(info["cover"], size, r)
        if info["png"] is None:
            raise ValueError("не найден ffmpeg или нет адреса обложки")
    except Exception as e:  # noqa: BLE001
        info["errors"] = [f"обложка: {type(e).__name__}: {e}"[:300]]
        log_crash(info["errors"][0])
    return info


def plural_tracks(n):
    if n % 10 == 1 and n % 100 != 11:
        return f"{n} трек"
    if n % 10 in (2, 3, 4) and n % 100 not in (12, 13, 14):
        return f"{n} трека"
    return f"{n} треков"


def clean_spotify(token):
    """Приводит ссылку или URI трека Spotify к виду https://open.spotify.com/track/ID."""
    m = SP_TRACK_RE.search(token) or SP_URI_RE.search(token)
    return "https://open.spotify.com/track/" + m.group(1) if m else None


def parse_failure(spotify, reason):
    """Описание сбойного трека по строке ошибки."""
    m = YT_RE.search(reason)
    yt = m.group(0).rstrip(".,;:)") if m else None
    m = re.search(r"for song:\s*(.+)$", reason)
    return {"spotify": spotify, "name": m.group(1).strip() if m else None, "yt": yt,
            "reason": reason, "short": "проверяю\u2026", "long": ""}


# ---------- Системное: тёмный заголовок окна, сигнал о завершении ----------
def dark_titlebar(win):
    """Тёмная рамка окна в Windows 10/11, чтобы заголовок не выбивался из стиля."""
    try:
        import ctypes
        win.update_idletasks()
        hwnd = ctypes.windll.user32.GetParent(win.winfo_id())
        on = ctypes.c_int(1)
        for attr in (20, 19):  # DWMWA_USE_IMMERSIVE_DARK_MODE (на старых сборках 19)
            if ctypes.windll.dwmapi.DwmSetWindowAttribute(
                    hwnd, attr, ctypes.byref(on), ctypes.sizeof(on)) == 0:
                break
        r, g, b = (int(BG[i:i + 2], 16) for i in (1, 3, 5))
        color = ctypes.c_int((b << 16) | (g << 8) | r)  # COLORREF = 0x00BBGGRR
        ctypes.windll.dwmapi.DwmSetWindowAttribute(  # цвет заголовка, Windows 11
            hwnd, 35, ctypes.byref(color), ctypes.sizeof(color))
    except Exception:  # noqa: BLE001
        pass


def signal_done(root, level):
    """Звук и мигание кнопки на панели задач. level: ok / warn / fail."""
    try:
        import winsound
        winsound.MessageBeep({"ok": winsound.MB_ICONASTERISK,
                              "warn": winsound.MB_ICONEXCLAMATION,
                              "fail": winsound.MB_ICONHAND}[level])
    except Exception:  # noqa: BLE001
        pass
    try:
        if root.focus_displayof() is None:  # окно не в фокусе: мигаем в панели задач
            import ctypes
            from ctypes import wintypes

            class FLASHWINFO(ctypes.Structure):
                _fields_ = [("cbSize", wintypes.UINT), ("hwnd", wintypes.HWND),
                            ("dwFlags", wintypes.DWORD), ("uCount", wintypes.UINT),
                            ("dwTimeout", wintypes.DWORD)]

            hwnd = ctypes.windll.user32.GetParent(root.winfo_id())
            # FLASHW_TRAY | FLASHW_TIMERNOFG: мигать, пока окно не станет активным
            info = FLASHWINFO(ctypes.sizeof(FLASHWINFO), hwnd, 0x2 | 0xC, 0, 0)
            ctypes.windll.user32.FlashWindowEx(ctypes.byref(info))
    except Exception:  # noqa: BLE001
        pass


# ---------- Свои виджеты: скругления, градиент ----------
# Скруглённые формы рисуются как PNG-картинки со сглаженными краями и прозрачными
# углами. Собирать их из овалов и прямоугольников нельзя: Tk считает границы этих
# примитивов по-разному, и на скруглениях получаются «съехавшие» пиксели.
def lerp_hex(c1, c2, t):
    a = [int(c1[i:i + 2], 16) for i in (1, 3, 5)]
    b = [int(c2[i:i + 2], 16) for i in (1, 3, 5)]
    return "#%02x%02x%02x" % tuple(int(a[i] + (b[i] - a[i]) * t) for i in range(3))


def _rgb(c):
    return (int(c[1:3], 16), int(c[3:5], 16), int(c[5:7], 16))


def _png(w, h, rows):
    """Минимальный кодировщик PNG (RGBA, 8 бит) на стандартной библиотеке."""
    raw = b"".join(b"\x00" + row for row in rows)

    def chunk(tag, data):
        return (struct.pack(">I", len(data)) + tag + data
                + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF))

    return (b"\x89PNG\r\n\x1a\n"
            + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 6, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw, 1))
            + chunk(b"IEND", b""))


def shape_image(w, h, r, fill, outline=None, bw=1, gradient=None):
    """Картинка скруглённого прямоугольника w x h с радиусом r.

    outline: цвет тонкой обводки (толщина bw пикселей), None = без обводки.
    gradient: (цвет1, цвет2): заливка плавно меняется слева направо.
    Край считается по расстоянию до границы формы, поэтому он гладкий при любых
    размерах и масштабах экрана."""
    w, h = max(2, int(w)), max(2, int(h))
    r = int(max(0, min(r, w // 2, h // 2)))
    f_rgb = _rgb(fill)
    o_rgb = _rgb(outline) if outline else None
    g1, g2 = (_rgb(gradient[0]), _rgb(gradient[1])) if gradient else (None, None)
    hw, hh = w / 2.0, h / 2.0

    def pixel(x, y):
        qx = abs(x + 0.5 - hw) - (hw - r)
        qy = abs(y + 0.5 - hh) - (hh - r)
        d = math.hypot(max(qx, 0.0), max(qy, 0.0)) + min(max(qx, qy), 0.0) - r
        a = min(1.0, max(0.0, 0.5 - d))  # покрытие формы: вне 0, внутри 1
        if a <= 0.0:
            return b"\x00\x00\x00\x00"
        if g1:
            t = x / max(1, w - 1)
            base = tuple(g1[i] + (g2[i] - g1[i]) * t for i in range(3))
        else:
            base = f_rgb
        if o_rgb:
            k = min(1.0, max(0.0, 0.5 - (d + bw)))  # доля заливки, остальное обводка
            base = tuple(o_rgb[i] + (base[i] - o_rgb[i]) * k for i in range(3))
        return bytes((int(base[0] + 0.5), int(base[1] + 0.5), int(base[2] + 0.5),
                      int(a * 255 + 0.5)))

    if g1:  # градиент меняется по горизонтали: считаем каждый пиксель (кнопки маленькие)
        rows = [b"".join(pixel(x, y) for x in range(w)) for y in range(h)]
    else:   # быстрый путь: считаем только углы, середина строки это повтор одного пикселя
        n_mid = w - 2 * r
        steady, half = None, []
        for y in range((h + 1) // 2):
            if steady is not None:
                half.append(steady)
                continue
            left = [pixel(x, y) for x in range(r)]
            mid = pixel(r + n_mid // 2, y) if n_mid > 0 else b""
            row = b"".join(left) + mid * n_mid + b"".join(reversed(left))
            if y >= max(r, bw + 1):  # дальше строки одинаковые
                steady = row
            half.append(row)
        rows = [half[min(y, h - 1 - y)] for y in range(h)]
    return tk.PhotoImage(data=base64.b64encode(_png(w, h, rows)))


_SHAPES = {}


def cached_shape(*args):
    """shape_image с кэшем для мелких элементов (кнопки, бейджи) одинакового размера."""
    if args not in _SHAPES:
        if len(_SHAPES) > 300:
            _SHAPES.clear()  # виджеты держат свои картинки сами, пустой кэш им не мешает
        _SHAPES[args] = shape_image(*args)
    return _SHAPES[args]


class Card(tk.Frame):
    """Скруглённая карточка. Содержимое кладётся в card.body.

    Устроена как Frame: подложка-Canvas рисует скруглённый фон под содержимым,
    а размер карточки считается из размера содержимого сам."""

    def __init__(self, master, bg=BG, fill=CARD, outline=BORDER, radius=18, pad=16):
        super().__init__(master, bg=bg)
        self.fill, self.outline, self.radius = fill, outline, px(radius)
        self._back = tk.Canvas(self, bg=bg, highlightthickness=0, bd=0)
        self._back.place(x=0, y=0, relwidth=1, relheight=1)
        self.body = tk.Frame(self, bg=fill)  # создан после подложки, значит лежит над ней
        self.body.pack(fill="both", expand=True, padx=px(pad), pady=px(pad))
        self._img, self._size = None, None
        self._back.bind("<Configure>", self._redraw)

    def _redraw(self, e):
        if e.width < 4 or e.height < 4 or self._size == (e.width, e.height):
            return
        self._size = (e.width, e.height)
        self._img = shape_image(e.width, e.height, self.radius, self.fill, self.outline)
        self._back.delete("bg")
        self._back.create_image(0, 0, anchor="nw", image=self._img, tags="bg")


class RoundScrollbar(tk.Canvas):
    """Тонкая скруглённая полоса прокрутки; прячется, пока всё помещается."""

    def __init__(self, master, command, bg=CARD):
        # height=1: у Canvas высота по умолчанию 7 см, и полоса раздувала бы лог и список
        super().__init__(master, width=px(8), height=1, bg=bg, highlightthickness=0, bd=0)
        self.command = command
        self.lo, self.hi, self._grab, self._img = 0.0, 1.0, None, None
        self.bind("<Configure>", lambda e: self._draw())
        self.bind("<ButtonPress-1>", self._press)
        self.bind("<B1-Motion>", self._motion)

    def set(self, lo, hi):
        self.lo, self.hi = float(lo), float(hi)
        if self.lo <= 0.0 and self.hi >= 1.0:
            self.grid_remove()
        else:
            self.grid()
        self._draw()

    def _thumb(self):
        h = max(1, self.winfo_height())
        y1 = self.lo * h
        y2 = max(self.hi * h, y1 + px(28))
        return y1, min(y2, float(h))

    def _draw(self):
        self.delete("all")
        w = self.winfo_width()
        y1, y2 = self._thumb()
        if w < 3 or y2 - y1 < 3:
            return
        self._img = shape_image(w, int(y2 - y1), w // 2, "#3a403c")
        self.create_image(0, int(y1), anchor="nw", image=self._img)

    def _press(self, e):
        y1, y2 = self._thumb()
        if y1 <= e.y <= y2:
            self._grab = e.y - y1
        else:  # щелчок мимо ползунка: переносим его центр под курсор
            self._grab = (y2 - y1) / 2.0
            self._motion(e)

    def _motion(self, e):
        if self._grab is not None:
            frac = (e.y - self._grab) / max(1, self.winfo_height())
            self.command("moveto", max(0.0, min(1.0, frac)))


class RoundButton(tk.Canvas):
    """Скруглённая кнопка. kind: primary (градиент), secondary, ghost."""

    def __init__(self, master, text, command=None, kind="secondary", width=None,
                 height=38, bg=BG):
        self.text, self.command, self.kind = text, command, kind
        self.font = tkfont.Font(font=fnt(12, "semi"))
        self._bw = px(width) if width else self.font.measure(text) + px(40)
        self._bh = px(height)
        super().__init__(master, width=self._bw, height=self._bh, bg=bg,
                         highlightthickness=0, bd=0, cursor="hand2")
        self._state, self._hover, self._down, self._keep = "normal", False, False, None
        self.bind("<Enter>", lambda e: self._set(hover=True))
        self.bind("<Leave>", lambda e: self._set(hover=False, down=False))
        self.bind("<ButtonPress-1>", lambda e: self._set(down=True))
        self.bind("<ButtonRelease-1>", self._release)
        self._draw()

    def configure(self, cnf=None, **kw):
        if cnf:
            kw.update(cnf)
        state, text = kw.pop("state", None), kw.pop("text", None)
        if kw:
            super().configure(**kw)
        if text is not None:
            self.text = text
        if state is not None:
            self._state = state
            super().configure(cursor="arrow" if state == "disabled" else "hand2")
        if state is not None or text is not None:
            self._draw()

    config = configure

    def _set(self, hover=None, down=None):
        if hover is not None:
            self._hover = hover
        if down is not None:
            self._down = down
        self._draw()

    def _release(self, e):
        was_down = self._down
        self._set(down=False)
        inside = 0 <= e.x < self._bw and 0 <= e.y < self._bh
        if was_down and inside and self._state != "disabled" and self.command:
            self.command()

    def _draw(self):
        self.delete("all")
        w, h = self._bw, self._bh
        disabled = self._state == "disabled"
        hover = self._hover and not disabled
        down = self._down and not disabled
        img = None
        if self.kind == "primary":
            c1, c2, tc = GREEN_DARK, GREEN, "#ffffff"
            if disabled:
                c1, c2, tc = "#13261b", "#183423", "#5d6560"
            elif down:
                c1, c2 = lerp_hex(c1, "#000000", 0.2), lerp_hex(c2, "#000000", 0.2)
            elif hover:
                c1, c2 = lerp_hex(c1, "#ffffff", 0.12), lerp_hex(c2, "#ffffff", 0.12)
            img = cached_shape(w, h, h // 2, c1, None, 1, (c1, c2))
        else:
            fill, outline, tc = FIELD, BORDER, FG
            if self.kind == "ghost":
                fill, outline, tc = None, None, MUTED
                if hover or down:
                    fill, tc = FIELD, FG
                elif disabled:
                    tc = "#555c58"
            elif self.kind == "dim":  # «Журнал»: цвета макета, при наведении текст светлеет
                fill, outline, tc = OFF_FILL, OFF_LINE, FG if hover else OFF_FG
            elif disabled:
                fill, outline, tc = OFF_FILL, OFF_LINE, OFF_FG
            elif down:
                fill = "#161918"
            elif hover:
                fill = FIELD_HOVER
            if fill:
                img = cached_shape(w, h, h // 2, fill, outline, max(1, int(SCALE)))
        self._keep = img  # без ссылки на картинку Tk её бы удалил
        if img is not None:
            self.create_image(0, 0, anchor="nw", image=img)
        self.create_text(w / 2.0, h / 2.0, text=self.text, fill=tc, font=self.font)


class RoundField(tk.Canvas):
    """Скруглённое поле ввода (или выпадающий список). Сам виджет ввода: .entry."""

    def __init__(self, master, textvariable=None, show="", values=None, bg=CARD,
                 height=38, width=200, font=None):
        super().__init__(master, width=px(width), height=px(height), bg=bg,
                         highlightthickness=0, bd=0)
        if values is not None:
            self.entry = ttk.Combobox(self, textvariable=textvariable, values=values,
                                      style="Flat.TCombobox", font=F_BASE)
        else:
            self.entry = tk.Entry(self, textvariable=textvariable, show=show, bd=0,
                                  relief="flat", highlightthickness=0, bg=FIELD, fg=FG,
                                  insertbackground=FG, selectbackground=GREEN_DARK,
                                  selectforeground="#ffffff", font=font or F_BASE)
        self._win = self.create_window(px(16), px(height) // 2, window=self.entry,
                                       anchor="w")
        self._focus, self._img, self._last = False, None, None
        self.bind("<Configure>", lambda e: self._paint())
        self.entry.bind("<FocusIn>", lambda e: self._focus_ring(True), add="+")
        self.entry.bind("<FocusOut>", lambda e: self._focus_ring(False), add="+")

    def _focus_ring(self, on):
        self._focus = on
        self._paint()

    def _paint(self):
        w, h = self.winfo_width(), self.winfo_height()
        key = (w, h, self._focus)
        if w < 4 or h < 4 or key == self._last:
            return
        self._last = key
        self._img = shape_image(w, h, px(12), FIELD, GREEN if self._focus else BORDER,
                                max(1, int(SCALE)))
        self.delete("bg")
        self.create_image(0, 0, anchor="nw", image=self._img, tags="bg")
        self.tag_lower("bg")
        self.coords(self._win, px(16), h / 2.0)
        self.itemconfigure(self._win, width=max(10, w - px(32)))


class RoundProgress(tk.Canvas):
    """Тонкая скруглённая полоса прогресса (с «бегущей» анимацией, пока итог неизвестен)."""

    def __init__(self, master, bg=BG, height=8):
        super().__init__(master, height=px(height), bg=bg, highlightthickness=0, bd=0)
        self.value, self.maximum, self.mode = 0, 1, "determinate"
        self._job, self._phase, self._seg_w, self._keep = None, 0.0, 0, []
        self.bind("<Configure>", lambda e: self._draw())

    def set(self, value, maximum):
        self.stop()
        self.mode = "determinate"
        self.value, self.maximum = value, max(1, maximum)
        self._draw()

    def start(self):
        self.mode = "indeterminate"
        self._draw()
        if self._job is None:
            self._tick()

    def stop(self):
        if self._job is not None:
            self.after_cancel(self._job)
            self._job = None

    def _seg_x(self):
        t = 1 - abs(2 * self._phase - 1)  # туда-обратно без обрезания по краям
        t = t * t * (3 - 2 * t)
        return int((self.winfo_width() - self._seg_w) * t)

    def _tick(self):
        self._phase = (self._phase + 0.012) % 1.0
        self.coords("seg", self._seg_x(), 0)
        self._job = self.after(30, self._tick)

    def _draw(self):
        w, h = self.winfo_width(), self.winfo_height()
        self.delete("all")
        self._keep = []
        if w < 4 or h < 2:
            return
        trough = cached_shape(w, h, h // 2, FIELD)
        self._keep.append(trough)
        self.create_image(0, 0, anchor="nw", image=trough)
        if self.mode == "determinate":
            if self.value <= 0:
                return
            fw = max(h, int(w * self.value / self.maximum))
            img = shape_image(fw, h, h // 2, ACCENT)
            self._keep.append(img)
            self.create_image(0, 0, anchor="nw", image=img)
        else:
            self._seg_w = max(h * 2, int(w * 0.3))
            img = cached_shape(self._seg_w, h, h // 2, ACCENT)
            self._keep.append(img)
            self.create_image(self._seg_x(), 0, anchor="nw", image=img, tags="seg")


class Switch(tk.Canvas):
    """Переключатель в стиле iOS, связан с BooleanVar."""

    def __init__(self, master, variable, bg=BG):
        self._bw, self._bh = px(44), px(26)
        super().__init__(master, width=self._bw, height=self._bh, bg=bg,
                         highlightthickness=0, bd=0, cursor="hand2")
        self.var, self._keep = variable, []
        self.bind("<Button-1>", lambda e: self.var.set(not self.var.get()))
        variable.trace_add("write", lambda *a: self._draw())
        self._draw()

    def _draw(self):
        try:
            self.delete("all")
            on = bool(self.var.get())
            w, h = self._bw, self._bh
            d = h - px(6)
            pill = cached_shape(w, h, h // 2, GREEN if on else "#3a403c")
            knob = cached_shape(d, d, d // 2, "#ffffff")
            self._keep = [pill, knob]
            self.create_image(0, 0, anchor="nw", image=pill)
            self.create_image(w - px(3) - d if on else px(3), px(3), anchor="nw",
                              image=knob)
        except tk.TclError:
            pass


# ---------- Приложение ----------
class App:
    _save_errors_ok = None  # кэш: понимает ли установленный spotDL флаг --save-errors

    def __init__(self, root):
        self.root = root
        self.root.report_callback_exception = self._report_error
        self.cfg = load_config()
        save_config(self.cfg)  # создаст файл со всеми ключами, если его не было
        self.q = queue.Queue()
        self.proc = None
        self.running = False
        self.stopped = False
        self.total = 0
        self.done = 0
        self.n_ok = 0
        self.n_skip = 0
        self.output = []       # только вывод spotDL, по нему ищем подсказки
        self.error_lines = []  # строки с ошибками треков (запасной путь)
        self.errors_file_used = False
        self.run_link = ""
        self.failed = []       # сбойные треки: словари из parse_failure
        self.manual_entry = None
        self.ids = itertools.count(1)
        self.gen = 0           # номер «поколения» списка сбойных, чтобы отсечь старые проверки
        self.settings_win = None
        self._cleaning = False
        self.log_open = self.failed_open = False
        self.has_result = self.awaiting_info = False
        self.info_seq, self.card_link = 0, ""

        self._style()
        self._build()
        self._fit_window()
        self.root.protocol("WM_DELETE_WINDOW", self._on_close)
        self.root.after(60, lambda: dark_titlebar(self.root))
        self.root.after(100, self._poll)

    def _report_error(self, exc, val, tb):
        """Ошибки интерфейса: в файл и в лог (консоли у программы нет)."""
        log_crash("".join(traceback.format_exception(exc, val, tb)))
        try:
            self._log(f"Внутренняя ошибка программы: {val}. Подробности в {CRASH_FILE}", "err")
        except Exception:  # noqa: BLE001
            pass

    # ----- оформление -----
    def _style(self):
        st = ttk.Style()
        st.theme_use("clam")
        st.configure(".", background=BG, foreground=FG, font=F_BASE)
        # Выпадающий список браузеров: плоский, в цвет поля
        st.configure("Flat.TCombobox", fieldbackground=FIELD, background=FIELD,
                     foreground=FG, arrowcolor=MUTED, bordercolor=FIELD,
                     lightcolor=FIELD, darkcolor=FIELD, selectbackground=FIELD,
                     selectforeground=FG, padding=0, borderwidth=0)
        st.map("Flat.TCombobox", fieldbackground=[("readonly", FIELD)],
               foreground=[("readonly", FG)], selectbackground=[("readonly", FIELD)],
               background=[("active", FIELD_HOVER)])
        self.root.option_add("*TCombobox*Listbox.background", FIELD)
        self.root.option_add("*TCombobox*Listbox.foreground", FG)
        self.root.option_add("*TCombobox*Listbox.selectBackground", GREEN_DARK)
        self.root.option_add("*TCombobox*Listbox.selectForeground", "#ffffff")
        self.root.option_add("*TCombobox*Listbox.font", F_BASE)

    def _label(self, parent, text="", font=None, fg=FG, bg=CARD, **kw):
        return tk.Label(parent, text=text, font=font or F_BASE, fg=fg, bg=bg, **kw)

    def _build(self):
        root = self.root
        root.title("Spoty Downloader")
        root.configure(bg=BG)
        root.resizable(False, False)
        c = self.cv = tk.Canvas(root, bg=BG, highlightthickness=0, bd=0, width=px(WIN_W))
        c.pack(fill="both", expand=True)

        def text(x, y, value, font, color, **kw):
            return c.create_text(px(x), px(y), text=value, font=font, fill=color,
                                 anchor=kw.pop("anchor", "w"), **kw)

        def put(widget, x, y, **kw):
            return c.create_window(px(x), px(y), window=widget, anchor="nw", **kw)

        text(25, 44.5, "Spoty Downloader", fnt(24, "bold"), FG)
        gear = RoundButton(root, "Настройки", command=self._open_settings, kind="ghost",
                           width=96, height=32)
        put(gear, 504, 34)

        text(24, 86.5, "Ссылка Spotify", F_SMALL, MUTED)
        self.link_var = tk.StringVar()
        self.link_field = RoundField(root, textvariable=self.link_var, bg=BG,
                                     font=fnt(11))
        put(self.link_field, 20, 99, width=px(466), height=px(38))
        self.link_entry = self.link_field.entry
        put(RoundButton(root, "Вставить", command=self._paste_link, width=112), 496, 99)

        text(24, 164.5, "Папка для файлов", F_SMALL, MUTED)
        start_dir = cfg_str(self.cfg, "last_dir") or str(Path.home() / "Music")
        self.dir_var = tk.StringVar(value=start_dir)
        self.dir_field = RoundField(root, textvariable=self.dir_var, bg=BG, font=fnt(11))
        put(self.dir_field, 20, 177, width=px(466), height=px(38))
        self.dir_entry = self.dir_field.entry
        put(RoundButton(root, "Обзор...", command=self._choose_dir, width=112), 496, 177)
        self.sort_var = tk.BooleanVar(value=cfg_bool(self.cfg, "sort_folders", True))
        self.sort_var.trace_add("write", self._on_sort_change)

        # Карточка с обложкой
        self.info = tk.Canvas(root, bg=BG, highlightthickness=0, bd=0)
        put(self.info, 20, 235, width=px(588), height=px(140))
        self._card_bg = shape_image(px(588), px(140), px(19), CARD, BORDER,
                                    max(1, int(SCALE)))
        self._no_cover = shape_image(px(110), px(110), px(12), FIELD)
        self._cover = None

        self.start_btn = RoundButton(root, "Скачать", command=self._start,
                                     kind="primary", width=128, height=40)
        put(self.start_btn, 20, 395)
        self.stop_btn = RoundButton(root, "Стоп", command=self._stop, width=84, height=40)
        put(self.stop_btn, 158, 395)
        self.stop_btn.configure(state="disabled")
        self.log_btn = RoundButton(root, "Журнал", command=self._toggle_log, kind="dim",
                                   width=102, height=40)
        put(self.log_btn, 506, 395)
        self.log_btn.configure(state="disabled")

        # Журнал (открывается кнопкой)
        self.logcard = Card(root, bg=BG, radius=19, pad=12)
        self.log_win = put(self.logcard, 20, 455, width=px(588), height=px(176),
                           state="hidden")
        lb = self.logcard.body
        lb.columnconfigure(0, weight=1)
        lb.rowconfigure(0, weight=1)
        self.log = tk.Text(lb, bg=CARD, fg="#c9d1cc", insertbackground=FG,
                           selectbackground=GREEN_DARK, selectforeground="#ffffff",
                           relief="flat", bd=0, highlightthickness=0, wrap="word",
                           width=1, height=1, font=(MONO, -px(12)), state="disabled")
        self.log.grid(row=0, column=0, sticky="nsew")
        sb = RoundScrollbar(lb, command=self.log.yview)
        sb.grid(row=0, column=1, sticky="ns", padx=(px(6), 0))
        self.log.configure(yscrollcommand=sb.set)
        self.log.tag_configure("err", foreground="#e05a5a")
        self.log.tag_configure("ok", foreground=ACCENT)

        # Статус, прогресс, счётчики, подсказка
        self.st_item = text(20, 465.5, "", fnt(12, "semi"), FG, width=px(520))
        self.pct_item = text(610, 465.5, "", fnt(12, "bold"), ACCENT, anchor="e")
        self.bar = RoundProgress(root)
        self.bar_win = put(self.bar, 20, 482, width=px(588), height=px(8))
        self.ok_item = text(20, 508, "", fnt(11, "semi"), ACCENT)
        self.bad_item = text(0, 508, "", fnt(11, "semi"), ERR)
        self.skip_item = text(0, 508, "", fnt(11), MUTED)
        self.more_item = text(0, 508, "", fnt(11), MUTED)
        for item in (self.bad_item, self.more_item):
            c.tag_bind(item, "<Button-1>", lambda e: self._toggle_failed())
            c.tag_bind(item, "<Enter>", lambda e: c.configure(cursor="hand2"))
            c.tag_bind(item, "<Leave>", lambda e: c.configure(cursor=""))
        self.hint_item = text(20, 0, "", F_SMALL, ERR, anchor="nw", width=px(588))

        # Сбойные треки: открываются щелчком по «Не удалось»
        self.failed_card = Card(root, bg=BG, radius=19)
        self.failed_win = put(self.failed_card, 20, 0, width=px(588), state="hidden")
        fb = self.failed_card.body
        fb.columnconfigure(0, weight=1)
        title = tk.Frame(fb, bg=CARD)
        title.grid(row=0, column=0, columnspan=2, sticky="w")
        self._label(title, "Не скачались", F_BOLD, FG).pack(side="left")
        self._label(title, "  выбери трек", F_SMALL, MUTED).pack(side="left")
        lf = tk.Frame(fb, bg=CARD)
        lf.grid(row=1, column=0, columnspan=2, sticky="ew", pady=(px(8), px(6)))
        lf.columnconfigure(0, weight=1)
        self.fail_list = tk.Listbox(
            lf, height=3, bg=CARD, fg=FG, selectbackground=GREEN_DARK,
            selectforeground="#ffffff", highlightthickness=0, bd=0, relief="flat",
            activestyle="none", exportselection=False, font=F_BASE)
        self.fail_list.grid(row=0, column=0, sticky="ew")
        fsb = RoundScrollbar(lf, command=self.fail_list.yview)
        fsb.grid(row=0, column=1, sticky="ns", padx=(px(6), 0))
        self.fail_list.configure(yscrollcommand=fsb.set)
        self.fail_list.bind("<<ListboxSelect>>", lambda e: self._on_select())
        self.detail = self._label(fb, "", F_BASE, MUTED, justify="left", anchor="w",
                                  wraplength=px(550))
        self.detail.grid(row=2, column=0, columnspan=2, sticky="w")
        self._label(fb, "Ссылка на другой ролик YouTube для этого трека", F_SMALL,
                    MUTED).grid(row=3, column=0, columnspan=2, sticky="w", pady=(px(8), 0))
        self.yt_var = tk.StringVar()
        self.yt_field = RoundField(fb, textvariable=self.yt_var)
        self.yt_field.grid(row=4, column=0, sticky="ew", pady=(px(6), 0))
        self.yt_entry = self.yt_field.entry
        self.manual_btn = RoundButton(fb, "Скачать так", command=self._manual_download,
                                      bg=CARD)
        self.manual_btn.grid(row=4, column=1, padx=(px(10), 0), pady=(px(6), 0))
        self.manual_btn.configure(state="disabled")
        # Вставка/копирование по коду клавиши работают на любой раскладке,
        # а правая кнопка мыши даёт обычное контекстное меню.
        for w in (self.link_entry, self.dir_entry, self.yt_entry, self.log):
            self._bind_clipboard(w)
        # Выключенный Text сам фокус не берёт, поэтому без этого Ctrl+C в логе молчит
        self.log.bind("<Button-1>", lambda e: self.log.focus_set(), add="+")
        self.link_var.trace_add("write", self._on_link_change)
        self._set_card()
        self._set_status("Ожидание ссылки")

    # ----- карточка, статус, раскладка -----
    def _fit_text(self, value, font, width):
        f = tkfont.Font(font=font)
        if f.measure(value) <= width:
            return value
        while value and f.measure(value + "…") > width:
            value = value[:-1]
        return value + "…"

    def _set_card(self, title="Здесь появится название", artist="Вставь ссылку Spotify",
                  kind=None, count=0, png=None):
        self.card_data = dict(title=title, artist=artist, kind=kind, count=count, png=png)
        c = self.info
        c.delete("all")
        c.create_image(0, 0, anchor="nw", image=self._card_bg)
        self._cover = tk.PhotoImage(data=png) if png else self._no_cover
        c.create_image(px(15), px(15), anchor="nw", image=self._cover)
        for value, y, font in ((title, 39.5, fnt(16, "semi")), (artist, 65.5, fnt(13))):
            c.create_text(px(147), px(y), anchor="w", fill=FG, font=font,
                          text=self._fit_text(value, font, px(420)))
        if not kind:
            return
        item = c.create_text(px(147), px(104), anchor="w", fill=FG, font=fnt(11),
                             text=KIND_LABEL[kind])
        if count:
            x = c.bbox(item)[2] + px(5)
            c.create_rectangle(x, px(103), x + px(2.5), px(105.5), fill=FG, width=0)
            more = "+" if count in (50, 100) and not self.total else ""
            label = f"{count}+ треков" if more else plural_tracks(count)
            c.create_text(x + px(8), px(104), anchor="w", fill=FG, font=fnt(11), text=label)

    def _set_status(self, value, color=FG):
        self.cv.itemconfigure(self.st_item, text=value, fill=color)
        self._fit_window()

    def _set_hint(self, value):
        self.cv.itemconfigure(self.hint_item, text=value)
        self._fit_window()

    def _set_percent(self, value):
        self.cv.itemconfigure(self.pct_item, text="" if value is None else f"{value}%")

    def _set_counts(self):
        show = self.has_result
        bad = len(self.failed)
        values = ((self.ok_item, f"Скачано: {self.n_ok}" if show else ""),
                  (self.bad_item, f"Не удалось: {bad}" if bad else ""),
                  (self.skip_item, f"Пропущено: {self.n_skip}" if show and self.n_skip else ""),
                  (self.more_item, ("Скрыть" if self.failed_open else "Подробнее") if bad else ""))
        for item, value in values:
            self.cv.itemconfigure(item, text=value)
        self._fit_window()

    def _fit_window(self):
        """Расставляет нижние блоки и подгоняет высоту окна под содержимое."""
        if not hasattr(self, "failed_win"):
            return
        c = self.cv
        sy = 465.5
        if self.log_open:
            screen = self.root.winfo_screenheight() / SCALE
            h = max(90, min(176, screen - 80 - 560))  # на низких экранах журнал ниже
            c.itemconfigure(self.log_win, height=px(h), state="normal")
            sy = 455 + h + 27.5
        else:
            c.itemconfigure(self.log_win, state="hidden")
        c.coords(self.st_item, px(20), px(sy))
        box = c.bbox(self.st_item)
        extra = max(0, (box[3] - box[1]) / SCALE - 18) if box else 0
        c.coords(self.st_item, px(20), px(sy + extra / 2))
        c.coords(self.pct_item, px(610), px(sy))
        c.coords(self.bar_win, px(20), px(sy + 16.5 + extra))
        x, y = px(20), px(sy + 42.5 + extra)
        for item in (self.ok_item, self.bad_item, self.skip_item, self.more_item):
            c.coords(item, x, y)
            if c.itemcget(item, "text"):
                x = c.bbox(item)[2] + px(10)
        bottom = px(sy + 77.5 + extra)
        if c.itemcget(self.hint_item, "text"):
            c.coords(self.hint_item, px(20), px(sy + 58 + extra))
            bottom = c.bbox(self.hint_item)[3] + px(18)
        if self.failed_open:
            c.coords(self.failed_win, px(20), bottom - px(8))
            c.itemconfigure(self.failed_win, state="normal")
            self.failed_card.update_idletasks()
            bottom += self.failed_card.winfo_reqheight() + px(12)
        else:
            c.itemconfigure(self.failed_win, state="hidden")
        c.configure(height=bottom)
        self.root.geometry(f"{px(WIN_W)}x{bottom}")

    def _toggle_log(self):
        self.log_open = not self.log_open
        if self.log_open:
            self.failed_open = False
        self._set_counts()

    def _toggle_failed(self):
        if not self.failed:
            return
        self.failed_open = not self.failed_open
        if self.failed_open:
            self.log_open = False
        self._set_counts()

    # ----- сведения о ссылке -----
    def _request_info(self, kind, clean):
        self.info_seq += 1
        seq = self.info_seq
        self.card_link = clean
        sp = clean.split("|")[-1]
        sp_kind = parse_one_spotify(sp)[0]
        self._set_card("Загрузка информации…", "", kind)
        size, r = px(110), px(12)

        cfg = load_config()
        cid, secret = cfg_str(cfg, "client_id"), cfg_str(cfg, "client_secret")
        extra = (["--use-official-api", "--client-id", cid, "--client-secret", secret]
                 if cid and secret else [])

        def work():
            if seq == self.info_seq:
                self.q.put(("info", seq, kind, fetch_info(sp_kind, sp, size, r, extra)))

        self.root.after(400, lambda: threading.Thread(target=work, daemon=True).start())

    def _handle_info(self, seq, kind, info):
        if seq != self.info_seq:
            return
        for err in info["errors"]:
            self._log("Сведения о ссылке: " + err)
        if info["title"]:
            count = info["count"] or (1 if kind in ("track", "custom") else 0)
            if kind == "artist":
                count = 0
            if self.total and self.running:
                count = self.total
            self._set_card(info["title"], info["artist"], kind, count, info["png"])
        else:
            self._set_card("Нет сведений о ссылке", "Скачать всё равно можно", kind)
        if self.awaiting_info:
            self.awaiting_info = False
            self.bar.set(0, 1)
            self._set_status("Готово к загрузке")

    # ----- буфер обмена, горячие клавиши, меню -----
    def _bind_clipboard(self, widget):
        widget.bind("<Control-KeyPress>", self._on_ctrl)
        self._attach_menu(widget)

    def _on_ctrl(self, event):
        action = {86: "paste", 67: "copy", 88: "cut", 65: "all"}.get(event.keycode)
        if action is None:
            return None
        self._edit(event.widget, action)
        return "break"  # гасим штатную обработку, иначе на английской раскладке будет дубль

    @staticmethod
    def _is_editable(widget):
        return isinstance(widget, (tk.Entry, ttk.Entry))  # лог только для чтения

    def _edit(self, widget, action):
        editable = self._is_editable(widget)
        if action == "paste" and editable:
            widget.event_generate("<<Paste>>")
        elif action == "cut" and editable:
            widget.event_generate("<<Cut>>")
        elif action == "copy":
            widget.event_generate("<<Copy>>")
        elif action == "all":
            if isinstance(widget, tk.Text):
                widget.tag_add("sel", "1.0", "end-1c")
            else:
                widget.selection_range(0, "end")
                widget.icursor("end")

    def _attach_menu(self, widget):
        state = "normal" if self._is_editable(widget) else "disabled"
        menu = tk.Menu(widget, tearoff=0, bg=FIELD, fg=FG, bd=0,
                       activebackground=GREEN_DARK, activeforeground="#ffffff",
                       disabledforeground=MUTED)
        menu.add_command(label="Вырезать", state=state,
                         command=lambda: self._edit(widget, "cut"))
        menu.add_command(label="Копировать",
                         command=lambda: self._edit(widget, "copy"))
        menu.add_command(label="Вставить", state=state,
                         command=lambda: self._edit(widget, "paste"))
        menu.add_separator()
        menu.add_command(label="Выделить всё",
                         command=lambda: self._edit(widget, "all"))

        def popup(event):
            widget.focus_set()
            try:
                menu.tk_popup(event.x_root, event.y_root)
            finally:
                menu.grab_release()

        widget.bind("<Button-3>", popup)

    def _paste_link(self):
        try:
            text = self.root.clipboard_get()
        except tk.TclError:
            return
        lines = text.strip().splitlines()
        if lines:
            self.link_var.set(lines[0].strip())  # хвост ?si=... срежет _on_link_change
            self.link_entry.icursor("end")

    def _choose_dir(self):
        path = filedialog.askdirectory(initialdir=self.dir_var.get() or str(Path.home()),
                                       title="Куда сохранять")
        if path:
            self.dir_var.set(os.path.normpath(path))

    # ----- переключатель сортировки по папкам -----
    def _on_sort_change(self, *_):
        self.cfg = load_config()  # выбор запоминается сразу
        self.cfg["sort_folders"] = bool(self.sort_var.get())
        save_config(self.cfg)

    # ----- тип ссылки и очистка ?si=... -----
    def _on_link_change(self, *_):
        if self._cleaning:
            return
        text = self.link_var.get()
        kind, clean = parse_spotify_link(text) if text.strip() else (None, text)
        if kind and clean != text:  # срезаем ?si=..., пробелы и т.п.
            self._cleaning = True
            try:
                self.link_var.set(clean)
                self.link_entry.icursor("end")
            finally:
                self._cleaning = False
        if self.running or (kind and clean == self.card_link and self.has_result):
            return
        self.has_result, self.failed_open = False, False
        self.awaiting_info = bool(kind)
        self.gen += 1
        self.failed = []
        self._set_percent(None)
        self.cv.itemconfigure(self.hint_item, text="")
        self.bar.set(0, 1)
        self._refresh_failed()
        self._set_counts()
        if kind:
            self.bar.start()
            self._set_status("Обрабатываю ссылку…")
            self._request_info(kind, clean)
            return
        self.info_seq += 1
        self.card_link = ""
        self._set_card()
        if text.strip():
            self._set_status("Это не ссылка Spotify", ERR)
        else:
            self._set_status("Ожидание ссылки")

    # ----- окно настроек -----
    def _open_settings(self):
        if self.settings_win is not None and self.settings_win.winfo_exists():
            self.settings_win.lift()
            self.settings_win.focus_force()
            return
        cfg = load_config()
        win = tk.Toplevel(self.root)
        self.settings_win = win
        win.title("Настройки")
        win.configure(bg=BG)
        win.transient(self.root)
        win.resizable(False, False)
        win.bind("<Escape>", lambda e: win.destroy())

        body = tk.Frame(win, bg=BG)
        body.pack(fill="both", expand=True, padx=px(26), pady=px(22))
        body.columnconfigure(0, weight=1)
        wrap = px(440)

        self._label(body, "Настройки", F_HEAD, FG, BG).grid(
            row=0, column=0, columnspan=2, sticky="w", pady=(0, px(16)))

        self._label(body, "Браузер для куки YouTube", F_BOLD, FG, BG).grid(
            row=1, column=0, columnspan=2, sticky="w")
        self._label(body, "Нужен для треков 18+. В браузере должен быть вход в YouTube "
                    "с подтверждённым возрастом. Можно вписать профиль Firefox: "
                    "firefox:ИМЯ_ПРОФИЛЯ", F_SMALL, MUTED, BG, justify="left",
                    wraplength=wrap).grid(row=2, column=0, columnspan=2, sticky="w",
                                          pady=(px(2), px(8)))
        browser_var = tk.StringVar(value=cfg_str(cfg, "cookies_browser") or NO_BROWSER)
        combo = RoundField(body, textvariable=browser_var, values=[NO_BROWSER] + BROWSERS,
                           bg=BG, width=440)
        combo.grid(row=3, column=0, columnspan=2, sticky="ew", pady=(0, px(18)))

        self._label(body, "Ключи Spotify API", F_BOLD, FG, BG).grid(
            row=4, column=0, columnspan=2, sticky="w")
        self._label(body, "Нужны только если упираешься в суточный лимит Spotify. "
                    "Заполни оба поля или оставь оба пустыми.", F_SMALL, MUTED, BG,
                    justify="left", wraplength=wrap).grid(
            row=5, column=0, columnspan=2, sticky="w", pady=(px(2), px(8)))
        id_var = tk.StringVar(value=cfg_str(cfg, "client_id"))
        id_field = RoundField(body, textvariable=id_var, bg=BG)
        id_field.grid(row=6, column=0, columnspan=2, sticky="ew")
        self._label(body, "client_id", F_SMALL, MUTED, BG).grid(
            row=7, column=0, columnspan=2, sticky="w", pady=(px(3), px(8)))
        secret_var = tk.StringVar(value=cfg_str(cfg, "client_secret"))
        secret_field = RoundField(body, textvariable=secret_var, show="\u2022", bg=BG)
        secret_field.grid(row=8, column=0, sticky="ew")
        shown = {"on": False}

        def toggle_secret():
            shown["on"] = not shown["on"]
            secret_field.entry.configure(show="" if shown["on"] else "\u2022")
            show_btn.configure(text="Скрыть" if shown["on"] else "Показать")

        show_btn = RoundButton(body, "Показать", command=toggle_secret, kind="ghost",
                               width=96, bg=BG)
        show_btn.grid(row=8, column=1, padx=(px(8), 0))
        self._label(body, "client_secret", F_SMALL, MUTED, BG).grid(
            row=9, column=0, columnspan=2, sticky="w", pady=(px(3), px(18)))

        sound_var = tk.BooleanVar(value=cfg_bool(cfg, "notify_sound", True))
        srow = tk.Frame(body, bg=BG)
        srow.grid(row=10, column=0, columnspan=2, sticky="ew", pady=(0, px(14)))
        srow.columnconfigure(1, weight=1)
        Switch(srow, sound_var, bg=BG).grid(row=0, column=0, rowspan=2)
        self._label(srow, "Сигнал при завершении", F_BOLD, FG, BG).grid(
            row=0, column=1, sticky="w", padx=(px(12), 0))
        self._label(srow, "Звук и мигание кнопки на панели задач, если окно свёрнуто",
                    F_SMALL, MUTED, BG).grid(row=1, column=1, sticky="w", padx=(px(12), 0))

        frow = tk.Frame(body, bg=BG)
        frow.grid(row=11, column=0, columnspan=2, sticky="w")
        Switch(frow, self.sort_var, bg=BG).pack(side="left")
        self._label(frow, "Сортировать по папкам", F_BOLD, FG, BG).pack(
            side="left", padx=(px(12), 0))

        err = self._label(body, "", F_SMALL, ERR, BG, justify="left", wraplength=wrap)
        err.grid(row=12, column=0, columnspan=2, sticky="w")

        def save():
            browser = browser_var.get().strip()
            if browser == NO_BROWSER:
                browser = ""
            cid, secret = id_var.get().strip(), secret_var.get().strip()
            if bool(cid) != bool(secret):
                err.configure(text="Заполни оба ключа или оставь оба пустыми.")
                return
            fresh = load_config()  # last_dir и прочие ключи сохраняем как есть
            fresh["cookies_browser"] = browser
            fresh["client_id"] = cid
            fresh["client_secret"] = secret
            fresh["notify_sound"] = bool(sound_var.get())
            if not save_config(fresh):
                err.configure(text="Не удалось записать config.json.")
                return
            self.cfg = fresh
            win.destroy()

        def open_file():
            if not CONFIG_FILE.exists():
                save_config(load_config())
            try:
                subprocess.Popen(["notepad.exe", str(CONFIG_FILE)])
            except OSError as e:
                err.configure(text=f"Не удалось открыть файл: {e}")

        row = tk.Frame(body, bg=BG)
        row.grid(row=14, column=0, columnspan=2, sticky="ew", pady=(px(18), 0))
        RoundButton(row, "Открыть config.json", command=open_file, kind="ghost",
                    bg=BG).pack(side="left")
        RoundButton(row, "Сохранить", command=save, kind="primary", width=120,
                    bg=BG).pack(side="right")
        RoundButton(row, "Отмена", command=win.destroy, width=90, bg=BG).pack(
            side="right", padx=(0, px(8)))

        for w in (combo.entry, id_field.entry, secret_field.entry):
            self._bind_clipboard(w)

        win.update_idletasks()
        x = self.root.winfo_x() + max(0, (self.root.winfo_width() - win.winfo_reqwidth()) // 2)
        y = self.root.winfo_y() + px(70)
        win.geometry(f"+{x}+{y}")
        win.after(60, lambda: dark_titlebar(win))
        win.focus_set()

    # ----- лог, прогресс, итог -----
    def _log(self, text, tag=None):
        self.log.configure(state="normal")
        self.log.insert("end", text + "\n", (tag,) if tag else ())
        self.log.see("end")
        self.log.configure(state="disabled")
        self.log_btn.configure(state="normal")
        if tag == "err" and not self.running:  # иначе при закрытом журнале ошибку не видно
            self._set_status(text, ERR)

    def _refresh_progress(self):
        if self.total > 0:
            shown = min(self.done, self.total)
            self.bar.set(shown, self.total)
            self._set_percent(int(100 * shown / self.total))
            if self.running:
                self._set_status(f"Загрузка… {shown} из {self.total}")
        elif self.running:  # формат вывода не распознан: полоса остаётся «бегущей»
            self._set_status("Загрузка…")
        self._set_counts()

    def _handle_line(self, line):
        if any(n in line for n in NOISE):
            return
        self.output.append(line)
        low = line.lower()
        if DOWNLOADED_RE.search(line):
            self._log(line, "ok")
        elif any(w in low for w in ("error", "exception", "traceback", "failed")):
            self._log(line, "err")
        else:
            self._log(line)

        m = ERR_LINE_RE.search(line)
        if m and m.group(1) not in IGNORED_ERRORS:
            self.error_lines.append(line)

        m = FOUND_RE.search(line)
        if m:
            self.total = int(m.group(1))
            d = self.card_data
            if self.manual_entry is None and d["kind"]:
                self._set_card(**{**d, "count": self.total})
            self._refresh_progress()
        elif DOWNLOADED_RE.search(line):
            self.n_ok += 1
            self.done += 1
            self._refresh_progress()
        elif SKIPPING_RE.search(line):
            self.n_skip += 1
            self.done += 1
            self._refresh_progress()

    # ----- список сбойных треков -----
    def _row_text(self, e):
        if e["name"]:
            name = e["name"]
        elif e["spotify"]:
            name = "трек " + e["spotify"].rsplit("/", 1)[-1]
        else:
            name = e["reason"][:60] or "трек без названия"
        return f"  {name}  \u2014  {e['short']}"

    def _selected(self):
        sel = self.fail_list.curselection()
        if sel and sel[0] < len(self.failed):
            return self.failed[sel[0]]
        return None

    def _show_detail(self):
        e = self._selected()
        self.detail.configure(text=(e["long"] or "Проверяю причину\u2026") if e else "")

    def _on_select(self):
        self.yt_var.set("")
        self._show_detail()
        self._fit_window()  # у разных причин разная длина текста

    def _refresh_failed(self):
        sel = self.fail_list.curselection()
        idx = sel[0] if sel else 0
        self.fail_list.delete(0, "end")
        for e in self.failed:
            self.fail_list.insert("end", self._row_text(e))
        if self.failed:
            idx = min(idx, len(self.failed) - 1)
            self.fail_list.selection_set(idx)
            self.fail_list.see(idx)
            self._show_detail()
        else:
            self.failed_open = False
            self.detail.configure(text="")
            self.yt_var.set("")
        self._update_buttons()
        self._set_counts()

    def _update_buttons(self):
        self.start_btn.configure(state="disabled" if self.running else "normal")
        self.stop_btn.configure(state="normal" if self.running else "disabled")
        can_manual = bool(self.failed) and not self.running
        self.manual_btn.configure(state="normal" if can_manual else "disabled")

    def _manual_download(self):
        """«Скачать так»: собирает YouTubeURL|SpotifyURL для выбранного трека."""
        if self.running:
            return
        e = self._selected()
        if e is None:
            return
        yt = self.yt_var.get().strip()
        if not YT_RE.match(yt):
            self._log("Вставь ссылку на ролик YouTube (youtube.com или youtu.be).", "err")
            return
        if not e["spotify"]:
            self._log("У этого трека нет ссылки Spotify. Вставь в основное поле "
                      "строку YouTubeURL|SpotifyURL вручную.", "err")
            return
        self._start(link=f"{yt}|{e['spotify']}", manual=e)

    # ----- запуск и остановка -----
    def _build_cmd(self, link, folder):
        if self.sort_var.get():
            name = "/{album-artist}/{album}/{track-number}. {title}.{output-ext}"
        else:  # без папок: артист в имени, иначе одноимённые треки совпали бы
            name = "/{artist} - {title}.{output-ext}"
        template = folder.replace("\\", "/").rstrip("/") + name
        cmd = [PYTHON, "-m", "spotdl", "download", link,
               "--format", "m4a", "--bitrate", "auto", "--output", template]
        client_id = cfg_str(self.cfg, "client_id")
        client_secret = cfg_str(self.cfg, "client_secret")
        if client_id and client_secret:
            cmd += ["--use-official-api", "--client-id", client_id,
                    "--client-secret", client_secret]
        browser = cfg_str(self.cfg, "cookies_browser")
        if browser:
            cmd += ["--yt-dlp-args", f"--cookies-from-browser {browser}"]
        return cmd

    @staticmethod
    def _make_env():
        env = os.environ.copy()
        env["PYTHONUTF8"] = "1"
        env["PYTHONIOENCODING"] = "utf-8"
        env["COLUMNS"] = "200"  # чтобы rich не переносил длинные строки
        return env

    def _start(self, link=None, manual=None):
        if self.running:
            return
        link = (link if link is not None else self.link_var.get()).strip()
        folder = self.dir_var.get().strip()
        self._set_hint("")

        if not link:
            self._log("Вставь ссылку на трек, альбом или плейлист Spotify.", "err")
            return
        kind, clean = parse_spotify_link(link)
        if kind:
            link = clean  # без ?si=... и прочего хвоста
        elif "spotify" not in link.lower():
            self._log("Это не похоже на ссылку Spotify.", "err")
            return
        if not folder:
            self._log("Выбери папку для файлов.", "err")
            return
        try:
            os.makedirs(folder, exist_ok=True)
        except OSError as e:
            self._log(f"Не могу создать папку: {e}", "err")
            return
        if importlib.util.find_spec("spotdl") is None:
            self._log("spotDL не установлен. Запусти install.bat или выполни: "
                      'python -m pip install -U spotdl "yt-dlp[default]"', "err")
            return

        self.cfg = load_config()  # подхватываем правки config.json без перезапуска
        self.cfg["last_dir"] = folder
        self.cfg["sort_folders"] = bool(self.sort_var.get())
        save_config(self.cfg)

        if not deno_available():
            self._log("Deno не найден, YouTube может не отдать аудио. "
                      "Установи: " + DENO_CMD, "err")

        if manual is None and kind and clean != self.card_link:
            self._request_info(kind, clean)
        self.awaiting_info = False
        self.has_result = True
        self.running = True
        self.stopped = False
        self.proc = None
        self.total = 0
        self.done = 0
        self.n_ok = 0
        self.n_skip = 0
        self.output = []
        self.error_lines = []
        self.run_link = link
        if manual is None:  # обычный запуск: старый список сбойных больше не нужен
            self.gen += 1
            self.failed = []
            self.manual_entry = None
        else:
            self.manual_entry = manual
        self._refresh_failed()  # заодно обновит состояние кнопок
        self.bar.start()
        self._set_percent(None)
        self._set_status("Подготовка…")
        self._log(f"Скачиваю ({KIND_WORD.get(kind, 'ссылка')}): {link}")

        cmd = self._build_cmd(link, folder)
        threading.Thread(target=self._worker, args=(cmd, self._make_env()),
                         daemon=True).start()

    def _kill(self):
        p = self.proc
        if p is not None and p.poll() is None:
            subprocess.run(["taskkill", "/F", "/T", "/PID", str(p.pid)],
                           capture_output=True, creationflags=NO_WINDOW)

    def _stop(self):
        if not self.running:
            return
        self.stopped = True
        self._log("Останавливаю\u2026")
        threading.Thread(target=self._kill, daemon=True).start()

    @staticmethod
    def _supports_save_errors(env):
        """Один раз проверяет, знает ли установленный spotDL флаг --save-errors."""
        if App._save_errors_ok is None:
            try:
                r = subprocess.run([PYTHON, "-m", "spotdl", "--help"],
                                   capture_output=True, text=True, encoding="utf-8",
                                   errors="replace", env=env, stdin=subprocess.DEVNULL,
                                   creationflags=NO_WINDOW, timeout=60)
                App._save_errors_ok = "--save-errors" in (r.stdout or "") + (r.stderr or "")
            except (OSError, subprocess.TimeoutExpired):
                App._save_errors_ok = False
        return App._save_errors_ok

    def _worker(self, cmd, env):
        """Фоновый поток: запускает spotDL и читает его вывод посимвольно."""
        try:
            self._run_spotdl(cmd, env)
        except Exception:  # noqa: BLE001
            log_crash(traceback.format_exc())
            self.q.put(("line", "Внутренняя ошибка при запуске spotDL, подробности в "
                        + str(CRASH_FILE)))
            self.q.put(("done", -1))

    def _run_spotdl(self, cmd, env):
        # spotDL дописывает ошибки в конец файла, поэтому старый файл удаляем
        use_file = False
        try:
            CONFIG_DIR.mkdir(parents=True, exist_ok=True)
            if ERRORS_FILE.exists():
                ERRORS_FILE.unlink()
            use_file = self._supports_save_errors(env)
        except OSError:
            use_file = False
        if use_file:
            cmd = cmd + ["--save-errors", str(ERRORS_FILE)]
        self.errors_file_used = use_file
        if self.stopped:  # «Стоп» нажали, пока шла проверка
            self.q.put(("done", -1))
            return

        try:
            proc = subprocess.Popen(
                cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                stdin=subprocess.DEVNULL, text=True, encoding="utf-8",
                errors="replace", env=env, creationflags=NO_WINDOW)
        except Exception as e:  # noqa: BLE001
            self.q.put(("line", f"Не удалось запустить spotDL: {e}"))
            self.q.put(("done", -1))
            return
        self.proc = proc
        if self.stopped:  # «Стоп» нажали раньше, чем процесс успел стартовать
            self._kill()

        buf = []
        last = [None]

        def flush():
            line = ANSI_RE.sub("", "".join(buf)).strip()
            buf.clear()
            if line and line != last[0]:  # прогресс-бары перерисовывают одну строку
                last[0] = line
                self.q.put(("line", line))

        while True:
            ch = proc.stdout.read(1)
            if ch == "":
                break
            if ch in "\r\n":
                flush()
            else:
                buf.append(ch)
        flush()
        proc.wait()
        self.q.put(("done", proc.returncode))

    def _poll(self):
        """Раз в 100 мс забирает сообщения из очереди и обновляет окно."""
        try:
            while True:
                item = self.q.get_nowait()
                if item[0] == "line":
                    self._handle_line(item[1])
                elif item[0] == "done":
                    self._finish(item[1])
                elif item[0] == "info":
                    self._handle_info(*item[1:])
                elif item[0] == "diag":
                    self._handle_diag(*item[1:])
        except queue.Empty:
            pass
        self.root.after(100, self._poll)

    # ----- конец загрузки: итог, сбойные треки, диагностика -----
    def _finish(self, code):
        self.running = False
        self.bar.stop()

        if self.stopped:
            self._log("Остановлено.")
        elif code == 0:
            full = max(self.total, 1)
            self.bar.set(full, full)
            self._set_percent(100)
            self._log("Готово.", "ok")
        else:
            self._log(f"spotDL завершился с ошибкой (код {code}).", "err")

        if self.stopped or code != 0:
            if self.total > 0:
                self._refresh_progress()
            else:
                self.bar.set(0, 1)
        if self.stopped:
            self._set_status("Загрузка остановлена")
        elif code != 0:
            self._set_status("Загрузка не завершилась", ERR)
        else:
            self._set_status("Загрузка завершена")

        run_failed = self._apply_results(code)
        self._show_hint(code)
        if not self.stopped:
            if code != 0:
                level = "fail"
            elif run_failed:
                level = "warn"
            else:
                level = "ok"
            if cfg_bool(self.cfg, "notify_sound", True):
                signal_done(self.root, level)

    def _collect_failures(self, code):
        """Сбойные треки этого запуска: из файла ошибок spotDL, иначе из строк лога."""
        entries = []
        if self.errors_file_used:
            try:
                text = ERRORS_FILE.read_text(encoding="utf-8", errors="replace")
            except OSError:
                text = ""
            for raw in text.splitlines():
                line = raw.strip()
                if not line or STAMP_RE.match(line):
                    continue
                m = re.match(r"(\S+)\s+-\s+(.*)$", line)
                spotify = clean_spotify(m.group(1)) if m else None
                reason = m.group(2) if spotify else line
                entries.append(parse_failure(spotify, reason))
        # Запасной путь: файла нет или формат другой. Отдельные треки spotDL ловит сам
        # и завершается с кодом 0, а ненулевой код значит падение целиком (например,
        # нет ffmpeg): такие ошибки к трекам не относятся.
        if not entries and code == 0:
            for line in self.error_lines:
                m = ERR_LINE_RE.search(line)
                entries.append(parse_failure(None, line[m.start(1):] if m else line))
        # единственный сбойный трек без ссылки: ссылку берём из запроса
        if len(entries) == 1 and entries[0]["spotify"] is None:
            m = SP_TRACK_RE.search(self.run_link)
            if m:
                entries[0]["spotify"] = "https://open.spotify.com/track/" + m.group(1)
        for e in entries:
            e["id"] = next(self.ids)
        return entries

    def _apply_results(self, code):
        """Обновляет итог и список сбойных. Возвращает True, если в этом запуске были сбои."""
        entries = self._collect_failures(code)
        manual, self.manual_entry = self.manual_entry, None
        to_check = []

        if manual is None:
            self.failed = entries
            if code != 0 and not entries and not self.stopped:
                self._set_status("Загрузка не завершилась. Подробности в журнале.", ERR)
            to_check = entries
        else:
            label = manual.get("name") or "трек"
            if entries:  # снова не вышло: обновляем запись новой причиной
                e = entries[0]
                manual.update(yt=e["yt"], reason=e["reason"], short="проверяю\u2026", long="")
                if e["name"]:
                    manual["name"] = e["name"]
                to_check = [manual]
                self._set_status(f"Снова не вышло: {label}. Сбойных треков: "
                                  f"{len(self.failed)}", FG)
            elif code == 0 and not self.stopped:
                if manual in self.failed:
                    self.failed.remove(manual)
                left = len(self.failed)
                self._set_status(
                    f"Скачано: {label}. " + (f"Сбойных треков осталось: {left}" if left
                                             else "Все треки скачаны."),
                    GREEN)
            else:
                self._set_status(f"Не получилось: {label}. Сбойных треков: "
                                  f"{len(self.failed)}", FG)

        self._refresh_failed()
        if to_check:
            self._start_diag(to_check)
        return bool(entries)

    def _start_diag(self, entries):
        snap = [(e["id"], e["spotify"], e["name"], e["yt"], e["reason"]) for e in entries]
        browser = cfg_str(load_config(), "cookies_browser")
        threading.Thread(target=self._diag_worker,
                         args=(snap, browser, self._make_env(), self.gen),
                         daemon=True).start()

    def _diag_worker(self, snap, browser, env, gen):
        """Фоновая проверка причин: название трека и разбор ошибки yt-dlp."""
        for i, (eid, spotify, name, yt, reason) in enumerate(snap):
            if self.gen != gen:  # начался новый запуск, эти данные уже не нужны
                return
            try:
                if not name and spotify:
                    name = fetch_track_title(spotify)
                if i >= DIAG_LIMIT:
                    short, long = ("не проверялось",
                                   f"Причину проверил только у первых {DIAG_LIMIT} треков, "
                                   "у остальных она, скорее всего, такая же.")
                elif yt:
                    short, long = diagnose_youtube(yt, browser, env)
                else:
                    short, long = explain_error(reason, browser)
            except Exception as e:  # noqa: BLE001
                log_crash(traceback.format_exc())
                short, long = "ошибка", f"Не удалось проверить причину: {e}"
            self.q.put(("diag", eid, name, short, long, gen))

    def _handle_diag(self, eid, name, short, long, gen):
        if gen != self.gen:
            return
        for e in self.failed:
            if e["id"] == eid:
                if name:
                    e["name"] = name
                e["short"], e["long"] = short, long
                self._refresh_failed()
                return

    def _show_hint(self, code):
        if self.stopped:
            return
        text = "\n".join(self.output).lower()
        for keys, message, only_on_fail, track_level in HINTS:
            if only_on_fail and code == 0:
                continue
            if track_level and self.failed:  # причину по трекам покажет список
                continue
            if any(k in text for k in keys):
                self._set_hint(message)
                return

    def _on_close(self):
        if self.running:
            self.stopped = True
            self._kill()
        self.root.destroy()


def main():
    global SCALE
    try:
        try:  # чёткий текст на мониторах с масштабом 125-150%
            import ctypes
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except Exception:  # noqa: BLE001
            pass
        load_fonts()
        root = tk.Tk()
        SCALE = max(1.0, root.winfo_fpixels("1i") / 96.0)
        init_fonts()
        App(root)
        root.mainloop()
    except Exception:  # noqa: BLE001
        text = traceback.format_exc()
        log_crash(text)
        try:  # без консоли иначе ошибка запуска пропала бы бесследно
            import ctypes
            ctypes.windll.user32.MessageBoxW(
                0, "Программа не запустилась.\n\n" + text[-700:]
                + "\n\nПодробности: " + str(CRASH_FILE), "Spotify Downloader", 0x10)
        except Exception:  # noqa: BLE001
            pass
        sys.exit(1)


if __name__ == "__main__":
    main()
