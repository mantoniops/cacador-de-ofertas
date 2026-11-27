"""Confiabilidade da loja e do vendedor (0 a 100), com os motivos de cada ponto."""
from __future__ import annotations

import json
import logging
import re
import time
from dataclasses import dataclass, field
from datetime import date

from . import normalize as N

log = logging.getLogger(__name__)


@dataclass
class Trust:
    score: int
    label: str
    reasons: list[str] = field(default_factory=list)
    store_known: bool = True


def store_base(store: str, cfg: dict) -> tuple[int | None, str | None]:
    s = N.clean(store)
    best = (None, None)
    for name, spec in cfg["stores"].items():
        for alias in [name] + spec.get("aliases", []):
            a = N.clean(alias)
            if s == a or re.search(r"\b" + re.escape(a) + r"\b", s):
                if best[0] is None or len(a) > len(best[1] or ""):
                    best = (spec["score"], name)
    return best[0], best[1]


def cnpj_lookup(db, http, seller_key: str, cnpj: str, cache_days: int = 30) -> dict | None:
    cnpj = re.sub(r"\D", "", cnpj or "")
    if len(cnpj) != 14:
        return None
    row = db.seller(seller_key)
    if row and row["cnpj"] == cnpj and row["cnpj_checked_at"] and time.time() - row["cnpj_checked_at"] < cache_days * 86400:
        return json.loads(row["cnpj_data"]) if row["cnpj_data"] else None
    data = http.get_json(f"https://brasilapi.com.br/api/cnpj/v1/{cnpj}")
    slim = None
    if isinstance(data, dict) and data.get("cnpj"):
        slim = {k: data.get(k) for k in ("razao_social", "nome_fantasia", "descricao_situacao_cadastral",
                                          "data_inicio_atividade", "uf", "capital_social", "porte")}
    if row:
        db.save_cnpj(seller_key, cnpj, slim)
    return slim


def _years_since(iso: str | None) -> float | None:
    try:
        d = date.fromisoformat(iso[:10])
    except (TypeError, ValueError):
        return None
    return (date.today() - d).days / 365.25


def evaluate(offer, db, http, cfg: dict) -> Trust:
    reasons: list[str] = []
    base, store_name = store_base(offer.store, cfg)
    if base is None:
        if not cfg.get("allow_unknown_stores", False):
            return Trust(0, "loja fora da lista", [f"loja '{offer.store}' não está na lista de lojas confiáveis"], False)
        base, store_name = cfg.get("unknown_store_score", 30), offer.store
        reasons.append("loja desconhecida")

    seller_key = f"{N.clean(offer.store)}|{offer.seller_id or N.clean(offer.seller_name or '') or '1p'}"
    db.touch_seller(seller_key, offer.store, offer.seller_id, offer.seller_name, offer.uid, offer.seller_info)
    row = db.seller(seller_key)

    if offer.first_party:
        score = base
        reasons.append(f"vendido pela própria {store_name}")
    elif offer.first_party is None:
        score = base - cfg.get("unknown_seller_penalty", 15)
        reasons.append("vendedor não identificado na fonte (pode ser parceiro do marketplace)")
    else:
        score = cfg.get("marketplace_base", 45)
        reasons.append(f"vendedor parceiro: {offer.seller_name or offer.seller_id}")
        info = offer.seller_info or {}

        # CNPJ na Receita (BrasilAPI, gratuito)
        if info.get("cnpj"):
            c = cnpj_lookup(db, http, seller_key, info["cnpj"])
            if c:
                sit = (c.get("descricao_situacao_cadastral") or "").upper()
                if sit == "ATIVA":
                    score += 15
                    reasons.append("CNPJ ativo na Receita")
                else:
                    score -= 40
                    reasons.append(f"CNPJ com situação {sit or 'desconhecida'}")
                age = _years_since(c.get("data_inicio_atividade"))
                if age is not None:
                    if age >= 5:
                        score += 15
                    elif age >= 2:
                        score += 10
                    elif age >= 1:
                        score += 3
                    elif age < 0.5:
                        score -= 15
                    reasons.append(f"empresa aberta há {age:.1f} ano(s)")
        if info.get("pj") is False:
            score -= 10
            reasons.append("vendedor pessoa física")
        elif info.get("pj"):
            score += 5

        # reputação na plataforma (ex.: Mercado Livre)
        level = info.get("level_id") or ""
        level_pts = {"5_green": 20, "4_light_green": 10, "3_yellow": -5, "2_orange": -20, "1_red": -35}
        if level in level_pts:
            score += level_pts[level]
            reasons.append(f"reputação na plataforma: {level}")
        power = (info.get("power_seller") or "").lower()
        if power in ("platinum", "gold", "silver"):
            score += {"platinum": 10, "gold": 7, "silver": 3}[power]
            reasons.append(f"MercadoLíder {power}")
        tx = info.get("transactions")
        if isinstance(tx, int):
            score += 10 if tx >= 1000 else (3 if tx >= 200 else (-10 if tx < 50 else 0))
            reasons.append(f"{tx} vendas concluídas")
        neg = info.get("negative_ratio")
        if isinstance(neg, (int, float)) and neg > 0.05:
            score -= 10
            reasons.append(f"{neg:.0%} de avaliações negativas")
        if info.get("official_store"):
            score += 20
            reasons.append("loja oficial da marca no marketplace")

        # histórico que o próprio agente acumulou sobre o vendedor
        if row:
            days = (time.time() - row["first_seen"]) / 86400
            n_list = len(json.loads(row["listings"] or "[]"))
            if days >= 30:
                score += 10
            elif days >= 7:
                score += 3
            elif days < 1:
                score -= 5
            if n_list >= 20:
                score += 5
            reasons.append(f"visto pelo agente há {days:.0f} dia(s), em {n_list} anúncio(s)")
        score = min(score, base + 5)  # parceiro não vale mais que a plataforma

    if offer.rating_count and offer.rating_count >= 50 and (offer.rating or 0) >= 4.3:
        score += 3
        reasons.append(f"produto com {offer.rating_count} avaliações (nota {offer.rating})")
    if offer.via_aggregator and offer.community_score:
        if offer.community_score >= cfg.get("community_hot", 300):
            score += 5
            reasons.append(f"comunidade aprovou ({offer.community_score:.0f})")
        elif offer.community_score < 0:
            score -= 10
            reasons.append("comunidade rejeitou a oferta")

    score = max(0, min(100, int(score)))
    label = "alta" if score >= 80 else "média" if score >= 60 else "baixa"
    return Trust(score, label, reasons)
