from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Any


@dataclass
class Offer:
    """Uma oferta vista em uma fonte (loja ou agregador)."""

    source: str                 # coletor que achou (kabum, vtex:brastemp, pelando...)
    store: str                  # loja onde se compra (KaBuM, Magalu, Amazon...)
    title: str
    price: float                # preço efetivo (menor preço à vista: Pix/boleto)
    url: str
    listing_id: str             # id único do anúncio dentro da fonte
    list_price: float | None = None   # "de R$ X" anunciado (só informativo, NÃO usado como referência)
    seller_id: str | None = None
    seller_name: str | None = None
    first_party: bool | None = None   # True = vendido pela própria loja
    seller_info: dict[str, Any] = field(default_factory=dict)
    ean: str | None = None
    brand: str | None = None
    available: bool = True
    condition_hint: str | None = None  # "vitrine", "usado"... quando a fonte informa
    rating: float | None = None
    rating_count: int | None = None
    via_aggregator: bool = False
    community_score: float | None = None  # temperatura/curtidas no agregador
    shipping: float = 0.0
    collected_at: float = field(default_factory=time.time)

    # preenchidos pelo pipeline
    category: str | None = None
    condition: str = "novo"
    is_accessory: bool = False
    head_ok: bool = False      # a categoria é o núcleo do título (não um complemento)
    product_key: str | None = None

    @property
    def uid(self) -> str:
        return f"{self.source}:{self.listing_id}"

    @property
    def effective_price(self) -> float:
        return round(self.price + (self.shipping or 0.0), 2)
