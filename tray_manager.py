# -*- coding: utf-8 -*-
"""
علبة النظام (System Tray) على ويندوز باستخدام ctypes + Shell_NotifyIconW فقط.
لا توجد مكتبات خارجية. تعمل في خيط مستقل وترسل أوامر بسيطة إلى خيط Tkinter.
"""

import ctypes
import queue
import threading
from ctypes import wintypes
from pathlib import Path

# أرقام رسائل ويندوز
WM_DESTROY = 0x0002
WM_CLOSE = 0x0010
WM_QUIT = 0x0012
WM_USER = 0x0400
WM_TRAYICON = WM_USER + 20
WM_NULL = 0x0000

WM_LBUTTONUP = 0x0202
WM_LBUTTONDBLCLK = 0x0203
WM_RBUTTONUP = 0x0205
WM_CONTEXTMENU = 0x007B

# Shell_NotifyIcon
NIM_ADD = 0x00000000
NIM_MODIFY = 0x00000001
NIM_DELETE = 0x00000002
NIF_MESSAGE = 0x00000001
NIF_ICON = 0x00000002
NIF_TIP = 0x00000004

# LoadImage
IMAGE_ICON = 1
LR_LOADFROMFILE = 0x00000010
LR_DEFAULTSIZE = 0x00000040

# AppendMenu / TrackPopupMenu
MF_STRING = 0x00000000
MF_SEPARATOR = 0x00000800
TPM_RIGHTBUTTON = 0x0002
TPM_RETURNCMD = 0x0100

ERROR_CLASS_ALREADY_EXISTS = 1410
IDI_APPLICATION = 32512

# أوامر القائمة
CMD_SHOW_HIDE = 1
CMD_EXPORT_MARKDOWN = 4
CMD_CLEAR_ALL = 5
CMD_MONITOR_TOGGLE = 6
CMD_SETTINGS = 7
CMD_QUIT = 8
CMD_SLOT_FIRST = 100          # 100..109 للخانات 1..10

CLASS_NAME = "MultiCopyTrayWindow"


class NOTIFYICONDATAW(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.DWORD),
        ("hWnd", wintypes.HWND),
        ("uID", wintypes.UINT),
        ("uFlags", wintypes.UINT),
        ("uCallbackMessage", wintypes.UINT),
        ("hIcon", wintypes.HICON),
        ("szTip", wintypes.WCHAR * 128),
        ("dwState", wintypes.DWORD),
        ("dwStateMask", wintypes.DWORD),
        ("szInfo", wintypes.WCHAR * 256),
        ("uVersion", wintypes.UINT),
        ("szInfoTitle", wintypes.WCHAR * 64),
        ("dwInfoFlags", wintypes.DWORD),
        ("guidItem", ctypes.c_byte * 16),
        ("hBalloonIcon", wintypes.HICON),
    ]


class POINT(ctypes.Structure):
    _fields_ = [("x", wintypes.LONG), ("y", wintypes.LONG)]


WNDPROC = ctypes.WINFUNCTYPE(
    ctypes.c_ssize_t, wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)


class WNDCLASSEXW(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.UINT),
        ("style", wintypes.UINT),
        ("lpfnWndProc", WNDPROC),
        ("cbClsExtra", ctypes.c_int),
        ("cbWndExtra", ctypes.c_int),
        ("hInstance", wintypes.HINSTANCE),
        ("hIcon", wintypes.HICON),
        ("hCursor", wintypes.HANDLE),
        ("hbrBackground", wintypes.HBRUSH),
        ("lpszMenuName", wintypes.LPCWSTR),
        ("lpszClassName", wintypes.LPCWSTR),
        ("hIconSm", wintypes.HICON),
    ]


class MSG(ctypes.Structure):
    _fields_ = [
        ("hwnd", wintypes.HWND),
        ("message", wintypes.UINT),
        ("wParam", wintypes.WPARAM),
        ("lParam", wintypes.LPARAM),
        ("time", wintypes.DWORD),
        ("pt", POINT),
    ]


class TrayManager(threading.Thread):
    def __init__(self, out_queue, title="الناسخ المتعدد", icon_path=None, slots_count=10):
        super().__init__(daemon=True, name="SystemTray")
        self.out_queue = out_queue or queue.Queue()
        self.title = title[:120]
        self.icon_path = Path(icon_path) if icon_path else None
        self.slots_count = int(slots_count)
        self.slots_provider = None      # دالة اختيارية تعيد الخانات لعرض أول كلمات
        self.hwnd = None
        self.thread_id = None
        self.icon_added = False
        self.error = None
        self._ready = threading.Event()
        self._stop_requested = False
        self._hicon = None
        self._wndproc_ref = None

    # ------------------------------------------------------------------ API
    def start_and_wait(self, timeout=3.0):
        self.start()
        self._ready.wait(timeout)
        return self.icon_added

    def stop(self):
        self._stop_requested = True
        try:
            if self.thread_id:
                ctypes.windll.user32.PostThreadMessageW(
                    self.thread_id, WM_QUIT, 0, 0)
        except Exception:
            pass

    # -------------------------------------------------------------- internals
    def _emit(self, command):
        self.out_queue.put(command)

    def _load_icon(self):
        user32 = ctypes.windll.user32
        if self.icon_path and self.icon_path.exists():
            try:
                icon = user32.LoadImageW(
                    None, str(self.icon_path), IMAGE_ICON, 0, 0,
                    LR_LOADFROMFILE | LR_DEFAULTSIZE)
                if icon:
                    return icon
            except Exception:
                pass
        try:
            return user32.LoadIconW(None, IDI_APPLICATION)
        except Exception:
            return None

    def _slot_hint(self, index):
        try:
            if self.slots_provider:
                value = self.slots_provider(index) or ""
                value = " ".join(str(value).split())[:35]
                if value:
                    return f"{index + 1}. {value}"
        except Exception:
            pass
        return f"الخانة {index + 1}"

    def _show_menu(self):
        user32 = ctypes.windll.user32
        menu = user32.CreatePopupMenu()
        if not menu:
            return
        try:
            user32.AppendMenuW(menu, MF_STRING, CMD_SHOW_HIDE, "إظهار / إخفاء النافذة")
            user32.AppendMenuW(menu, MF_SEPARATOR, 0, None)
            for i in range(min(self.slots_count, 10)):
                user32.AppendMenuW(
                    menu, MF_STRING, CMD_SLOT_FIRST + i, self._slot_hint(i))
            user32.AppendMenuW(menu, MF_SEPARATOR, 0, None)
            user32.AppendMenuW(menu, MF_STRING, CMD_EXPORT_MARKDOWN, "تصدير Markdown")
            user32.AppendMenuW(menu, MF_STRING, CMD_MONITOR_TOGGLE, "إيقاف / تشغيل المراقبة")
            user32.AppendMenuW(menu, MF_SEPARATOR, 0, None)
            user32.AppendMenuW(menu, MF_STRING, CMD_CLEAR_ALL, "مسح الكل")
            user32.AppendMenuW(menu, MF_STRING, CMD_SETTINGS, "الإعدادات")
            user32.AppendMenuW(menu, MF_SEPARATOR, 0, None)
            user32.AppendMenuW(menu, MF_STRING, CMD_QUIT, "خروج")

            pt = POINT()
            user32.GetCursorPos(ctypes.byref(pt))
            user32.SetForegroundWindow(self.hwnd)
            command = user32.TrackPopupMenu(
                menu, TPM_RETURNCMD | TPM_RIGHTBUTTON, pt.x, pt.y, 0, self.hwnd, None)
            user32.PostMessageW(self.hwnd, WM_NULL, 0, 0)
            if command:
                self._emit(int(command))
        finally:
            user32.DestroyMenu(menu)

    def _wnd_proc(self, hwnd, message, wparam, lparam):
        if message == WM_TRAYICON:
            event = int(lparam) & 0xFFFF
            if event == WM_LBUTTONUP or event == WM_LBUTTONDBLCLK:
                self._emit(CMD_SHOW_HIDE)
            elif event in (WM_RBUTTONUP, WM_CONTEXTMENU):
                self._show_menu()
            return 0
        if message == WM_CLOSE:
            ctypes.windll.user32.DestroyWindow(hwnd)
            return 0
        if message == WM_DESTROY:
            return 0
        try:
            return ctypes.windll.user32.DefWindowProcW(hwnd, message, wparam, lparam)
        except Exception:
            return 0

    def _register_class(self):
        user32 = ctypes.windll.user32
        kernel32 = ctypes.windll.kernel32
        hinstance = kernel32.GetModuleHandleW(None)
        self._wndproc_ref = WNDPROC(self._wnd_proc)
        wc = WNDCLASSEXW()
        wc.cbSize = ctypes.sizeof(WNDCLASSEXW)
        wc.lpfnWndProc = self._wndproc_ref
        wc.hInstance = hinstance
        wc.lpszClassName = CLASS_NAME
        wc.hIcon = None
        wc.hCursor = None
        wc.hbrBackground = None
        atom = user32.RegisterClassExW(ctypes.byref(wc))
        if not atom:
            err = kernel32.GetLastError()
            if err != ERROR_CLASS_ALREADY_EXISTS:
                raise OSError(err, "RegisterClassExW failed")
        return hinstance

    def _add_icon(self):
        if not self.hwnd:
            return False
        nid = NOTIFYICONDATAW()
        nid.cbSize = ctypes.sizeof(NOTIFYICONDATAW)
        nid.hWnd = self.hwnd
        nid.uID = 1
        nid.uFlags = NIF_MESSAGE | NIF_TIP | (NIF_ICON if self._hicon else 0)
        nid.uCallbackMessage = WM_TRAYICON
        nid.hIcon = self._hicon
        nid.szTip = self.title
        shell32 = ctypes.windll.shell32
        ok = bool(shell32.Shell_NotifyIconW(NIM_ADD, ctypes.byref(nid)))
        self.icon_added = ok
        return ok

    def _remove_icon(self):
        if not self.hwnd:
            return
        try:
            nid = NOTIFYICONDATAW()
            nid.cbSize = ctypes.sizeof(NOTIFYICONDATAW)
            nid.hWnd = self.hwnd
            nid.uID = 1
            ctypes.windll.shell32.Shell_NotifyIconW(NIM_DELETE, ctypes.byref(nid))
        except Exception:
            pass
        self.icon_added = False

    def run(self):
        try:
            user32 = ctypes.windll.user32
            kernel32 = ctypes.windll.kernel32
            kernel32.GetCurrentThreadId.restype = wintypes.DWORD
            self.thread_id = kernel32.GetCurrentThreadId()
            hinstance = self._register_class()
            self.hwnd = user32.CreateWindowExW(
                0, CLASS_NAME, CLASS_NAME, 0, 0, 0, 0, 0,
                None, None, hinstance, None)
            if not self.hwnd:
                raise OSError(kernel32.GetLastError(), "CreateWindowExW failed")
            self._hicon = self._load_icon()
            self._add_icon()
        except Exception as exc:
            self.error = exc
            self.icon_added = False
        finally:
            self._ready.set()

        if self.hwnd and self.icon_added:
            msg = MSG()
            user32 = ctypes.windll.user32
            while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
                user32.TranslateMessage(ctypes.byref(msg))
                user32.DispatchMessageW(ctypes.byref(msg))

        self._remove_icon()
        try:
            if self.hwnd:
                ctypes.windll.user32.DestroyWindow(self.hwnd)
        except Exception:
            pass
        self.hwnd = None
        try:
            if self._hicon:
                ctypes.windll.user32.DestroyIcon(self._hicon)
        except Exception:
            pass
        self._hicon = None
