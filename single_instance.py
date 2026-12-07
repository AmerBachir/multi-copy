# -*- coding: utf-8 -*-
"""نسخة واحدة فقط + تمرير أوامر سطر الأوامر للنسخة العاملة (Socket مدمج في بايثون)."""

import json
import os
import queue
import socket
import threading

DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 51273


class SingleInstance:
    def __init__(self, name="multi-copy", incoming=None, host=DEFAULT_HOST, port=DEFAULT_PORT):
        self.name = name
        self.incoming = incoming if incoming is not None else queue.Queue()
        self.host = host
        self.port = int(port)
        self.sock = None
        self._stop = threading.Event()
        self._thread = None

    def acquire(self, args=None, cwd=None):
        """يعيد True للنسخة الأساسية. إذا كانت نسخة تعمل، يرسل الأوامر لها ويعيد False."""
        payload = {"args": list(args or []), "cwd": cwd or os.getcwd(), "name": self.name}
        server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        try:
            server.bind((self.host, self.port))
            server.listen(8)
            server.settimeout(0.5)
            self.sock = server
            self._thread = threading.Thread(
                target=self._serve, daemon=True, name="SingleInstanceServer")
            self._thread.start()
            return True
        except OSError:
            try:
                server.close()
            except Exception:
                pass
            self._forward(payload)
            return False

    def _forward(self, payload):
        try:
            with socket.create_connection((self.host, self.port), timeout=1.0) as client:
                client.sendall(json.dumps(payload, ensure_ascii=False).encode("utf-8"))
        except OSError:
            pass

    def _serve(self):
        while not self._stop.is_set():
            try:
                conn, _addr = self.sock.accept()
            except socket.timeout:
                continue
            except OSError:
                break
            with conn:
                try:
                    data = b""
                    conn.settimeout(1.0)
                    while len(data) < 1024 * 1024:
                        chunk = conn.recv(65536)
                        if not chunk:
                            break
                        data += chunk
                        if b"\n" in chunk:
                            break
                    if data:
                        payload = json.loads(data.decode("utf-8"))
                        self.incoming.put(payload)
                except Exception:
                    continue

    def stop(self):
        self._stop.set()
        if self.sock:
            try:
                self.sock.close()
            except Exception:
                pass
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=1.0)
