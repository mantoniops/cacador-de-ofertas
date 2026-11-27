"""Compara o preço com a mediana do mercado (não com o "de R$ X") e classifica a oferta."""
from __future__ import annotations

import statistics
import time
from dataclasses import dataclass, field

TIERS = ("nada", "boa", "excelente", "bug")


@dataclass
class Baseline:
    median: float | None
    mad: float | None
    n: int
    stores: int
    days: int
    source: str            # "historico", "mercado_atual" ou "sem_referencia"
    all_time_min: float | None = None


@dataclass
class Score:
    tier: str
    discount: float | None          # 1 - preço/mediana
    robust_z: float | None          # (mediana - preço) / (1.4826*MAD)
    below_min: bool
    reasons: list[str] = field(default_factory=list)
    bug_signals: list[str] = field(default_factory=list)
    confidence: str = "baixa"


def build_baseline(rows, current_uid: str, cfg: dict, all_time_min: float | None, now: float | None = None) -> Baseline:
    """rows: menor preço por (anúncio, dia). Exclui os dias recentes do próprio anúncio avaliado,
    para que a queda que estamos avaliando não contamine a referência."""
    now = now or time.time()
    excl = now - cfg.get("exclude_own_recent_hours", 48) * 3600
    vals, stores, days = [], set(), set()
    for r in rows:
        if r["uid"] == current_uid and r["ts"] >= excl:
            continue
        vals.append(float(r["price"]))
        stores.add(r["store"])
        days.add(r["day"])
    if not vals:
        return Baseline(None, None, 0, 0, 0, "sem_referencia", all_time_min)
    med = statistics.median(vals)
    mad = statistics.median([abs(v - med) for v in vals])
    enough_hist = len(vals) >= cfg.get("min_observations", 5) and len(days) >= cfg.get("min_days", 3)
    enough_market = len(stores) >= cfg.get("min_stores_current", 3)
    if enough_hist:
        src = "historico"
    elif enough_market:
        src = "mercado_atual"
    else:
        src = "sem_referencia"
    return Baseline(med, mad, len(vals), len(stores), len(days), src, all_time_min)


def _near(ratio: float, target: float, tol: float = 0.15) -> bool:
    return abs(ratio / target - 1) <= tol


def score(price: float, base: Baseline, cfg: dict, category_floor: float | None = None,
          prev_price: float | None = None, prev_seen: float | None = None, now: float | None = None) -> Score:
    now = now or time.time()
    t = cfg["tiers"]
    reasons: list[str] = []
    bug: list[str] = []

    # sinais de bug que independem do histórico
    if prev_price and prev_seen and now - prev_seen <= 36 * 3600 and price <= prev_price * (1 - t["sudden_drop"]):
        bug.append(f"queda súbita de {1 - price / prev_price:.0%} no mesmo anúncio em menos de 36h")
    if category_floor and price < category_floor * t.get("floor_factor", 0.5):
        bug.append(f"preço abaixo do mínimo plausível da categoria (R$ {category_floor:,.0f})")

    if base.median is None or base.source == "sem_referencia":
        # Sem referência de mercado, o sinal confiável é o PRÓPRIO anúncio: visto há pouco a R$ X, agora a <= 40% disso
        own_drop = bool(prev_price and prev_seen and now - prev_seen <= 36 * 3600
                        and price <= prev_price * (1 - t["bug_discount"]))
        # "mínimo plausível da categoria": desligado por padrão (gera falso positivo com peças e itens baratos)
        below_floor = bool(t.get("floor_bug", False) and category_floor
                           and price < category_floor * t.get("floor_factor", 0.5))
        if base.median is not None and price >= base.median * (1 - t["excellent_discount"]):
            below_floor = own_drop = False
        tier = "bug" if (own_drop or below_floor) else "nada"
        if base.median is not None:
            reasons.append(f"referência fraca ({base.n} obs., {base.stores} loja(s))")
        return Score(tier, None if base.median is None else 1 - price / base.median, None, False,
                     reasons, bug, "baixa")

    disc = 1 - price / base.median
    spread = 1.4826 * base.mad if base.mad else base.median * 0.03  # sem variação: assume 3%
    z = (base.median - price) / max(spread, base.median * 0.01)
    below_min = base.all_time_min is not None and price < base.all_time_min

    ratio = base.median / price if price > 0 else 0
    if _near(ratio, 10) or _near(ratio, 100):
        bug.append(f"preço ~1/{round(ratio):d} da mediana (erro de vírgula/dígito?)")
    if disc >= t["bug_discount"]:
        bug.append(f"{disc:.0%} abaixo da mediana")

    reasons.append(f"{disc:.0%} abaixo da mediana de R$ {base.median:,.2f} ({base.n} obs., {base.stores} loja(s), {base.days} dia(s))")
    if below_min:
        reasons.append(f"abaixo do menor preço já visto (R$ {base.all_time_min:,.2f})")

    if bug and disc >= t["excellent_discount"]:
        tier = "bug"
    elif disc >= t["excellent_discount"] and z >= t["excellent_z"]:
        tier = "excelente"
    elif disc >= t["good_discount"] and z >= t["good_z"] and (below_min or not t.get("good_requires_new_min", True)):
        tier = "boa"
    else:
        tier = "nada"

    conf = "alta" if base.source == "historico" and base.stores >= 2 else "média"
    return Score(tier, disc, z, below_min, reasons, bug, conf)


def tier_rank(tier: str) -> int:
    return TIERS.index(tier) if tier in TIERS else 0
