"""Keep one copy of the app running.

The first copy listens on a Unix socket. A copy started later finds it, asks it to
bring its window to the front, and quits. Two copies would fight over the programmer.

Plain Python sockets with a QSocketNotifier are used rather than QtNetwork, which
needs Kerberos libraries that the Flatpak runtime doesn't include.
"""
import os
import socket
import tempfile

from PySide6.QtCore import QSocketNotifier


def _socket_path() -> str:
    runtime = os.environ.get("XDG_RUNTIME_DIR")
    flatpak_id = os.environ.get("FLATPAK_ID")
    if runtime and flatpak_id:
        d = os.path.join(runtime, "app", flatpak_id)   # shared by every copy of the Flatpak
    elif runtime:
        d = runtime
    else:
        d = tempfile.gettempdir()
    try:
        os.makedirs(d, exist_ok=True)
    except OSError:
        d = tempfile.gettempdir()
    return os.path.join(d, f"tl866-gui-{os.getuid()}.sock")


class SingleInstance:
    def __init__(self):
        self.path = _socket_path()
        self.server = None
        self.notifier = None
        self.window = None

    def already_running(self) -> bool:
        """True if another copy answered; it has been asked to show its window."""
        s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        s.settimeout(0.5)
        try:
            s.connect(self.path)
            token = os.environ.get("XDG_ACTIVATION_TOKEN", "")
            s.sendall(f"raise {token}\n".encode())
            return True
        except OSError:
            return False          # nobody listening (no socket, or one left by a crash)
        finally:
            s.close()

    def listen(self, window):
        self.window = window
        try:
            os.unlink(self.path)  # nobody answered already_running(), so any file is stale
        except OSError:
            pass
        try:
            srv = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            srv.bind(self.path)
            srv.listen(4)
            srv.setblocking(False)
        except OSError:
            return                # can't listen: the app still works, just without the check
        self.server = srv
        self.notifier = QSocketNotifier(srv.fileno(), QSocketNotifier.Read)
        self.notifier.activated.connect(self._on_connection)

    def close(self):
        if self.server:
            self.notifier.setEnabled(False)
            self.server.close()
            self.server = None
            try:
                os.unlink(self.path)
            except OSError:
                pass

    def _on_connection(self, *_):
        try:
            conn, _addr = self.server.accept()
        except OSError:
            return
        msg = b""
        conn.settimeout(0.5)
        try:
            while not msg.endswith(b"\n"):
                part = conn.recv(256)
                if not part:
                    break
                msg += part
        except OSError:
            pass
        finally:
            conn.close()
        msg = msg.decode(errors="ignore").strip()
        if msg.startswith("raise"):
            self._raise(msg[5:].strip())

    def _raise(self, token: str):
        w = self.window
        if w is None:
            return
        if token:
            os.environ["XDG_ACTIVATION_TOKEN"] = token   # lets Wayland bring the window forward
        if w.isMinimized():
            w.showNormal()
        w.show()
        w.raise_()
        w.activateWindow()
