import tkinter as tk
from tkinter import ttk, messagebox
import sqlite3
from datetime import date, datetime, timedelta
import io
import math
import struct
import wave
import threading
import random
import os
import tempfile

try:
    import winsound
except ImportError:
    winsound = None

# Optional female text-to-speech voice (install with: pip install pyttsx3)
try:
    import pyttsx3
except ImportError:
    pyttsx3 = None

# ============================================================
# DEADLINE HUB | Dashboard inspired by the supplied reference
# Tkinter + SQLite | Keeps existing deadline_hub.db data
# ============================================================

DB_NAME = "deadline_hub.db"

# Palette: deep indigo, soft violet, bright cyan and glassy panels
BG = "#090617"
RAIL = "#0D0A1D"
SIDEBAR = "#15102A"
SIDEBAR_ACTIVE = "#7136B8"
PANEL = "#17122B"
PANEL_DARK = "#211A3A"
PANEL_LIGHT = "#8B42D6"
BORDER = "#65449A"
WHITE = "#F5F1EF"
MUTED = "#B6AAA5"
CYAN = "#B77BFF"
VIOLET = "#A56AE8"
PINK = "#B77BFF"
GREEN = "#12C878"
YELLOW = "#FF941F"
FONT = "Segoe UI"

# ---------------- DATABASE ----------------
conn = sqlite3.connect(DB_NAME)
cursor = conn.cursor()
cursor.execute("""
CREATE TABLE IF NOT EXISTS tasks (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    title TEXT NOT NULL,
    category TEXT NOT NULL,
    due_date TEXT NOT NULL,
    difficulty INTEGER NOT NULL,
    status TEXT DEFAULT 'En cours'
)
""")
conn.commit()

# New modules: projects and Pomodoro history. Existing tasks are preserved.
cursor.execute("""
CREATE TABLE IF NOT EXISTS projects (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    description TEXT DEFAULT '',
    start_date TEXT NOT NULL,
    due_date TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'Not Started',
    progress INTEGER NOT NULL DEFAULT 0
)
""")
cursor.execute("""
CREATE TABLE IF NOT EXISTS pomodoro_sessions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    session_date TEXT NOT NULL,
    duration_minutes INTEGER NOT NULL,
    session_type TEXT NOT NULL DEFAULT 'Focus'
)
""")
conn.commit()


def all_tasks():
    # Select only the six fields used by the dashboard. The existing
    # database may contain extra columns from an older/newer app version.
    cursor.execute("""
        SELECT id, title, category, due_date, difficulty, status
        FROM tasks
        ORDER BY due_date ASC
    """)
    return cursor.fetchall()


def days_left(due):
    try:
        return (datetime.strptime(due, "%Y-%m-%d").date() - date.today()).days
    except (ValueError, TypeError):
        return 9999


def priority(task):
    if task[5] == "Terminée":
        return "Terminée"
    remaining = days_left(task[3])
    if remaining < 0:
        return "En retard"
    if remaining <= 3:
        return "Urgente"
    if remaining <= 7:
        return "À venir"
    return "Normale"


# ---------------- SOUND ----------------
# Soft, rounded notes: gentle volume and no sharp high-pitched alerts.
SOUNDS = {
    "add": [(523, 110), (659, 130)],
    "done": [(587, 150), (740, 180), (880, 260)],
    "delete": [(440, 150), (349, 180)],
    "error": [(330, 180), (294, 210)],
    "alert": [(587, 150), (740, 180), (880, 220)],
    "click": [(587, 65)],
    "focus": [(392, 180), (494, 190), (587, 260)],
    "break": [(523, 220), (659, 240), (784, 320)],
    "break_done": [(494, 180), (587, 220), (740, 280)],
    # A playful cartoon-style completion sting (short, soft, and bouncy).
    "task_funny": [(784, 95), (523, 95), (880, 120), (659, 110), (1046, 180)],
}
SOUND_ENABLED = True


def sound_wav(notes, rate=22050, volume=0.16):
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(rate)
        samples = bytearray()
        for freq, ms in notes:
            count = int(rate * ms / 1000)
            for i in range(count):
                envelope = min(i / max(1, rate * .012),
                               (count - i) / max(1, rate * .02), 1)
                # A softer envelope avoids clicks and keeps sounds unobtrusive.
                value = int(32767 * volume * max(0, envelope) *
                            math.sin(2 * math.pi * freq * i / rate))
                samples.extend(struct.pack("<h", value))
            samples.extend(b"\x00\x00" * int(rate * .035))
        wav.writeframes(samples)
    return buffer.getvalue()


def applause_wav(rate=22050):
    """Create a short, soft celebratory clap-like sound followed by a bright chime."""
    samples = bytearray()
    # Three tiny filtered-noise bursts create a clap texture without being harsh.
    for burst in range(3):
        count = int(rate * (0.075 if burst < 2 else 0.095))
        for i in range(count):
            envelope = min(1, i / (rate * .004), (count - i) / (rate * .035))
            noise = random.uniform(-1, 1)
            tone = math.sin(2 * math.pi * (1450 + burst * 180) * i / rate) * .22
            value = int(32767 * .075 * envelope * (noise * .55 + tone * .45))
            samples.extend(struct.pack("<h", value))
        samples.extend(b"\x00\x00" * int(rate * .045))

    # Add a two-note chime to the same PCM stream.
    tone_bytes = bytearray()
    for freq, ms in [(659, 130), (784, 190)]:
        count = int(rate * ms / 1000)
        for i in range(count):
            envelope = min(i / max(1, rate * .012),
                           (count - i) / max(1, rate * .02), 1)
            value = int(32767 * .13 * max(0, envelope) *
                        math.sin(2 * math.pi * freq * i / rate))
            tone_bytes.extend(struct.pack("<h", value))
        tone_bytes.extend(b"\\x00\\x00" * int(rate * .035))

    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as final_wav:
        final_wav.setnchannels(1)
        final_wav.setsampwidth(2)
        final_wav.setframerate(rate)
        final_wav.writeframes(bytes(samples) + bytes(tone_bytes))
    return buffer.getvalue()


# ---------------- CALM BACKGROUND MUSIC ----------------
# A small original ambient loop is synthesized locally: no internet or extra
# audio files/packages are needed. It is separate from the short UI effects.
MUSIC_ENABLED = False
MUSIC_VOLUME = 5  # percent; very soft piano ambience by default
MUSIC_AUDIO = None
MUSIC_FILE = None
MUSIC_RATE = 22050


def make_calm_music(volume_percent=12, rate=MUSIC_RATE):
    """Create a gentle, slow piano-like ambient arpeggio for studying."""
    duration = 16.0
    total = int(rate * duration)
    master = max(0.0, min(100.0, float(volume_percent))) / 100.0 * 0.10
    pcm = bytearray()
    # Warm, mellow chord sequence; softly plucked notes replace the old sustained pad.
    chords = [
        (196.00, 246.94, 293.66, 392.00),
        (174.61, 220.00, 261.63, 349.23),
        (146.83, 196.00, 246.94, 293.66),
        (164.81, 207.65, 246.94, 329.63),
    ]
    beat = 0.5
    for i in range(total):
        t = i / rate
        chord_index = int(t // 4.0) % len(chords)
        within = t % 4.0
        note_index = int(within // beat) % 4
        freq = chords[chord_index][note_index]
        note_t = within % beat
        # Rounded attack and exponential decay mimic a very soft felt piano.
        attack = min(1.0, note_t / 0.025)
        decay = math.exp(-note_t * 3.0)
        fundamental = math.sin(2 * math.pi * freq * t)
        overtone = 0.22 * math.sin(2 * math.pi * freq * 2.0 * t)
        soft_harmonic = 0.06 * math.sin(2 * math.pi * freq * 3.0 * t)
        # Low-level chord bed keeps the melody warm without sounding busy.
        bed = sum(math.sin(2 * math.pi * f * t) for f in chords[chord_index][:3]) * 0.045
        edge = min(1.0, t / 0.8, (duration - t) / 0.8)
        sample = (fundamental + overtone + soft_harmonic) * attack * decay * 0.34 + bed
        value = int(32767 * master * sample * max(0.0, edge))
        pcm.extend(struct.pack("<h", max(-32767, min(32767, value))))

    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(rate)
        wav.writeframes(pcm)
    return buffer.getvalue()


def start_background_music():
    """Start looping calm music from a temporary WAV file (Windows-safe)."""
    global MUSIC_ENABLED, MUSIC_AUDIO, MUSIC_FILE
    if not winsound:
        MUSIC_ENABLED = False
        music_status.config(text="MUSIC N/A")
        return
    try:
        # Stop any previous loop before replacing its temporary audio file.
        try:
            winsound.PlaySound(None, 0)
        except Exception:
            pass
        if MUSIC_FILE and os.path.exists(MUSIC_FILE):
            try:
                os.remove(MUSIC_FILE)
            except OSError:
                pass

        MUSIC_AUDIO = make_calm_music(MUSIC_VOLUME)
        with tempfile.NamedTemporaryFile(prefix="deadline_hub_music_", suffix=".wav", delete=False) as audio_file:
            audio_file.write(MUSIC_AUDIO)
            MUSIC_FILE = audio_file.name

        # SND_MEMORY cannot be combined with SND_ASYNC. A WAV filename can.
        winsound.PlaySound(
            MUSIC_FILE,
            winsound.SND_FILENAME | winsound.SND_ASYNC | winsound.SND_LOOP
        )
        MUSIC_ENABLED = True
        music_button.config(text="Ⅱ  PAUSE")
        music_status.config(text="CALM MUSIC ON")
    except Exception as exc:
        MUSIC_ENABLED = False
        music_button.config(text="▶  PLAY")
        music_status.config(text="MUSIC ERROR")
        print("Background music error:", exc)


def stop_background_music():
    global MUSIC_ENABLED, MUSIC_FILE
    MUSIC_ENABLED = False
    if winsound:
        try:
            winsound.PlaySound(None, 0)
        except Exception:
            pass
    # The sound is stopped before deleting its temporary WAV file.
    if MUSIC_FILE and os.path.exists(MUSIC_FILE):
        try:
            os.remove(MUSIC_FILE)
        except OSError:
            pass
        MUSIC_FILE = None
    music_button.config(text="▶  PLAY")
    music_status.config(text="CALM MUSIC OFF")


def toggle_background_music():
    if MUSIC_ENABLED:
        stop_background_music()
    else:
        start_background_music()


def change_music_volume(value):
    global MUSIC_VOLUME
    MUSIC_VOLUME = int(float(value))
    if MUSIC_ENABLED:
        start_background_music()


def play_sound(kind="click"):
    """Play a short UI sound without freezing the interface."""
    if not SOUND_ENABLED:
        return
    def worker():
        try:
            if winsound:
                audio = applause_wav() if kind == "applause" else sound_wav(
                    SOUNDS.get(kind, SOUNDS["click"]), volume=0.20 if kind == "task_funny" else 0.16
                )
                winsound.PlaySound(audio, winsound.SND_MEMORY)
            else:
                root.after(0, root.bell)
        except Exception:
            try:
                if winsound:
                    winsound.MessageBeep(winsound.MB_ICONEXCLAMATION)
                else:
                    root.after(0, root.bell)
            except Exception:
                try:
                    root.after(0, root.bell)
                except Exception:
                    pass
    threading.Thread(target=worker, daemon=True).start()


def play_funny_task_sound():
    """Play a short funny completion sound without a spoken catchphrase."""
    play_sound("task_funny")


# ---------------- CALM FEMALE VOICE + VISUAL WELCOME ----------------
# Uses an installed Windows female voice when available. The visual sparkle
# message remains as a fallback if pyttsx3 or a suitable voice is unavailable.
INTRO_TEXT = "Hi! Ready to focus?"


def _show_visual_message(message, on_complete=None):
    """Show a short animated message in the hero banner."""
    try:
        if not root.winfo_exists():
            if on_complete:
                on_complete()
            return
        width = max(hero_art.winfo_width(), 700)
        hero_art.delete("visual_message")
        x = width * 0.70
        box = hero_art.create_rectangle(
            x - 150, 8, x + 150, 42, fill="#39205D",
            outline="#C28BFF", width=1, tags=("visual_message",)
        )
        hero_art.create_text(
            x, 25, text=message, fill="#F8EFFF",
            font=(FONT, 9, "bold"), width=285, tags=("visual_message",)
        )
        def fade(step=0):
            if not root.winfo_exists():
                return
            if step < 22:
                pulse = (math.sin(step * 0.55) + 1) / 2
                color = mix("#8B42D6", "#FFD6F4", pulse)
                hero_art.itemconfig(box, outline=color)
                hero_art.move("visual_message", 0, -0.25 if step < 8 else 0)
                root.after(90, lambda: fade(step + 1))
            else:
                hero_art.delete("visual_message")
                if on_complete:
                    on_complete()
        fade()
    except Exception:
        if on_complete:
            root.after(0, on_complete)


def _speak_female_async(message, on_complete=None):
    """Speak calmly in a female system voice without freezing Tkinter."""
    if not pyttsx3:
        if on_complete:
            root.after(0, on_complete)
        return

    def worker():
        spoken = False
        try:
            engine = pyttsx3.init()
            voices = engine.getProperty("voices") or []
            female_hints = ("zira", "hazel", "susan", "eva", "aria",
                            "jenny", "samantha", "female", "woman")
            selected = None
            for voice in voices:
                identity = (str(getattr(voice, "name", "")) + " " +
                            str(getattr(voice, "id", ""))).lower()
                if any(hint in identity for hint in female_hints):
                    selected = voice
                    break
            if selected is not None:
                engine.setProperty("voice", selected.id)
            engine.setProperty("rate", 145)
            engine.setProperty("volume", 0.72)
            engine.say(message)
            engine.runAndWait()
            spoken = True
            engine.stop()
        except Exception:
            spoken = False
        finally:
            if on_complete and root.winfo_exists():
                root.after(0, on_complete)

    threading.Thread(target=worker, daemon=True).start()


def speak_text(text, status_widget=None, on_complete=None):
    """Display the message and speak it in a soft female voice."""
    _show_visual_message(text)
    _speak_female_async(text, on_complete=on_complete)


def speak_intro(on_complete=None):
    """Play a short, calm female welcome and show its matching animation."""
    speak_text(INTRO_TEXT, on_complete=on_complete)


# ---------------- WINDOW / STYLE ----------------
root = tk.Tk()
root.title("Deadline Hub  •  Student Productivity Studio")
root.geometry("1280x760")
root.minsize(1100, 680)
root.configure(bg=BG)
try:
    root.state("zoomed")
except tk.TclError:
    pass

style = ttk.Style()
style.theme_use("clam")
style.configure("Treeview",
                background=PANEL_DARK, foreground=WHITE,
                fieldbackground=PANEL_DARK, rowheight=38,
                borderwidth=0, font=(FONT, 9))
style.configure("Treeview.Heading",
                background=SIDEBAR, foreground=CYAN,
                font=(FONT, 9, "bold"), padding=(9, 11), relief="flat")
style.map("Treeview",
          background=[("selected", "#65449A")],
          foreground=[("selected", WHITE)])
style.configure("TCombobox", fieldbackground=PANEL_DARK,
                background=PANEL_LIGHT, foreground=WHITE,
                arrowcolor=CYAN, padding=7)
style.map("TCombobox",
          fieldbackground=[("readonly", PANEL_DARK)],
          foreground=[("readonly", WHITE)],
          selectbackground=[("readonly", PANEL_DARK)],
          selectforeground=[("readonly", WHITE)])
style.configure("Vertical.TScrollbar", background=PANEL_LIGHT,
                troughcolor=PANEL_DARK, arrowcolor=MUTED,
                bordercolor=PANEL_DARK)

# ---------------- ANIMATION ENGINE ----------------
import time

_anim_ids = {}


def ease_out(t):
    return 1 - (1 - t) ** 3


def _rgb(color):
    return tuple(v >> 8 for v in root.winfo_rgb(color))


def mix(c1, c2, t):
    a, b = _rgb(c1), _rgb(c2)
    return "#%02x%02x%02x" % tuple(int(a[i] + (b[i] - a[i]) * t) for i in range(3))


def lighten(color, amount=.16):
    return mix(color, "#FFFFFF", amount)


def animate(key, duration, step, done=None, fps=60):
    """Run step(p) with p eased 0..1. A new animation with the same key replaces the old one."""
    old = _anim_ids.pop(key, None)
    if old is not None:
        try:
            root.after_cancel(old)
        except tk.TclError:
            pass
    t0 = time.perf_counter()

    def frame():
        t = min(1.0, (time.perf_counter() - t0) * 1000 / duration)
        try:
            step(ease_out(t))
        except tk.TclError:      # widget destroyed meanwhile
            _anim_ids.pop(key, None)
            return
        if t < 1:
            _anim_ids[key] = root.after(int(1000 / fps), frame)
        else:
            _anim_ids.pop(key, None)
            if done:
                done()
    frame()


def fade_bg(widget, target, duration=150):
    try:
        start = widget.cget("bg")
        mix(start, target, 0)
    except tk.TclError:
        return
    animate((widget, "bg"), duration,
            lambda p: widget.config(bg=mix(start, target, p)))


def animate_number(widget, target, duration=650):
    try:
        start = int(widget.cget("text"))
    except (ValueError, tk.TclError):
        start = 0
    if start == target:
        widget.config(text=str(target))
        return
    animate((widget, "num"), duration,
            lambda p: widget.config(text=str(round(start + (target - start) * p))),
            lambda: widget.config(text=str(target)))


_pulse_token = {}


def set_pulse(widget, enabled, c1="#D28CFF", c2="#FF5C7A"):
    """Gentle colour pulse (used for the Overdue counter)."""
    if not enabled:
        _pulse_token[widget] = None
        return
    if _pulse_token.get(widget) is not None:
        return
    token = object()
    _pulse_token[widget] = token
    t0 = time.perf_counter()

    def tick():
        if _pulse_token.get(widget) is not token:
            try:
                widget.config(fg=WHITE)
            except tk.TclError:
                pass
            return
        try:
            k = (math.sin((time.perf_counter() - t0) * 3.2) + 1) / 2
            widget.config(fg=mix(c1, c2, k))
            widget.after(50, tick)
        except tk.TclError:
            _pulse_token[widget] = None
    tick()


# ---------------- HELPERS ----------------
def label(parent, text, size=10, color=WHITE, bold=False, **kwargs):
    return tk.Label(parent, text=text, bg=kwargs.pop("bg", parent.cget("bg")),
                    fg=color, font=(FONT, size, "bold" if bold else "normal"),
                    **kwargs)


def button(parent, text, command, bg=PANEL_LIGHT, fg=WHITE,
           hover=CYAN, padx=13, pady=9, size=9):
    b = tk.Button(parent, text=text, command=command, bg=bg, fg=fg,
                  activebackground=hover, activeforeground=BG,
                  font=(FONT, size, "bold"), relief="flat", bd=0,
                  cursor="hand2", padx=padx, pady=pady)
    hover_bg = lighten(bg, .16)
    b.bind("<Enter>", lambda _e: fade_bg(b, hover_bg, 130))
    b.bind("<Leave>", lambda _e: fade_bg(b, bg, 180))
    return b


def card(parent, padx=17, pady=15):
    return tk.Frame(parent, bg=PANEL, padx=padx, pady=pady,
                    highlightthickness=1, highlightbackground=BORDER)


# ---------------- APP SHELL: REFERENCE-MATCHED DASHBOARD ----------------
import calendar

root.configure(bg="#090617")
style = ttk.Style()
style.theme_use("clam")
style.configure(
    "Treeview", background="#1C1733", foreground=WHITE,
    fieldbackground="#1C1733", rowheight=25, borderwidth=0,
    font=(FONT, 8)
)
style.configure(
    "Treeview.Heading", background="#2B2149", foreground="#E8E2DF",
    font=(FONT, 8, "bold"), padding=(5, 7), relief="flat"
)
style.map("Treeview",
          background=[("selected", "#7652A8")],
          foreground=[("selected", WHITE)])
style.configure("TCombobox", fieldbackground="#211A3A",
                background="#7136B8", foreground=WHITE,
                arrowcolor="#C28BFF", padding=5)
style.map("TCombobox",
          fieldbackground=[("readonly", "#211A3A")],
          foreground=[("readonly", WHITE)],
          selectbackground=[("readonly", "#211A3A")],
          selectforeground=[("readonly", WHITE)])
style.configure("Vertical.TScrollbar", background="#352A55",
                troughcolor="#1A1530", arrowcolor=MUTED,
                bordercolor="#1A1530")

shell = tk.Frame(root, bg="#090617")
shell.pack(fill="both", expand=True)

# Left sidebar, matching the reference proportions.
nav = tk.Frame(shell, bg="#15102A", width=194,
               highlightthickness=1, highlightbackground="#49316E")
nav.pack(side="left", fill="y")
nav.pack_propagate(False)

content = tk.Frame(shell, bg="#090617")
content.pack(side="left", fill="both", expand=True)

# Brand mark and wordmark
brand = tk.Frame(nav, bg="#15102A")
brand.pack(fill="x", padx=12, pady=(18, 13))
label(brand, "▣", 31, "#B77BFF", True, bg="#15102A").pack(anchor="center")
brand_name = tk.Frame(brand, bg="#15102A")
brand_name.pack(anchor="center", pady=(1, 0))
label(brand_name, "Deadline ", 16, WHITE, True, bg="#15102A").pack(side="left")
label(brand_name, "Hub", 16, "#C28BFF", True, bg="#15102A").pack(side="left")
label(brand, "Plan  •  Organize  •  Achieve", 8, MUTED,
      bg="#15102A").pack(anchor="center", pady=(4, 0))

# Tiny animated glow under the brand name.
_brand_glow = tk.Canvas(brand, height=8, bg="#15102A", highlightthickness=0)
_brand_glow.pack(fill="x", padx=25, pady=(3, 0))
_brand_glow.create_line(8, 4, 145, 4, fill="#49316E", width=2, tags=("glow_line",))
_brand_glow.create_oval(72, 1, 80, 7, fill="#D8B7FF", outline="",
                        tags=("glow_dot",))
def animate_brand_glow(frame=0):
    if not root.winfo_exists():
        return
    w = max(_brand_glow.winfo_width(), 150)
    x = 8 + ((frame * 3) % max(1, w - 16))
    _brand_glow.coords("glow_dot", x - 4, 1, x + 4, 7)
    pulse = (math.sin(frame * .18) + 1) / 2
    _brand_glow.itemconfig("glow_dot", fill=mix("#8B42D6", "#FFF0B8", pulse))
    root.after(180, lambda: animate_brand_glow(frame + 1))
_brand_glow.after(700, animate_brand_glow)
tk.Frame(nav, bg="#7652A8", height=2).pack(fill="x", padx=15, pady=(5, 15))

_nav_buttons = []


def set_active_nav(btn):
    for nb in _nav_buttons:
        is_active = nb is btn
        nb._active = is_active
        nb.config(fg=WHITE if is_active else "#E8E2DF",
                  font=(FONT, 9, "bold" if is_active else "normal"))
        fade_bg(nb, "#7136B8" if is_active else "#15102A", 240)


def nav_button(text, command, active=False, sticky=False):
    def clicked():
        if sticky:
            set_active_nav(b)
        command()
    b = tk.Button(
        nav, text=text, command=clicked, anchor="w",
        bg=("#7136B8" if active else "#15102A"),
        fg=(WHITE if active else "#E8E2DF"),
        activebackground="#8B42D6", activeforeground=WHITE,
        font=(FONT, 9, "bold" if active else "normal"),
        relief="flat", bd=0, padx=16, pady=6, cursor="hand2"
    )
    b._active = active
    b.bind("<Enter>", lambda _e: fade_bg(b, "#8B42D6" if b._active else "#2A1F4A", 120))
    b.bind("<Leave>", lambda _e: fade_bg(b, "#7136B8" if b._active else "#15102A", 180))
    _nav_buttons.append(b)
    b.pack(fill="x", padx=10, pady=2)
    return b

nav_button("⌂   Dashboard", lambda: show_dashboard_page("tasks"), active=True, sticky=True)
nav_button("＋   Add Task", lambda: add_task())
nav_button("▣   Projects", lambda: open_projects_window())
nav_button("◷   Pomodoro", lambda: show_dashboard_page("pomodoro"), sticky=True)
nav_button("▥   Advanced Stats", lambda: show_dashboard_page("stats"), sticky=True)
nav_button("✦   Study Assistant", lambda: show_dashboard_page("assistant"), sticky=True)
nav_button("▦   Weekly Planner", lambda: show_dashboard_page("planner"), sticky=True)
nav_button("♡   Study Pet", lambda: show_dashboard_page("pet"), sticky=True)
nav_button("▤   Study Report", lambda: show_dashboard_page("report"), sticky=True)
nav_button("⚙   Settings", lambda: open_settings_window())
nav_button("ⓘ   About", lambda: messagebox.showinfo(
    "About Deadline Hub",
    "Deadline Hub helps you organize tasks, priorities and deadlines."
))

# Decorative lower sidebar illustration, drawn directly on Canvas.
side_art = tk.Canvas(nav, bg="#1A1232", height=34, highlightthickness=1,
                     highlightbackground="#55377F")
side_art.pack(side="bottom", fill="x", padx=10, pady=4)
side_art.create_text(95, 35, text="You've got", fill="#FFB36C",
                     font=("Segoe Script", 19, "italic"))
side_art.create_text(95, 62, text="this!", fill="#FFB36C",
                     font=("Segoe Script", 20, "italic"))
side_art.create_line(47, 91, 139, 82, fill="#FF8A45", width=2, smooth=True)
side_art.create_polygon(
    0, 170, 22, 142, 38, 155, 57, 126, 73, 149, 95, 115,
    117, 150, 137, 132, 158, 154, 194, 170,
    fill="#25183F", outline="#5D1B13"
)

side_art.create_polygon(
    0, 180, 0, 160, 34, 151, 55, 166, 86, 140, 112, 165,
    145, 150, 194, 167, 194, 180, fill="#120D25", outline=""
)

# Extra animated illustration: a tiny space-cat, floating planet and twinkling stars.
# Everything is drawn with Canvas shapes, so no extra image package is required.
_space_stars = []
for sx, sy, size in [(18, 24, 2), (42, 48, 1.7), (80, 20, 2),
                     (115, 38, 1.6), (172, 23, 2), (22, 105, 1.5),
                     (104, 92, 1.8), (180, 83, 1.5)]:
    star = side_art.create_text(sx, sy, text="✦", fill="#D8B7FF",
                                font=(FONT, max(7, int(size * 5)), "bold"))
    _space_stars.append((star, sx, sy, size))

# Little ringed planet on the left.
side_art.create_oval(22, 119, 48, 145, fill="#8B5CF6",
                     outline="#D8B7FF", width=1, tags=("space_planet",))
side_art.create_oval(15, 127, 55, 138, outline="#FFB36C",
                     width=2, tags=("space_planet",))
side_art.create_oval(28, 124, 34, 130, fill="#E9D5FF",
                     outline="", tags=("space_planet",))

# The space-cat mascot on the right.
side_art.create_oval(124, 115, 181, 172, outline="#A56AE8",
                     width=2, tags=("mascot_halo",))
side_art.create_polygon(133, 132, 137, 111, 151, 126,
                        fill="#C9B6F4", outline="#8B72C8",
                        width=1, tags=("mascot",))
side_art.create_polygon(155, 126, 170, 111, 173, 134,
                        fill="#C9B6F4", outline="#8B72C8",
                        width=1, tags=("mascot",))
side_art.create_oval(130, 121, 176, 164, fill="#E9E3FA",
                     outline="#B99BEA", width=2, tags=("mascot",))
side_art.create_oval(139, 137, 145, 145, fill="#30234F",
                     outline="", tags=("mascot", "mascot_eye_left"))
side_art.create_oval(160, 137, 166, 145, fill="#30234F",
                     outline="", tags=("mascot", "mascot_eye_right"))
side_art.create_oval(149, 146, 156, 151, fill="#FF8EAE",
                     outline="", tags=("mascot",))
side_art.create_arc(145, 147, 160, 159, start=205, extent=130,
                    style="arc", outline="#7652A8", width=1,
                    tags=("mascot",))
side_art.create_oval(133, 146, 140, 151, fill="#FFB7C8",
                     outline="", tags=("mascot",))
side_art.create_oval(166, 146, 173, 151, fill="#FFB7C8",
                     outline="", tags=("mascot",))
side_art.create_oval(139, 158, 167, 181, fill="#A56AE8",
                     outline="#D8B7FF", width=1, tags=("mascot",))
side_art.create_oval(145, 164, 151, 170, fill="#F8EFFF",
                     outline="", tags=("mascot",))
side_art.create_oval(156, 164, 162, 170, fill="#F8EFFF",
                     outline="", tags=("mascot",))
side_art.create_text(151, 103, text="✧", fill="#FFB36C",
                     font=(FONT, 15, "bold"), tags=("mascot_spark",))

_mascot_bob = [0.0]
_mascot_spark_bob = [0.0]
_mascot_blink = [0]

def animate_space_scene(frame=0):
    if not root.winfo_exists():
        return
    # Soft twinkle: stars brighten and dim at different speeds.
    for index, (item, sx, sy, size) in enumerate(_space_stars):
        pulse = (math.sin(frame * .13 + index * 1.7) + 1) / 2
        side_art.itemconfig(
            item, fill=mix("#65449A", "#FFF0B8", pulse),
            font=(FONT, max(7, int(7 + pulse * 5)), "bold")
        )
    # The mascot gently floats instead of staying perfectly still.
    new_bob = math.sin(frame * .10) * 2.0
    side_art.move("mascot", 0, new_bob - _mascot_bob[0])
    new_spark_bob = math.sin(frame * .12) * 2.0
    side_art.move("mascot_spark", 0, new_spark_bob - _mascot_spark_bob[0])
    _mascot_bob[0] = new_bob
    _mascot_spark_bob[0] = new_spark_bob

    # A quick blink every few seconds, without moving the eyes out of place.
    _mascot_blink[0] += 1
    if _mascot_blink[0] % 48 == 0:
        side_art.itemconfig("mascot_eye_left", fill="#E9E3FA")
        side_art.itemconfig("mascot_eye_right", fill="#E9E3FA")
        root.after(130, lambda: (
            side_art.itemconfig("mascot_eye_left", fill="#30234F"),
            side_art.itemconfig("mascot_eye_right", fill="#30234F")
        ) if root.winfo_exists() else None)
    root.after(420, lambda: animate_space_scene(frame + 1))

side_art.after(500, animate_space_scene)

# Header hero: title, decorative red/orange flowing ribbons, date and sound.
topbar = tk.Frame(content, bg="#090617")
topbar.pack(fill="x", padx=14, pady=(12, 9))
hero = tk.Frame(topbar, bg="#17102D", height=112,
                highlightthickness=1, highlightbackground="#55377F")
hero.pack(fill="x")
hero.pack_propagate(False)
hero_art = tk.Canvas(hero, bg="#17102D", height=112, highlightthickness=0)
hero_art.place(relx=0, rely=0, relwidth=1, relheight=1)
hero_art.create_polygon(520, 0, 670, 0, 630, 45, 590, 78, 545, 105,
                        510, 112, 540, 77, 562, 42,
                        fill="#38205E", outline="")
hero_art.create_polygon(650, 0, 760, 0, 725, 40, 690, 74, 645, 96,
                        610, 110, 633, 70, 650, 30,
                        fill="#6530A8", outline="")
hero_art.create_polygon(770, 0, 900, 0, 900, 55, 860, 75, 810, 80,
                        760, 104, 790, 60,
                        fill="#E72A13", outline="")
hero_art.create_line(500, 108, 560, 70, 615, 0,
                     fill="#4A2878", width=2, smooth=True)
hero_art.create_line(680, 110, 750, 75, 900, 38,
                     fill="#C28BFF", width=3, smooth=True)

# Ambient sparkle artwork: tiny stars gently pulse around the banner.
_sparkles = []
for sx, sy, radius in [(470, 24, 3), (535, 82, 2), (710, 22, 3),
                       (760, 88, 2), (865, 19, 3), (930, 70, 2),
                       (1000, 32, 2), (1080, 83, 3)]:
    item = hero_art.create_oval(sx-radius, sy-radius, sx+radius, sy+radius,
                                fill="#D9B8FF", outline="")
    _sparkles.append((item, sx, sy, radius))

def animate_sparkles(frame=0):
    if not root.winfo_exists():
        return
    for index, (item, sx, sy, radius) in enumerate(_sparkles):
        pulse = (math.sin(frame * .10 + index * 1.35) + 1) / 2
        r = radius * (.65 + pulse * .65)
        hero_art.coords(item, sx-r, sy-r, sx+r, sy+r)
        hero_art.itemconfig(item, fill=mix("#68449B", "#F4DFFF", pulse))
    root.after(380, lambda: animate_sparkles(frame + 1))

# A tiny robot mascot that waves hello/bye in the welcome banner.
hero_robot = tk.Canvas(hero, width=78, height=94, bg="#17102D",
                       highlightthickness=0)
hero_robot.pack(side="right", padx=(0, 8), pady=(8, 5))
# antenna + head
hero_robot.create_line(36, 15, 36, 8, fill="#C28BFF", width=2)
hero_robot.create_oval(32, 3, 40, 11, fill="#FFB36C", outline="")
hero_robot.create_rectangle(17, 15, 55, 48, fill="#DCD6F5",
                            outline="#A56AE8", width=2)
hero_robot.create_rectangle(21, 20, 51, 43, fill="#25183F", outline="")
hero_robot.create_oval(27, 27, 33, 33, fill="#8EEBFF", outline="")
hero_robot.create_oval(40, 27, 46, 33, fill="#8EEBFF", outline="")
hero_robot.create_arc(31, 31, 43, 41, start=205, extent=130,
                      style="arc", outline="#FFB36C", width=2)
# body and legs
hero_robot.create_rectangle(22, 51, 50, 75, fill="#8B42D6",
                            outline="#C28BFF", width=2)
hero_robot.create_rectangle(26, 75, 32, 83, fill="#DCD6F5", outline="")
hero_robot.create_rectangle(41, 75, 47, 83, fill="#DCD6F5", outline="")
hero_robot.create_line(22, 56, 11, 65, fill="#DCD6F5", width=4,
                       capstyle="round")
# waving arm (redrawn by the animation)
robot_arm = hero_robot.create_line(49, 55, 61, 34, fill="#DCD6F5",
                                   width=5, capstyle="round")
robot_hand = hero_robot.create_oval(55, 25, 68, 38, fill="#FFB36C",
                                    outline="#FFD09B", width=1)
hero_robot.create_text(37, 91, text="BYE!", fill="#C28BFF",
                        font=(FONT, 7, "bold"))
_robot_wave = [0]

def animate_welcome():
    if not root.winfo_exists():
        return
    # Alternate the hand position to make a clear waving gesture.
    if _robot_wave[0] % 2 == 0:
        hero_robot.coords(robot_arm, 49, 55, 62, 22)
        hero_robot.coords(robot_hand, 56, 14, 69, 27)
    else:
        hero_robot.coords(robot_arm, 49, 55, 68, 35)
        hero_robot.coords(robot_hand, 63, 28, 76, 41)
    _robot_wave[0] += 1
    hero_robot.after(1500, animate_welcome)

hero.after(350, animate_welcome)
hero.after(500, animate_sparkles)

def celebrate_task():
    """Brief confetti burst in the banner when a task is completed."""
    pieces = []
    colors = ["#C28BFF", "#FFB36C", "#8EEBFF", "#12C878", "#FF7A9A"]
    width = max(hero.winfo_width(), 700)
    for _ in range(28):
        x = random.randint(int(width * .38), int(width * .92))
        y = random.randint(-18, 35)
        size = random.randint(3, 6)
        color = random.choice(colors)
        item = hero_art.create_rectangle(x, y, x + size, y + size * 1.8,
                                         fill=color, outline="", tags="confetti")
        pieces.append((item, random.uniform(-1.2, 1.2), random.uniform(2.0, 4.8)))

    # A floating "LEVEL UP" toast appears with a little pop animation.
    center_x = max(width / 2, 420)
    toast_box = hero_art.create_rectangle(
        center_x - 112, 118, center_x + 112, 148,
        fill="#39205D", outline="#D8B7FF", width=2,
        tags=("celebration_toast",)
    )
    toast_text = hero_art.create_text(
        center_x, 133, text="✦  TASK COMPLETE!  ✦",
        fill="#FFF0B8", font=(FONT, 11, "bold"),
        tags=("celebration_toast",)
    )

    def lift_toast(step=0):
        if not root.winfo_exists():
            return
        progress = min(1.0, step / 9)
        dy = -5.2 if step < 9 else 0
        if step < 9:
            hero_art.move("celebration_toast", 0, dy)
            root.after(24, lambda: lift_toast(step + 1))
        elif step < 38:
            root.after(35, lambda: lift_toast(step + 1))
        else:
            hero_art.delete("celebration_toast")

    lift_toast()

    def fall(step=0):
        if not root.winfo_exists():
            return
        alive = False
        for item, dx, dy in pieces:
            coords = hero_art.coords(item)
            if coords and coords[1] < 118:
                hero_art.move(item, dx, dy)
                alive = True
        if alive and step < 34:
            root.after(28, lambda: fall(step + 1))
        else:
            hero_art.delete("confetti")
    fall()

hero_left = tk.Frame(hero, bg="#17102D")
hero_left.pack(side="left", fill="both", expand=True, padx=18, pady=13)
label(hero_left, "◎", 48, "#B77BFF", True, bg="#17102D").pack(side="left", padx=(0, 14))
hero_words = tk.Frame(hero_left, bg="#17102D")
hero_words.pack(side="left", anchor="center")
label(hero_words, "Hello and welcome to", 11, WHITE,
      bg="#17102D").pack(anchor="w")
hero_title = tk.Frame(hero_words, bg="#17102D")
hero_title.pack(anchor="w")
label(hero_title, "Deadline ", 27, WHITE, True, bg="#17102D").pack(side="left")
label(hero_title, "Hub!", 27, "#B77BFF", True, bg="#17102D").pack(side="left")
label(hero_words, "Stay organized, reach your goals!  🚀", 11,
      MUTED, bg="#17102D").pack(anchor="w")

hero_right = tk.Frame(hero, bg="#17102D")
hero_right.pack(side="right", padx=14, pady=13, anchor="ne")
sound_button = tk.Button(
    hero_right, text="🔊", command=lambda: toggle_sound(),
    bg="#17102D", fg=WHITE, activebackground="#25100D",
    activeforeground=WHITE, relief="flat", bd=0,
    font=(FONT, 15), cursor="hand2"
)
sound_button.pack(side="left", padx=(0, 4))
sound_status = tk.Label(hero_right, text="SOUND ON", bg="#17102D",
                        fg="#C28BFF", font=(FONT, 7, "bold"))
sound_status.pack(side="left", padx=(0, 10))

music_button = tk.Button(
    hero_right, text="▶  PLAY", command=toggle_background_music,
    bg="#291B48", fg=WHITE, activebackground="#3A285B",
    activeforeground=WHITE, relief="flat", bd=0,
    font=(FONT, 8, "bold"), cursor="hand2", padx=9, pady=7
)
music_button.pack(side="left", padx=(0, 5))
music_status = tk.Label(hero_right, text="CALM MUSIC OFF", bg="#17102D",
                        fg="#C28BFF", font=(FONT, 7, "bold"))
music_status.pack(side="left", padx=(0, 5))
music_volume = tk.Scale(
    hero_right, from_=0, to=40, orient="horizontal", command=change_music_volume,
    bg="#17102D", fg=WHITE, troughcolor="#65449A", activebackground=CYAN,
    highlightthickness=0, bd=0, length=72, sliderlength=12, showvalue=False
)
music_volume.set(MUSIC_VOLUME)
music_volume.pack(side="left", padx=(0, 8))

def toggle_sound():
    global SOUND_ENABLED
    SOUND_ENABLED = not SOUND_ENABLED
    sound_button.config(text="🔊" if SOUND_ENABLED else "🔇")
    sound_status.config(text="SOUND ON" if SOUND_ENABLED else "SOUND OFF",
                        fg="#C28BFF" if SOUND_ENABLED else MUTED)
    if SOUND_ENABLED:
        play_sound("alert")
date_badge = tk.Label(
    hero_right, text="▣  " + date.today().strftime("%a, %b %d, %Y"),
    bg="#291B48", fg=WHITE, font=(FONT, 9, "bold"),
    padx=12, pady=9, highlightthickness=1, highlightbackground="#7652A8"
)
date_badge.pack(side="left")

# Four compact metric cards.
stats_panel = tk.Frame(content, bg="#090617")
stats_panel.pack(fill="x", padx=14, pady=(0, 10))
stat_values = {}
stat_specs = [
    ("Total Tasks", "0", "#B77BFF", "▤"),
    ("Urgent", "0", "#FF941F", "◷"),
    ("Completed", "0", "#12C878", "✓"),
    ("Overdue", "0", "#D28CFF", "⚠"),
]
for i, (name, initial, accent, symbol) in enumerate(stat_specs):
    tile = tk.Frame(stats_panel, bg="#1A1530", highlightthickness=1,
                    highlightbackground="#49316E", padx=11, pady=8)
    tile.pack(side="left", fill="both", expand=True,
              padx=(0 if i == 0 else 7, 0))
    label(tile, symbol, 24, accent, True, bg="#1A1530").pack(side="left", padx=(0, 10))
    text_box = tk.Frame(tile, bg="#1A1530")
    text_box.pack(side="left", fill="x", expand=True)
    label(text_box, name, 8, MUTED, bg="#1A1530").pack(anchor="w")
    val = label(text_box, initial, 19, WHITE, True, bg="#1A1530")
    val.pack(anchor="w")
    stat_values[name] = val

# Middle area: task list and calendar.
middle = tk.Frame(content, bg="#090617")
middle.pack(fill="both", expand=True, padx=14, pady=(0, 10))
left_column = tk.Frame(middle, bg="#090617")
left_column.pack(side="left", fill="both", expand=True, padx=(0, 7))
right_column = tk.Frame(middle, bg="#090617", width=228)
right_column.pack(side="right", fill="y", padx=(7, 0))
right_column.pack_propagate(False)

task_card = tk.Frame(left_column, bg="#15102A", highlightthickness=1,
                     highlightbackground="#65449A", padx=9, pady=9)
task_card.pack(fill="both", expand=True)
task_head = tk.Frame(task_card, bg="#15102A")
task_head.pack(fill="x", pady=(0, 7))
label(task_head, "☷  Your Tasks", 15, WHITE, True,
      bg="#15102A").pack(side="left")
new_task_btn = button(task_head, "+  Add Task", lambda: add_task(),
                      bg="#8B42D6", fg=WHITE, hover="#C28BFF",
                      padx=12, pady=7, size=8)
new_task_btn.pack(side="right")

toolbar = tk.Frame(task_card, bg="#15102A")
toolbar.pack(fill="x", pady=(0, 7))
search_var = tk.StringVar()
filter_var = tk.StringVar(value="Toutes")
search_box = tk.Frame(toolbar, bg="#251D40", highlightthickness=1,
                      highlightbackground="#49316E")
search_box.pack(side="left", fill="x", expand=True, padx=(0, 6))
label(search_box, "⌕", 13, "#C28BFF", True, bg="#251D40").pack(side="left", padx=(7, 3))
search_entry = tk.Entry(search_box, textvariable=search_var, bg="#251D40",
                        fg=WHITE, insertbackground=WHITE, relief="flat",
                        font=(FONT, 8))
search_entry.pack(side="left", fill="x", expand=True, ipady=4, padx=(0, 6))
filter_box = ttk.Combobox(
    toolbar, textvariable=filter_var,
    values=["Toutes", "En cours", "Terminée", "Urgente", "En retard"],
    state="readonly", width=10, font=(FONT, 8)
)
filter_box.pack(side="right", ipady=1)

columns = ("ID", "Title", "Category", "Due date", "Priority", "Status", "Actions")
task_table = ttk.Treeview(task_card, columns=columns, show="headings",
                          selectmode="browse")
widths = {"ID": 28, "Title": 145, "Category": 68, "Due date": 82,
          "Priority": 75, "Status": 68, "Actions": 57}
for col in columns:
    task_table.heading(col, text="#" if col == "ID" else col)
    task_table.column(col, width=widths[col],
                      anchor="w" if col == "Title" else "center",
                      stretch=(col == "Title"))
task_table.tag_configure("done", foreground="#12C878")
task_table.tag_configure("urgent", foreground="#FF941F")
task_table.tag_configure("late", foreground="#B77BFF")
task_table.tag_configure("normal", foreground=WHITE)
scroll = ttk.Scrollbar(task_card, orient="vertical", command=task_table.yview)
task_table.configure(yscrollcommand=scroll.set)
task_table.pack(side="left", fill="both", expand=True)
scroll.pack(side="right", fill="y")

def task_table_action(event):
    item = task_table.identify_row(event.y)
    col = task_table.identify_column(event.x)
    if not item:
        return
    task_table.selection_set(item)
    if col == "#7":
        task = task_table.item(item, "values")
        if not task:
            return
        # The three compact symbols represent complete, edit and delete.
        rel_x = event.x - task_table.bbox(item, column="#7")[0]
        if rel_x < 19:
            complete_task()
        elif rel_x < 39:
            edit_task()
        else:
            delete_task()
task_table.bind("<Button-1>", task_table_action, add="+")

# Calendar panel.
calendar_card = tk.Frame(right_column, bg="#15102A", highlightthickness=1,
                         highlightbackground="#65449A", padx=10, pady=10)
calendar_card.pack(fill="both", expand=True)
label(calendar_card, "▣  Calendar", 11, WHITE, True,
      bg="#15102A").pack(anchor="w", pady=(0, 7))
tk.Frame(calendar_card, bg="#65449A", height=1).pack(fill="x", pady=(0, 7))
today = date.today()
_calendar_month = [today.year, today.month]
cal_heading = tk.Frame(calendar_card, bg="#15102A")
cal_heading.pack(fill="x", pady=(0, 6))
cal_grid = tk.Frame(calendar_card, bg="#15102A")
cal_grid.pack(fill="both", expand=True)
cal_month_label = label(cal_heading, today.strftime("%B %Y"), 10, WHITE, True,
                        bg="#15102A")


def render_calendar():
    for child in cal_grid.winfo_children():
        child.destroy()
    year, month = _calendar_month
    cal_month_label.config(text=date(year, month, 1).strftime("%B %Y"))
    for col, day_name in enumerate(("Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat")):
        label(cal_grid, day_name, 7, MUTED, bg="#15102A").grid(
            row=0, column=col, padx=1, pady=4, sticky="nsew")
    deadline_days = set()
    for task in all_tasks():
        try:
            due_date = datetime.strptime(task[3], "%Y-%m-%d").date()
            if due_date.year == year and due_date.month == month and task[5] != "Terminée":
                deadline_days.add(due_date.day)
        except (ValueError, TypeError):
            pass
    month_matrix = calendar.Calendar(firstweekday=6).monthdayscalendar(year, month)
    for row_index, week in enumerate(month_matrix, start=1):
        for col_index, day_num in enumerate(week):
            cell_bg, cell_fg = "#15102A", "#D4CECB"
            is_today = (year == today.year and month == today.month and day_num == today.day)
            if is_today:
                cell_bg, cell_fg = "#9B5DE5", WHITE
            elif day_num in deadline_days:
                cell_bg, cell_fg = "#392653", "#FFD39A"
            day_label = tk.Label(
                cal_grid, text=("" if day_num == 0 else
                                (f"{day_num} •" if day_num in deadline_days and not is_today else str(day_num))),
                bg=cell_bg, fg=cell_fg,
                font=(FONT, 8, "bold" if is_today or day_num in deadline_days else "normal"),
                padx=2, pady=5
            )
            day_label.grid(row=row_index, column=col_index, padx=1, pady=1, sticky="nsew")
    for col in range(7):
        cal_grid.grid_columnconfigure(col, weight=1)


def shift_calendar_month(amount):
    year, month = _calendar_month
    month += amount
    if month < 1:
        year, month = year - 1, 12
    elif month > 12:
        year, month = year + 1, 1
    _calendar_month[:] = [year, month]
    render_calendar()

button(cal_heading, "‹", lambda: shift_calendar_month(-1), bg="#251D40",
       padx=8, pady=2, size=8).pack(side="left")
cal_month_label.pack(side="left", expand=True)
button(cal_heading, "›", lambda: shift_calendar_month(1), bg="#251D40",
       padx=8, pady=2, size=8).pack(side="right")
render_calendar()

# Bottom cards: progress ring, quote and notifications.
bottom = tk.Frame(content, bg="#090617")
bottom.pack(fill="x", padx=14, pady=(0, 12))
quick_card = tk.Frame(bottom, bg="#1A1530", highlightthickness=1,
                      highlightbackground="#65449A", padx=9, pady=8)
quick_card.pack(side="left", fill="both", expand=True, padx=(0, 6))
label(quick_card, "▥  Quick Stats", 10, WHITE, True,
      bg="#1A1530").pack(anchor="w")
quick_inner = tk.Frame(quick_card, bg="#1A1530")
quick_inner.pack(fill="both", expand=True, pady=(1, 0))
donut_canvas = tk.Canvas(quick_inner, width=112, height=91, bg="#1A1530",
                         highlightthickness=0)
donut_canvas.pack(side="left")
legend = tk.Frame(quick_inner, bg="#1A1530")
legend.pack(side="left", fill="both", expand=True, pady=3)
legend_items = {}
for name, color in [("Completed", "#B77BFF"), ("In progress", "#FF941F"),
                    ("Overdue", "#C28BFF")]:
    line = tk.Frame(legend, bg="#1A1530")
    line.pack(anchor="w", pady=2, fill="x")
    tk.Label(line, text="●", fg=color, bg="#1A1530",
             font=(FONT, 9)).pack(side="left")
    val = label(line, name, 7, MUTED, bg="#1A1530")
    val.pack(side="left", padx=(4, 0))
    legend_items[name] = val

# Pomodoro is a full dashboard page (it replaces the task list area).
POMO_BG = "#111827"
POMO_PANEL = "#1F2937"
POMO_PINK = "#5EEAD4"
POMO_PINK_LIGHT = "#99F6E4"
POMO_LILAC = "#E5E7EB"

pomodoro_card = tk.Frame(left_column, bg=POMO_BG, highlightthickness=1,
                          highlightbackground="#334155", padx=24, pady=22)
label(pomodoro_card, "POMODORO  /  FOCUS MODE", 16, WHITE, True,
      bg=POMO_BG).pack(anchor="center", pady=(2, 5))
label(pomodoro_card, "One task at a time. Make your focus count.",
      9, "#94A3B8", bg=POMO_BG).pack(anchor="center", pady=(0, 18))

focus_minutes_var = tk.StringVar(value="25")
settings_row = tk.Frame(pomodoro_card, bg=POMO_BG)
settings_row.pack(anchor="center", pady=(0, 12))
label(settings_row, "Concentration time:", 9, WHITE, True,
      bg=POMO_BG).pack(side="left", padx=(0, 10))
focus_picker = ttk.Combobox(
    settings_row, textvariable=focus_minutes_var,
    values=["15", "20", "25", "30", "45", "60", "90", "120"],
    state="readonly", width=7, font=(FONT, 9)
)
focus_picker.pack(side="left")
label(settings_row, "minutes", 8, MUTED, bg=POMO_BG).pack(side="left", padx=6)

# Circular neon timer inspired by the user's reference image.
pomo_dial = tk.Canvas(pomodoro_card, width=430, height=190,
                      bg=POMO_BG, highlightthickness=0)
pomo_dial.pack(fill="x", pady=(2, 4))
# Soft halo and double ring.
pomo_dial.create_oval(135, 5, 295, 165, fill=POMO_PANEL, outline="#334155", width=10)
pomo_dial.create_oval(142, 12, 288, 158, outline="#475569", width=2)
pomo_dial.create_arc(142, 12, 288, 158, start=90, extent=-359,
                     style="arc", outline=POMO_PINK, width=5,
                     tags=("pomo_progress_ring",))
pomodoro_mode = tk.Label(pomodoro_card, text="FOCUS SESSION",
                         bg=POMO_BG, fg="#94A3B8", font=(FONT, 8, "bold"))
pomodoro_clock = tk.Label(pomodoro_card, text="25:00",
                          bg=POMO_BG, fg=POMO_PINK,
                          font=(FONT, 34, "bold"))
pomo_dial.create_window(215, 62, window=pomodoro_mode)
pomo_dial.create_window(215, 94, window=pomodoro_clock)
pomo_dial.create_text(215, 124, text="STAY PRESENT  •  STAY FOCUSED",
                      fill="#94A3B8", font=(FONT, 7, "bold"))
# tiny glowing decorative dots around the timer
for dx, dy in [(119, 38), (311, 48), (124, 135), (306, 132)]:
    pomo_dial.create_oval(dx-2, dy-2, dx+2, dy+2,
                          fill=POMO_PINK_LIGHT, outline="")

# Animated focus-energy bar and mini night-sky scene.
pomo_visual = tk.Canvas(pomodoro_card, width=430, height=54,
                        bg=POMO_BG, highlightthickness=0)
pomo_visual.pack(fill="x", pady=(0, 3))
pomo_visual.create_text(215, 10, text="FOCUS PROGRESS", fill="#94A3B8",
                        font=(FONT, 7, "bold"), tags=("pomo_caption",))
pomo_visual.create_rectangle(34, 23, 396, 32, fill="#334155",
                             outline="#475569", width=1, tags=("pomo_track",))
pomo_visual.create_rectangle(34, 23, 34, 32, fill=POMO_PINK,
                             outline="", tags=("pomo_fill",))
pomo_visual.create_oval(28, 20, 40, 35, fill="#FFD0F1",
                        outline="", tags=("pomo_orb",))
# Minimal timer design: no decorative scene or extra animated elements.

pomo_message_label = tk.Label(
    pomodoro_card, text="Ready when you are.",
    bg=POMO_BG, fg="#CBD5E1", font=(FONT, 9, "bold"))
pomo_message_label.pack(pady=(4, 10))

pomodoro_sessions_label = tk.Label(
    pomodoro_card, text="Sessions completed: 0",
    bg=POMO_BG, fg=MUTED, font=(FONT, 8))
pomodoro_sessions_label.pack(pady=(0, 8))

_pomo_mode = ["Focus"]
_pomo_remaining = [25 * 60]
_pomo_total_seconds = [25 * 60]
_pomo_running = [False]
_pomo_started = [False]
_pomo_after = [None]
_pomo_total_seconds = [25 * 60]
_pomo_break_minutes = tk.StringVar(value="5")
_pomo_goal = tk.StringVar(value="4")
_pomo_anim_frame = [0]
_pomo_quotes = [
    "Small steps create big results ✨",
    "Deep breath. Clear mind. One task.",
    "You are building your future, minute by minute.",
    "Progress, not perfection 💜",
    "Stay curious. Stay focused. Keep going."
]
_pomo_quote_index = [0]

def selected_break_minutes():
    try:
        return max(1, int(_pomo_break_minutes.get()))
    except ValueError:
        return 5

def update_pomo_visual():
    total = max(1, _pomo_total_seconds[0])
    remaining = max(0, _pomo_remaining[0])
    progress = max(0.0, min(1.0, 1 - remaining / total))
    x2 = 34 + 362 * progress
    pomo_visual.coords("pomo_fill", 34, 23, max(34, x2), 32)
    pomo_visual.coords("pomo_orb", max(28, x2 - 6), 20, x2 + 6, 35)
    pomo_visual.itemconfig("pomo_fill",
        fill=POMO_PINK if _pomo_mode[0] == "Focus" else "#72E5C2")
    pomo_visual.itemconfig("pomo_orb",
        fill="#FFD0F1" if _pomo_mode[0] == "Focus" else "#C7FFE9")

def animate_pomo_scene(frame=0):
    if not root.winfo_exists():
        return
    _pomo_anim_frame[0] = frame
    pulse = (math.sin(frame * .12) + 1) / 2
    pomo_visual.itemconfig("pomo_stars",
        fill=mix("#624A83", "#FFF0B8", pulse))
    pomo_visual.itemconfig("pomo_caption",
        fill=mix("#9D8AB8", "#EBD8FF", pulse))
    pomo_dial.itemconfig("pomo_progress_ring", width=3.5 + pulse * 1.8)


    root.after(2400, lambda: animate_pomo_scene(frame + 1))

def rotate_pomo_quote():
    if not root.winfo_exists():
        return
    _pomo_quote_index[0] = (_pomo_quote_index[0] + 1) % len(_pomo_quotes)
    pomo_message_label.config(text="✦  " + _pomo_quotes[_pomo_quote_index[0]])
    root.after(24000, rotate_pomo_quote)

def selected_focus_minutes():
    try:
        return max(1, int(focus_minutes_var.get()))
    except ValueError:
        return 25

def update_dashboard_pomodoro():
    pomodoro_clock.config(
        text=f"{_pomo_remaining[0] // 60:02d}:{_pomo_remaining[0] % 60:02d}"
    )
    pomodoro_mode.config(
        text="✦ FOCUS SESSION ✦" if _pomo_mode[0] == "Focus" else "☁ BREAK TIME ☁"
    )
    pomodoro_clock.config(
        fg=POMO_PINK if _pomo_mode[0] == "Focus" else "#72E5C2"
    )
    focus_picker.config(state="readonly" if not _pomo_running[0] and not _pomo_started[0] and _pomo_mode[0] == "Focus" else "disabled")
    elapsed = max(0.0, min(1.0, 1 - _pomo_remaining[0] / max(1, _pomo_total_seconds[0])))
    pomo_dial.itemconfig("pomo_progress_ring", extent=-max(1, 359 * (1 - elapsed)))
    pomo_dial.itemconfig("pomo_progress_ring",
                         outline=POMO_PINK if _pomo_mode[0] == "Focus" else "#72E5C2")
    update_pomo_visual()

def change_focus_duration(_event=None):
    if not _pomo_running[0] and _pomo_mode[0] == "Focus":
        _pomo_remaining[0] = selected_focus_minutes() * 60
        _pomo_total_seconds[0] = _pomo_remaining[0]
        update_dashboard_pomodoro()

focus_picker.bind("<<ComboboxSelected>>", change_focus_duration)

def refresh_pomodoro_sessions():
    count = cursor.execute(
        "SELECT COUNT(*) FROM pomodoro_sessions WHERE session_type='Focus'"
    ).fetchone()[0]
    pomodoro_sessions_label.config(text=f"Sessions completed: {count}")

def finish_dashboard_pomodoro():
    _pomo_running[0] = False
    _pomo_after[0] = None
    play_sound("done" if _pomo_mode[0] == "Focus" else "break_done")
    if _pomo_mode[0] == "Focus":
        duration = selected_focus_minutes()
        cursor.execute(
            "INSERT INTO pomodoro_sessions(session_date, duration_minutes, session_type) VALUES(?,?,?)",
            (date.today().isoformat(), duration, "Focus")
        )
        conn.commit()
        refresh_pomodoro_sessions()
        refresh_pomo_goal()
        refresh_focus_garden()
        if pet_card.winfo_ismapped():
            refresh_study_pet()
        if report_card.winfo_ismapped():
            refresh_study_report()
        completed = cursor.execute(
            "SELECT COUNT(*) FROM pomodoro_sessions WHERE session_type='Focus'"
        ).fetchone()[0]
        long_break = completed % 4 == 0
        break_minutes = 15 if long_break else selected_break_minutes()
        pomo_message_label.config(
            text=("🏆 FOUR SESSIONS! Take a 15-minute recharge!" if long_break
                  else "🎉 Focus session complete! You earned a break.")
        )
        _pomo_mode[0] = "Break"
        _pomo_remaining[0] = break_minutes * 60
        _pomo_total_seconds[0] = _pomo_remaining[0]
        pomo_start_button.config(text="START BREAK")
    else:
        pomo_message_label.config(text="🌟 Welcome back! Ready for another focus round?")
        _pomo_mode[0] = "Focus"
        _pomo_started[0] = False
        _pomo_remaining[0] = selected_focus_minutes() * 60
        _pomo_total_seconds[0] = _pomo_remaining[0]
    update_dashboard_pomodoro()
    pomo_start_button.config(text="START")
    refresh_dashboard_stats()

def dashboard_pomodoro_tick():
    if not _pomo_running[0]:
        return
    if _pomo_remaining[0] > 0:
        _pomo_remaining[0] -= 1
        update_dashboard_pomodoro()
        _pomo_after[0] = root.after(1000, dashboard_pomodoro_tick)
    else:
        finish_dashboard_pomodoro()

def dashboard_pomodoro_start_pause():
    if _pomo_running[0]:
        _pomo_running[0] = False
        if _pomo_after[0] is not None:
            root.after_cancel(_pomo_after[0])
            _pomo_after[0] = None
        pomo_start_button.config(text="RESUME FOCUS" if _pomo_mode[0] == "Focus" else "RESUME BREAK")
        update_dashboard_pomodoro()
    else:
        if _pomo_mode[0] == "Focus" and not _pomo_started[0]:
            _pomo_remaining[0] = selected_focus_minutes() * 60
            _pomo_total_seconds[0] = _pomo_remaining[0]
            _pomo_started[0] = True
        _pomo_running[0] = True
        play_sound("focus" if _pomo_mode[0] == "Focus" else "break")
        pomo_start_button.config(text="PAUSE FOCUS" if _pomo_mode[0] == "Focus" else "PAUSE BREAK")
        update_dashboard_pomodoro()
        dashboard_pomodoro_tick()

def dashboard_pomodoro_reset():
    _pomo_running[0] = False
    _pomo_started[0] = False
    if _pomo_after[0] is not None:
        root.after_cancel(_pomo_after[0])
        _pomo_after[0] = None
    _pomo_remaining[0] = (selected_focus_minutes() if _pomo_mode[0] == "Focus" else selected_break_minutes()) * 60
    _pomo_total_seconds[0] = _pomo_remaining[0]
    pomo_start_button.config(text="START" if _pomo_mode[0] == "Focus" else "START BREAK")
    update_dashboard_pomodoro()

pomo_controls = tk.Frame(pomodoro_card, bg=POMO_BG)
pomo_controls.pack(pady=9)
pomo_start_button = button(pomo_controls, "START", dashboard_pomodoro_start_pause,
                            bg=POMO_PINK, hover=POMO_PINK_LIGHT, fg="#0F172A", padx=28, pady=11, size=10)
pomo_start_button.pack(side="left", padx=5)
button(pomo_controls, "RESET", dashboard_pomodoro_reset,
       bg="#334155", hover="#475569", fg=WHITE, padx=22, pady=11, size=9).pack(side="left", padx=5)
pomo_options = tk.Frame(pomodoro_card, bg=POMO_BG)
pomo_options.pack(anchor="center", pady=(10, 2))
label(pomo_options, "Break:", 8, WHITE, True, bg=POMO_BG).pack(side="left")
break_picker = ttk.Combobox(
    pomo_options, textvariable=_pomo_break_minutes,
    values=["5", "10", "15"], state="readonly", width=4, font=(FONT, 8)
)
break_picker.pack(side="left", padx=(5, 14))
label(pomo_options, "Daily session goal:", 8, WHITE, True,
      bg=POMO_BG).pack(side="left")
goal_picker = ttk.Combobox(
    pomo_options, textvariable=_pomo_goal,
    values=["2", "3", "4", "6", "8"], state="readonly", width=4,
    font=(FONT, 8)
)
goal_picker.pack(side="left", padx=5)

pomo_goal_label = tk.Label(
    pomodoro_card, text="🎯 Daily goal: 0 / 4 sessions",
    bg=POMO_BG, fg=POMO_PINK_LIGHT, font=(FONT, 9, "bold")
)
pomo_goal_label.pack(pady=(7, 0))

def refresh_pomo_goal(*_args):
    today_count = cursor.execute(
        "SELECT COUNT(*) FROM pomodoro_sessions WHERE session_type='Focus' AND session_date=?",
        (date.today().isoformat(),)
    ).fetchone()[0]
    goal = int(_pomo_goal.get())
    pomo_goal_label.config(
        text=f"🎯 Daily goal: {min(today_count, goal)} / {goal} sessions"
        + ("  •  GOAL COMPLETE! 🏆" if today_count >= goal else "")
    )
    refresh_pomodoro_sessions()

goal_picker.bind("<<ComboboxSelected>>", lambda _e: (refresh_pomo_goal(), refresh_focus_quest()))
break_picker.bind("<<ComboboxSelected>>", lambda _e: pomo_message_label.config(
    text=f"☁ Your next break will be {selected_break_minutes()} minutes."
))

# Rotating encouragement and animated focus scene.
root.after(1800, animate_pomo_scene)
root.after(5000, rotate_pomo_quote)
refresh_pomo_goal()

# Keep task list visible by default; Pomodoro page is shown on sidebar click.
pomodoro_card.pack_forget()
refresh_pomodoro_sessions()

# Compact advanced statistics are visible on the dashboard too.
dashboard_stats_card = tk.Frame(
    stats_panel, bg="#1A1530", highlightthickness=1,
    highlightbackground="#65449A", padx=11, pady=8
)
# Keep the detailed study statistics in the top dashboard metrics row,
# where they remain visible without scrolling or being squeezed below the task table.
dashboard_stats_card.pack(side="left", fill="both", expand=True, padx=(7, 0))
label(dashboard_stats_card, "▥  STUDY STATS", 10, WHITE, True,
      bg="#1A1530").pack(anchor="w")
dashboard_stats_main = tk.Label(
    dashboard_stats_card, text="Completion: 0%",
    bg="#1A1530", fg=WHITE, font=(FONT, 9, "bold"))
dashboard_stats_main.pack(anchor="w", pady=(7, 2))
dashboard_stats_detail = tk.Label(
    dashboard_stats_card, text="Projects: 0  •  Focus: 0h",
    bg="#1A1530", fg=MUTED, font=(FONT, 7))
dashboard_stats_detail.pack(anchor="w")
dashboard_stats_bar = tk.Canvas(
    dashboard_stats_card, height=9, bg="#1A1530", highlightthickness=0
)
dashboard_stats_bar.pack(fill="x", pady=(8, 2))

def refresh_dashboard_stats(tasks=None):
    if tasks is None:
        tasks = all_tasks()
    total_count = len(tasks)
    completed_count = sum(t[5] == "Terminée" for t in tasks)
    rate = round(completed_count / total_count * 100) if total_count else 0
    projects_count = len(project_rows())
    focus_minutes = cursor.execute(
        "SELECT COALESCE(SUM(duration_minutes),0) FROM pomodoro_sessions WHERE session_type='Focus'"
    ).fetchone()[0]
    dashboard_stats_main.config(text=f"Completion: {rate}%")
    dashboard_stats_detail.config(
        text=f"Projects: {projects_count}  •  Focus: {focus_minutes // 60}h {focus_minutes % 60}m"
    )
    dashboard_stats_bar.delete("all")
    dashboard_stats_bar.update_idletasks()
    width = max(dashboard_stats_bar.winfo_width(), 100)
    dashboard_stats_bar.create_rectangle(0, 1, width, 8, fill="#352A55", outline="")
    if rate:
        dashboard_stats_bar.create_rectangle(
            0, 1, width * rate / 100, 8, fill="#B77BFF", outline=""
        )
    # Repaint after the layout settles so the bar is correct on first launch too.
    dashboard_stats_bar.after_idle(lambda: (
        dashboard_stats_bar.delete("all"),
        dashboard_stats_bar.create_rectangle(
            0, 1, max(dashboard_stats_bar.winfo_width(), 100), 8,
            fill="#352A55", outline=""
        ),
        dashboard_stats_bar.create_rectangle(
            0, 1, max(dashboard_stats_bar.winfo_width(), 100) * rate / 100, 8,
            fill="#B77BFF", outline=""
        ) if rate else None
    ))

notification_card = tk.Frame(bottom, bg="#1A1530", highlightthickness=1,
                             highlightbackground="#65449A", padx=10, pady=8)
notification_card.pack(side="left", fill="both", expand=True, padx=(6, 0))
label(notification_card, "♟  Notifications", 10, WHITE, True,
      bg="#1A1530").pack(anchor="w")
upcoming_text = tk.Label(
    notification_card, text="No deadlines in the next 14 days.",
    bg="#1A1530", fg=MUTED, font=(FONT, 8),
    justify="left", wraplength=190
)
upcoming_text.pack(anchor="w", fill="x", pady=(8, 5))
label(notification_card, "View All  →", 8, "#B77BFF", True,
      bg="#1A1530").pack(anchor="e")

# ---------------- STATS PAGE: CURVES ----------------
stats_card = tk.Frame(left_column, bg="#15102A", highlightthickness=1,
                      highlightbackground="#65449A", padx=14, pady=12)
label(stats_card, "▥  ADVANCED STATISTICS", 15, WHITE, True,
      bg="#15102A").pack(anchor="w", pady=(0, 8))
label(stats_card, "Tasks due – next 14 days", 9, MUTED, True,
      bg="#15102A").pack(anchor="w")
tasks_curve = tk.Canvas(stats_card, bg="#15102A", height=150, highlightthickness=0)
tasks_curve.pack(fill="both", expand=True, pady=(2, 10))
label(stats_card, "Focus minutes – last 14 days", 9, MUTED, True,
      bg="#15102A").pack(anchor="w")
focus_curve = tk.Canvas(stats_card, bg="#15102A", height=150, highlightthickness=0)
focus_curve.pack(fill="both", expand=True, pady=(2, 0))


def draw_curve(canvas, values, labels, color, progress=1.0):
    canvas.delete("all")
    w = max(canvas.winfo_width(), 420)
    h = max(canvas.winfo_height(), 120)
    left, right, top, bottom = 34, 14, 14, 24
    max_v = max(values + [1])
    n = len(values)
    step = (w - left - right) / max(n - 1, 1)
    base_y = h - bottom
    pts = []
    for i, v in enumerate(values):
        x = left + i * step
        y = base_y - (base_y - top) * v / max_v * progress
        pts.append((x, y))
    # grid + y labels
    for k in range(4):
        gy = base_y - (base_y - top) * k / 3
        canvas.create_line(left, gy, w - right, gy, fill="#352A55")
        canvas.create_text(left - 6, gy, text=str(round(max_v * k / 3)),
                           fill=MUTED, anchor="e", font=(FONT, 7))
    # soft filled area under the curve
    area = [left, base_y]
    for x, y in pts:
        area += [x, y]
    area += [pts[-1][0], base_y]
    canvas.create_polygon(*area, fill=color, outline="", stipple="gray25")
    # the curve itself
    flat = [c for p in pts for c in p]
    if n >= 3:
        canvas.create_line(*flat, fill=color, width=3, smooth=True)
    else:
        canvas.create_line(*flat, fill=color, width=3)
    for (x, y), v in zip(pts, values):
        canvas.create_oval(x - 3, y - 3, x + 3, y + 3, fill=WHITE, outline=color)
        if v and progress > 0.97:
            canvas.create_text(x, y - 11, text=str(v), fill=WHITE, font=(FONT, 7, "bold"))
    for i, lab in enumerate(labels):
        if i % 2 == 0:
            canvas.create_text(pts[i][0], h - 9, text=lab, fill=MUTED, font=(FONT, 7))


def draw_stats_curves(_event=None, progress=1.0):
    if not stats_card.winfo_ismapped():
        return
    today_d = date.today()
    # 1) open tasks due per day, today -> +13 days
    open_tasks = [t for t in all_tasks() if t[5] != "Terminée"]
    due_counts = [sum(days_left(t[3]) == i for t in open_tasks) for i in range(14)]
    due_labels = [(today_d + timedelta(days=i)).strftime("%d/%m") for i in range(14)]
    draw_curve(tasks_curve, due_counts, due_labels, "#B77BFF", progress)
    # 2) focus minutes per day, -13 days -> today
    days = [today_d - timedelta(days=13 - i) for i in range(14)]
    rows = cursor.execute(
        "SELECT session_date, SUM(duration_minutes) FROM pomodoro_sessions "
        "WHERE session_type='Focus' GROUP BY session_date").fetchall()
    per_day = {r[0]: r[1] for r in rows}
    focus_vals = [int(per_day.get(d.isoformat(), 0)) for d in days]
    draw_curve(focus_curve, focus_vals, [d.strftime("%d/%m") for d in days], "#12C878", progress)


def _curve_resized(_e=None):
    if "curves" not in _anim_ids:      # do not interrupt the grow animation
        root.after_idle(draw_stats_curves)


tasks_curve.bind("<Configure>", _curve_resized)
focus_curve.bind("<Configure>", _curve_resized)



# ---------------- FOCUS GARDEN: GROW WITH EVERY FOCUS SESSION ----------------
# The garden is linked to the existing Pomodoro history. No extra packages
# and no changes to existing task/session records are required.
garden_card = tk.Frame(
    left_column, bg="#210735", highlightthickness=1,
    highlightbackground="#71308F", padx=18, pady=16
)

garden_header = tk.Frame(garden_card, bg="#210735")
garden_header.pack(fill="x")
label(garden_header, "🌱  FOCUS GARDEN", 16, "#F8EFFF", True,
      bg="#210735").pack(side="left")
garden_level_label = tk.Label(
    garden_header, text="SEEDLING", bg="#3A1556", fg="#FFB8E9",
    font=(FONT, 8, "bold"), padx=10, pady=5
)
garden_level_label.pack(side="right")

label(
    garden_card,
    "Every completed focus session helps your little garden grow. "
    "Keep showing up and watch it bloom.",
    9, "#D9BDEB", bg="#210735"
).pack(anchor="w", pady=(7, 12))

garden_scene = tk.Canvas(
    garden_card, height=125, bg="#32104F", highlightthickness=0
)
garden_scene.pack(fill="x", pady=(0, 12))

garden_stats = tk.Frame(garden_card, bg="#210735")
garden_stats.pack(fill="x", pady=(0, 7))

def _garden_stat(parent, title, initial):
    panel = tk.Frame(parent, bg="#2B0848", padx=10, pady=9,
                     highlightthickness=1, highlightbackground="#71308F")
    panel.pack(side="left", fill="both", expand=True, padx=4)
    tk.Label(panel, text=title, bg="#2B0848", fg="#CBA9DE",
             font=(FONT, 7, "bold")).pack(anchor="w")
    value = tk.Label(panel, text=initial, bg="#2B0848", fg="#F8EFFF",
                     font=(FONT, 15, "bold"))
    value.pack(anchor="w", pady=(4, 0))
    return value

garden_sessions_value = _garden_stat(garden_stats, "FOCUS SESSIONS", "0")
garden_hours_value = _garden_stat(garden_stats, "FOCUS TIME", "0h")
garden_streak_value = _garden_stat(garden_stats, "DAY STREAK", "0")

garden_progress_title = tk.Label(
    garden_card, text="NEXT GROWTH MILESTONE",
    bg="#210735", fg="#EBD5FF", font=(FONT, 9, "bold")
)
garden_progress_title.pack(anchor="w")
garden_progress_text = tk.Label(
    garden_card, text="Complete your first focus session to plant a seed.",
    bg="#210735", fg="#D9BDEB", font=(FONT, 8)
)
garden_progress_text.pack(anchor="w", pady=(3, 4))
garden_progress = tk.Canvas(
    garden_card, height=12, bg="#210735", highlightthickness=0
)
garden_progress.pack(fill="x")

garden_quote = tk.Label(
    garden_card, text="“Little by little, a little becomes a lot.”",
    bg="#210735", fg="#D9A6FF", font=(FONT, 9, "italic")
)
garden_quote.pack(anchor="center", pady=(5, 0))

# ---------------- FOCUS QUEST: XP, LEVELS & DAILY MISSION ----------------
# Progress is calculated from the existing Pomodoro history, so no old data
# is changed and no extra database table or package is needed.
quest_panel = tk.Frame(
    garden_card, bg="#2B0848", highlightthickness=1,
    highlightbackground="#8B42D6", padx=12, pady=10
)
quest_panel.pack(fill="x", pady=(7, 0))
quest_top = tk.Frame(quest_panel, bg="#2B0848")
quest_top.pack(fill="x")
tk.Label(quest_top, text="✦  FOCUS QUEST", bg="#2B0848", fg="#F8EFFF",
         font=(FONT, 10, "bold")).pack(side="left")
quest_level_label = tk.Label(quest_top, text="LEVEL 1", bg="#4A216D",
                             fg="#FFE5A8", font=(FONT, 8, "bold"),
                             padx=8, pady=3)
quest_level_label.pack(side="right")
quest_xp_label = tk.Label(quest_panel, text="0 XP  •  Your journey starts here",
                          bg="#2B0848", fg="#D9BDEB", font=(FONT, 8))
quest_xp_label.pack(anchor="w", pady=(5, 5))
quest_xp_bar = tk.Canvas(quest_panel, height=9, bg="#2B0848",
                         highlightthickness=0)
quest_xp_bar.pack(fill="x", pady=(0, 8))
quest_mission_label = tk.Label(
    quest_panel, text="🎯 DAILY QUEST  •  Complete 4 focus sessions today",
    bg="#2B0848", fg="#F8EFFF", font=(FONT, 8, "bold"), anchor="w"
)
quest_mission_label.pack(fill="x")
quest_mission_bar = tk.Canvas(quest_panel, height=8, bg="#2B0848",
                              highlightthickness=0)
quest_mission_bar.pack(fill="x", pady=(5, 7))
quest_badge_label = tk.Label(
    quest_panel, text="🏅 FIRST LIGHT  •  Complete your first focus session",
    bg="#2B0848", fg="#FFDAA6", font=(FONT, 8), anchor="w"
)
quest_badge_label.pack(fill="x")


def refresh_focus_quest():
    row = cursor.execute(
        "SELECT COUNT(*), COALESCE(SUM(duration_minutes),0) "
        "FROM pomodoro_sessions WHERE session_type='Focus'"
    ).fetchone()
    sessions, minutes = int(row[0]), int(row[1])
    xp = sessions * 25 + minutes * 2
    level = xp // 250 + 1
    level_start = (level - 1) * 250
    level_progress = (xp - level_start) / 250
    quest_level_label.config(text=f"LEVEL {level}")
    quest_xp_label.config(text=f"{xp:,} XP  •  {250 - (xp - level_start)} XP to Level {level + 1}")
    quest_xp_bar.delete("all")
    quest_xp_bar.update_idletasks()
    qw = max(quest_xp_bar.winfo_width(), 100)
    quest_xp_bar.create_rectangle(0, 1, qw, 8, fill="#43245D", outline="")
    quest_xp_bar.create_rectangle(0, 1, qw * level_progress, 8,
                                  fill="#C28BFF", outline="")

    today_count = cursor.execute(
        "SELECT COUNT(*) FROM pomodoro_sessions "
        "WHERE session_type='Focus' AND session_date=?",
        (date.today().isoformat(),)
    ).fetchone()[0]
    try:
        daily_goal = max(1, int(_pomo_goal.get()))
    except (ValueError, NameError):
        daily_goal = 4
    quest_mission_label.config(
        text=(f"🏆 DAILY QUEST COMPLETE!  {today_count}/{daily_goal} sessions — amazing work!"
              if today_count >= daily_goal else
              f"🎯 DAILY QUEST  •  {today_count}/{daily_goal} focus sessions today")
    )
    quest_mission_bar.delete("all")
    quest_mission_bar.update_idletasks()
    mw = max(quest_mission_bar.winfo_width(), 100)
    quest_mission_bar.create_rectangle(0, 1, mw, 7, fill="#43245D", outline="")
    quest_mission_bar.create_rectangle(
        0, 1, mw * min(1, today_count / daily_goal), 7,
        fill="#FFB36C" if today_count >= daily_goal else "#B77BFF", outline=""
    )

    badges = [
        (1, "🌱 FIRST LIGHT"), (5, "✨ MOMENTUM MAKER"),
        (10, "🌸 BLOOM MASTER"), (25, "🌌 FOCUS LEGEND"),
        (50, "👑 UNSTOPPABLE")
    ]
    unlocked = [name for needed, name in badges if sessions >= needed]
    next_badge = next(((needed, name) for needed, name in badges if sessions < needed), None)
    if next_badge:
        needed, name = next_badge
        quest_badge_label.config(
            text=f"🏅 NEXT BADGE: {name}  •  {needed - sessions} session(s) left",
            fg="#FFDAA6"
        )
    else:
        quest_badge_label.config(text="👑 ALL BADGES UNLOCKED — YOU ARE A FOCUS LEGEND!",
                                 fg="#FFE5A8")


def _garden_streak():
    rows = cursor.execute(
        "SELECT DISTINCT session_date FROM pomodoro_sessions "
        "WHERE session_type='Focus' ORDER BY session_date DESC"
    ).fetchall()
    active_days = {r[0] for r in rows}
    today = date.today()
    check_day = today if today.isoformat() in active_days else today - timedelta(days=1)
    streak = 0
    while check_day.isoformat() in active_days:
        streak += 1
        check_day -= timedelta(days=1)
    return streak

def _draw_garden(stage, sessions):
    garden_scene.delete("all")
    w = max(garden_scene.winfo_width(), 440)
    h = 265

    # A calm dusk sky, distant hills, stars and a little moon.
    garden_scene.create_rectangle(0, 0, w, h, fill="#32104F", outline="")
    for x, y, r in [(35, 34, 2), (92, 61, 1), (w-60, 35, 2),
                    (w-112, 70, 1), (w//2-105, 29, 1), (w//2+120, 49, 2)]:
        garden_scene.create_oval(x-r, y-r, x+r, y+r,
                                 fill="#F0D9FF", outline="")
    garden_scene.create_oval(w-82, 24, w-42, 64,
                             fill="#FFE0F2", outline="")
    garden_scene.create_oval(w-70, 17, w-35, 52,
                             fill="#32104F", outline="")

    # Soft rolling hills and soil.
    garden_scene.create_oval(-w*.2, 155, w*.65, 310,
                             fill="#4B2864", outline="")
    garden_scene.create_oval(w*.35, 145, w*1.2, 310,
                             fill="#63317E", outline="")
    garden_scene.create_rectangle(0, 220, w, h, fill="#392044", outline="")
    garden_scene.create_oval(w*.22, 205, w*.78, 287,
                             fill="#4A285E", outline="#9C62B8", width=2)

    cx = w / 2
    # Plant stages: seed -> sprout -> leafy plant -> flowering plant -> garden.
    if stage == 0:
        garden_scene.create_oval(cx-9, 237, cx+9, 249,
                                 fill="#D8B7FF", outline="#F1E7FF", width=2)
        garden_scene.create_text(cx, 177, text="Your garden is waiting...",
                                 fill="#F8EFFF", font=(FONT, 11, "bold"))
        garden_scene.create_text(cx, 195, text="Finish a focus session to plant your first seed",
                                 fill="#D9BDEB", font=(FONT, 8))
    else:
        stem_top = {1: 183, 2: 147, 3: 126, 4: 118}.get(stage, 118)
        garden_scene.create_line(cx, 238, cx, stem_top,
                                 fill="#D9A6FF", width=6, capstyle="round")
        if stage >= 2:
            garden_scene.create_oval(cx-42, 169, cx-2, 195,
                                     fill="#B77BFF", outline="#E8C4FF", width=2)
            garden_scene.create_oval(cx+2, 151, cx+43, 179,
                                     fill="#B77BFF", outline="#E8C4FF", width=2)
        if stage >= 3:
            garden_scene.create_oval(cx-57, 132, cx-10, 161,
                                     fill="#9D5BD0", outline="#E8C4FF", width=2)
            garden_scene.create_oval(cx+10, 126, cx+57, 155,
                                     fill="#9D5BD0", outline="#E8C4FF", width=2)
            garden_scene.create_oval(cx-9, 105, cx+9, 123,
                                     fill="#D8B7FF", outline="#F1E7FF", width=2)
            for angle in range(0, 360, 45):
                rad = math.radians(angle)
                px = cx + math.cos(rad) * 15
                py = 105 + math.sin(rad) * 15
                garden_scene.create_oval(px-7, py-7, px+7, py+7,
                                         fill="#C28BFF", outline="#F1E7FF")
        if stage >= 4:
            for bx, by in [(cx-112, 201), (cx+112, 198), (cx-78, 177), (cx+82, 173)]:
                garden_scene.create_line(bx, 238, bx, by,
                                         fill="#D9A6FF", width=4)
                garden_scene.create_oval(bx-15, by-14, bx+3, by+1,
                                         fill="#B77BFF", outline="#E8C4FF")
                garden_scene.create_oval(bx-2, by-18, bx+16, by-3,
                                         fill="#B77BFF", outline="#E8C4FF")
                garden_scene.create_oval(bx-4, by-28, bx+5, by-19,
                                         fill="#FF9BE5", outline="#FFE0F2")
        stage_names = {
            1: "A tiny sprout is growing!",
            2: "Your plant is getting stronger!",
            3: "Look! Your plant is blooming!",
            4: "You grew a whole little garden!"
        }
        garden_scene.create_text(cx, 82 if stage >= 3 else 112,
                                 text=stage_names.get(stage, "Your garden is thriving!"),
                                 fill="#F8EFFF", font=(FONT, 11, "bold"))
        garden_scene.create_text(cx, 99 if stage >= 3 else 130,
                                 text=f"{sessions} focus sessions • keep it up!",
                                 fill="#D9BDEB", font=(FONT, 8))
    # Small fireflies make the scene feel alive without extra dependencies.
    for fx, fy in [(w*.16, 155), (w*.83, 126), (w*.12, 205), (w*.9, 184)]:
        garden_scene.create_oval(fx-3, fy-3, fx+3, fy+3,
                                 fill="#D8B7FF", outline="")

def refresh_focus_garden():
    row = cursor.execute(
        "SELECT COUNT(*), COALESCE(SUM(duration_minutes),0) "
        "FROM pomodoro_sessions WHERE session_type='Focus'"
    ).fetchone()
    sessions, minutes = int(row[0]), int(row[1])
    streak = _garden_streak()
    stage = 0 if sessions == 0 else (1 if sessions < 2 else
             2 if sessions < 4 else 3 if sessions < 8 else 4)
    level = ["SEED", "SPROUT", "LEAFY", "BLOOMING", "GARDEN"][stage]
    garden_level_label.config(text=level)
    garden_sessions_value.config(text=str(sessions))
    garden_hours_value.config(text=f"{minutes // 60}h {minutes % 60:02d}m")
    garden_streak_value.config(text=str(streak))
    milestones = [1, 2, 4, 8, 12]
    next_goal = next((m for m in milestones if sessions < m), None)
    if next_goal is None:
        garden_progress_text.config(text="🌟 Your garden is fully grown! Keep nurturing it.")
        progress = 1.0
    else:
        previous = max((m for m in milestones if m <= sessions), default=0)
        garden_progress_text.config(
            text=f"{sessions}/{next_goal} sessions — {next_goal - sessions} more to your next milestone"
        )
        progress = (sessions - previous) / max(1, next_goal - previous)
    garden_progress.delete("all")
    garden_progress.update_idletasks()
    gw = max(garden_progress.winfo_width(), 100)
    garden_progress.create_rectangle(0, 2, gw, 10, fill="#3A1556", outline="")
    garden_progress.create_rectangle(0, 2, gw * progress, 10,
                                     fill="#C28BFF", outline="")
    _draw_garden(stage, sessions)
    refresh_focus_quest()

garden_scene.bind("<Configure>", lambda _e: refresh_focus_garden())
garden_card.after(150, refresh_focus_garden)

# ---------------- SMART STUDY FEATURES ----------------
# These pages reuse the existing tasks and Pomodoro history. No old records
# are rewritten, and no third-party package is required.
FEATURE_BG = "#15102A"
FEATURE_PANEL = "#1F1738"
FEATURE_ACCENT = "#C28BFF"


def feature_heading(parent, title, subtitle):
    label(parent, title, 16, WHITE, True, bg=FEATURE_BG).pack(anchor="w")
    label(parent, subtitle, 9, MUTED, bg=FEATURE_BG).pack(anchor="w", pady=(4, 12))


def make_feature_page():
    frame = tk.Frame(left_column, bg=FEATURE_BG, highlightthickness=1,
                     highlightbackground="#65449A", padx=18, pady=16)
    return frame


# 1) Smart Study Assistant
assistant_card = make_feature_page()
feature_heading(assistant_card, "✦  SMART STUDY ASSISTANT",
                "A clear suggestion for what deserves your attention first.")
assistant_summary = tk.Label(assistant_card, text="Let's organize your next study session.",
                             bg=FEATURE_BG, fg="#EBDFFF", font=(FONT, 10, "bold"),
                             wraplength=680, justify="left")
assistant_summary.pack(anchor="w", pady=(0, 10))
assistant_list = tk.Frame(assistant_card, bg=FEATURE_BG)
assistant_list.pack(fill="both", expand=True)
assistant_tip = tk.Label(assistant_card, text="Tip: break a large task into small focus sessions.",
                         bg=FEATURE_PANEL, fg="#D9BDEB", font=(FONT, 9),
                         padx=12, pady=10, wraplength=700, justify="left")
assistant_tip.pack(fill="x", pady=(12, 0))


def refresh_study_assistant():
    for child in assistant_list.winfo_children():
        child.destroy()
    pending = [t for t in all_tasks() if t[5] != "Terminée"]
    if not pending:
        assistant_summary.config(text="All clear! No pending tasks. Add a task whenever you are ready.")
        label(assistant_list, "🌟 You have no pending tasks right now.", 11, GREEN,
              True, bg=FEATURE_BG).pack(anchor="w", pady=15)
        return
    def score(task):
        left = days_left(task[3])
        # Overdue tasks first, then closest deadline, then higher difficulty.
        urgency = -1000 if left < 0 else left * 10
        return (urgency - int(task[4]) * 2, left, -int(task[4]))
    ordered = sorted(pending, key=score)
    top = ordered[:3]
    first = top[0]
    left = days_left(first[3])
    if left < 0:
        advice = f'Your first priority is "{first[1]}" — it is {abs(left)} day(s) overdue.'
    elif left == 0:
        advice = f'Your first priority is "{first[1]}" — its deadline is today.'
    elif left == 1:
        advice = f'Your first priority is "{first[1]}" — its deadline is tomorrow.'
    else:
        advice = f'Start with "{first[1]}" — it is the closest important deadline.'
    assistant_summary.config(text=advice)
    for index, task in enumerate(top, 1):
        due = days_left(task[3])
        estimate = 25 + int(task[4]) * 10
        due_text = "Overdue" if due < 0 else ("Today" if due == 0 else f"In {due} days")
        tile = tk.Frame(assistant_list, bg=FEATURE_PANEL, padx=12, pady=10,
                        highlightthickness=1, highlightbackground="#49316E")
        tile.pack(fill="x", pady=4)
        row = tk.Frame(tile, bg=FEATURE_PANEL)
        row.pack(fill="x")
        label(row, f"{index:02d}  {task[1]}", 10, WHITE, True,
              bg=FEATURE_PANEL).pack(side="left", fill="x", expand=True)
        label(row, due_text, 8, "#FFB36C" if due <= 3 else FEATURE_ACCENT,
              True, bg=FEATURE_PANEL).pack(side="right")
        label(tile, f"{task[2]}  •  Difficulty {task[4]}/5  •  Suggested focus: {estimate} min",
              8, MUTED, bg=FEATURE_PANEL).pack(anchor="w", pady=(5, 0))
    assistant_tip.config(text=f"You have {len(pending)} pending task(s). Try one {selected_focus_minutes()}-minute focus block, then take a short break.")

button(assistant_card, "↻  Refresh recommendation", refresh_study_assistant,
       bg=VIOLET).pack(anchor="e", pady=(10, 0))


# 2) Weekly Planner
planner_card = make_feature_page()
feature_heading(planner_card, "▦  WEEKLY STUDY PLANNER",
                "Your pending tasks are placed across the next seven days, with deadlines respected.")
planner_top = tk.Frame(planner_card, bg=FEATURE_BG)
planner_top.pack(fill="x", pady=(0, 8))
planner_summary = label(planner_top, "Your next 7 days", 9, MUTED, bg=FEATURE_BG)
planner_summary.pack(side="left")
planner_grid = tk.Frame(planner_card, bg=FEATURE_BG)
planner_grid.pack(fill="both", expand=True)


def refresh_weekly_planner():
    for child in planner_grid.winfo_children():
        child.destroy()
    today_d = date.today()
    buckets = [[] for _ in range(7)]
    pending = [t for t in all_tasks() if t[5] != "Terminée"]
    pending.sort(key=lambda t: (days_left(t[3]), -int(t[4])))
    for task in pending:
        due = days_left(task[3])
        latest_slot = min(6, max(0, due))
        # Place each task on the least-loaded day up to its deadline.
        candidates = range(latest_slot + 1)
        chosen = min(candidates, key=lambda i: (len(buckets[i]), i))
        buckets[chosen].append(task)
    for i in range(7):
        day = today_d + timedelta(days=i)
        column = tk.Frame(planner_grid, bg=FEATURE_PANEL, padx=7, pady=8,
                          highlightthickness=1,
                          highlightbackground="#7652A8" if i == 0 else "#49316E")
        column.grid(row=0, column=i, sticky="nsew", padx=3, pady=3)
        planner_grid.grid_columnconfigure(i, weight=1, uniform="week")
        label(column, "TODAY" if i == 0 else day.strftime("%a").upper(),
              8, FEATURE_ACCENT if i == 0 else MUTED, True,
              bg=FEATURE_PANEL).pack(anchor="w")
        label(column, day.strftime("%d %b"), 9, WHITE, True,
              bg=FEATURE_PANEL).pack(anchor="w", pady=(2, 8))
        if not buckets[i]:
            label(column, "Free\nspace ✨", 8, MUTED, bg=FEATURE_PANEL,
                  justify="left").pack(anchor="w", pady=6)
        for task in buckets[i]:
            due = days_left(task[3])
            tag = "Due" if due == i else ("Late" if due < 0 else "Plan")
            tk.Label(column, text=f"• {task[1][:24]}\n{tag}  ·  {25 + int(task[4])*10}m",
                     bg="#30234F", fg=WHITE, font=(FONT, 7),
                     justify="left", wraplength=105, padx=5, pady=5).pack(fill="x", pady=3)
    planner_summary.config(text=f"{len(pending)} pending task(s) distributed across 7 days")

button(planner_card, "↻  Rebuild this week", refresh_weekly_planner,
       bg=VIOLET).pack(anchor="e", pady=(10, 0))


# 3) Virtual Study Pet (XP is derived from existing records, so it persists automatically).
pet_card = make_feature_page()
feature_heading(pet_card, "♡  YOUR VIRTUAL STUDY PET",
                "Every focus session and completed task helps your companion grow.")
pet_scene = tk.Canvas(pet_card, height=260, bg="#211536", highlightthickness=0)
pet_scene.pack(fill="x", pady=(0, 12))
pet_stats = tk.Frame(pet_card, bg=FEATURE_BG)
pet_stats.pack(fill="x")
pet_level_value = _garden_stat(pet_stats, "PET LEVEL", "1")
pet_xp_value = _garden_stat(pet_stats, "TOTAL XP", "0")
pet_task_value = _garden_stat(pet_stats, "TASKS DONE", "0")
pet_progress_text = label(pet_card, "Your pet is waiting for its first study session!", 9,
                          "#D9BDEB", bg=FEATURE_BG)
pet_progress_text.pack(anchor="w", pady=(10, 4))
pet_progress_bar = tk.Canvas(pet_card, height=12, bg=FEATURE_BG, highlightthickness=0)
pet_progress_bar.pack(fill="x")


def refresh_study_pet():
    sessions, minutes = cursor.execute(
        "SELECT COUNT(*), COALESCE(SUM(duration_minutes),0) FROM pomodoro_sessions WHERE session_type='Focus'"
    ).fetchone()
    completed_tasks = sum(t[5] == "Terminée" for t in all_tasks())
    xp = int(sessions) * 25 + int(minutes) * 2 + completed_tasks * 40
    level = xp // 250 + 1
    progress = (xp % 250) / 250
    pet_level_value.config(text=str(level))
    pet_xp_value.config(text=f"{xp:,}")
    pet_task_value.config(text=str(completed_tasks))
    stages = ["BABY", "CURIOUS", "STUDENT", "GENIUS", "MASTER"]
    stage = min(4, (level - 1) // 2)
    pet_scene.delete("all")
    w = max(pet_scene.winfo_width(), 500)
    pet_scene.create_oval(w/2-92, 36, w/2+92, 220, fill="#30234F", outline="#8B42D6", width=2)
    body_color = ["#C9B6F4", "#BCA7F0", "#A88BE5", "#9672D8", "#805AC8"][stage]
    cx = w / 2
    # Cute little companion, drawn with Tkinter shapes.
    pet_scene.create_oval(cx-58, 90, cx+58, 190, fill=body_color, outline="#E8D8FF", width=3)
    pet_scene.create_polygon(cx-43, 112, cx-49, 58, cx-8, 94,
                             fill=body_color, outline="#E8D8FF", width=2)
    pet_scene.create_polygon(cx+43, 112, cx+49, 58, cx+8, 94,
                             fill=body_color, outline="#E8D8FF", width=2)
    pet_scene.create_oval(cx-29, 128, cx-15, 146, fill="#241A3D", outline="")
    pet_scene.create_oval(cx+15, 128, cx+29, 146, fill="#241A3D", outline="")
    pet_scene.create_arc(cx-15, 143, cx+15, 166, start=205, extent=130,
                         style="arc", outline="#51366F", width=3)
    pet_scene.create_oval(cx-43, 151, cx-27, 161, fill="#FFB7D2", outline="")
    pet_scene.create_oval(cx+27, 151, cx+43, 161, fill="#FFB7D2", outline="")
    pet_scene.create_text(cx, 238, text=f"{stages[stage]}  •  LEVEL {level}",
                          fill="#F8EFFF", font=(FONT, 11, "bold"))
    pet_progress_text.config(text=f"{xp % 250}/250 XP to level {level + 1}  •  +25 XP per focus session, +40 XP per completed task")
    pet_progress_bar.delete("all")
    pw = max(pet_progress_bar.winfo_width(), 100)
    pet_progress_bar.create_rectangle(0, 2, pw, 10, fill="#39264F", outline="")
    pet_progress_bar.create_rectangle(0, 2, pw * progress, 10, fill=FEATURE_ACCENT, outline="")


# 4) Study Performance Report
report_card = make_feature_page()
feature_heading(report_card, "▤  STUDY PERFORMANCE REPORT",
                "A quick view of consistency, completed work and focus time.")
report_metrics = tk.Frame(report_card, bg=FEATURE_BG)
report_metrics.pack(fill="x", pady=(0, 12))
report_values = {}
for title in ("COMPLETION RATE", "TASKS COMPLETED", "FOCUS TIME", "FOCUS SESSIONS"):
    tile = tk.Frame(report_metrics, bg=FEATURE_PANEL, padx=10, pady=10,
                    highlightthickness=1, highlightbackground="#49316E")
    tile.pack(side="left", fill="both", expand=True, padx=4)
    label(tile, title, 7, MUTED, True, bg=FEATURE_PANEL).pack(anchor="w")
    value = label(tile, "0", 15, WHITE, True, bg=FEATURE_PANEL)
    value.pack(anchor="w", pady=(5, 0))
    report_values[title] = value
label(report_card, "FOCUS MINUTES — LAST 7 DAYS", 9, WHITE, True,
      bg=FEATURE_BG).pack(anchor="w")
report_chart = tk.Canvas(report_card, height=220, bg=FEATURE_PANEL, highlightthickness=0)
report_chart.pack(fill="both", expand=True, pady=(8, 10))
report_insight = label(report_card, "Your weekly insight will appear here.", 9,
                       "#D9BDEB", bg=FEATURE_BG)
report_insight.pack(anchor="w")


def refresh_study_report():
    tasks = all_tasks()
    total = len(tasks)
    completed = sum(t[5] == "Terminée" for t in tasks)
    sessions, minutes = cursor.execute(
        "SELECT COUNT(*), COALESCE(SUM(duration_minutes),0) FROM pomodoro_sessions WHERE session_type='Focus'"
    ).fetchone()
    rate = round(completed * 100 / total) if total else 0
    report_values["COMPLETION RATE"].config(text=f"{rate}%")
    report_values["TASKS COMPLETED"].config(text=f"{completed}/{total}")
    report_values["FOCUS TIME"].config(text=f"{int(minutes)//60}h {int(minutes)%60:02d}m")
    report_values["FOCUS SESSIONS"].config(text=str(sessions))
    today_d = date.today()
    days = [today_d - timedelta(days=6-i) for i in range(7)]
    rows = cursor.execute(
        "SELECT session_date, SUM(duration_minutes) FROM pomodoro_sessions "
        "WHERE session_type='Focus' GROUP BY session_date"
    ).fetchall()
    per_day = {r[0]: int(r[1] or 0) for r in rows}
    values = [per_day.get(d.isoformat(), 0) for d in days]
    report_chart.delete("all")
    report_chart.update_idletasks()
    cw = max(report_chart.winfo_width(), 460)
    ch = max(report_chart.winfo_height(), 180)
    left, right, top, bottom = 34, 16, 18, 34
    max_value = max(values + [25])
    for k in range(4):
        y = ch-bottom-(ch-top-bottom)*k/3
        report_chart.create_line(left, y, cw-right, y, fill="#493A61")
        report_chart.create_text(left-7, y, text=str(round(max_value*k/3)),
                                 fill=MUTED, anchor="e", font=(FONT, 7))
    step = (cw-left-right)/6
    points=[]
    for i, value in enumerate(values):
        x=left+i*step
        y=ch-bottom-(ch-top-bottom)*value/max_value
        points.append((x,y))
        report_chart.create_rectangle(x-13, y, x+13, ch-bottom,
                                      fill="#8B42D6", outline="")
        report_chart.create_text(x, ch-bottom+15, text=days[i].strftime("%a"),
                                 fill=MUTED, font=(FONT, 8))
        if value:
            report_chart.create_text(x, y-10, text=str(value), fill=WHITE,
                                     font=(FONT, 7, "bold"))
    best_index = max(range(7), key=lambda i: values[i])
    if sum(values):
        insight = f"Most focused day this week: {days[best_index].strftime('%A')} ({values[best_index]} minutes). Keep your rhythm going!"
    else:
        insight = "No focus sessions recorded in the last 7 days. Start with one short session today."
    report_insight.config(text=insight)


def open_settings_window():
    win = tk.Toplevel(root)
    win.title("Deadline Hub | Settings")
    win.geometry("430x350")
    win.resizable(False, False)
    win.configure(bg=BG)
    win.transient(root)
    label(win, "⚙  SETTINGS", 17, WHITE, True, bg=BG).pack(anchor="w", padx=22, pady=(20, 5))
    label(win, "Make your study space comfortable.", 9, MUTED, bg=BG).pack(anchor="w", padx=22, pady=(0, 15))
    sound_var = tk.BooleanVar(value=SOUND_ENABLED)
    music_var = tk.BooleanVar(value=MUSIC_ENABLED)
    tk.Checkbutton(win, text="Enable interface sounds", variable=sound_var,
                   bg=BG, fg=WHITE, selectcolor=FEATURE_PANEL,
                   activebackground=BG, activeforeground=WHITE,
                   font=(FONT, 10)).pack(anchor="w", padx=24, pady=7)
    tk.Checkbutton(win, text="Enable calm background music", variable=music_var,
                   bg=BG, fg=WHITE, selectcolor=FEATURE_PANEL,
                   activebackground=BG, activeforeground=WHITE,
                   font=(FONT, 10)).pack(anchor="w", padx=24, pady=7)
    label(win, "Music volume", 9, MUTED, bg=BG).pack(anchor="w", padx=24, pady=(10, 0))
    volume_var = tk.IntVar(value=MUSIC_VOLUME)
    tk.Scale(win, from_=0, to=40, orient="horizontal", variable=volume_var,
             bg=BG, fg=WHITE, troughcolor="#65449A", highlightthickness=0,
             length=350).pack(padx=24, anchor="w")
    def save_settings():
        global SOUND_ENABLED, MUSIC_VOLUME
        SOUND_ENABLED = sound_var.get()
        MUSIC_VOLUME = int(volume_var.get())
        sound_button.config(text="🔊" if SOUND_ENABLED else "🔇")
        sound_status.config(text="SOUND ON" if SOUND_ENABLED else "SOUND OFF")
        music_volume.set(MUSIC_VOLUME)
        if music_var.get():
            start_background_music()
        else:
            stop_background_music()
        win.destroy()
    button(win, "SAVE SETTINGS", save_settings, bg=VIOLET).pack(fill="x", padx=24, pady=15)


# Sidebar navigation swaps the main content instead of opening another window.
def show_dashboard_page(page_name):
    task_card.pack_forget()
    pomodoro_card.pack_forget()
    stats_card.pack_forget()
    garden_card.pack_forget()
    assistant_card.pack_forget()
    planner_card.pack_forget()
    pet_card.pack_forget()
    report_card.pack_forget()
    if page_name == "pomodoro":
        pomodoro_card.pack(fill="both", expand=True, pady=(22, 0))
        shown = None
    elif page_name == "stats":
        shown = stats_card
    elif page_name == "assistant":
        refresh_study_assistant()
        shown = assistant_card
    elif page_name == "planner":
        refresh_weekly_planner()
        shown = planner_card
    elif page_name == "pet":
        refresh_study_pet()
        shown = pet_card
    elif page_name == "report":
        refresh_study_report()
        shown = report_card
    else:
        shown = task_card
    if shown is not None:
        shown.pack(fill="both", expand=True, pady=(22, 0))
        # smooth slide-up entrance
        animate("page", 260, lambda p: shown.pack_configure(pady=(int(22 * (1 - p)), 0)))
    refresh_dashboard()
    if page_name == "stats":
        root.update_idletasks()
        animate("curves", 950, lambda p: draw_stats_curves(progress=p))


# Hidden compatibility canvas: the existing analytics helper remains available.
bars_canvas = tk.Canvas(content, width=360, height=160,
                        bg="#1A1530", highlightthickness=0)

# Search and keyboard actions.
search_var.trace_add("write", lambda *_: display_tasks())
filter_box.bind("<<ComboboxSelected>>", lambda _e: display_tasks())
task_table.bind("<Double-1>", lambda _e: edit_task())
root.bind("<Control-n>", lambda _e: add_task())
root.bind("<Control-f>", lambda _e: search_entry.focus_set())
root.bind("<Delete>", lambda _e: delete_task())


# ---------------- TASK FORM ----------------
def open_task_window(existing=None):
    win = tk.Toplevel(root)
    win.title("Edit task" if existing else "Create task")
    win.geometry("460x540")
    win.resizable(False, False)
    win.configure(bg=SIDEBAR)
    win.transient(root)
    win.grab_set()

    body = tk.Frame(win, bg=SIDEBAR, padx=28, pady=23)
    body.pack(fill="both", expand=True)
    label(body, "EDIT TASK" if existing else "NEW TASK", 16, CYAN, True, bg=SIDEBAR).pack(anchor="w")
    label(body, "Add the details and keep your schedule under control.", 8, MUTED, bg=SIDEBAR).pack(anchor="w", pady=(5, 14))

    def field(caption, default=""):
        label(body, caption, 8, WHITE, True, bg=SIDEBAR).pack(anchor="w", pady=(10, 5))
        ent = tk.Entry(body, bg=PANEL_DARK, fg=WHITE, insertbackground=WHITE,
                       relief="flat", font=(FONT, 10))
        ent.pack(fill="x", ipady=9)
        if default:
            ent.insert(0, default)
        return ent

    title_entry = field("TASK TITLE", existing[1] if existing else "")
    label(body, "CATEGORY", 8, WHITE, True, bg=SIDEBAR).pack(anchor="w", pady=(12, 5))
    category = ttk.Combobox(body, values=["Devoir", "Projet", "Examen", "Révision", "Autre"],
                            state="readonly", font=(FONT, 9))
    category.pack(fill="x", ipady=5)
    category.set(existing[2] if existing else "Devoir")
    due_entry = field("DUE DATE (YYYY-MM-DD)",
                      existing[3] if existing else date.today().strftime("%Y-%m-%d"))
    label(body, "DIFFICULTY", 8, WHITE, True, bg=SIDEBAR).pack(anchor="w", pady=(12, 5))
    difficulty = ttk.Combobox(body, values=["1", "2", "3", "4", "5"],
                              state="readonly", font=(FONT, 9))
    difficulty.pack(fill="x", ipady=5)
    difficulty.set(str(existing[4]) if existing else "3")

    def save():
        title = title_entry.get().strip()
        due = due_entry.get().strip()
        if not title:
            play_sound("error")
            messagebox.showwarning("Missing title", "Give this task a name, bestie 😅", parent=win)
            return
        try:
            datetime.strptime(due, "%Y-%m-%d")
        except ValueError:
            play_sound("error")
            messagebox.showerror("Invalid date", "Date format: YYYY-MM-DD. Easy peasy ✨", parent=win)
            return
        if existing:
            cursor.execute("""UPDATE tasks SET title=?, category=?, due_date=?, difficulty=? WHERE id=?""",
                           (title, category.get(), due, int(difficulty.get()), existing[0]))
            sound = "click"
        else:
            cursor.execute("""INSERT INTO tasks (title, category, due_date, difficulty) VALUES (?, ?, ?, ?)""",
                           (title, category.get(), due, int(difficulty.get())))
            sound = "add"
        conn.commit()
        win.destroy()
        play_sound(sound)
        refresh_dashboard()

    button(body, "SAVE TASK   ✓", save, bg=VIOLET, hover=CYAN,
           padx=16, pady=12).pack(fill="x", pady=(22, 0))
    title_entry.focus_set()


# ---------------- TASK OPERATIONS ----------------
def selected_task():
    selection = task_table.selection()
    if not selection:
        messagebox.showinfo("Select a task", "Pick a task first 👀", parent=root)
        return None
    return task_table.item(selection[0], "values")


def add_task():
    open_task_window()


def edit_task():
    row = selected_task()
    if not row:
        return
    cursor.execute("SELECT * FROM tasks WHERE id=?", (int(row[0]),))
    record = cursor.fetchone()
    if record:
        open_task_window(record)


def complete_task():
    row = selected_task()
    if not row:
        return
    task_id = int(row[0])
    cursor.execute("SELECT status FROM tasks WHERE id=?", (task_id,))
    current = cursor.fetchone()
    if not current:
        return
    new_status = "En cours" if current[0] == "Terminée" else "Terminée"
    cursor.execute("UPDATE tasks SET status=? WHERE id=?", (new_status, task_id))
    conn.commit()
    if new_status == "Terminée":
        play_funny_task_sound()
        celebrate_task()
    else:
        play_sound("click")
    refresh_dashboard()


def delete_task():
    row = selected_task()
    if not row:
        return
    if messagebox.askyesno("Delete task", f'Delete "{row[1]}" permanently?', parent=root):
        cursor.execute("DELETE FROM tasks WHERE id=?", (int(row[0]),))
        conn.commit()
        play_sound("delete")
        refresh_dashboard()


# ---------------- DRAW ANALYTICS ----------------
def draw_donut(tasks, progress=1.0):
    donut_canvas.delete("all")
    completed = sum(t[5] == "Terminée" for t in tasks)
    overdue = sum(t[5] != "Terminée" and days_left(t[3]) < 0 for t in tasks)
    active = max(0, len(tasks) - completed - overdue)
    values = [(completed, GREEN), (active, CYAN), (overdue, PINK)]
    total = sum(v for v, _ in values)
    cx, cy, radius, thickness = 55, 45, 34, 10

    if total == 0:
        donut_canvas.create_oval(cx-radius, cy-radius, cx+radius, cy+radius,
                                 outline="#65449A", width=thickness)
        center_text = "0%"
    else:
        start = -90
        for value, color in values:
            if value:
                extent = 360 * value / total * progress
                donut_canvas.create_arc(cx-radius, cy-radius, cx+radius, cy+radius,
                                        start=start, extent=extent, style="arc",
                                        outline=color, width=thickness)
                start += extent
        center_text = f"{round(completed / total * 100 * progress)}%" if total else "0%"
    donut_canvas.create_text(cx, cy-7, text=center_text, fill=WHITE,
                             font=(FONT, 12, "bold"))
    donut_canvas.create_text(cx, cy+15, text="TASKS", fill=MUTED,
                             font=(FONT, 6, "bold"))
    legend_items["Completed"].config(text=f"Completed   {completed}")
    legend_items["In progress"].config(text=f"In progress   {active}")
    legend_items["Overdue"].config(text=f"Overdue   {overdue}")


def draw_bars(tasks):
    bars_canvas.delete("all")
    width = max(bars_canvas.winfo_width(), 360)
    height = max(bars_canvas.winfo_height(), 160)
    periods = [("Overdue", lambda d: d < 0, PINK),
               ("Today–3d", lambda d: 0 <= d <= 3, YELLOW),
               ("4–7 days", lambda d: 4 <= d <= 7, VIOLET),
               ("8–14 days", lambda d: 8 <= d <= 14, GREEN)]
    open_tasks = [t for t in tasks if t[5] != "Terminée"]
    counts = [sum(test(days_left(t[3])) for t in open_tasks) for _, test, _ in periods]
    max_count = max(counts + [1])
    left, right = 78, width - 22
    row_h = 34
    for i, ((name, _, color), count) in enumerate(zip(periods, counts)):
        y = 15 + i * row_h
        bars_canvas.create_text(0, y + 8, text=name, fill=MUTED,
                                anchor="w", font=(FONT, 8))
        bars_canvas.create_rectangle(left, y, right, y + 13,
                                     fill="#49316E", outline="")
        bar_end = left + (right-left) * count / max_count
        if count:
            bars_canvas.create_rectangle(left, y, bar_end, y + 13,
                                         fill=color, outline="")
        bars_canvas.create_text(right + 4, y + 7, text=str(count),
                                fill=WHITE, anchor="w", font=(FONT, 8, "bold"))


def animate_donut(tasks):
    animate('donut', 850, lambda p: draw_donut(tasks, p))


# ---------------- REFRESH DASHBOARD ----------------
def display_tasks():
    for item in task_table.get_children():
        task_table.delete(item)
    query = search_var.get().strip().lower()
    selected_filter = filter_var.get()
    tasks = sorted(all_tasks(), key=lambda t: (
        t[5] == "Terminée", days_left(t[3]), -int(t[4])
    ))
    for task in tasks:
        task_id, title, category, due, difficulty, status = task
        level = priority(task)
        if query and query not in f"{title} {category} {due} {status}".lower():
            continue
        if selected_filter == "En cours" and status != "En cours":
            continue
        if selected_filter == "Terminée" and status != "Terminée":
            continue
        if selected_filter == "Urgente" and level != "Urgente":
            continue
        if selected_filter == "En retard" and level != "En retard":
            continue
        tag = "normal"
        if status == "Terminée":
            tag = "done"
        elif level == "En retard":
            tag = "late"
        elif level == "Urgente":
            tag = "urgent"
        task_table.insert("", "end",
                          values=(task_id, title, category, due,
                                  level, status, "✓   ✎   ×"),
                          tags=(tag,))


def refresh_dashboard():
    tasks = all_tasks()
    refresh_focus_garden()
    total = len(tasks)
    completed = sum(t[5] == "Terminée" for t in tasks)
    overdue = sum(t[5] != "Terminée" and days_left(t[3]) < 0 for t in tasks)
    urgent = sum(t[5] != "Terminée" and 0 <= days_left(t[3]) <= 3 for t in tasks)

    animate_number(stat_values["Total Tasks"], total)
    animate_number(stat_values["Urgent"], urgent)
    animate_number(stat_values["Completed"], completed)
    animate_number(stat_values["Overdue"], overdue)
    set_pulse(stat_values["Overdue"], overdue > 0)

    upcoming_tasks = sorted(
        [t for t in tasks if t[5] != "Terminée" and 0 <= days_left(t[3]) <= 14],
        key=lambda t: t[3]
    )
    overdue_tasks = sorted(
        [t for t in tasks if t[5] != "Terminée" and days_left(t[3]) < 0],
        key=lambda t: t[3]
    )
    notices = []
    for task in overdue_tasks[:2]:
        notices.append(f"🔴  {task[1]} — overdue")
    for task in upcoming_tasks[:3]:
        delta = days_left(task[3])
        when = "Today" if delta == 0 else ("Tomorrow" if delta == 1 else f"In {delta} days")
        notices.append(f"🟠  {task[1]} — {when}")
    if notices:
        upcoming_text.config(text="\\n".join(notices[:4]), fg=WHITE)
    else:
        upcoming_text.config(text="No deadlines in the next 14 days.", fg=MUTED)

    display_tasks()
    animate_donut(tasks)
    draw_bars(tasks)
    refresh_dashboard_stats(tasks)
    refresh_pomodoro_sessions()
    # Keep recommendation and planning data current after task edits/completion.
    if assistant_card.winfo_ismapped():
        refresh_study_assistant()
    if planner_card.winfo_ismapped():
        refresh_weekly_planner()
    if pet_card.winfo_ismapped():
        refresh_study_pet()
    if report_card.winfo_ismapped():
        refresh_study_report()


# ---------------- STARTUP DEADLINE REMINDER ----------------
def show_startup_reminders(on_complete=None):
    """Show a popup for overdue and near deadlines when the app opens."""
    tasks = [t for t in all_tasks() if t[5] != "Terminée"]
    overdue = sorted([t for t in tasks if days_left(t[3]) < 0],
                     key=lambda t: t[3])
    soon = sorted([t for t in tasks if 0 <= days_left(t[3]) <= 7],
                  key=lambda t: t[3])

    if not overdue and not soon:
        # Keep the requested startup sequence even when there are no deadlines.
        root.after(250, lambda: play_sound("alert"))
        root.after(1050, lambda: speak_text(
            "Quick reminder. Check your tasks.",
            on_complete=on_complete
        ))
        return

    popup = tk.Toplevel(root)
    popup.title("Your deadline check")
    popup.geometry("570x490")
    popup.minsize(500, 400)
    popup.configure(bg=SIDEBAR)
    popup.transient(root)
    popup.grab_set()

    body = tk.Frame(popup, bg=SIDEBAR, padx=25, pady=22)
    body.pack(fill="both", expand=True)

    label(body, "⚠  DEADLINE CHECK", 17, CYAN, True, bg=SIDEBAR).pack(anchor="w")
    label(body, "A quick look at what needs your attention.", 9, MUTED,
          bg=SIDEBAR).pack(anchor="w", pady=(5, 15))

    if overdue:
        label(body, "Oops... time-travel is not an option 😅", 9, PINK, True,
              bg=SIDEBAR).pack(anchor="w", pady=(3, 7))
        for task in overdue[:5]:
            label(body, f"•  {task[1]}  —  due {task[3]}",
                  9, WHITE, bg=SIDEBAR).pack(anchor="w", pady=3)

    if soon:
        label(body, "Coming soon. You got this ✨", 9, YELLOW, True,
              bg=SIDEBAR).pack(anchor="w", pady=(14, 7))
        for task in soon[:7]:
            delta = days_left(task[3])
            when = "today" if delta == 0 else ("tomorrow" if delta == 1 else f"in {delta} days")
            label(body, f"•  {task[1]}  —  {when} ({task[3]})",
                  9, WHITE, bg=SIDEBAR).pack(anchor="w", pady=3)

    label(body, "One step at a time. You are making progress. ✨",
          9, CYAN, True, bg=SIDEBAR).pack(anchor="w", pady=(17, 12))

    button(body, "GOT IT — LET'S WORK", popup.destroy,
           bg=VIOLET, hover=CYAN, padx=16, pady=12).pack(fill="x")

    # Short visual reminder (no spoken voice).
    if overdue:
        spoken = (f"{len(overdue)} overdue." if overdue else f"{len(soon)} due soon.")
    else:
        spoken = f"{len(soon)} due this week."
    # Startup order: alert chime -> animated reminder -> background music.
    root.after(250, lambda: play_sound("alert"))
    root.after(1050, lambda: speak_text(spoken, on_complete=on_complete))


# ---------------- PROJECT MANAGEMENT ----------------
def project_rows():
    cursor.execute("SELECT id, name, description, start_date, due_date, status, progress FROM projects ORDER BY due_date")
    return cursor.fetchall()


def open_project_form(refresh, existing=None):
    win = tk.Toplevel(root)
    win.title("Edit project" if existing else "New project")
    win.geometry("470x560")
    win.configure(bg=SIDEBAR)
    win.resizable(False, False)
    win.transient(root)
    win.grab_set()
    body = tk.Frame(win, bg=SIDEBAR, padx=25, pady=22)
    body.pack(fill="both", expand=True)
    label(body, "EDIT PROJECT" if existing else "CREATE PROJECT", 16, CYAN, True, bg=SIDEBAR).pack(anchor="w")

    def field(caption, default=""):
        label(body, caption, 9, WHITE, True, bg=SIDEBAR).pack(anchor="w", pady=(13, 5))
        ent = tk.Entry(body, bg=PANEL_DARK, fg=WHITE, insertbackground=WHITE, relief="flat", font=(FONT, 10))
        ent.pack(fill="x", ipady=8)
        if default:
            ent.insert(0, default)
        return ent

    name_entry = field("PROJECT NAME", existing[1] if existing else "")
    desc_entry = field("DESCRIPTION", existing[2] if existing else "")
    start_entry = field("START DATE (YYYY-MM-DD)", existing[3] if existing else date.today().isoformat())
    due_entry = field("DEADLINE (YYYY-MM-DD)", existing[4] if existing else (date.today()+timedelta(days=14)).isoformat())
    label(body, "STATUS", 9, WHITE, True, bg=SIDEBAR).pack(anchor="w", pady=(13, 5))
    status_box = ttk.Combobox(body, values=["Not Started", "In Progress", "Completed", "On Hold"], state="readonly")
    status_box.pack(fill="x", ipady=5)
    status_box.set(existing[5] if existing else "Not Started")
    label(body, "PROGRESS (%)", 9, WHITE, True, bg=SIDEBAR).pack(anchor="w", pady=(13, 5))
    progress_var = tk.IntVar(value=int(existing[6]) if existing else 0)
    progress_spin = tk.Spinbox(body, from_=0, to=100, increment=5, textvariable=progress_var,
                               bg=PANEL_DARK, fg=WHITE, buttonbackground=PANEL_LIGHT, relief="flat")
    progress_spin.pack(fill="x", ipady=5)

    def save():
        name = name_entry.get().strip()
        start, due = start_entry.get().strip(), due_entry.get().strip()
        if not name:
            messagebox.showwarning("Missing name", "Your project needs a name 😄", parent=win)
            return
        try:
            datetime.strptime(start, "%Y-%m-%d")
            datetime.strptime(due, "%Y-%m-%d")
            progress = max(0, min(100, int(progress_var.get())))
        except (ValueError, tk.TclError):
            messagebox.showerror("Invalid information", "Check dates + progress (0–100), then try again 😅", parent=win)
            return
        status = status_box.get()
        if status == "Completed":
            progress = 100
        if progress == 100 and status == "In Progress":
            status = "Completed"
        values = (name, desc_entry.get().strip(), start, due, status, progress)
        if existing:
            cursor.execute("UPDATE projects SET name=?, description=?, start_date=?, due_date=?, status=?, progress=? WHERE id=?", values + (existing[0],))
        else:
            cursor.execute("INSERT INTO projects(name, description, start_date, due_date, status, progress) VALUES(?,?,?,?,?,?)", values)
        conn.commit()
        play_sound("add")
        win.destroy()
        refresh()
    button(body, "SAVE PROJECT  ✓", save, bg=VIOLET, hover=CYAN, padx=16, pady=12).pack(fill="x", pady=(22, 0))


def open_projects_window():
    win = tk.Toplevel(root)
    win.title("Deadline Hub | Project Management")
    win.geometry("1050x620")
    win.configure(bg=BG)
    top = tk.Frame(win, bg=BG, padx=18, pady=15)
    top.pack(fill="x")
    label(top, "▣  PROJECT MANAGEMENT", 18, WHITE, True, bg=BG).pack(side="left")
    table_frame = tk.Frame(win, bg=SIDEBAR, padx=12, pady=12)
    table_frame.pack(fill="both", expand=True, padx=18, pady=(0, 12))
    cols = ("ID", "Project", "Start", "Deadline", "Status", "Progress")
    table = ttk.Treeview(table_frame, columns=cols, show="headings", selectmode="browse")
    widths = (45, 250, 110, 110, 130, 110)
    for col, width in zip(cols, widths):
        table.heading(col, text=col)
        table.column(col, width=width, anchor="center")
    table.pack(side="left", fill="both", expand=True)
    scroll = ttk.Scrollbar(table_frame, orient="vertical", command=table.yview)
    table.configure(yscrollcommand=scroll.set)
    scroll.pack(side="right", fill="y")
    desc = tk.Label(win, text="Select a project to view its description.", bg=BG, fg=MUTED, anchor="w", justify="left", wraplength=950)
    desc.pack(fill="x", padx=22, pady=(0, 8))

    def refresh():
        for item in table.get_children():
            table.delete(item)
        for row in project_rows():
            table.insert("", "end", iid=str(row[0]), values=(row[0], row[1], row[3], row[4], row[5], f"{row[6]}%"))
        refresh_dashboard()
    def selected():
        sel = table.selection()
        if not sel:
            messagebox.showinfo("Select project", "Choose a project first 👀", parent=win)
            return None
        pid = int(sel[0])
        return next((r for r in project_rows() if r[0] == pid), None)
    def show_desc(_event=None):
        row = selected()
        if row:
            desc.config(text=f"{row[1]}  |  {row[2] or 'No description'}")
    def add():
        open_project_form(refresh)
    def edit():
        row = selected()
        if row: open_project_form(refresh, row)
    def delete():
        row = selected()
        if row and messagebox.askyesno("Delete project", f"Delete '{row[1]}'?", parent=win):
            cursor.execute("DELETE FROM projects WHERE id=?", (row[0],))
            conn.commit()
            play_sound("delete")
            refresh()
            desc.config(text="Select a project to view its description.")
    table.bind("<<TreeviewSelect>>", show_desc)
    actions = tk.Frame(win, bg=BG, padx=18, pady=12)
    actions.pack(fill="x")
    button(actions, "+  Add Project", add, bg=VIOLET).pack(side="left", padx=(0, 8))
    button(actions, "Edit", edit, bg=PANEL_LIGHT).pack(side="left", padx=5)
    button(actions, "Delete", delete, bg="#7652A8").pack(side="left", padx=5)
    button(actions, "Close", win.destroy, bg=PANEL_DARK).pack(side="right")
    refresh()


# ---------------- POMODORO TIMER ----------------
def open_pomodoro_window():
    """Compatibility shortcut: the app has one shared Pomodoro timer only."""
    show_dashboard_page("pomodoro")



# ---------------- ADVANCED STATISTICS ----------------
def open_advanced_stats():
    win = tk.Toplevel(root)
    win.title("Deadline Hub | Advanced Statistics")
    win.geometry("980x650")
    win.configure(bg=BG)
    label(win, "▥  ADVANCED STATISTICS", 19, WHITE, True, bg=BG).pack(anchor="w", padx=22, pady=(18, 12))
    tasks = all_tasks()
    projects = project_rows()
    total_tasks = len(tasks)
    completed = sum(t[5] == "Terminée" for t in tasks)
    active = total_tasks - completed
    overdue = sum(t[5] != "Terminée" and days_left(t[3]) < 0 for t in tasks)
    project_done = sum(p[5] == "Completed" or p[6] >= 100 for p in projects)
    focus_total = cursor.execute("SELECT COALESCE(SUM(duration_minutes),0) FROM pomodoro_sessions WHERE session_type='Focus'").fetchone()[0]
    focus_count = cursor.execute("SELECT COUNT(*) FROM pomodoro_sessions WHERE session_type='Focus'").fetchone()[0]
    metrics = tk.Frame(win, bg=BG)
    metrics.pack(fill="x", padx=15)
    metric_data = [("TOTAL TASKS", total_tasks, CYAN), ("COMPLETED", completed, GREEN),
                   ("OVERDUE", overdue, PINK), ("PROJECTS DONE", f"{project_done}/{len(projects)}", YELLOW),
                   ("FOCUS TIME", f"{focus_total//60}h {focus_total%60}m", CYAN)]
    for title, value, color in metric_data:
        tile = tk.Frame(metrics, bg=PANEL, padx=13, pady=13, highlightthickness=1, highlightbackground=BORDER)
        tile.pack(side="left", fill="both", expand=True, padx=5)
        label(tile, title, 8, MUTED, True, bg=PANEL).pack(anchor="w")
        label(tile, str(value), 20, color, True, bg=PANEL).pack(anchor="w", pady=(5, 0))
    chart_area = tk.Frame(win, bg=BG)
    chart_area.pack(fill="both", expand=True, padx=20, pady=18)
    task_card = tk.Frame(chart_area, bg=PANEL, padx=15, pady=15)
    task_card.pack(side="left", fill="both", expand=True, padx=(0, 8))
    project_card = tk.Frame(chart_area, bg=PANEL, padx=15, pady=15)
    project_card.pack(side="left", fill="both", expand=True, padx=(8, 0))
    label(task_card, "TASK COMPLETION", 11, WHITE, True, bg=PANEL).pack(anchor="w")
    task_canvas = tk.Canvas(task_card, bg=PANEL, height=260, highlightthickness=0)
    task_canvas.pack(fill="both", expand=True, pady=10)
    total = max(total_tasks, 1)
    task_canvas.create_oval(45, 45, 225, 225, outline="#352A55", width=22)
    if total_tasks:
        task_canvas.create_arc(45, 45, 225, 225, start=90, extent=-360*completed/total, style="arc", outline=GREEN, width=22)
    task_canvas.create_text(135, 125, text=f"{round(completed/total*100)}%", fill=WHITE, font=(FONT, 23, "bold"))
    task_canvas.create_text(135, 155, text=f"{completed} / {total_tasks} completed", fill=MUTED, font=(FONT, 9))
    label(project_card, "PROJECT PROGRESS", 11, WHITE, True, bg=PANEL).pack(anchor="w")
    project_canvas = tk.Canvas(project_card, bg=PANEL, height=260, highlightthickness=0)
    project_canvas.pack(fill="both", expand=True, pady=10)
    if not projects:
        project_canvas.create_text(170, 110, text="No projects yet", fill=MUTED, font=(FONT, 11))
    else:
        for i, proj in enumerate(projects[:7]):
            y = 22 + i*34
            project_canvas.create_text(4, y+7, text=proj[1][:20], fill=WHITE, anchor="w", font=(FONT, 8))
            project_canvas.create_rectangle(125, y, 300, y+14, fill="#333333", outline="")
            end = 125 + 175 * max(0, min(100, proj[6])) / 100
            project_canvas.create_rectangle(125, y, end, y+14, fill=CYAN, outline="")
            project_canvas.create_text(305, y+7, text=f"{proj[6]}%", fill=MUTED, anchor="w", font=(FONT, 8))
    footer = tk.Frame(win, bg=BG)
    footer.pack(fill="x", padx=22, pady=(0, 18))
    completion_rate = round(completed / total_tasks * 100) if total_tasks else 0
    label(footer, f"Active tasks: {active}    •    Completion rate: {completion_rate}%    •    Pomodoro sessions: {focus_count}", 10, MUTED, bg=BG).pack(side="left")
    button(footer, "Refresh", lambda: (win.destroy(), open_advanced_stats()), bg=VIOLET).pack(side="right")


# ---------------- NAV FOOTER OMITTED: reference layout already has nav ----------------

# Wire controls
new_task_btn.config(command=add_task)
task_table.bind("<Double-1>", lambda _e: edit_task())
root.bind("<Control-n>", lambda _e: add_task())
root.bind("<Control-f>", lambda _e: search_entry.focus_set())
root.bind("<Delete>", lambda _e: delete_task())


def redraw_on_resize(_event=None):
    if root.winfo_exists():
        tasks = all_tasks()
        draw_donut(tasks)
        draw_bars(tasks)


content.bind("<Configure>", lambda _e: root.after_idle(redraw_on_resize))


def close_app():
    stop_background_music()
    if _pomo_after[0] is not None:
        try:
            root.after_cancel(_pomo_after[0])
        except tk.TclError:
            pass
    try:
        conn.commit()
        conn.close()
    finally:
        root.destroy()


root.protocol("WM_DELETE_WINDOW", close_app)
root.update_idletasks()
refresh_dashboard()
# Startup order: animated welcome -> alert chime -> animated reminder -> soft piano ambience.
def startup_sequence():
    def show_reminders_after_welcome():
        # The reminder animation runs after welcome; music starts last.
        show_startup_reminders(on_complete=start_background_music)

    # Exact order: welcome animation -> alert chime -> reminder animation -> calm piano ambience.
    speak_intro(on_complete=show_reminders_after_welcome)


root.after(1200, startup_sequence)
root.mainloop()