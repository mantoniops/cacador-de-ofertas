from __future__ import annotations

from .amazon import AmazonCollector
from .kabum import KabumCollector
from .mercadolivre import MercadoLivreCollector
from .pelando import PelandoCollector
from .promobit import PromobitCollector
from .vtex import VtexCollector


def build(cfg: dict) -> list:
    src = cfg["sources"]
    terms = cfg["search_terms"]
    out = []
    if src.get("kabum", {}).get("enabled"):
        out.append(KabumCollector(src["kabum"], terms))
    for store in src.get("vtex", {}).get("stores", []):
        if store.get("enabled", True) and src["vtex"].get("enabled"):
            out.append(VtexCollector({**src["vtex"], **store}, terms))
    if src.get("amazon", {}).get("enabled"):
        out.append(AmazonCollector(src["amazon"], terms))
    if src.get("mercadolivre", {}).get("enabled"):
        out.append(MercadoLivreCollector(src["mercadolivre"], terms))
    if src.get("promobit", {}).get("enabled"):
        out.append(PromobitCollector(src["promobit"], terms))
    if src.get("pelando", {}).get("enabled"):
        out.append(PelandoCollector(src["pelando"], terms))
    return out
