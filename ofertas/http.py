"""Cliente HTTP educado: limite de ritmo por site, novas tentativas e backoff."""
from __future__ import annotations

import logging
import random
import threading
import time
from urllib.parse import urlparse

import requests

log = logging.getLogger(__name__)

UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/130.0 Safari/537.36"
)


class Http:
    def __init__(self, min_delay: float = 2.0, timeout: float = 25.0, retries: int = 2):
        self.s = requests.Session()
        self.s.headers.update({"User-Agent": UA, "Accept-Language": "pt-BR,pt;q=0.9,en;q=0.5"})
        self.min_delay = min_delay
        self.timeout = timeout
        self.retries = retries
        self._last: dict[str, float] = {}
        self._blocked_until: dict[str, float] = {}
        self._lock = threading.Lock()

    def _wait(self, host: str) -> None:
        with self._lock:
            last = self._last.get(host, 0.0)
            delay = self.min_delay + random.uniform(0, self.min_delay / 2)
            sleep = last + delay - time.time()
            if sleep > 0:
                time.sleep(sleep)
            self._last[host] = time.time()

    def blocked(self, url: str) -> bool:
        return self._blocked_until.get(urlparse(url).netloc, 0) > time.time()

    def get(self, url: str, **kw) -> requests.Response | None:
        host = urlparse(url).netloc
        if self.blocked(url):
            log.debug("pulando %s (site em pausa por bloqueio)", host)
            return None
        for attempt in range(self.retries + 1):
            self._wait(host)
            try:
                r = self.s.get(url, timeout=self.timeout, **kw)
            except requests.RequestException as e:
                log.warning("erro de rede em %s: %s", host, e)
                time.sleep(3 * (attempt + 1))
                continue
            if r.status_code in (200, 206):
                return r
            if r.status_code in (403, 429, 503):
                # sinal de limitação/bloqueio: dá um tempo para o site
                pause = 600 * (attempt + 1)
                log.warning("%s respondeu %s; pausando o site por %ds", host, r.status_code, pause)
                self._blocked_until[host] = time.time() + pause
                return None
            if r.status_code == 404:
                return None
            time.sleep(3 * (attempt + 1))
        return None

    def get_json(self, url: str, **kw):
        r = self.get(url, **kw)
        if r is None:
            return None
        try:
            return r.json()
        except ValueError:
            log.warning("resposta não-JSON de %s", url)
            return None

    def get_text(self, url: str, **kw) -> str | None:
        r = self.get(url, **kw)
        if r is None:
            return None
        r.encoding = r.encoding if r.encoding and r.encoding.lower() != "iso-8859-1" else "utf-8"
        return r.text
