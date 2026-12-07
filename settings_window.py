# -*- coding: utf-8 -*-
"""
لوحة إعدادات البرنامج: نافذة بلا إطار (حواف حادة) بشريط عنوان مخصص،
وتبويبات للمظهر والنسخ واللصق والسلوك والتكامل مع ويندوز.
التعديلات تُطبّق عند الضغط على «حفظ وتطبيق» عبر دالة on_apply الممررة من الواجهة.
"""

import tkinter as tk
from tkinter import ttk

from settings import Settings
from window_chrome import BorderlessController, CustomTitleBar

BG = "#eef1f6"
FONT = ("Tahoma", 10)
FONT_SMALL = ("Tahoma", 9)


class SettingsWindow:
    def __init__(self, parent, current_settings, on_apply, icon_photo=None):
        self.on_apply = on_apply
        self._initial = Settings(**vars(current_settings))
        self.vars = {}

        self.window = tk.Toplevel(parent)
        self.window.withdraw()
        self.window.configure(bg=BG)
        self.window.geometry("660x580")
        self.window.minsize(560, 480)
        if current_settings.use_custom_titlebar:
            self.window.overrideredirect(True)

        self.controller = BorderlessController(
            self.window, allow_maximize=False, enable_grips=True)
        self.titlebar = CustomTitleBar(
            self.window, self.controller,
            title="الإعدادات — الناسخ المتعدد",
            subtitle="التحكم في مظهر البرنامج وسلوكه",
            icon_photo=icon_photo,
            on_close=self._cancel,
        )
        self.controller.titlebar = self.titlebar
        self.titlebar.pack(fill="x")

        body = tk.Frame(self.window, bg=BG)
        body.pack(fill="both", expand=True, padx=14, pady=10)

        notebook = ttk.Notebook(body)
        notebook.pack(fill="both", expand=True)

        self._build_appearance_tab(notebook)
        self._build_clipboard_tab(notebook)
        self._build_behavior_tab(notebook)
        self._build_windows_tab(notebook)

        buttons = tk.Frame(self.window, bg=BG)
        buttons.pack(fill="x", padx=14, pady=(0, 12))
        tk.Button(
            buttons, text="استعادة الافتراضي", font=FONT_SMALL, bg="#64748b",
            fg="white", activebackground="#475569", activeforeground="white",
            relief="flat", padx=14, pady=6, cursor="hand2",
            command=self._restore_defaults,
        ).pack(side="left")
        tk.Button(
            buttons, text="حفظ وتطبيق", font=("Tahoma", 10, "bold"),
            bg="#2563eb", fg="white", activebackground="#1d4ed8",
            activeforeground="white", relief="flat", padx=18, pady=6,
            cursor="hand2", command=self._save,
        ).pack(side="right", padx=(8, 0))
        tk.Button(
            buttons, text="إلغاء", font=FONT_SMALL, bg="#f1f5f9", fg="#334155",
            activebackground="#e2e8f0", relief="flat", padx=18, pady=6,
            cursor="hand2", command=self._cancel,
        ).pack(side="right")

        self.window.protocol("WM_DELETE_WINDOW", self._cancel)
        self.window.deiconify()
        self.window.lift()
        self.window.focus_force()

    # -- أدوات مساعدة -----------------------------------------------------------
    def _bool_var(self, name, value):
        var = tk.BooleanVar(value=bool(value))
        self.vars[name] = var
        return var

    def _tab_frame(self, notebook, title):
        frame = tk.Frame(notebook, bg=BG)
        notebook.add(frame, text=title)
        return frame

    def _check(self, parent, text, name, value, note=None):
        tk.Checkbutton(
            parent, text=text, variable=self._bool_var(name, value),
            font=FONT, bg=BG, activebackground=BG,
        ).pack(anchor="e", padx=18, pady=5)
        if note:
            tk.Label(
                parent, text=note, font=FONT_SMALL, bg=BG, fg="#b45309",
                anchor="e",
            ).pack(anchor="e", padx=28, pady=(0, 4))

    def _section_title(self, parent, text):
        tk.Label(
            parent, text=text, font=("Tahoma", 11, "bold"), bg=BG,
            fg="#1e3a5f", anchor="e",
        ).pack(fill="x", padx=16, pady=(14, 6))

    # -- التبويبات ---------------------------------------------------------------
    def _build_appearance_tab(self, notebook):
        tab = self._tab_frame(notebook, "المظهر")
        self._section_title(tab, "السمة والشريط العلوي")
        tk.Label(
            tab, text="السمة: فاتحة (الاختيار الحالي)", font=FONT,
            bg=BG, fg="#475569", anchor="e",
        ).pack(anchor="e", padx=18, pady=5)
        self._check(
            tab, "استخدام الشريط العلوي المخصص (بدون إطار ويندوز وبحواف حادة)",
            "use_custom_titlebar", self._initial.use_custom_titlebar,
            note="إلغاء التحديد يعيد شريط ويندوز الافتراضي — يتطلب إعادة تشغيل البرنامج",
        )
        self._check(
            tab, "إبقاء النافذة دائمًا في الأعلى", "always_on_top",
            self._initial.always_on_top)

        self._section_title(tab, "حجم الخط")
        row = tk.Frame(tab, bg=BG)
        row.pack(fill="x", padx=18, pady=4)
        size_var = tk.IntVar(value=self._initial.font_size)
        self.vars["font_size"] = size_var
        size_label = tk.Label(row, text=f"{self._initial.font_size}", font=FONT, bg=BG)
        size_label.pack(side="left")
        tk.Scale(
            row, from_=9, to=14, resolution=1, orient="horizontal",
            variable=size_var, showvalue=False, length=260,
            command=lambda v: size_label.config(text=str(int(float(v)))),
        ).pack(side="right")

    def _build_clipboard_tab(self, notebook):
        tab = self._tab_frame(notebook, "النسخ واللصق")
        self._check(tab, "المراقبة التلقائية عند بدء البرنامج", "startup_monitor",
                    self._initial.startup_monitor)
        self._check(tab, "منع حفظ النصوص المكررة", "prevent_duplicates",
                    self._initial.prevent_duplicates)
        self._check(tab, "تحديد العنصر الجديد تلقائيًا", "auto_select_new",
                    self._initial.auto_select_new)
        self._check(tab, "وضع اللصق المتتالي مفعّل عند البدء", "sequential_default",
                    self._initial.sequential_default)

        self._section_title(tab, "سرعة فحص الحافظة")
        row = tk.Frame(tab, bg=BG)
        row.pack(fill="x", padx=18, pady=4)
        poll_var = tk.IntVar(value=self._initial.poll_interval_ms)
        self.vars["poll_interval_ms"] = poll_var
        poll_label = tk.Label(
            row, text=f"{self._initial.poll_interval_ms} مللي ثانية",
            font=FONT, bg=BG)
        poll_label.pack(side="left")
        tk.Scale(
            row, from_=250, to=2000, resolution=250, orient="horizontal",
            variable=poll_var, showvalue=False, length=260,
            command=lambda v: poll_label.config(
                text=f"{int(float(v))} مللي ثانية"),
        ).pack(side="right")

        self._section_title(tab, "عند امتلاء الخانات العشر")
        when_full = tk.StringVar(value=self._initial.when_full)
        self.vars["when_full"] = when_full
        for value, text in (
            ("replace_oldest", "استبدال العنصر الأقدم دائريًا"),
            ("stop", "عدم إضافة عناصر جديدة حتى يتم مسح خانة"),
        ):
            tk.Radiobutton(
                tab, text=text, variable=when_full, value=value,
                font=FONT, bg=BG, activebackground=BG, anchor="e",
            ).pack(anchor="e", padx=22, pady=3)

    def _build_behavior_tab(self, notebook):
        tab = self._tab_frame(notebook, "السلوك والاختصارات")
        self._section_title(tab, "عند الضغط على زر الإغلاق ✕")
        behavior = tk.StringVar(value=self._initial.close_behavior)
        self.vars["close_behavior"] = behavior
        for value, text in (
            ("exit", "خروج نهائي من البرنامج"),
            ("minimize", "تصغير النافذة إلى شريط المهام"),
            ("tray", "إخفاء النافذة في علبة النظام (System Tray)"),
        ):
            tk.Radiobutton(
                tab, text=text, variable=behavior, value=value,
                font=FONT, bg=BG, activebackground=BG, anchor="e",
            ).pack(anchor="e", padx=22, pady=3)

        self._section_title(tab, "الاختصارات والتنبيهات")
        self._check(tab, "الاختصارات العالمية (Ctrl+Shift+1..0 و Ctrl+Shift+V)",
                    "global_hotkeys", self._initial.global_hotkeys,
                    note="تفعيل/إلغاء الاختصارات يتطلب إعادة تشغيل البرنامج")
        self._check(tab, "لصق تلقائي بمحاكاة Ctrl+V عند استخدام الاختصار العالمي",
                    "simulate_paste_on_hotkey",
                    self._initial.simulate_paste_on_hotkey)
        self._check(tab, "رسالة تأكيد قبل «مسح الكل»", "confirm_clear_all",
                    self._initial.confirm_clear_all)
        self._check(tab, "رسالة تأكيد قبل «حذف المحدد»", "confirm_delete_selected",
                    self._initial.confirm_delete_selected)
        self._check(tab, "إشعار في شريط الحالة عند حفظ عنصر جديد", "notify_new_item",
                    self._initial.notify_new_item)

    def _build_windows_tab(self, notebook):
        tab = self._tab_frame(notebook, "ويندوز والتكامل")
        self._section_title(tab, "التكامل مع ويندوز — بدون صلاحيات مسؤول (HKCU)")

        self._check(tab, "أيقونة في علبة النظام (System Tray) + قائمة الفأرة الأيمن",
                    "enable_tray", self._initial.enable_tray)
        self._check(tab, "قائمة الفأرة الأيمن على سطح المكتب والمجلدات (Explorer)",
                    "context_menu", self._initial.context_menu)
        self._check(tab, "التشغيل التلقائي مع بدء ويندوز (مخفيًا في الخلفية)",
                    "start_with_windows", self._initial.start_with_windows)
        self._check(tab, "اختصار على سطح المكتب", "create_desktop_shortcut",
                    self._initial.create_desktop_shortcut)
        self._check(tab, "اختصار في قائمة ابدأ", "create_start_menu_shortcut",
                    self._initial.create_start_menu_shortcut)
        self._check(tab, "اختصار «إرسال إلى» SendTo", "send_to_shortcut",
                    self._initial.send_to_shortcut)

        tk.Label(
            tab,
            text="يمكن إضافة الاختصارات والقائمة والتشغيل التلقائي وإزالتها بإلغاء التحديد. "
                 "قوائم Jump Lists الاختيارية غير مطلوبة؛ علبة النظام وقائمة السياق وSendTo متاحة.",
            font=FONT_SMALL, bg=BG, fg="#64748b", anchor="e",
            wraplength=520, justify="right",
        ).pack(anchor="e", padx=18, pady=10)

    # -- الإجراءات ---------------------------------------------------------------
    def _collect(self):
        v = {name: var.get() for name, var in self.vars.items()}
        return Settings(
            theme="light",
            use_custom_titlebar=bool(v["use_custom_titlebar"]),
            always_on_top=bool(v["always_on_top"]),
            font_size=int(v["font_size"]),
            startup_monitor=bool(v["startup_monitor"]),
            poll_interval_ms=int(v["poll_interval_ms"]),
            prevent_duplicates=bool(v["prevent_duplicates"]),
            auto_select_new=bool(v["auto_select_new"]),
            when_full=str(v["when_full"]),
            sequential_default=bool(v["sequential_default"]),
            close_behavior=str(v["close_behavior"]),
            simulate_paste_on_hotkey=bool(v["simulate_paste_on_hotkey"]),
            global_hotkeys=bool(v["global_hotkeys"]),
            confirm_clear_all=bool(v["confirm_clear_all"]),
            confirm_delete_selected=bool(v["confirm_delete_selected"]),
            notify_new_item=bool(v["notify_new_item"]),
            enable_tray=bool(v["enable_tray"]),
            context_menu=bool(v["context_menu"]),
            start_with_windows=bool(v["start_with_windows"]),
            create_desktop_shortcut=bool(v["create_desktop_shortcut"]),
            create_start_menu_shortcut=bool(v["create_start_menu_shortcut"]),
            send_to_shortcut=bool(v["send_to_shortcut"]),
        )

    def _restore_defaults(self):
        defaults = Settings()
        for name, var in self.vars.items():
            if hasattr(defaults, name):
                var.set(getattr(defaults, name))

    def _save(self):
        new_settings = self._collect()
        try:
            self.on_apply(new_settings)
        finally:
            self.window.destroy()

    def _cancel(self):
        self.window.destroy()
