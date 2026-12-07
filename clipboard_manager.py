# -*- coding: utf-8 -*-
"""
مدير الحافظة والتخزين لبرنامج النسخ المتعدد.

- يعمل على ويندوز باستخدام ctypes فقط (بدون مكتبات خارجية إلزامية).
- إذا كانت مكتبة pyperclip مثبّتة تُستخدم كبديل احتياطي.
- التخزين: ملف data.json بجانب البرنامج (10 خانات).
"""

import ctypes
import json
import sys
import time
from datetime import datetime
from pathlib import Path

SLOTS_COUNT = 10

CF_UNICODETEXT = 13
GMEM_MOVEABLE = 0x0002


def get_data_path():
    """مسار ملف الحفظ: بجانب ملف الـ exe عند التغليف، أو بجانب الكود عند التشغيل العادي."""
    if getattr(sys, "frozen", False):
        base = Path(sys.executable).resolve().parent
    else:
        base = Path(__file__).resolve().parent
    return base / "data.json"


# ---------------------------------------------------------------------------
# قراءة / كتابة حافظة ويندوز
# ---------------------------------------------------------------------------
class WindowsClipboard:
    @staticmethod
    def _open():
        user32 = ctypes.windll.user32
        for _ in range(5):
            if user32.OpenClipboard(None):
                return True
            time.sleep(0.05)
        return False

    @classmethod
    def get_text(cls):
        user32 = ctypes.windll.user32
        kernel32 = ctypes.windll.kernel32
        if not cls._open():
            return ""
        try:
            handle = user32.GetClipboardData(CF_UNICODETEXT)
            if not handle:
                return ""
            ptr = kernel32.GlobalLock(handle)
            if not ptr:
                return ""
            try:
                return ctypes.cast(ptr, ctypes.c_wchar_p).value or ""
            finally:
                kernel32.GlobalUnlock(handle)
        finally:
            user32.CloseClipboard()

    @classmethod
    def set_text(cls, text):
        user32 = ctypes.windll.user32
        kernel32 = ctypes.windll.kernel32
        if not cls._open():
            return False
        try:
            user32.EmptyClipboard()
            data = (text or "") + "\0"
            size = len(data) * ctypes.sizeof(ctypes.c_wchar)
            handle = kernel32.GlobalAlloc(GMEM_MOVEABLE, size)
            if not handle:
                return False
            ptr = kernel32.GlobalLock(handle)
            if not ptr:
                kernel32.GlobalFree(handle)
                return False
            try:
                ctypes.memmove(ptr, data.encode("utf-16-le"), size)
            finally:
                kernel32.GlobalUnlock(handle)
            return bool(user32.SetClipboardData(CF_UNICODETEXT, handle))
        finally:
            user32.CloseClipboard()


class Clipboard:
    """واجهة موحّدة للحافظة مع محاكاة اختصار اللصق كأفضل محاولة."""

    @staticmethod
    def get():
        try:
            return WindowsClipboard.get_text()
        except Exception:
            pass
        try:
            import pyperclip  # اختياري

            return pyperclip.paste() or ""
        except Exception:
            return ""

    @staticmethod
    def set(text):
        try:
            if WindowsClipboard.set_text(text):
                return True
        except Exception:
            pass
        try:
            import pyperclip  # اختياري

            pyperclip.copy(text)
            return True
        except Exception:
            return False

    @staticmethod
    def simulate_paste():
        """محاكاة Ctrl+V عبر keybd_event (ويندوز فقط، بأفضل محاولة)."""
        try:
            user32 = ctypes.windll.user32
            VK_CONTROL = 0x11
            VK_V = 0x56
            KEYEVENTF_KEYUP = 0x0002
            user32.keybd_event(VK_CONTROL, 0, 0, 0)
            user32.keybd_event(VK_V, 0, 0, 0)
            time.sleep(0.03)
            user32.keybd_event(VK_V, 0, KEYEVENTF_KEYUP, 0)
            user32.keybd_event(VK_CONTROL, 0, KEYEVENTF_KEYUP, 0)
            return True
        except Exception:
            return False


# ---------------------------------------------------------------------------
# إدارة الخانات العشر + الحفظ الدائم
# ---------------------------------------------------------------------------
class SlotManager:
    def __init__(self, path=None):
        self.path = Path(path) if path else get_data_path()
        self.slots = [""] * SLOTS_COUNT
        self.selected = [False] * SLOTS_COUNT  # حالة خانة الاختيار لكل خانة
        self.next_index = 0          # الخانة التالية عند امتلاء الكل
        self.sequential_index = 0    # مؤشر اللصق المتتالي
        self.load()

    # -- الحفظ والاسترجاع ---------------------------------------------------
    def load(self):
        try:
            if self.path.exists():
                data = json.loads(self.path.read_text(encoding="utf-8"))
                slots = data.get("slots", []) if isinstance(data, dict) else []
                slots = [str(s) for s in slots][:SLOTS_COUNT]
                self.slots = slots + [""] * (SLOTS_COUNT - len(slots))
                if isinstance(data, dict) and isinstance(data.get("selected"), list):
                    selected = [bool(s) for s in data["selected"]][:SLOTS_COUNT]
                    self.selected = selected + [False] * (SLOTS_COUNT - len(selected))
                else:
                    # ترقية من إصدار قديم: الخانات الممتلئة محددة افتراضيًا
                    self.selected = [s != "" for s in self.slots]
                # لا يمكن تحديد خانة فارغة
                self.selected = [sel and slot != "" for sel, slot in zip(self.selected, self.slots)]
                self.next_index = int(data.get("next_index", 0)) % SLOTS_COUNT if isinstance(data, dict) else 0
                self.sequential_index = (
                    int(data.get("sequential_index", 0)) % SLOTS_COUNT if isinstance(data, dict) else 0
                )
        except Exception:
            self.slots = [""] * SLOTS_COUNT
            self.selected = [False] * SLOTS_COUNT
            self.next_index = 0
            self.sequential_index = 0

    def save(self):
        try:
            data = {
                "slots": self.slots,
                "selected": self.selected,
                "next_index": self.next_index,
                "sequential_index": self.sequential_index,
            }
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
            tmp.replace(self.path)
        except Exception:
            pass

    # -- العمليات ------------------------------------------------------------
    def get_slot(self, index):
        return self.slots[index] if 0 <= index < SLOTS_COUNT else ""

    def find(self, text):
        for i, s in enumerate(self.slots):
            if s == text and text != "":
                return i
        return -1

    def add(self, text, allow_duplicate=False):
        """أضف النص في أول خانة فارغة، أو استبدل الأقدم (دائريًا) إذا امتلأت كل الخانات.
        يعيد رقم الخانة المستخدمة، أو -1 إذا كان النص فارغًا.
        إذا كان النص مكررًا يعيد خانته دون إضافة نسخة جديدة إلا إذا allow_duplicate."""
        if text is None or text.strip() == "":
            return -1
        existing = self.find(text)
        if existing != -1 and not allow_duplicate:
            return existing
        try:
            chosen = self.slots.index("")
        except ValueError:
            chosen = self.next_index
        self.slots[chosen] = text
        self.selected[chosen] = True  # العنصر الجديد محدّد تلقائيًا
        self.next_index = (chosen + 1) % SLOTS_COUNT
        self.save()
        return chosen

    def set_slot(self, index, text):
        if 0 <= index < SLOTS_COUNT:
            self.slots[index] = text or ""
            if not self.slots[index]:
                self.selected[index] = False
            self.save()

    def clear_slot(self, index):
        self.set_slot(index, "")

    def clear_all(self):
        self.slots = [""] * SLOTS_COUNT
        self.selected = [False] * SLOTS_COUNT
        self.next_index = 0
        self.sequential_index = 0
        self.save()

    def count_filled(self):
        return sum(1 for s in self.slots if s != "")

    # -- التحديد (Checkbox) ---------------------------------------------------
    def is_selected(self, index):
        return bool(self.selected[index]) if 0 <= index < SLOTS_COUNT else False

    def set_selected(self, index, value):
        if 0 <= index < SLOTS_COUNT and self.slots[index] != "":
            self.selected[index] = bool(value)
            self.save()

    def filled_indices(self):
        return [i for i, s in enumerate(self.slots) if s != ""]

    def selected_indices(self):
        return [i for i in self.filled_indices() if self.selected[i]]

    def count_selected(self):
        return len(self.selected_indices())

    def select_all_filled(self):
        for i in self.filled_indices():
            self.selected[i] = True
        self.save()

    def clear_selection(self):
        self.selected = [False] * SLOTS_COUNT
        self.save()

    def delete_selected(self):
        """حذف جميع الخانات المحددة، يعيد عدد المحذوفات."""
        indices = self.selected_indices()
        for i in indices:
            self.slots[i] = ""
            self.selected[i] = False
        if indices:
            self.save()
        return len(indices)

    def combined_selected_text(self, separator="\n\n"):
        """دمج العناصر المحددة في نص واحد (بفاصل سطر فارغ افتراضيًا)."""
        return separator.join(self.slots[i] for i in self.selected_indices())

    def next_filled_from(self, start):
        """أول خانة غير فارغة ابتداءً من start (دائريًا)، لاستخدامها في اللصق المتتالي."""
        for offset in range(SLOTS_COUNT):
            idx = (start + offset) % SLOTS_COUNT
            if self.slots[idx] != "":
                return idx
        return -1

    def advance_sequential(self, index):
        self.sequential_index = (index + 1) % SLOTS_COUNT
        self.save()


def preview_text(text, limit=85):
    """معاينة مختصرة من سطر واحد لعرضها في الواجهة."""
    if not text:
        return ""
    one_line = " ".join(text.split())
    if len(one_line) > limit:
        return one_line[:limit].rstrip() + "…"
    return one_line


def build_markdown(manager, indices=None):
    """بناء محتوى ملف Markdown من الخانات المطلوبة (افتراضيًا: المحددة، وإلا كل الممتلئة).
    يعيد (النص, قائمة الأرقام المستخدمة)."""
    if indices is None:
        indices = manager.selected_indices() or manager.filled_indices()
    indices = [i for i in indices if manager.get_slot(i) != ""]

    lines = [
        "# النسخ المتعدد — عناصر مصدّرة",
        "",
        f"- تاريخ التصدير: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}",
        f"- عدد العناصر: {len(indices)}",
        "",
    ]
    for number, idx in enumerate(indices, start=1):
        lines.append(f"## العنصر {number} (الخانة {idx + 1})")
        lines.append("")
        lines.append(manager.get_slot(idx).strip())
        lines.append("")
        lines.append("---")
        lines.append("")
    return "\n".join(lines), indices
