"""Pelando: comunidade de ofertas; cada card informa loja, preço e "temperatura" (votos)."""
from __future__ import annotations

import html
import re

from .. import normalize as N
from ..models import Offer
from .base import Collector

CARD = re.compile(
    r'<h3[^>]*><a href="(?P<url>[^"]+)" data-deal-id="(?P<id>[^"]+)" data-inactive="(?P<inactive>\w+)"[^>]*>'
    r"(?P<title>.*?)</a></h3>(?P<rest>.*?)(?=<h3|\Z)", re.S)


class PelandoCollector(Collector):
    name = "pelando"

    def collect(self, http, max_terms=None):
        out, seen = [], set()
        for url in self.cfg.get("urls", ["https://www.pelando.com.br/recentes"]):
            t = http.get_text(url)
            if not t:
                continue
            for o in self.parse(t):
                if o.listing_id not in seen:
                    seen.add(o.listing_id)
                    out.append(o)
        return out

    @staticmethod
    def parse(t: str):
        res = []
        for m in CARD.finditer(t):
            if m.group("inactive") == "true":
                continue  # oferta expirada
            rest = m.group("rest")[:6000]
            pm = re.search(r"_deal-card-stamp[^>]*><small>R\$</small>([\d\.,]+)", rest)
            sm = re.search(r"Vendido por </span><a[^>]*>([^<]+)</a>", rest)
            if not pm or not sm:
                continue
            price = N.parse_brl(pm.group(1))
            if not price:
                continue
            tm = re.search(r"data-temperature-level[^>]*>.*?<span>(-?\d+)", rest, re.S)
            res.append(Offer(
                source="pelando", store=html.unescape(sm.group(1)).strip(),
                title=html.unescape(re.sub(r"<[^>]+>", "", m.group("title"))).strip(),
                price=price, url=m.group("url"), listing_id=m.group("id"),
                first_party=None, via_aggregator=True,
                community_score=float(tm.group(1)) if tm else None,
            ))
        return res
