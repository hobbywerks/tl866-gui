"""Keep one copy of the app running.

The first copy listens on a local socket. A copy started later finds it, asks it to
bring its window to the front, and quits. Two copies would fight over the programmer.
"""
import os
import tempfile

from PySide6.QtNetwork import QLocalServer, QLocalSocket

APP_ID = "io.github.hobbywerks.tl866-gui"


def _socket_path() -> str:
    runtime = os.environ.get("XDG_RUNTIME_DIR")
    flatpak_id = os.environ.get("FLATPAK_ID")
    if runtime and flatpak_id:
        # shared by every instance of the same Flatpak app
        d = os.path.join(runtime, "app", flatpak_id)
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
        self.window = None

    def already_running(self) -> bool:
        """True if another copy answered; it has been asked to show its window."""
        sock = QLocalSocket()
        sock.connectToServer(self.path)
        if not sock.waitForConnected(500):
            return False
        token = os.environ.get("XDG_ACTIVATION_TOKEN", "")
        sock.write(f"raise {token}\n".encode())
        sock.waitForBytesWritten(500)
        sock.disconnectFromServer()
        return True

    def listen(self, window):
        self.window = window
        self.server = QLocalServer()
        if not self.server.listen(self.path):
            # left over from a copy that crashed: nobody answered, so take it over
            QLocalServer.removeServer(self.path)
            self.server.listen(self.path)
        self.server.newConnection.connect(self._on_connection)

    def _on_connection(self):
        while self.server.hasPendingConnections():
            sock = self.server.nextPendingConnection()
            sock.readyRead.connect(lambda s=sock: self._on_message(s))
            sock.disconnected.connect(sock.deleteLater)

    def _on_message(self, sock):
        msg = bytes(sock.readAll()).decode(errors="ignore").strip()
        if not msg.startswith("raise") or self.window is None:
            return
        token = msg[5:].strip()
        if token:
            # lets Wayland compositors (KDE, GNOME) bring the window forward
            os.environ["XDG_ACTIVATION_TOKEN"] = token
        w = self.window
        if w.isMinimized():
            w.showNormal()
        w.show()
        w.raise_()
        w.activateWindow()
