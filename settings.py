# -*- coding: utf-8 -*-
"""
إعدادات البرنامج المحفوظة في settings.json (بجانب data.json).
كل الإعدادات قابلة للتطبيق الفوري إلا ما هو موسوم بأنه يتطلب إعادة تشغيل:
الشريط العلوي المخصص (use_custom_titlebar) والاختصارات العالمية (global_hotkeys).
"""

import json
from dataclasses import asdict, dataclass
from pathlib import Path

from clipboard_manager import get_data_path

CLOSE_BEHAVIORS = ("exit", "minimize", "tray")
WHEN_FULL_MODES = ("replace_oldest", "stop")


def get_settings_path():
    return get_data_path().with_name("settings.json")


@dataclass
class Settings:
    theme: str = "light"                      # فاتحة فقط حاليًا
    use_custom_titlebar: bool = True          # يتطلب إعادة تشغيل
    always_on_top: bool = False
    font_size: int = 10                       # حجم خط معاينة العناصر

    startup_monitor: bool = True              # المراقبة الافتراضية عند البدء
    poll_interval_ms: int = 500               # سرعة فحص الحافظة
    prevent_duplicates: bool = True           # منع حفظ النص المكرر
    auto_select_new: bool = True              # تحديد العنصر الجديد تلقائيًا
    when_full: str = "replace_oldest"         # أو "stop" عند الامتلاء
    sequential_default: bool = False          # وضع اللصق المتتالي عند البدء

    close_behavior: str = "exit"              # exit أو minimize (الدرج لاحقًا)
    simulate_paste_on_hotkey: bool = True     # محاكاة Ctrl+V عند الاختصار العالمي
    global_hotkeys: bool = True               # يتطلب إعادة تشغيل
    confirm_clear_all: bool = True            # تأكيد قبل مسح الكل
    confirm_delete_selected: bool = True      # تأكيد قبل حذف المحدد
    notify_new_item: bool = True              # إشعار في شريط الحالة عند حفظ عنصر

    # التكامل مع ويندوز
    enable_tray: bool = True                  # أيقونة علبة النظام
    context_menu: bool = False                # قائمة الفأرة الأيمن في Explorer/المجلدات
    start_with_windows: bool = False          # تشغيل البرنامج مع بدء ويندوز
    create_desktop_shortcut: bool = False     # اختصار سطح المكتب
    create_start_menu_shortcut: bool = False  # اختصار قائمة ابدأ
    send_to_shortcut: bool = False            # اختصار SendTo

    # -- التحميل والحفظ -------------------------------------------------------
    @classmethod
    def load(cls, path=None):
        path = Path(path) if path else get_settings_path()
        try:
            if path.exists():
                data = json.loads(path.read_text(encoding="utf-8"))
                if isinstance(data, dict):
                    allowed = set(cls.__dataclass_fields__)
                    clean = {k: v for k, v in data.items() if k in allowed}
                    return cls._sanitize(clean)
        except Exception:
            pass
        return cls()

    @classmethod
    def _sanitize(cls, data):
        s = cls(**{k: v for k, v in data.items() if k in cls.__dataclass_fields__})
        s.theme = "light"
        s.poll_interval_ms = max(250, min(2000, int(s.poll_interval_ms)))
        s.font_size = max(9, min(14, int(s.font_size)))
        if s.close_behavior not in CLOSE_BEHAVIORS:
            s.close_behavior = "exit"
        if s.when_full not in WHEN_FULL_MODES:
            s.when_full = "replace_oldest"
        return s

    def save(self, path=None):
        path = Path(path) if path else get_settings_path()
        try:
            tmp = path.with_suffix(".tmp")
            tmp.write_text(
                json.dumps(asdict(self), ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
            tmp.replace(path)
        except Exception:
            pass
