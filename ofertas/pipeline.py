"""Uma rodada do agente: coletar -> filtrar -> identificar -> registrar -> pontuar -> verificar vendedor -> alertar."""
from __future__ import annotations

import logging
import math
import time
from collections import Counter

from . import matcher, trust
from . import normalize as N
from .scoring import build_baseline, score, tier_rank

log = logging.getLogger(__name__)


def price_bucket(price: float) -> int:
    """Faixas de 5%: só realerta o mesmo produto/loja se o preço cair mais ~5%."""
    return int(math.floor(math.log(max(price, 1.0)) / math.log(1.05)))


def classify(o, cfg) -> str | None:
    """Preenche categoria/condição/marca. Retorna o motivo do descarte, ou None se a oferta segue."""
    if not o.title or o.price <= 0:
        return "sem título/preço"
    cat, pos = N.detect_category(o.title, cfg["categories"])
    if not cat:
        return "fora das categorias"
    o.category = cat
    if N.is_accessory(o.title, pos):
        o.is_accessory = True
        return "acessório/peça"
    o.head_ok = N.head_ok(o.title, pos)
    o.condition = N.detect_condition(o.title, o.condition_hint)
    if o.condition not in cfg["filters"]["allowed_conditions"]:
        return f"condição: {o.condition}"
    o.brand = N.detect_brand(o.title, o.brand)
    return None


def run_cycle(cfg, db, http, collectors, notifier, dry_run=False, max_terms=None, force=False) -> dict:
    t0 = time.time()
    offers = []
    by_source = {}
    for c in collectors:
        c.last_run = db.get_state(f"last_run:{c.name}", c.last_run)
        c._term_cursor = db.get_state(f"cursor:{c.name}", 0) % max(1, len(c.terms))
        if not (force or c.due()):
            continue
        try:
            got = c.collect(http, max_terms=max_terms)
        except Exception:  # noqa: BLE001 — uma fonte com erro não derruba as outras
            log.exception("coletor %s falhou", c.name)
            got = []
        c.last_run = time.time()
        db.set_state(f"last_run:{c.name}", c.last_run)
        db.set_state(f"cursor:{c.name}", c._term_cursor)
        log.info("%-22s %4d ofertas", c.name, len(got))
        for o in got:
            by_source[o.source] = c
        offers.extend(got)

    drops = Counter()
    kept = []
    for o in offers:
        why = classify(o, cfg)
        if why:
            drops[why.split(":")[0]] += 1
            continue
        o.product_key = matcher.resolve(db, o, cfg["matching"]["threshold"])
        prev = db.last_price(o.uid)
        db.record(o)
        kept.append((o, prev))
    db.commit()

    bcfg, scfg, tcfg, acfg = cfg["baseline"], cfg["scoring"], cfg["trust"], cfg["alerts"]
    now = time.time()
    stats = Counter(coletadas=len(offers), registradas=len(kept))
    sent_this_cycle = set()
    for o, (prev_price, prev_seen) in kept:
        rows = db.history(o.product_key, now - bcfg["window_days"] * 86400)
        atm = db.all_time_min(o.product_key, o.uid, now - bcfg["exclude_own_recent_hours"] * 3600)
        base = build_baseline(rows, o.uid, bcfg, atm, now)
        # o "mínimo plausível" só vale para título claro de produto principal com marca conhecida
        floor = cfg["categories"][o.category].get("floor") if (o.head_ok and o.brand in N.BRAND_SET) else None
        s = score(o.effective_price, base, scfg, floor, prev_price, prev_seen, now)
        if tier_rank(s.tier) < tier_rank(acfg["min_tier"]):
            continue
        stats[f"candidata_{s.tier}"] += 1

        dedupe = f"{o.product_key}|{N.clean(o.store)}"
        bucket = price_bucket(o.effective_price)
        if dedupe in sent_this_cycle or db.already_alerted(dedupe, bucket):
            continue

        col = by_source.get(o.source)
        if col:
            try:
                col.enrich(o, http)
            except Exception:  # noqa: BLE001
                log.exception("enrich falhou para %s", o.uid)
        tr = trust.evaluate(o, db, http, tcfg)
        if not tr.store_known:
            stats["loja_nao_confiavel"] += 1
            continue
        scam = bool(s.discount and s.discount >= tcfg["scam_discount"] and tr.score < tcfg["min_score"])
        if scam and not acfg.get("send_scam_warnings", False):
            stats["golpe_provavel_suprimido"] += 1
            log.info("golpe provável suprimido: %s | %s | %s", o.title[:60], o.store, o.url)
            continue
        if tr.score < tcfg["min_score"] and not scam:
            stats["vendedor_pouco_confiavel"] += 1
            continue

        if notifier.send(o, s, base, tr, scam):
            stats["alertas"] += 1
            sent_this_cycle.add(dedupe)
            if not dry_run:
                db.save_alert(dedupe, bucket, s.tier, {"uid": o.uid, "price": o.effective_price})
    db.commit()
    stats.update({f"descartada_{k}": v for k, v in drops.items()})
    stats["segundos"] = int(time.time() - t0)
    log.info("rodada: %s", dict(stats))
    return dict(stats)
