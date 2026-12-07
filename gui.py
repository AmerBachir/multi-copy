# -*- coding: utf-8 -*-
"""
واجهة برنامج النسخ المتعدد (Tkinter).

الميزات:
- نافذة بدون إطار افتراضي بحواف حادة وشريط عنوان مخصص (أيقونة، اسم، حالة،
  زر إعدادات، تثبيت في الأعلى، وأزرار تصغير/تكبير/إغلاق) مع سحب وتغيير حجم.
- لوحة إعدادات (settings.json) تُطبّق فورًا: المراقبة، التكرار، الامتلاء، الإغلاق...
- 10 خانات للنسخ، حفظ تلقائي عند النسخ من أي برنامج (مراقبة الحافظة).
- خانة اختيار (Checkbox) لكل عنصر لتحديد العناصر المراد نسخها/حذفها/تصديرها.
- زر لصق/نسخ وحذف لكل خانة + إضافة يدوية + مسح الكل + تصدير إلى ملف Markdown.
- اختصارات عالمية على مستوى ويندوز: Ctrl+Shift+1 .. Ctrl+Shift+0
  للصق الخانة مباشرة (نسخ + محاكاة Ctrl+V في البرنامج الحالي).
- اختصار عالمي Ctrl+Shift+V للصق المتتالي (حسب الترتيب) عند تفعيل الوضع.
- الاختصارات الأصلية تعمل على ويندوز بـ RegisterHotKey عبر ctypes
  في خيط مستقل، لذلك لا حاجة لأي مكتبة خارجية.
"""

import ctypes
import queue
import threading
import tkinter as tk
from datetime import datetime
from pathlib import Path
from tkinter import filedialog, messagebox

from clipboard_manager import (
    SLOTS_COUNT, Clipboard, SlotManager, build_markdown, preview_text,
)
from settings import Settings
from settings_window import SettingsWindow
from tray_manager import (
    CMD_CLEAR_ALL, CMD_EXPORT_MARKDOWN, CMD_MONITOR_TOGGLE, CMD_QUIT,
    CMD_SETTINGS, CMD_SHOW_HIDE, CMD_SLOT_FIRST, TrayManager,
)
from window_chrome import (
    BorderlessController, CustomTitleBar, get_icon_path, get_logo_path,
)
from windows_integration import apply_windows_integration

WM_HOTKEY = 0x0312
WM_QUIT = 0x0012
MOD_CONTROL = 0x0002
MOD_SHIFT = 0x0004
MOD_NOREPEAT = 0x4000

HOTKEY_FIRST = 1001          # 1001..1010 للخانات 1..10
HOTKEY_SEQUENTIAL = 1011     # Ctrl+Shift+V

VK_CODES = {
    0: 0x30, 1: 0x31, 2: 0x32, 3: 0x33, 4: 0x34,
    5: 0x35, 6: 0x36, 7: 0x37, 8: 0x38, 9: 0x39,
}
VK_V = 0x56


class _POINT(ctypes.Structure):
    _fields_ = [("x", ctypes.c_long), ("y", ctypes.c_long)]


class _MSG(ctypes.Structure):
    _fields_ = [
        ("hwnd", ctypes.c_void_p),
        ("message", ctypes.c_uint),
        ("wParam", ctypes.c_size_t),
        ("lParam", ctypes.c_size_t),
        ("time", ctypes.c_ulong),
        ("pt", _POINT),
    ]


class GlobalHotkeyListener(threading.Thread):
    """يستمع للاختصارات العالمية في خيط ويندوز مستقل ويرسلها لقائمة GUI."""

    def __init__(self, out_queue):
        super().__init__(daemon=True, name="HotkeyListener")
        self.out_queue = out_queue
        self.thread_id = None
        self.registered = []

    def run(self):
        try:
            user32 = ctypes.windll.user32
            kernel32 = ctypes.windll.kernel32
            self.thread_id = kernel32.GetCurrentThreadId()

            mods = MOD_CONTROL | MOD_SHIFT | MOD_NOREPEAT
            for idx in range(SLOTS_COUNT):
                digit = (idx + 1) % 10  # الخانة 10 -> مفتاح 0
                hk_id = HOTKEY_FIRST + idx
                if user32.RegisterHotKey(None, hk_id, mods, VK_CODES[digit]):
                    self.registered.append(hk_id)
            if user32.RegisterHotKey(None, HOTKEY_SEQUENTIAL, mods, VK_V):
                self.registered.append(HOTKEY_SEQUENTIAL)

            if not self.registered:
                return

            msg = _MSG()
            while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
                if msg.message == WM_HOTKEY:
                    self.out_queue.put(int(msg.wParam))
                user32.TranslateMessage(ctypes.byref(msg))
                user32.DispatchMessageW(ctypes.byref(msg))
        except Exception:
            pass
        finally:
            try:
                user32 = ctypes.windll.user32
                for hk_id in self.registered:
                    user32.UnregisterHotKey(None, hk_id)
            except Exception:
                pass

    def stop(self):
        try:
            if self.thread_id:
                ctypes.windll.user32.PostThreadMessageW(self.thread_id, WM_QUIT, 0, 0)
        except Exception:
            pass


class MultiCopyApp:
    def __init__(self, root):
        self.root = root
        self.root.title("الناسخ المتعدد — 10 عناصر")
        self.root.geometry("960x720")
        self.root.minsize(960, 580)
        self.root.configure(bg="#eef1f6")

        self.settings = Settings.load()
        self.manager = SlotManager()
        self.monitor_enabled = tk.BooleanVar(value=self.settings.startup_monitor)
        self.sequential_mode = tk.BooleanVar(value=self.settings.sequential_default)
        self.status_var = tk.StringVar(value="")

        # أيقونة البرنامج (شريط المهام/الأيقونة) + صورة الشريط العلوي
        self._icon_photo = None
        try:
            icon_path = get_icon_path()
            if icon_path is not None:
                self.root.iconbitmap(str(icon_path))
            logo_path = get_logo_path()
            if logo_path is not None:
                self._icon_photo = tk.PhotoImage(file=str(logo_path))
        except Exception:
            self._icon_photo = None

        self.custom_titlebar_mode = bool(self.settings.use_custom_titlebar)
        if self.custom_titlebar_mode:
            # نافذة بدون إطار افتراضي وبحواف حادة تمامًا
            self.root.overrideredirect(True)
        try:
            self.root.attributes("-topmost", bool(self.settings.always_on_top))
        except Exception:
            pass

        self.last_captured = Clipboard.get()  # لا نضيف محتوى الحافظة الحالي عند البدء
        self.hotkey_queue = queue.Queue()
        self.hotkey_listener = GlobalHotkeyListener(self.hotkey_queue)
        if self.settings.global_hotkeys:
            self.hotkey_listener.start()

        self._row_preview_labels = []
        self._row_number_labels = []
        self._row_check_vars = []
        self._row_checkboxes = []
        self._destroyed = False
        self._settings_window = None
        self._titlebar = None
        self._controller = None
        self._tray = None
        self._slot_context_menu = None

        self._build_ui()
        self._refresh_ui()
        self._bind_local_hotkeys()
        self.root.protocol("WM_DELETE_WINDOW", self.request_close)
        self._set_status("البرنامج جاهز. انسخ أي نص بـ Ctrl+C وسيُحفظ تلقائيًا في الخانة التالية.")
        self.root.after(int(self.settings.poll_interval_ms), self._poll)
        self.root.after(150, self._process_hotkey_queue)
        self.root.after(150, self._process_tray_queue)
        if self.settings.enable_tray:
            self._start_tray()

    # ------------------------------------------------------------------ UI
    def _build_ui(self):
        font_title = ("Tahoma", 16, "bold")
        font_normal = ("Tahoma", 10)
        font_small = ("Tahoma", 9)

        if self.custom_titlebar_mode:
            # الشريط العلوي المخصص: أيقونة + اسم + حالة المراقبة + إعدادات/تثبيت/تصغير/تكبير/إغلاق
            self._controller = BorderlessController(self.root, enable_grips=True)
            self._titlebar = CustomTitleBar(
                self.root, self._controller,
                title="الناسخ المتعدد — 10 عناصر",
                subtitle="انسخ حتى 10 نصوص ثم الصق أي خانة وقتما تشاء",
                icon_photo=self._icon_photo,
                on_close=self.request_close,
                on_minimize=self._minimize_window,
                on_toggle_maximize=self._controller.toggle_maximize,
                on_settings=self.open_settings,
                on_topmost_toggle=self._toggle_topmost,
                topmost=bool(self.settings.always_on_top),
            )
            self._controller.titlebar = self._titlebar
            self._titlebar.pack(fill="x")
            self._titlebar.set_monitor_active(self.monitor_enabled.get())
        else:
            # الوضع الاحتياطي: الشريط الأزرق القديم مع عنوان ويندوز الافتراضي
            header = tk.Frame(self.root, bg="#1d4ed8")
            header.pack(fill="x")
            tk.Label(
                header, text="النسخ المتعدد — 10 عناصر", font=font_title,
                bg="#1d4ed8", fg="white", anchor="e",
            ).pack(fill="x", padx=16, pady=(10, 0))
            tk.Label(
                header,
                text="انسخ حتى 10 نصوص بـ Ctrl+C ثم الصق أي خانة وقتما تشاء",
                font=font_small, bg="#1d4ed8", fg="#bfdbfe", anchor="e",
            ).pack(fill="x", padx=16, pady=(2, 10))

        controls = tk.Frame(self.root, bg="#eef1f6")
        controls.pack(fill="x", padx=14, pady=(10, 4))
        tk.Checkbutton(
            controls, text="المراقبة التلقائية للنسخ", variable=self.monitor_enabled,
            font=font_normal, bg="#eef1f6", activebackground="#eef1f6",
            command=self._on_monitor_toggle,
        ).pack(side="right", padx=(8, 0))
        tk.Checkbutton(
            controls, text="وضع اللصق المتتالي (Ctrl+Shift+V)", variable=self.sequential_mode,
            font=font_normal, bg="#eef1f6", activebackground="#eef1f6",
            command=self._on_sequential_toggle,
        ).pack(side="right")

        self.count_var = tk.StringVar(value="")
        tk.Label(
            controls, textvariable=self.count_var, font=font_small,
            bg="#eef1f6", fg="#475569",
        ).pack(side="left")
        if not self.custom_titlebar_mode:
            # في وضع الشريط الافتراضي لا يوجد ترس في الأعلى، فهذا بديله هنا
            tk.Button(
                controls, text="⚙ الإعدادات", font=font_small, bg="#2563eb",
                fg="white", activebackground="#1d4ed8", activeforeground="white",
                relief="flat", padx=12, pady=4, cursor="hand2",
                command=self.open_settings,
            ).pack(side="left", padx=(8, 0))

        rows_frame = tk.Frame(self.root, bg="#eef1f6")
        rows_frame.pack(fill="both", expand=True, padx=14, pady=6)

        for i in range(SLOTS_COUNT):
            row = tk.Frame(rows_frame, bg="white", highlightbackground="#cbd5e1", highlightthickness=1)
            row.pack(fill="x", pady=3)
            row.columnconfigure(2, weight=1)

            check_var = tk.BooleanVar(value=False)
            checkbox = tk.Checkbutton(
                row, variable=check_var, bg="white", activebackground="white",
                selectcolor="white", cursor="hand2",
                command=lambda idx=i, var=check_var: self._on_checkbox_toggle(idx, var),
            )
            checkbox.grid(row=0, column=0, padx=(8, 0), pady=6, sticky="w")
            self._row_check_vars.append(check_var)
            self._row_checkboxes.append(checkbox)

            num = tk.Label(
                row, text=str(i + 1), font=("Tahoma", 11, "bold"),
                bg="#dbeafe", fg="#1e40af", width=3, pady=4,
            )
            num.grid(row=0, column=1, padx=(2, 0), pady=6, sticky="w")
            self._row_number_labels.append(num)

            preview = tk.Label(
                row, text="— فارغ —", font=font_normal, bg="white",
                fg="#94a3b8", anchor="e", justify="right",
            )
            preview.grid(row=0, column=2, padx=10, pady=6, sticky="ew")
            preview.bind("<Double-Button-1>", lambda _e, idx=i: self.copy_slot(idx))
            preview.bind(
                "<Button-3>",
                lambda event, idx=i: self._show_slot_context_menu(event, idx))
            self._row_preview_labels.append(preview)

            tk.Button(
                row, text="لصق", font=font_small, bg="#2563eb", fg="white",
                activebackground="#1d4ed8", activeforeground="white",
                relief="flat", padx=10, pady=3, cursor="hand2",
                command=lambda idx=i: self.copy_slot(idx),
            ).grid(row=0, column=3, padx=3, pady=6)

            tk.Button(
                row, text="حذف", font=font_small, bg="#f1f5f9", fg="#b91c1c",
                activebackground="#fee2e2", relief="flat", padx=10, pady=3, cursor="hand2",
                command=lambda idx=i: self.delete_slot(idx),
            ).grid(row=0, column=4, padx=(3, 8), pady=6)

        # إجراءات الأسفل: صف واحد مرتب في أربع مجموعات واضحة.
        actions = tk.Frame(self.root, bg="#eef1f6")
        actions.pack(fill="x", padx=14, pady=(4, 6))
        button_font = ("Tahoma", 9)
        button_font_bold = ("Tahoma", 9, "bold")
        button_padx = 8
        button_pady = 5

        # المجموعات تُبنى من اليمين لليسار حتى تظهر ترتيبًا واضحًا في واجهة اليمين.
        groups = [
            [
                ("إضافة نص", self.add_manual, "#0f766e", "#115e59", False),
            ],
            [
                ("نسخ المحدد", self.copy_selected, "#2563eb", "#1d4ed8", True),
                ("لصق التالي", self.paste_next, "#475569", "#334155", False),
                ("تصدير Markdown", self.export_markdown, "#7c3aed", "#6d28d9", True),
            ],
            [
                ("تحديد الكل", self.select_all_filled, "#0f766e", "#115e59", False),
                ("إلغاء التحديد", self.clear_selection, "#64748b", "#475569", False),
            ],
            [
                ("حذف المحدد", self.delete_selected_items, "#b45309", "#92400e", False),
                ("مسح الكل", self.clear_all, "#dc2626", "#b91c1c", False),
            ],
        ]

        # التعبئة من اليمين تعكس الإدخال؛ نعكسه لتظهر المجموعات بالترتيب الصحيح للعربية (RTL).
        for group_index, group in enumerate(groups):
            for _label, _command, _bg, _active_bg, _bold in group:
                tk.Button(
                    actions, text=_label, font=button_font_bold if _bold else button_font,
                    bg=_bg, fg="white", activebackground=_active_bg,
                    activeforeground="white", relief="flat",
                    padx=button_padx, pady=button_pady, cursor="hand2",
                    command=_command,
                ).pack(side="right", padx=(4, 0))
            if group_index < len(groups) - 1:
                tk.Frame(actions, bg="#cbd5e1", width=1).pack(
                    side="right", fill="y", padx=4, pady=3)

        footer = tk.Frame(self.root, bg="#e2e8f0")
        footer.pack(fill="x")
        tk.Label(
            footer,
            text="حدّد العناصر بخانة الاختيار ثم انسخها مجمّعة أو صدّرها Markdown  •  Ctrl+Shift+1..0 للصق خانة مباشرة  •  Ctrl+Shift+V للصق العنصر التالي",
            font=font_small, bg="#e2e8f0", fg="#334155", anchor="center", wraplength=740, pady=6,
        ).pack(fill="x", padx=8)
        tk.Label(
            self.root, textvariable=self.status_var, font=font_small,
            bg="#eef1f6", fg="#1e3a5f", anchor="e", wraplength=740, pady=4,
        ).pack(fill="x", padx=14)

    def _show_slot_context_menu(self, event, index):
        """قائمة فأرة أيمن لكل خانة داخل البرنامج، منظّمة بمجموعات."""
        text = self.manager.get_slot(index)
        selected = self.manager.is_selected(index)
        menu = tk.Menu(self.root, tearoff=0)

        def run(action):
            try:
                menu.destroy()
            except Exception:
                pass
            action()

        if text:
            menu.add_command(
                label="نسخ الخانة إلى الحافظة", command=lambda: run(lambda: self.copy_slot(index)))
            menu.add_command(
                label="لصق الخانة في البرنامج الحالي",
                command=lambda: run(lambda: self.copy_slot(index, simulate=True)))
            menu.add_separator()
            menu.add_command(
                label="إلغاء تحديد العنصر" if selected else "تحديد العنصر",
                command=lambda: run(lambda: self._set_slot_selected(index, not selected)))
            menu.add_separator()
            menu.add_command(label="حذف هذه الخانة", command=lambda: run(lambda: self.delete_slot(index)))
        else:
            menu.add_command(label="إضافة نص يدويًا", command=lambda: run(self.add_manual))

        if self.manager.selected_indices():
            menu.add_separator()
            menu.add_command(label="نسخ المحدد مجمّعًا", command=lambda: run(self.copy_selected))
            menu.add_command(label="حذف المحدد", command=lambda: run(self.delete_selected_items))
            menu.add_command(label="تصدير المحدد إلى Markdown", command=lambda: run(self.export_markdown))

        menu.tk_popup(event.x_root, event.y_root)
        menu.grab_release()
        self._slot_context_menu = menu
        return "break"

    def _set_slot_selected(self, index, value):
        self.manager.set_selected(index, value)
        self._refresh_ui()

    def _bind_local_hotkeys(self):
        for idx in range(SLOTS_COUNT):
            digit = (idx + 1) % 10
            self.root.bind(f"<Control-{digit}>", lambda _e, i=idx: self.copy_slot(i))
            self.root.bind(f"<Control-Shift-{digit}>", lambda _e, i=idx: self.copy_slot(i))

    # -------------------------------------------------------------- Refresh
    def _refresh_ui(self):
        for i in range(SLOTS_COUNT):
            text = self.manager.get_slot(i)
            label = self._row_preview_labels[i]
            if text:
                label.config(text=f"{self._next_marker(i)}{preview_text(text)}", fg="#0f172a")
            else:
                label.config(text="— فارغ —", fg="#94a3b8")
            # مزامنة خانة الاختيار مع حالة التحديد المحفوظة، وتفعيلها فقط للخانات الممتلئة
            self._row_check_vars[i].set(self.manager.is_selected(i))
            self._row_checkboxes[i].config(state="normal" if text else "disabled")
            if self.sequential_mode.get() and i == self.manager.sequential_index and text:
                self._row_number_labels[i].config(bg="#fde68a", fg="#92400e")
            else:
                self._row_number_labels[i].config(bg="#dbeafe", fg="#1e40af")
        self.count_var.set(
            f"الممتلئ: {self.manager.count_filled()} / {SLOTS_COUNT}"
            f"  •  المحدد: {self.manager.count_selected()}"
        )
        if self._titlebar is not None:
            self._titlebar.set_monitor_active(self.monitor_enabled.get())

    def _on_checkbox_toggle(self, index, var):
        self.manager.set_selected(index, bool(var.get()))
        self.count_var.set(
            f"الممتلئ: {self.manager.count_filled()} / {SLOTS_COUNT}"
            f"  •  المحدد: {self.manager.count_selected()}"
        )
        self._set_status(
            f"العناصر المحددة الآن: {self.manager.count_selected()} "
            f"(الخانة {index + 1} {'محددة' if var.get() else 'غير محددة'})."
        )

    def _next_marker(self, idx):
        if self.sequential_mode.get() and idx == self.manager.sequential_index:
            return "التالي ← "
        return ""

    def _set_status(self, text):
        self.status_var.set(text)

    def _on_monitor_toggle(self):
        if self.monitor_enabled.get():
            self.last_captured = Clipboard.get()
            self._set_status("المراقبة التلقائية مفعّلة: أي نسخ جديد سيُحفظ في الخانة التالية.")
        else:
            self._set_status("المراقبة التلقائية متوقفة. يمكنك الإضافة يدويًا أو إعادة التفعيل.")
        # حفظ كتفضيل بدء التشغيل أيضًا
        self.settings.startup_monitor = bool(self.monitor_enabled.get())
        self.settings.save()
        self._refresh_ui()

    def _on_sequential_toggle(self):
        self.settings.sequential_default = bool(self.sequential_mode.get())
        self.settings.save()
        self._refresh_ui()

    # -------------------------------------------------------------- Actions
    def copy_slot(self, index, simulate=False):
        text = self.manager.get_slot(index)
        if not text:
            self._set_status(f"الخانة {index + 1} فارغة.")
            return False
        if Clipboard.set(text):
            self.last_captured = text
            if simulate:
                self.root.after(150, Clipboard.simulate_paste)
                self._set_status(f"تم لصق الخانة {index + 1} في البرنامج الحالي.")
            else:
                self._set_status(f"نُسخت الخانة {index + 1} إلى الحافظة. الصقها بـ Ctrl+V في برنامجك.")
            return True
        self._set_status("تعذّر الوصول إلى الحافظة. حاول مرة أخرى.")
        return False

    def _next_candidate_index(self):
        """الخانة التالية للصق المتتالي: المحددة أولًا إن وُجد تحديد، وإلا كل الممتلئة."""
        candidates = self.manager.selected_indices() or self.manager.filled_indices()
        if not candidates:
            return -1
        start = self.manager.sequential_index
        for idx in candidates:
            if idx >= start:
                return idx
        return candidates[0]

    def paste_next(self, simulate=False):
        """يلصق عنصرًا واحدًا فقط في كل مرة (التالي بالترتيب)، وليس الكل دفعة واحدة.
        لنسخ عدة عناصر دفعة واحدة استخدم زر «نسخ المحدد مجمّعًا»."""
        idx = self._next_candidate_index()
        if idx == -1:
            self._set_status("لا توجد عناصر للصقها. انسخ بعض النصوص أولًا.")
            return
        only_selected = bool(self.manager.selected_indices())
        if self.copy_slot(idx, simulate=simulate):
            self.manager.advance_sequential(idx)
            self._refresh_ui()
            scope = "المحددة" if only_selected else "الممتلئة"
            self._set_status(
                f"تم لصق عنصر واحد (الخانة {idx + 1}) من العناصر {scope}. "
                "اضغط الزر مرة أخرى للعنصر التالي."
            )

    def delete_slot(self, index):
        if not self.manager.get_slot(index):
            return
        self.manager.clear_slot(index)
        self._refresh_ui()
        self._set_status(f"تم حذف الخانة {index + 1}.")

    def clear_all(self, ask_confirm=None):
        if self.manager.count_filled() == 0:
            self._set_status("القائمة فارغة أصلًا.")
            return
        need_confirm = self.settings.confirm_clear_all if ask_confirm is None else bool(ask_confirm)
        if not need_confirm or messagebox.askyesno(
                "مسح الكل", "هل تريد مسح جميع الخانات العشر؟"):
            self.manager.clear_all()
            # مهم: اعتبر محتوى الحافظة الحالي «مقروءًا» حتى لا يعيد المراقب
            # إضافته تلقائيًا كعنصر واحد بعد المسح مباشرة
            self.last_captured = Clipboard.get()
            self._refresh_ui()
            self._set_status("تم مسح جميع الخانات والتحديدات.")

    # ---------------------------------------------------------- إجراءات التحديد
    def select_all_filled(self):
        if self.manager.count_filled() == 0:
            self._set_status("لا توجد عناصر لتحديدها. انسخ بعض النصوص أولًا.")
            return
        self.manager.select_all_filled()
        self._refresh_ui()
        self._set_status(f"تم تحديد كل العناصر الممتلئة ({self.manager.count_selected()}).")

    def clear_selection(self):
        self.manager.clear_selection()
        self._refresh_ui()
        self._set_status("تم إلغاء تحديد كل العناصر.")

    def copy_selected(self):
        indices = self.manager.selected_indices()
        if not indices:
            self._set_status("لم يتم تحديد أي عنصر. ضع علامة في خانة الاختيار بجانب العناصر المطلوبة أولًا.")
            return
        combined = self.manager.combined_selected_text()
        if Clipboard.set(combined):
            self.last_captured = combined
            self._set_status(
                f"تم نسخ {len(indices)} عنصر محدد مجمّعًا إلى الحافظة "
                "(بين كل عنصر وآخر سطر فارغ). الصقها بـ Ctrl+V."
            )
        else:
            self._set_status("تعذّر الوصول إلى الحافظة. حاول مرة أخرى.")

    def delete_selected_items(self):
        indices = self.manager.selected_indices()
        if not indices:
            self._set_status("لم يتم تحديد أي عنصر لحذفه. حدّد العناصر أولًا.")
            return
        if not self.settings.confirm_delete_selected or messagebox.askyesno(
                "حذف المحدد", f"هل تريد حذف العناصر المحددة ({len(indices)}) فقط؟"):
            deleted = self.manager.delete_selected()
            self.last_captured = Clipboard.get()
            self._refresh_ui()
            self._set_status(f"تم حذف {deleted} عنصر محدد.")

    def export_markdown(self):
        selected = self.manager.selected_indices()
        indices = selected or self.manager.filled_indices()
        if not indices:
            self._set_status("لا توجد عناصر لتصديرها. انسخ بعض النصوص أولًا.")
            return

        default_name = "multi-copy-" + datetime.now().strftime("%Y%m%d-%H%M%S") + ".md"
        path = filedialog.asksaveasfilename(
            title="تصدير إلى ملف Markdown",
            defaultextension=".md",
            initialdir=str(self.manager.path.parent),
            initialfile=default_name,
            filetypes=[("Markdown", "*.md"), ("All files", "*.*")],
        )
        if not path:
            self._set_status("تم إلغاء التصدير.")
            return

        try:
            written_path, count = self.export_markdown_to_file(path, indices=indices)
        except OSError as exc:
            self._set_status(f"تعذّر حفظ الملف: {exc}")
            return

        scope = "المحددة" if selected else "كل الممتلئة (لا يوجد تحديد)"
        self._set_status(f"تم تصدير {count} عنصر ({scope}) إلى: {written_path}")

    def export_markdown_to_file(self, output_path, indices=None):
        """تصدير غير تفاعلي إلى ملف Markdown، يستخدمه زر التصدير وسطر الأوامر وقائمة ويندوز."""
        output_path = Path(output_path)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        if indices is None:
            indices = self.manager.selected_indices() or self.manager.filled_indices()
        content, used = build_markdown(self.manager, indices)
        if not used:
            raise OSError("لا توجد عناصر لتصديرها.")
        with open(output_path, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(content)
        return output_path, len(used)

    def add_manual(self):
        dialog = tk.Toplevel(self.root)
        dialog.withdraw()
        dialog.title("إضافة نص يدويًا")
        dialog.geometry("520x280")
        dialog.configure(bg="#eef1f6")
        dialog.transient(self.root)
        if self.custom_titlebar_mode:
            # نفس أسلوب النافذة الرئيسية: بلا إطار وبحواف حادة وشريط عنوان مصغر
            dialog.overrideredirect(True)
            controller = BorderlessController(
                dialog, allow_maximize=False, enable_grips=False)
            bar = CustomTitleBar(
                dialog, controller, title="إضافة نص يدويًا",
                icon_photo=self._icon_photo, on_close=dialog.destroy)
            controller.titlebar = bar
            bar.pack(fill="x")
        dialog.grab_set()
        dialog.deiconify()

        tk.Label(
            dialog, text="الصق أو اكتب النص المراد حفظه في الخانة التالية:",
            font=("Tahoma", 10), bg="#eef1f6", anchor="e",
        ).pack(fill="x", padx=14, pady=(12, 6))

        text_widget = tk.Text(dialog, font=("Tahoma", 11), height=8, wrap="word")
        text_widget.pack(fill="both", expand=True, padx=14, pady=(0, 10))
        text_widget.focus_set()

        buttons = tk.Frame(dialog, bg="#eef1f6")
        buttons.pack(fill="x", padx=14, pady=(0, 12))

        def save():
            content = text_widget.get("1.0", "end").strip("\n")
            if content.strip() == "" and content == "":
                dialog.destroy()
                return
            existing = self.manager.find(content)
            if existing != -1 and self.settings.prevent_duplicates:
                self._set_status(f"هذا النص موجود مسبقًا في الخانة {existing + 1}.")
                dialog.destroy()
                return
            if (self.manager.count_filled() >= SLOTS_COUNT
                    and self.settings.when_full == "stop"
                    and existing == -1):
                self._set_status("القائمة ممتلئة. احذف خانة أولًا أو بدّل إعداد الامتلاء.")
                dialog.destroy()
                return
            idx = self.manager.add(
                content, allow_duplicate=not self.settings.prevent_duplicates)
            if idx != -1 and not self.settings.auto_select_new:
                self.manager.set_selected(idx, False)
            self._refresh_ui()
            self._set_status(f"تم حفظ النص في الخانة {idx + 1}.")
            dialog.destroy()

        tk.Button(
            buttons, text="حفظ", font=("Tahoma", 10, "bold"), bg="#2563eb", fg="white",
            relief="flat", padx=18, pady=4, cursor="hand2", command=save,
        ).pack(side="right", padx=(8, 0))
        tk.Button(
            buttons, text="إلغاء", font=("Tahoma", 10), bg="#f1f5f9", fg="#334155",
            relief="flat", padx=18, pady=4, cursor="hand2", command=dialog.destroy,
        ).pack(side="right")

    # -------------------------------------------------------------- Polling
    def _poll_clipboard(self):
        if not self.monitor_enabled.get():
            return
        try:
            text = Clipboard.get()
        except Exception:
            return
        if not text or text == self.last_captured:
            return
        self.last_captured = text
        existing = self.manager.find(text)
        if existing != -1 and self.settings.prevent_duplicates:
            return  # مكرر: لا نضيفه مرة أخرى
        if (existing == -1 and self.manager.count_filled() >= SLOTS_COUNT
                and self.settings.when_full == "stop"):
            if self.settings.notify_new_item:
                self._set_status("القائمة ممتلئة (10). لم تتم إضافة العنصر الجديد.")
            return
        idx = self.manager.add(
            text, allow_duplicate=not self.settings.prevent_duplicates)
        if idx != -1:
            if not self.settings.auto_select_new:
                self.manager.set_selected(idx, False)
            self._refresh_ui()
            if self.settings.notify_new_item:
                self._set_status(f"تم حفظ عنصر جديد في الخانة {idx + 1}.")

    def _process_hotkey_queue(self):
        if self._destroyed:
            return
        try:
            while True:
                hotkey_id = self.hotkey_queue.get_nowait()
                if not self.settings.global_hotkeys:
                    continue
                simulate = bool(self.settings.simulate_paste_on_hotkey)
                if HOTKEY_FIRST <= hotkey_id < HOTKEY_FIRST + SLOTS_COUNT:
                    idx = hotkey_id - HOTKEY_FIRST
                    self.copy_slot(idx, simulate=simulate)
                elif hotkey_id == HOTKEY_SEQUENTIAL:
                    if self.sequential_mode.get():
                        self.paste_next(simulate=simulate)
                    else:
                        self._set_status("فعّل «وضع اللصق المتتالي» لاستخدام Ctrl+Shift+V.")
        except queue.Empty:
            pass
        if not self._destroyed:
            self.root.after(120, self._process_hotkey_queue)

    def _poll(self):
        if self._destroyed:
            return
        self._poll_clipboard()
        self.root.after(int(self.settings.poll_interval_ms), self._poll)

    # --------------------------------------------------- Settings & window chrome
    def request_close(self):
        """سلوك زر الإغلاق حسب الإعدادات: خروج، تصغير، أو إخفاء في علبة النظام."""
        behavior = getattr(self.settings, "close_behavior", "exit")
        if behavior == "tray":
            if self._tray is not None:
                self.hide_to_tray()
            else:
                self._minimize_window()
        elif behavior == "minimize":
            self._minimize_window()
        else:
            self.on_close()

    def show_window(self):
        try:
            self.root.deiconify()
            self.root.lift()
            self.root.focus_force()
            if self.settings.always_on_top:
                self.root.attributes("-topmost", True)
        except Exception:
            pass
        self._set_status("تم إظهار النافذة.")

    def hide_to_tray(self):
        try:
            self.root.withdraw()
        except Exception:
            pass
        self._set_status("البرنامج يعمل في علبة النظام. النقر على أيقونته يعيد إظهار النافذة.")

    def toggle_window(self):
        try:
            visible = self.root.state() not in ("withdrawn", "iconic")
        except Exception:
            visible = self.root.winfo_viewable()
        if visible:
            if self._tray is not None:
                self.hide_to_tray()
            else:
                self._minimize_window()
        else:
            self.show_window()

    def _minimize_window(self):
        try:
            self.root.iconify()
        except Exception:
            pass

    def _toggle_topmost(self):
        self.settings.always_on_top = not bool(self.settings.always_on_top)
        try:
            self.root.attributes("-topmost", self.settings.always_on_top)
        except Exception:
            pass
        self.settings.save()
        if self._titlebar is not None:
            self._titlebar.set_topmost(self.settings.always_on_top)
        self._set_status(
            "التثبيت في الأعلى: مفعّل." if self.settings.always_on_top
            else "التثبيت في الأعلى: متوقف.")

    def open_settings(self):
        if self._settings_window is not None:
            try:
                self._settings_window.window.lift()
                self._settings_window.window.focus_force()
                return
            except Exception:
                self._settings_window = None
        self._settings_window = SettingsWindow(
            self.root, self.settings, self.apply_settings,
            icon_photo=self._icon_photo)
        self._settings_window.window.protocol(
            "WM_DELETE_WINDOW", self._on_settings_closed)

    def _on_settings_closed(self):
        self._settings_window = None
        try:
            self.root.lift()
        except Exception:
            pass

    def apply_settings(self, new_settings):
        old = self.settings
        restart_notes = []
        if new_settings.use_custom_titlebar != old.use_custom_titlebar:
            restart_notes.append("الشريط العلوي المخصص/الافتراضي")
        if new_settings.global_hotkeys != old.global_hotkeys:
            restart_notes.append("تفعيل الاختصارات العالمية")

        self.settings = new_settings
        self.settings.save()
        self._settings_window = None

        # تطبيق فوري لما يمكن تطبيقه
        self.monitor_enabled.set(self.settings.startup_monitor)
        if self.settings.startup_monitor:
            self.last_captured = Clipboard.get()
        self.sequential_mode.set(self.settings.sequential_default)
        try:
            self.root.attributes("-topmost", bool(self.settings.always_on_top))
        except Exception:
            pass
        if self._titlebar is not None:
            self._titlebar.set_topmost(self.settings.always_on_top)
        for label in self._row_preview_labels:
            label.config(font=("Tahoma", int(self.settings.font_size)))
        self._refresh_ui()

        # علبة النظام يمكن تشغيلها/إيقافها فورًا
        if bool(new_settings.enable_tray) != bool(old.enable_tray):
            if new_settings.enable_tray:
                self._start_tray()
            else:
                self._stop_tray()

        windows_errors = apply_windows_integration(new_settings, old)

        if windows_errors:
            self._set_status(
                "تم حفظ باقي الإعدادات، لكن بعض تكاملات ويندوز تعذّرت:\n"
                + "\n".join(windows_errors[:4]))
        elif restart_notes:
            self._set_status(
                "تم حفظ الإعدادات وتطبيقها. ملاحظة: تغيير "
                + " و".join(restart_notes)
                + " يتطلب إعادة تشغيل البرنامج.")
        else:
            self._set_status("تم حفظ الإعدادات وتطبيقها فورًا.")

    def _start_tray(self):
        if self._tray is not None:
            return
        tray = TrayManager(
            out_queue=queue.Queue(),
            title="الناسخ المتعدد — 10 عناصر",
            icon_path=get_icon_path(),
            slots_count=SLOTS_COUNT,
        )
        tray.slots_provider = self.manager.get_slot
        # طابور خاص بالدرج
        self._tray_queue = tray.out_queue
        tray.out_queue = self._tray_queue
        ok = tray.start_and_wait(timeout=3.0)
        if ok:
            self._tray = tray
            self._set_status("أيقونة علبة النظام مفعّلة.")
        else:
            error = tray.error
            tray.stop()
            self._tray = None
            self._set_status(
                "تعذّر تفعيل أيقونة علبة النظام." + (f" {error}" if error else ""))

    def _stop_tray(self):
        if self._tray is None:
            return
        try:
            self._tray.stop()
        except Exception:
            pass
        self._tray = None

    def _process_tray_queue(self):
        if self._destroyed:
            return
        tray_queue = getattr(self, "_tray_queue", None)
        if tray_queue is not None:
            try:
                while True:
                    command = int(tray_queue.get_nowait())
                    self._handle_tray_command(command)
            except queue.Empty:
                pass
        if not self._destroyed:
            self.root.after(150, self._process_tray_queue)

    def _handle_tray_command(self, command):
        if command == CMD_SHOW_HIDE:
            self.toggle_window()
        elif command == CMD_CLEAR_ALL:
            self.clear_all()
        elif command == CMD_EXPORT_MARKDOWN:
            self.export_markdown()
        elif command == CMD_MONITOR_TOGGLE:
            self.monitor_enabled.set(not self.monitor_enabled.get())
            self._on_monitor_toggle()
        elif command == CMD_SETTINGS:
            self.show_window()
            self.open_settings()
        elif command == CMD_QUIT:
            self.on_close()
        elif CMD_SLOT_FIRST <= command < CMD_SLOT_FIRST + SLOTS_COUNT:
            self.copy_slot(command - CMD_SLOT_FIRST, simulate=False)

    # ---------------------------------------------------------------- Close
    def on_close(self):
        self._destroyed = True
        try:
            self.hotkey_listener.stop()
        except Exception:
            pass
        self._stop_tray()
        try:
            self.manager.save()
        except Exception:
            pass
        try:
            if self._settings_window is not None:
                self._settings_window.window.destroy()
        except Exception:
            pass
        self.root.destroy()
