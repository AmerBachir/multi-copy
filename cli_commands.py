# -*- coding: utf-8 -*-
"""معالجة سطر الأوامر وطلبات نسخة واحدة وإجراءات قائمة السياق."""

import os
from datetime import datetime
from pathlib import Path


def _flag_value(args, name, default=None):
    try:
        idx = args.index(name)
    except ValueError:
        return default
    if idx + 1 >= len(args):
        return default
    return args[idx + 1]


def _resolve_path(value, cwd=None):
    path = Path(os.path.expandvars(os.path.expanduser(str(value))))
    if not path.is_absolute():
        path = Path(cwd or os.getcwd()) / path
    return path.resolve()


def _default_markdown_name():
    return "multi-copy-" + datetime.now().strftime("%Y%m%d-%H%M%S") + ".md"


def _output_file_for_export(target_path):
    target_path = _resolve_path(target_path)
    if target_path.suffix.lower() == ".md" and not target_path.is_dir():
        output_file = target_path
    else:
        output_file = target_path / _default_markdown_name()
    output_file.parent.mkdir(parents=True, exist_ok=True)
    return output_file


def process_cli(app, args, cwd=None, show=True, from_startup=False):
    """
    يعالج وسائط التشغيل أو رسالة تشغيل ثانية.

    الوسائط المدعومة:
      --hidden             بدء مخفيًا في علبة النظام/الخلفية
      --show               إظهار النافذة
      --settings           فتح لوحة الإعدادات
      --clear-all          مسح الخانات العشر بدون سؤال تأكيد
      --export-md PATH     تصدير العناصر إلى ملف .md أو مجلد
      --export-md-dir DIR  تصدير إلى مجلد مع اسم تلقائي
      --send-to PATHS...   تصدير إلى المجلد الذي يحتوي المسار الأول أو إلى المجلد نفسه
    """
    args = [str(a) for a in (args or [])]
    hidden = "--hidden" in args
    had_action = any(a in args for a in (
        "--show", "--settings", "--clear-all", "--export-md", "--export-md-dir", "--send-to"))

    # تحديد وجهة التصدير بالنسبة للمجلد الحالي للنسخة التي استُدعيت
    export_target = _flag_value(args, "--export-md") or _flag_value(args, "--export-md-dir")
    output_file = None
    if export_target:
        output_file = _output_file_for_export(_resolve_path(export_target, cwd))
    elif "--send-to" in args:
        idx = args.index("--send-to")
        send_paths = args[idx + 1:]
        if send_paths:
            first = _resolve_path(send_paths[0], cwd)
            target_dir = first if first.is_dir() else first.parent
        else:
            target_dir = Path(cwd or os.getcwd())
        output_file = _output_file_for_export(target_dir)
    else:
        export_target = ""

    if output_file is not None:
        try:
            written_path, count = app.export_markdown_to_file(output_file)
            app._set_status(f"تم تصدير {count} عنصر إلى: {written_path}")
        except Exception as exc:
            app._set_status(f"تعذّر تصدير Markdown: {exc}")
    elif "--clear-all" in args:
        app.clear_all(ask_confirm=False)
    elif args or from_startup:
        pass

    if "--settings" in args:
        app.open_settings()
    if "--show" in args:
        show = True
    if hidden:
        show = False
    if show and not (hidden and not had_action and not from_startup):
        app.show_window()
    elif hidden and not from_startup and not had_action:
        app.hide_to_tray()
    return output_file
