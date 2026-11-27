"""Promobit: comunidade que publica ofertas de todas as lojas (inclusive Magalu, Casas Bahia, ML)."""
from __future__ import annotations

import json
import re

from ..models import Offer
from .base import Collector

ND = re.compile(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', re.S)


class PromobitCollector(Collector):
    name = "promobit"

    def collect(self, http, max_terms=None):
        out, seen = [], set()
        for url in self.cfg.get("urls", ["https://www.promobit.com.br/promocoes/recentes/"]):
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
        m = ND.search(t)
        if not m:
            return []
        pp = json.loads(m.group(1)).get("props", {}).get("pageProps", {})
        offers = list((pp.get("serverOffers") or {}).get("offers") or []) + list(pp.get("serverFeaturedOffers") or [])
        res = []
        for o in offers:
            price = o.get("offerPrice")
            if not price or o.get("offerStatusName") not in (None, "APPROVED"):
                continue
            store = o.get("storeName") or ""
            if store.lower() == "promobit":  # posts editoriais, não ofertas
                continue
            r = o.get("ratings") or {}
            community = (o.get("offerLikes") or 0) * 10 + (r.get("amazing", 0) * 3 + r.get("great", 0) * 2 - r.get("bad", 0) * 5) * 10
            res.append(Offer(
                source="promobit", store=store, title=o.get("offerTitle") or "",
                price=float(price), list_price=o.get("offerOldPrice") or None,
                url=f"https://www.promobit.com.br/oferta/{o.get('offerSlug')}/",
                listing_id=str(o.get("offerId")), first_party=None, via_aggregator=True,
                community_score=community,
                seller_info={"coupon": o.get("offerCoupon")} if o.get("offerCoupon") else {},
            ))
        return res
