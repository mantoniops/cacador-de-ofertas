from __future__ import annotations

import logging
import time

log = logging.getLogger(__name__)


class Collector:
    name = "base"

    def __init__(self, cfg: dict, terms: list[str]):
        self.cfg = cfg
        self.terms = list(cfg.get("terms") or terms)
        self.interval = cfg.get("interval_minutes", 60) * 60
        self.pages = cfg.get("pages", 1)
        self.last_run = 0.0
        self._term_cursor = 0

    def due(self) -> bool:
        return time.time() - self.last_run >= self.interval

    def next_terms(self, limit: int | None) -> list[str]:
        """Rodízio de termos: cada rodada cobre um pedaço, sem sobrecarregar a loja."""
        if not limit or limit >= len(self.terms):
            return self.terms
        out = [self.terms[(self._term_cursor + i) % len(self.terms)] for i in range(limit)]
        self._term_cursor = (self._term_cursor + limit) % len(self.terms)
        return out

    def collect(self, http, max_terms: int | None = None) -> list:
        raise NotImplementedError

    def enrich(self, offer, http) -> None:
        """Busca detalhes extras (ex.: quem vende) só para candidatos a alerta."""
        return None
