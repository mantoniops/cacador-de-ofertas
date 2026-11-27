from __future__ import annotations

import logging
from urllib.parse import quote

from ..models import Offer
from .base import Collector

log = logging.getLogger(__name__)
API = "https://servicespub.prod.api.aws.grupokabum.com.br/catalog/v2/products?query={q}&page_size={size}&page_number={page}"


class KabumCollector(Collector):
    name = "kabum"

    def collect(self, http, max_terms=None):
        out = []
        for term in self.next_terms(max_terms):
            for page in range(1, self.pages + 1):
                j = http.get_json(API.format(q=quote(term), size=self.cfg.get("page_size", 100), page=page))
                if not j or not j.get("data"):
                    break
                for p in j["data"]:
                    o = self._parse(p)
                    if o:
                        out.append(o)
                if page >= (j.get("meta", {}).get("total_pages_count") or 1):
                    break
        return out

    @staticmethod
    def _parse(p):
        a = p.get("attributes") or {}
        if not a.get("available"):
            return None
        prices = [a.get("price_with_discount"), a.get("price")]
        flash = a.get("offer") or {}
        if isinstance(flash, dict):
            prices += [flash.get("price_with_discount"), flash.get("price")]
        prices = [float(x) for x in prices if isinstance(x, (int, float)) and x > 0]
        if not prices:
            return None
        mk = a.get("marketplace") or {}
        is_mk = bool(a.get("is_marketplace"))
        return Offer(
            source="kabum",
            store="KaBuM",
            title=a.get("title") or "",
            price=min(prices),
            list_price=a.get("old_price") or None,
            url=f"https://www.kabum.com.br/produto/{p['id']}",
            listing_id=str(p["id"]),
            seller_id=str(mk.get("seller_id")) if is_mk and mk.get("seller_id") else None,
            seller_name=(mk.get("seller_name") if is_mk else "KaBuM"),
            first_party=not is_mk,
            seller_info=({"cnpj": mk.get("cnpj"), "pj": mk.get("seller_sale_pj"), "company": mk.get("company"),
                          "uf": mk.get("state")} if is_mk else {}),
            brand=(a.get("manufacturer") or {}).get("name"),
            condition_hint="vitrine" if a.get("is_openbox") else None,
            rating=a.get("score_of_ratings"),
            rating_count=a.get("number_of_ratings"),
        )
