"""Mercado Livre pela API oficial (gratuita, exige cadastro de um aplicativo em developers.mercadolivre.com.br).

Sem ML_CLIENT_ID/ML_CLIENT_SECRET o coletor fica desligado: o site bloqueia leitura automatizada
e a API recusa chamadas sem token.
"""
from __future__ import annotations

import logging
import os
import time
from urllib.parse import quote

from ..models import Offer
from .base import Collector

log = logging.getLogger(__name__)
API = "https://api.mercadolibre.com"


class MercadoLivreCollector(Collector):
    name = "mercadolivre"

    def __init__(self, cfg, terms):
        super().__init__(cfg, terms)
        self._token = None
        self._token_exp = 0.0

    def _auth(self, http):
        if self._token and time.time() < self._token_exp - 60:
            return {"Authorization": f"Bearer {self._token}"}
        cid, sec = os.getenv("ML_CLIENT_ID"), os.getenv("ML_CLIENT_SECRET")
        if not cid or not sec:
            return None
        try:
            r = http.s.post(f"{API}/oauth/token", timeout=20, data={
                "grant_type": "client_credentials", "client_id": cid, "client_secret": sec})
            j = r.json()
        except Exception as e:  # noqa: BLE001
            log.warning("ML: falha ao obter token: %s", e)
            return None
        if "access_token" not in j:
            log.warning("ML: token recusado: %s", j.get("message") or j)
            return None
        self._token, self._token_exp = j["access_token"], time.time() + int(j.get("expires_in", 21600))
        return {"Authorization": f"Bearer {self._token}"}

    def collect(self, http, max_terms=None):
        h = self._auth(http)
        if not h:
            log.info("ML: sem credenciais (ML_CLIENT_ID/ML_CLIENT_SECRET); pulando")
            return []
        out = []
        for term in self.next_terms(max_terms):
            for page in range(self.pages):
                j = http.get_json(f"{API}/sites/MLB/search?q={quote(term)}&offset={page * 50}&limit=50", headers=h)
                if not j or not j.get("results"):
                    break
                for it in j["results"]:
                    if it.get("condition") != "new":
                        continue
                    seller = it.get("seller") or {}
                    out.append(Offer(
                        source="mercadolivre", store="Mercado Livre", title=it.get("title") or "",
                        price=float(it["price"]), list_price=it.get("original_price"),
                        url=it.get("permalink") or "", listing_id=it["id"],
                        seller_id=str(seller.get("id")) if seller.get("id") else None,
                        seller_name=seller.get("nickname"), first_party=False,
                        seller_info={"official_store": bool(it.get("official_store_id"))},
                    ))
        return out

    def enrich(self, offer, http):
        h = self._auth(http)
        if not h or not offer.seller_id:
            return
        u = http.get_json(f"{API}/users/{offer.seller_id}", headers=h)
        if not u:
            return
        rep = u.get("seller_reputation") or {}
        tx = rep.get("transactions") or {}
        ratings = tx.get("ratings") or {}
        offer.seller_name = u.get("nickname") or offer.seller_name
        offer.seller_info.update({
            "level_id": rep.get("level_id"),
            "power_seller": rep.get("power_seller_status"),
            "transactions": tx.get("completed") or tx.get("total"),
            "negative_ratio": ratings.get("negative"),
            "registration_date": u.get("registration_date"),
        })
