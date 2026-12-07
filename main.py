# -*- coding: utf-8 -*-
"""نقطة تشغيل برنامج النسخ المتعدد — 10 عناصر."""

import os
import queue
import sys
import tkinter as tk

from cli_commands import process_cli
from gui import MultiCopyApp
from single_instance import SingleInstance

SINGLE_INSTANCE_PORT = 51273


def main(argv=None):
    args = list(sys.argv[1:] if argv is None else argv)
    cwd = os.getcwd()
    hidden = "--hidden" in args

    incoming = queue.Queue()
    instance = SingleInstance("multi-copy", incoming=incoming, port=SINGLE_INSTANCE_PORT)
    if not instance.acquire(args=args, cwd=cwd):
        return 0

    root = tk.Tk()
    if hidden:
        root.withdraw()
    app = MultiCopyApp(root)

    process_cli(app, args, cwd=cwd, show=not hidden, from_startup=True)

    def process_incoming():
        if app._destroyed:
            return
        try:
            while True:
                payload = incoming.get_nowait()
                payload_args = payload.get("args", []) if isinstance(payload, dict) else []
                payload_cwd = payload.get("cwd", cwd) if isinstance(payload, dict) else cwd
                payload_hidden = "--hidden" in [str(a) for a in payload_args]
                process_cli(
                    app, payload_args, cwd=payload_cwd,
                    show=not payload_hidden, from_startup=False)
        except queue.Empty:
            pass
        if not app._destroyed:
            root.after(300, process_incoming)

    root.after(300, process_incoming)
    try:
        root.mainloop()
    finally:
        instance.stop()
        app._destroyed = True
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
