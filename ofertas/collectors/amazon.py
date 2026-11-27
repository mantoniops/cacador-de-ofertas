"""Amazon Brasil (página de busca). Melhor esforço: a Amazon limita acessos automatizados."""
from __future__ import annotations

import html
import re
from urllib.parse import quote

from .. import normalize as N
from ..models import Offer
from .base import Collector

SPLIT = 'data-component-type="s-search-result"'


def _txt(s: str) -> str:
    s = re.sub(r"<script.*?</script>|<style.*?</style>", " ", s, flags=re.S)
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", s))).strip()


class AmazonCollector(Collector):
    name = "amazon"

    def collect(self, http, max_terms=None):
        out = []
        for term in self.next_terms(max_terms):
            for page in range(1, self.pages + 1):
                t = http.get_text(f"https://www.amazon.com.br/s?k={quote(term)}&page={page}")
                if not t or "captcha" in t.lower()[:20000]:
                    break
                out.extend(self.parse_search(t))
        return out

    @staticmethod
    def parse_search(t: str):
        res = []
        parts = t.split(SPLIT)
        for i in range(1, len(parts)):
            head = parts[i - 1][-600:]
            m = re.findall(r'data-asin="([A-Z0-9]{10})"', head)
            if not m:
                continue
            asin = m[-1]
            b = parts[i]
            tm = re.search(r'<h2[^>]*aria-label="([^"]+)"', b) or re.search(r"<h2[^>]*>(.*?)</h2>", b, re.S)
            pm = re.search(r'<span class="a-price"[^>]*>\s*<span class="a-offscreen">([^<]+)<', b)
            if not tm or not pm:
                continue
            title = _txt(tm.group(1))
            price = N.parse_brl(html.unescape(pm.group(1)))
            if not price:
                continue
            lm = re.search(r'a-text-price[^>]*>\s*<span class="a-offscreen">([^<]+)<', b)
            rm = re.search(r"(\d,\d) de 5 estrelas", b)
            cm = re.search(r'aria-label="([\d\.]+) avalia', b)
            res.append(Offer(
                source="amazon", store="Amazon", title=title, price=price,
                list_price=N.parse_brl(html.unescape(lm.group(1))) if lm else None,
                url=f"https://www.amazon.com.br/dp/{asin}", listing_id=asin,
                first_party=None,  # a busca não mostra quem vende: confirmado em enrich()
                rating=float(rm.group(1).replace(",", ".")) if rm else None,
                rating_count=int(cm.group(1).replace(".", "")) if cm else None,
            ))
        return res

    def enrich(self, offer, http):
        t = http.get_text(offer.url)
        if not t:
            return
        i = t.find("offer-display-features")
        if i < 0:
            i = t.find("merchantInfoFeature")
        block = _txt(t[i:i + 6000]) if i >= 0 else ""
        m = re.search(r"Vendido por\s+(.{2,60}?)(?:\s{2,}|\s+Devolu|\s+Pagamento|\s+Embalagem|$)", block)
        if not m:
            return
        seller = m.group(1).strip()
        offer.seller_name = seller
        offer.first_party = "amazon" in seller.lower()
        if not offer.first_party:
            sm = re.search(r'seller=([A-Z0-9]{10,16})', t)
            offer.seller_id = sm.group(1) if sm else seller
