"""Single instance and command line → daemon calls on Windows (Linux uses D-Bus)."""

from __future__ import annotations

import getpass
from typing import Callable

from PySide6.QtCore import QCoreApplication
from PySide6.QtNetwork import QLocalServer, QLocalSocket

SERVER = f"emojify-{getpass.getuser()}"


def call(method: str) -> bool:
    """Send `method` to the running instance. False if there is none."""
    if QCoreApplication.instance() is None:
        QCoreApplication([])
    sock = QLocalSocket()
    sock.connectToServer(SERVER)
    if not sock.waitForConnected(300):
        return False
    sock.write(method.encode() + b"\n")
    sock.flush()
    sock.waitForBytesWritten(1000)
    sock.disconnectFromServer()
    return True


def serve(handler: Callable[[str], None]) -> QLocalServer | None:
    """Listen for commands; None if another instance already does."""
    if call("Ping"):
        return None
    QLocalServer.removeServer(SERVER)  # stale socket from a crashed instance
    server = QLocalServer()
    server.setSocketOptions(QLocalServer.SocketOption.UserAccessOption)
    if not server.listen(SERVER):
        return None

    def connection() -> None:
        sock = server.nextPendingConnection()

        def ready() -> None:
            while sock.canReadLine():
                method = bytes(sock.readLine()).decode(errors="replace").strip()
                if method and method != "Ping":
                    handler(method)

        sock.readyRead.connect(ready)
        sock.disconnected.connect(sock.deleteLater)

    server.newConnection.connect(connection)
    return server
