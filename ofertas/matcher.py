"""Identifica o mesmo produto em lojas diferentes (EAN > código do modelo > semelhança do título)."""
from __future__ import annotations

import hashlib
import json

from . import normalize as N

# Palavras que diferenciam versões de preço bem diferente (S24 vs S24 Ultra)
VARIANT_WORDS = {"ultra", "plus", "pro", "max", "fe", "lite", "mini", "se", "neo", "air", "prime",
                 "edge", "slim", "x", "s", "ti", "super", "xt", "duplex", "inverse", "side", "french"}
SPEC_KEYS = ("storage", "ram", "litros", "pol", "kg", "btus", "qtd")


def specs_compatible(a: dict, b: dict) -> bool:
    for k in SPEC_KEYS:
        if k in a and k in b and a[k] != b[k]:
            return False
    if ("qtd" in a) != ("qtd" in b):
        return False
    return True


def similarity(tok_a: set, spec_a: dict, tok_b: set, spec_b: dict) -> float:
    if not specs_compatible(spec_a, spec_b):
        return 0.0
    diff = tok_a ^ tok_b
    if diff & VARIANT_WORDS:
        return 0.0
    # números no título (S24 vs S23, 4060 vs 4070) precisam bater
    nums_a = {t for t in tok_a if any(c.isdigit() for c in t)}
    nums_b = {t for t in tok_b if any(c.isdigit() for c in t)}
    if nums_a and nums_b and nums_a != nums_b:
        return 0.0
    score = N.jaccard(tok_a, tok_b)
    inter = len(tok_a & tok_b)
    if inter >= 3 and inter / min(len(tok_a), len(tok_b)) >= 0.9:
        score = max(score, 0.8)
    if ("storage" in spec_a) != ("storage" in spec_b):
        score -= 0.1
    return score


def resolve(db, offer, threshold: float = 0.75) -> str:
    brand = offer.brand
    cat = offer.category
    specs = N.extract_specs(offer.title)
    code = N.model_code(offer.title)
    tokens = N.identity_tokens(offer.title, brand)

    if offer.ean:
        p = db.product_by_ean(offer.ean)
        if p:
            return p["key"]

    if code:
        key = f"mc:{code}"
        if specs.get("qtd"):
            key += f":x{specs['qtd']}"
        db.upsert_product(key, brand, cat, offer.title, tokens, specs, code, offer.ean)
        return key

    best_key, best = None, 0.0
    for p in db.candidates(brand, cat):
        s = similarity(tokens, specs, set(json.loads(p["tokens"] or "[]")), json.loads(p["specs"] or "{}"))
        if s > best:
            best_key, best = p["key"], s
    if best_key and best >= threshold:
        return best_key

    raw = json.dumps([brand, cat, sorted(tokens), specs], sort_keys=True)
    key = "sig:" + hashlib.sha1(raw.encode()).hexdigest()[:14]
    db.upsert_product(key, brand, cat, offer.title, tokens, specs, None, offer.ean)
    return key
