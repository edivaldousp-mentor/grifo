"""Acesso HTTP isolado em uma interface, para que os conectores possam ser testados sem rede."""
from __future__ import annotations
import shutil
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Protocol

USER_AGENT = "Mozilla/5.0 (Grifo/1.0.0-beta; uso academico/analitico)"


class Http(Protocol):
    def head(self, url: str) -> dict | None: ...
    def download(self, url: str, dest: Path) -> None: ...


class UrllibHttp:
    def __init__(self, retries: int = 4, timeout: int = 120):
        self.retries, self.timeout = retries, timeout

    def _open(self, url: str, method: str = "GET"):
        req = urllib.request.Request(url, method=method, headers={"User-Agent": USER_AGENT})
        return urllib.request.urlopen(req, timeout=self.timeout)

    def head(self, url: str) -> dict | None:
        """ETag, Last-Modified e Content-Length; None se o recurso não existe (404)."""
        try:
            with self._open(url, "HEAD") as r:
                return {"etag": r.headers.get("ETag"),
                        "last_modified": r.headers.get("Last-Modified"),
                        "content_length": r.headers.get("Content-Length")}
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return None
            raise

    def download(self, url: str, dest: Path) -> None:
        last = None
        for tentativa in range(1, self.retries + 1):
            try:
                with self._open(url) as r, open(dest, "wb") as f:
                    shutil.copyfileobj(r, f, length=1024 * 1024)
                return
            except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
                last = e
                if isinstance(e, urllib.error.HTTPError) and e.code in (403, 404):
                    raise
                time.sleep(5 * tentativa)
        raise RuntimeError(f"Download falhou após {self.retries} tentativas: {last}")
