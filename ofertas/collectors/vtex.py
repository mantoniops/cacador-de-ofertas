"""Lojas VTEX (muitas lojas oficiais de marcas: Brastemp, Consul, Electrolux, Motorola...)."""
from __future__ import annotations

from urllib.parse import quote

from ..models import Offer
from .base import Collector


class VtexCollector(Collector):
    def __init__(self, cfg, terms):
        super().__init__(cfg, terms)
        self.base = cfg["base_url"].rstrip("/")
        self.store = cfg["name"]
        self.name = f"vtex:{self.store.lower().replace(' ', '')}"

    def collect(self, http, max_terms=None):
        out = []
        step = 50
        for term in self.next_terms(max_terms):
            for page in range(self.pages):
                f, t = page * step, page * step + step - 1
                url = f"{self.base}/api/catalog_system/pub/products/search?ft={quote(term)}&_from={f}&_to={t}"
                j = http.get_json(url)
                if not j:
                    break
                for p in j:
                    out.extend(self._parse(p))
                if len(j) < step:
                    break
        return out

    def _parse(self, p):
        res = []
        for it in p.get("items") or []:
            best = None
            for s in it.get("sellers") or []:
                co = s.get("commertialOffer") or {}
                if not co.get("IsAvailable") or not co.get("Price"):
                    continue
                if best is None or co["Price"] < best[1]["Price"]:
                    best = (s, co)
            if not best:
                continue
            s, co = best
            first = str(s.get("sellerId")) == "1"  # seller "1" na VTEX = a própria loja
            name = it.get("nameComplete") or p.get("productName") or ""
            res.append(Offer(
                source=self.name,
                store=self.store,
                title=name,
                price=float(co["Price"]),
                list_price=float(co.get("ListPrice") or 0) or None,
                url=p.get("link") or f"{self.base}/{p.get('linkText')}/p",
                listing_id=f"{it.get('itemId')}:{s.get('sellerId')}",
                seller_id=str(s.get("sellerId")),
                seller_name=s.get("sellerName"),
                first_party=bool(first),
                ean=(it.get("ean") or None),
                brand=p.get("brand"),
            ))
        return res
