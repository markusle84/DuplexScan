from __future__ import annotations

import logging
import threading
from collections.abc import Callable
from pathlib import Path

from pyftpdlib.authorizers import DummyAuthorizer
from pyftpdlib.handlers import FTPHandler
from pyftpdlib.servers import FTPServer

from .config import Paths, Settings
from .network import detect_host_ip

log = logging.getLogger(__name__)


def _make_handler(callback: Callable[[Path], None]) -> type[FTPHandler]:
    class Handler(FTPHandler):
        def on_file_received(self, file: str) -> None:
            try:
                callback(Path(file))
            except Exception:
                log.exception("FTP-Datei konnte nicht übergeben werden: %s", file)

    return Handler


class FtpServer:
    def __init__(self, paths: Paths, settings: Settings, on_file: Callable[[Path], None]):
        self.paths = paths
        self.settings = settings
        self.on_file = on_file
        self.address: str | None = None
        self._server: FTPServer | None = None
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        authorizer = DummyAuthorizer()
        authorizer.add_user(
            self.settings.ftp_user,
            self.settings.ftp_password,
            str(self.paths.ftp),
            perm="elradfmwMT",
        )
        handler = _make_handler(self.on_file)
        handler.authorizer = authorizer
        handler.passive_ports = range(
            self.settings.pasv_min_port,
            self.settings.pasv_max_port + 1,
        )
        handler.masquerade_address = self._resolve_pasv_address()
        handler.banner = "DuplexScan FTP bereit"
        handler.timeout = 300
        self.address = handler.masquerade_address
        self._server = FTPServer(("0.0.0.0", self.settings.ftp_port), handler)
        self._thread = threading.Thread(
            target=self._serve,
            name="ftp-server",
            daemon=True,
        )
        self._thread.start()
        log.info(
            "FTP-Server auf Port %s gestartet (PASV %s-%s, Adresse %s)",
            self.settings.ftp_port,
            self.settings.pasv_min_port,
            self.settings.pasv_max_port,
            handler.masquerade_address or "automatisch",
        )

    def _serve(self) -> None:
        server = self._server
        if server is None:
            return
        try:
            server.serve_forever(timeout=1.0)
        except (OSError, RuntimeError):
            # close_all() beendet den IOLoop; das ist beim Neustart normal.
            pass

    def stop(self) -> None:
        server = self._server
        self._server = None
        if server is not None:
            server.close_all()
        thread = self._thread
        if thread is not None and thread.is_alive():
            thread.join(timeout=3)

    @property
    def running(self) -> bool:
        return self._server is not None

    def _resolve_pasv_address(self) -> str | None:
        if self.settings.pasv_address:
            return self.settings.pasv_address
        return detect_host_ip()
