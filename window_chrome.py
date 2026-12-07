# -*- coding: utf-8 -*-
"""
إطار النافذة المخصص: شريط عنوان بدون إطار افتراضي، حواف حادة (بلا استدارة)،
سحب النافذة، تكبير/استعادة بالنقر المزدوج، ومقابض تغيير الحجم على الحواف.

أزرار التحكم تستخدم رموز خط Segoe MDL2 Assets الخاصة بويندوز:
تصغير E921، تكبير E922، استعادة E923، إغلاق E8BB، تثبيت E718، إعدادات E713.
"""

import sys
import tkinter as tk
from pathlib import Path

GLYPH_MINIMIZE = "\ue921"
GLYPH_MAXIMIZE = "\ue922"
GLYPH_RESTORE = "\ue923"
GLYPH_CLOSE = "\ue8bb"
GLYPH_PIN = "\ue718"
GLYPH_SETTINGS = "\ue713"

BAR_BG = "#f8fafc"
BAR_FG = "#334155"
ACCENT = "#2563eb"


def get_assets_dir():
    """مجلد الأصول: داخل حزمة PyInstaller عند التغليف، أو مجلد المشروع."""
    if getattr(sys, "frozen", False):
        return Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent)) / "assets"
    return Path(__file__).resolve().parent / "assets"


def get_icon_path():
    p = get_assets_dir() / "icon.ico"
    return p if p.exists() else None


def get_logo_path():
    p = get_assets_dir() / "logo.png"
    return p if p.exists() else None


class BorderlessController:
    """يتحكم في نافذة بدون إطار: سحب، تكبير، تصغير، وتغيير حجم من الحواف."""

    def __init__(self, root, titlebar=None, allow_maximize=True,
                 enable_grips=True, grip_color="#eef1f6"):
        self.root = root
        self.titlebar = titlebar
        self.allow_maximize = allow_maximize
        self.is_maximized = False
        self._normal_geometry = None
        self._drag_offset = None
        self._resize_state = None
        if enable_grips:
            self._install_grips(grip_color)

    # -- السحب ---------------------------------------------------------------
    def attach_drag(self, widget):
        widget.bind("<ButtonPress-1>", self._drag_start)
        if self.allow_maximize:
            widget.bind("<Double-Button-1>", lambda _e: self.toggle_maximize())

    def _drag_start(self, event):
        if self.is_maximized:
            return
        self._drag_offset = (
            event.x_root - self.root.winfo_rootx(),
            event.y_root - self.root.winfo_rooty(),
        )
        event.widget.bind_all("<B1-Motion>", self._drag_motion)
        event.widget.bind_all("<ButtonRelease-1>", self._drag_end)

    def _drag_motion(self, event):
        if self._drag_offset is None:
            return
        x = event.x_root - self._drag_offset[0]
        y = event.y_root - self._drag_offset[1]
        self.root.geometry(f"+{x}+{y}")

    def _drag_end(self, event):
        self._drag_offset = None
        event.widget.unbind_all("<B1-Motion>")
        event.widget.unbind_all("<ButtonRelease-1>")

    # -- التكبير / التصغير -----------------------------------------------------
    def toggle_maximize(self):
        if not self.allow_maximize:
            return
        if not self.is_maximized:
            self._normal_geometry = self.root.geometry()
            try:
                self.root.state("zoomed")
            except Exception:
                try:
                    self.root.attributes("-zoomed", True)
                except Exception:
                    pass
            self.is_maximized = True
        else:
            try:
                self.root.state("normal")
            except Exception:
                try:
                    self.root.attributes("-zoomed", False)
                except Exception:
                    pass
            if self._normal_geometry:
                self.root.geometry(self._normal_geometry)
            self.is_maximized = False
        if self.titlebar is not None:
            self.titlebar.set_maximized(self.is_maximized)

    def minimize(self):
        self.root.iconify()

    # -- مقابض تغيير الحجم -----------------------------------------------------
    def _install_grips(self, grip_color):
        thickness = 6
        corner = 14
        specs = [
            # الاسم، أماكن place، العرض/الارتفاع، مؤشر الفأرة
            ("w", dict(x=0, y=0, width=thickness, relheight=1), "left_side"),
            ("e", dict(relx=1, x=-thickness, y=0, width=thickness, relheight=1), "right_side"),
            ("n", dict(x=0, y=0, relwidth=1, height=thickness), "top_side"),
            ("s", dict(x=0, rely=1, y=-thickness, relwidth=1, height=thickness), "bottom_side"),
            ("nw", dict(x=0, y=0, width=corner, height=corner), "top_left_corner"),
            ("ne", dict(relx=1, x=-corner, y=0, width=corner, height=corner), "top_right_corner"),
            ("sw", dict(x=0, rely=1, y=-corner, width=corner, height=corner), "bottom_left_corner"),
            ("se", dict(relx=1, rely=1, x=-corner, y=-corner, width=corner, height=corner), "bottom_right_corner"),
        ]
        for edge, place_kw, cursor in specs:
            grip = tk.Frame(self.root, bg=grip_color, cursor=cursor)
            grip.place(**place_kw)
            grip.bind("<ButtonPress-1>", lambda e, ed=edge: self._resize_start(e, ed))
            grip.lift()

    def _min_size(self):
        try:
            w, h = self.root.minsize()
            return max(int(w), 1), max(int(h), 1)
        except Exception:
            return 1, 1

    def _resize_start(self, event, edge):
        if self.is_maximized:
            return
        self._resize_state = (
            edge, event.x_root, event.y_root,
            self.root.winfo_width(), self.root.winfo_height(),
            self.root.winfo_rootx(), self.root.winfo_rooty(),
        )
        event.widget.bind_all("<B1-Motion>", self._resize_motion)
        event.widget.bind_all("<ButtonRelease-1>", self._resize_end)

    def _resize_motion(self, event):
        if self._resize_state is None:
            return
        edge, start_x, start_y, w, h, x, y = self._resize_state
        dx, dy = event.x_root - start_x, event.y_root - start_y
        if "e" in edge:
            w += dx
        if "s" in edge:
            h += dy
        if "w" in edge:
            w -= dx
            x += dx
        if "n" in edge:
            h -= dy
            y += dy
        min_w, min_h = self._min_size()
        if w < min_w:
            if "w" in edge:
                x -= (min_w - w)
            w = min_w
        if h < min_h:
            if "n" in edge:
                y -= (min_h - h)
            h = min_h
        self.root.geometry(f"{w}x{h}+{x}+{y}")

    def _resize_end(self, event):
        self._resize_state = None
        event.widget.unbind_all("<B1-Motion>")
        event.widget.unbind_all("<ButtonRelease-1>")


class CustomTitleBar(tk.Frame):
    """شريط عنوان مخصص حاد الحواف: أيقونة، اسم، حالة، إعدادات، تثبيت، وأزرار النافذة."""

    def __init__(self, parent, controller, title, subtitle="", icon_photo=None,
                 on_close=None, on_minimize=None, on_toggle_maximize=None,
                 on_settings=None, on_topmost_toggle=None, topmost=False):
        super().__init__(parent, bg=BAR_BG)
        self.controller = controller
        self._on_topmost_toggle = on_topmost_toggle
        self._topmost = topmost
        self._maximize_btn = None
        self._pin_btn = None
        self._status_dot = None
        self._status_text = None

        sep = tk.Frame(self, bg="#b6c2d2", height=1)
        sep.pack(side="bottom", fill="x")
        inner = tk.Frame(self, bg=BAR_BG)
        inner.pack(side="top", fill="both", expand=True)
        self._inner = inner

        # زر الإغلاق في أقصى اليمين (نمط ويندوز)، يليه التكبير ثم التصغير
        if on_close is not None:
            self._add_window_button(GLYPH_CLOSE, on_close, kind="close")
        if on_toggle_maximize is not None:
            self._maximize_btn = self._add_window_button(
                GLYPH_MAXIMIZE, on_toggle_maximize, kind="max")
        if on_minimize is not None:
            self._add_window_button(GLYPH_MINIMIZE, on_minimize, kind="min")
        if on_settings is not None:
            self._add_window_button(GLYPH_SETTINGS, on_settings, kind="gear")
        if on_topmost_toggle is not None:
            self._pin_btn = self._add_window_button(
                GLYPH_PIN, on_topmost_toggle, kind="pin")
            self.set_topmost(topmost)

        # مؤشر حالة المراقبة
        self._status_text = tk.Label(
            inner, text="المراقبة مفعّلة", font=("Tahoma", 8),
            bg=BAR_BG, fg="#64748b")
        self._status_text.pack(side="right", padx=(4, 0), pady=8)
        self._status_dot = tk.Label(
            inner, text="●", font=("Tahoma", 9), bg=BAR_BG, fg="#16a34a")
        self._status_dot.pack(side="right", pady=8)
        controller.attach_drag(self._status_text)
        controller.attach_drag(self._status_dot)

        # الأيقونة والاسم في الجهة الأخرى
        if icon_photo is not None:
            icon_label = tk.Label(inner, image=icon_photo, bg=BAR_BG)
            icon_label.pack(side="left", padx=(10, 6), pady=4)
            controller.attach_drag(icon_label)

        text_frame = tk.Frame(inner, bg=BAR_BG)
        text_frame.pack(side="left", pady=3)
        title_label = tk.Label(
            text_frame, text=title, font=("Tahoma", 10, "bold"),
            bg=BAR_BG, fg="#0f172a", anchor="w")
        title_label.pack(fill="x")
        controller.attach_drag(title_label)
        if subtitle:
            subtitle_label = tk.Label(
                text_frame, text=subtitle, font=("Tahoma", 8),
                bg=BAR_BG, fg="#64748b", anchor="w")
            subtitle_label.pack(fill="x")
            controller.attach_drag(subtitle_label)
        controller.attach_drag(text_frame)
        controller.attach_drag(inner)

    def _add_window_button(self, glyph, command, kind):
        btn = tk.Button(
            self._inner, text=glyph, font=("Segoe MDL2 Assets", 10),
            bg=BAR_BG, fg=BAR_FG, activebackground="#e2e8f0",
            activeforeground=BAR_FG, relief="flat", bd=0,
            highlightthickness=0, padx=12, pady=8, cursor="hand2",
            command=command)
        btn.pack(side="right", fill="y")
        if kind == "close":
            btn.bind("<Enter>", lambda _e: btn.config(bg="#e81123", fg="white"))
            btn.bind("<Leave>", lambda _e: btn.config(bg=BAR_BG, fg=BAR_FG))
        elif kind in ("min", "max", "gear", "pin"):
            btn.bind("<Enter>", lambda _e: btn.config(bg="#e2e8f0"))
            btn.bind("<Leave>", lambda _e, b=btn, active=self._topmost:
                     b.config(bg="#dbeafe" if (b is self._pin_btn and active) else BAR_BG))
        return btn

    # -- تحديثات الحالة ---------------------------------------------------------
    def set_maximized(self, value):
        if self._maximize_btn is not None:
            self._maximize_btn.config(
                text=GLYPH_RESTORE if value else GLYPH_MAXIMIZE)

    def set_monitor_active(self, active):
        if self._status_dot is not None:
            self._status_dot.config(fg="#16a34a" if active else "#94a3b8")
        if self._status_text is not None:
            self._status_text.config(
                text="المراقبة مفعّلة" if active else "المراقبة متوقفة")

    def set_topmost(self, value):
        self._topmost = bool(value)
        if self._pin_btn is not None:
            self._pin_btn.config(
                bg="#dbeafe" if self._topmost else BAR_BG,
                fg=ACCENT if self._topmost else BAR_FG)
