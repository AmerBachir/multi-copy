# -*- coding: utf-8 -*-
"""
تكامل ويندوز: سجل HKCU، اختصارات .lnk، التشغيل التلقائي، قائمة السياق، وتشغيل مرة واحدة.
كل شيء يستخدم مكتبات بايثون المدمجة فقط. لا حاجة لصلاحيات مسؤول لأن التسجيل تحت HKCU.
"""

import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from window_chrome import get_icon_path

APP_NAME = "MultiCopy"
APP_TITLE_AR = "الناسخ المتعدد"
CONTEXT_OPEN_KEY = "MultiCopyOpen"
CONTEXT_EXPORT_KEY = "MultiCopyExportMD"
RUN_VALUE_NAME = APP_NAME

RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
CLASSES = r"Software\Classes"
DIRECTORY_SHELL = CLASSES + r"\Directory\shell"
DIRECTORY_BG_SHELL = CLASSES + r"\Directory\Background\shell"
FOLDER_SHELL = CLASSES + r"\Folder\shell"

try:
    import winreg  # type: ignore
except Exception:
    winreg = None


def is_windows():
    return os.name == "nt" and winreg is not None


def get_persistent_icon_path():
    """أيقونة مستمرة للاختصارات/السجل، لا تشير لملفات مؤقتة داخل PyInstaller."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve()
    icon = get_icon_path()
    return Path(icon).resolve() if icon else None


def project_dir():
    return Path(__file__).resolve().parent


def get_launcher():
    """يعيد (target_executable, arguments_prefix) لتشغيل البرنامج من أي مكان."""
    if getattr(sys, "frozen", False):
        return str(Path(sys.executable).resolve()), ""

    main_py = project_dir() / "main.py"
    python = Path(sys.executable)
    pythonw = python.with_name("pythonw.exe")
    if pythonw.exists():
        python = pythonw
    return str(python.resolve()), f'"{main_py}"'


def build_command(extra_args=""):
    target, args_prefix = get_launcher()
    parts = [f'"{target}"']
    if args_prefix:
        parts.append(args_prefix)
    if extra_args:
        parts.append(extra_args)
    return " ".join(parts)


def get_command_prefix():
    target, args_prefix = get_launcher()
    parts = [f'"{target}"']
    if args_prefix:
        parts.append(args_prefix)
    return " ".join(parts)


# ---------------------------------------------------------------------------
# Registry helpers
# ---------------------------------------------------------------------------
def _require_windows():
    if not is_windows():
        raise RuntimeError("هذه الميزة متاحة على ويندوز فقط.")


def _set_value(key_path, value_name, value, root=None):
    _require_windows()
    root = root or winreg.HKEY_CURRENT_USER
    with winreg.CreateKey(root, key_path) as key:
        winreg.SetValueEx(key, value_name, 0, winreg.REG_SZ, value)


def _set_default_value(key_path, value, root=None):
    _set_value(key_path, "", value, root=root)


def _get_value(key_path, value_name="", root=None):
    _require_windows()
    root = root or winreg.HKEY_CURRENT_USER
    with winreg.OpenKey(root, key_path, 0, winreg.KEY_READ) as key:
        value, _kind = winreg.QueryValueEx(key, value_name)
        return value


def _delete_value(key_path, value_name, root=None):
    _require_windows()
    root = root or winreg.HKEY_CURRENT_USER
    try:
        with winreg.OpenKey(root, key_path, 0, winreg.KEY_SET_VALUE) as key:
            winreg.DeleteValue(key, value_name)
    except FileNotFoundError:
        pass


def _delete_tree(key_path, root=None):
    _require_windows()
    root = root or winreg.HKEY_CURRENT_USER
    try:
        with winreg.OpenKey(root, key_path, 0, winreg.KEY_READ | winreg.KEY_WRITE) as key:
            children = []
            index = 0
            while True:
                try:
                    children.append(winreg.EnumKey(key, index))
                    index += 1
                except OSError:
                    break
    except FileNotFoundError:
        return
    for child in children:
        _delete_tree(key_path + "\\" + child, root=root)
    try:
        winreg.DeleteKey(root, key_path)
    except FileNotFoundError:
        pass


def key_exists(key_path, root=None):
    if not is_windows():
        return False
    root = root or winreg.HKEY_CURRENT_USER
    try:
        with winreg.OpenKey(root, key_path, 0, winreg.KEY_READ):
            return True
    except OSError:
        return False


# ---------------------------------------------------------------------------
# Start with Windows
# ---------------------------------------------------------------------------
def is_start_with_windows():
    try:
        return bool(_get_value(RUN_KEY, RUN_VALUE_NAME))
    except Exception:
        return False


def set_start_with_windows(enabled):
    _require_windows()
    if enabled:
        _set_value(RUN_KEY, RUN_VALUE_NAME, build_command("--hidden"))
    else:
        _delete_value(RUN_KEY, RUN_VALUE_NAME)


# ---------------------------------------------------------------------------
# Explorer context menu
# ---------------------------------------------------------------------------
def _register_context_verb(parent_key, verb_key, title, command, icon=None):
    full_key = parent_key + "\\" + verb_key
    _set_default_value(full_key, title)
    _set_value(full_key, "MUIVerb", title)
    if icon:
        _set_value(full_key, "Icon", icon)
    _set_default_value(full_key + r"\command", command)


def _unregister_context_verb(parent_key, verb_key):
    _delete_tree(parent_key + "\\" + verb_key)


def is_context_menu():
    return key_exists(DIRECTORY_SHELL + "\\" + CONTEXT_OPEN_KEY)


def set_context_menu(enabled):
    _require_windows()
    icon_path = get_persistent_icon_path()
    icon = str(icon_path or "")
    verbs = [
        (CONTEXT_OPEN_KEY, APP_TITLE_AR, build_command()),
        (CONTEXT_EXPORT_KEY, "MultiCopy - تصدير العناصر إلى هنا Markdown", None),
    ]

    if not enabled:
        for parent in (DIRECTORY_SHELL, DIRECTORY_BG_SHELL, FOLDER_SHELL):
            for verb_key, _title, _command in verbs:
                _unregister_context_verb(parent, verb_key)
        return

    # عند التغليف يمكن استخدام أيقونة داخل exe نفسه؛ عند التشغيل العادي استخدم icon.ico المستمر.
    icon_value = (icon + ",0") if getattr(sys, "frozen", False) and icon else icon

    # نفس القائمة على المجلدات، الملفات المحددة داخل مجلد، وخلفية سطح المكتب/المجلد.
    for parent in (DIRECTORY_SHELL, FOLDER_SHELL):
        _register_context_verb(
            parent, CONTEXT_OPEN_KEY, APP_TITLE_AR, build_command(), icon=icon_value or None)
        _register_context_verb(
            parent, CONTEXT_EXPORT_KEY,
            "MultiCopy - تصدير العناصر إلى هنا Markdown",
            build_command('--export-md "%1"'), icon=icon_value or None)

    for parent in (DIRECTORY_BG_SHELL,):
        _register_context_verb(
            parent, CONTEXT_OPEN_KEY, APP_TITLE_AR, build_command(), icon=icon_value or None)
        _register_context_verb(
            parent, CONTEXT_EXPORT_KEY,
            "MultiCopy - تصدير العناصر إلى هنا Markdown",
            build_command('--export-md "%V"'), icon=icon_value or None)


# ---------------------------------------------------------------------------
# Shortcuts (.lnk) - PowerShell + WScript.Shell COM, no external Python packages
# ---------------------------------------------------------------------------
def _shortcut_path(folder, name="MultiCopy.lnk"):
    return Path(folder) / name


def _desktop_dir():
    return Path(os.environ.get("USERPROFILE", str(Path.home()))) / "Desktop"


def _appdata_dir():
    return Path(os.environ.get("APPDATA", str(Path.home() / "AppData" / "Roaming")))


def desktop_shortcut_path():
    return _shortcut_path(_desktop_dir(), "MultiCopy.lnk")


def start_menu_shortcut_path():
    return _shortcut_path(
        _appdata_dir() / "Microsoft" / "Windows" / "Start Menu" / "Programs",
        "MultiCopy.lnk",
    )


def send_to_shortcut_path():
    return _shortcut_path(_appdata_dir() / "Microsoft" / "Windows" / "SendTo", "MultiCopy.lnk")


_POWERSHELL_SCRIPT = r"""
param(
    [string]$ShortcutPath,
    [string]$TargetPath,
    [string]$Arguments,
    [string]$Description,
    [string]$IconPath
)
$ws = New-Object -ComObject WScript.Shell
$s = $ws.CreateShortcut($ShortcutPath)
$s.TargetPath = $TargetPath
$s.Arguments = $Arguments
$s.Description = $Description
if ($IconPath) { $s.IconLocation = "$IconPath,0" }
$s.Save()
"""


def create_shortcut(shortcut_path, target, arguments="", description="", icon_path=None):
    """إنشاء اختصار ويندوز .lnk باستخدام COM عبر PowerShell المدمج."""
    _require_windows()
    powershell = shutil.which("powershell") or shutil.which("pwsh")
    if not powershell:
        raise RuntimeError("PowerShell غير متوفر لإنشاء الاختصار.")

    shortcut_path = Path(shortcut_path)
    shortcut_path.parent.mkdir(parents=True, exist_ok=True)
    script_file = None
    try:
        with tempfile.NamedTemporaryFile(
                mode="w", suffix=".ps1", delete=False, encoding="utf-8-sig") as fh:
            fh.write(_POWERSHELL_SCRIPT)
            script_file = fh.name
        result = subprocess.run(
            [
                powershell, "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
                "-File", script_file,
                str(shortcut_path), str(target), arguments, description, str(icon_path or ""),
            ],
            capture_output=True, text=True, timeout=30, check=False,
        )
        if result.returncode != 0:
            raise RuntimeError(
                (result.stderr or result.stdout or "فشل إنشاء الاختصار").strip())
    finally:
        if script_file:
            try:
                os.remove(script_file)
            except OSError:
                pass


def _remove_file(path):
    try:
        Path(path).unlink()
    except FileNotFoundError:
        pass


def _app_shortcut(shortcut_path, extra_args="", description=""):
    target, args_prefix = get_launcher()
    arguments = " ".join(part for part in (args_prefix, extra_args) if part)
    icon = get_persistent_icon_path()
    create_shortcut(
        shortcut_path, target, arguments=arguments, description=description,
        icon_path=str(icon) if icon else None)


def set_desktop_shortcut(enabled):
    path = desktop_shortcut_path()
    if enabled:
        _app_shortcut(path, description=APP_TITLE_AR)
    else:
        _remove_file(path)


def set_start_menu_shortcut(enabled):
    path = start_menu_shortcut_path()
    if enabled:
        _app_shortcut(path, description=APP_TITLE_AR)
    else:
        _remove_file(path)


def set_send_to_shortcut(enabled):
    path = send_to_shortcut_path()
    if enabled:
        _app_shortcut(path, extra_args="--send-to", description="إرسال إلى MultiCopy")
    else:
        _remove_file(path)


def set_jump_list(enabled):
    """محجوز: Jump Lists الاختيارية تحتاج واجهات COM إضافية على ويندوز.
    الاختصارات + قائمة السياق + علبة النظام تغطي الدخول السريع."""
    return bool(enabled) and False


def apply_windows_integration(new_settings, old_settings=None):
    """تطبيق تغييرات تكامل ويندوز من لوحة الإعدادات. يعيد قائمة أخطاء للعرض."""
    errors = []
    if not is_windows():
        return errors

    def changed(name):
        return old_settings is None or bool(getattr(old_settings, name)) != bool(getattr(new_settings, name))

    checks = [
        ("context_menu", set_context_menu),
        ("start_with_windows", set_start_with_windows),
        ("create_desktop_shortcut", set_desktop_shortcut),
        ("create_start_menu_shortcut", set_start_menu_shortcut),
        ("send_to_shortcut", set_send_to_shortcut),
    ]
    for name, fn in checks:
        if changed(name):
            try:
                fn(bool(getattr(new_settings, name, False)))
            except Exception as exc:
                errors.append(f"{name}: {exc}")
    return errors
