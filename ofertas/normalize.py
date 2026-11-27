"""Limpeza de títulos: categoria, acessório, condição, marca, especificações e código do modelo."""
from __future__ import annotations

import re
import unicodedata

BRANDS = [
    "apple", "samsung", "motorola", "xiaomi", "redmi", "poco", "realme", "oppo", "honor", "huawei",
    "asus", "acer", "lenovo", "dell", "hp", "positivo", "vaio", "lg", "sony", "philips", "philco",
    "tcl", "aoc", "multilaser", "britania", "mondial", "electrolux", "brastemp", "consul", "midea",
    "panasonic", "arno", "oster", "black+decker", "walita", "cadence", "suggar", "fischer", "esmaltec",
    "atlas", "continental", "gree", "elgin", "springer", "daikin", "fujitsu", "hisense", "semp",
    "nvidia", "amd", "intel", "gigabyte", "msi", "zotac", "galax", "pny", "palit", "pcyes", "sapphire",
    "kingston", "crucial", "corsair", "western digital", "wd", "seagate", "sandisk", "adata", "xpg",
    "lexar", "teamgroup", "redragon", "logitech", "razer", "hyperx", "jbl", "edifier", "anker",
    "nintendo", "microsoft", "xbox", "playstation", "amazon", "kindle", "echo", "garmin", "amazfit",
    "mallory", "wap", "karcher", "electrolux", "tramontina", "dako", "itatiaia", "venax", "ge",
]

BRAND_SET = set(BRANDS) | {"apple", "xiaomi", "western digital", "adata"}

COLORS = {
    "preto", "preta", "branco", "branca", "prata", "cinza", "azul", "verde", "rosa", "roxo", "roxa",
    "vermelho", "vermelha", "dourado", "dourada", "grafite", "inox", "titanio", "natural", "lilas",
    "amarelo", "amarela", "bege", "marrom", "laranja", "black", "white", "silver", "gray", "grey",
    "blue", "green", "gold", "midnight", "starlight", "graphite", "platinum", "evolution", "titanium",
    "escuro", "claro", "meia", "noite", "estelar", "creme", "cor",
}

NOISE = {
    "de", "da", "do", "das", "dos", "com", "e", "em", "a", "o", "as", "os", "para", "pra", "por", "sem",
    "the", "and", "with", "novo", "nova", "original", "lacrado", "lacrada", "oficial", "garantia",
    "oferta", "promocao", "black", "friday", "frete", "gratis", "lancamento", "nf", "nota", "fiscal",
    "envio", "imediato", "pronta", "entrega", "versao", "global", "nacional", "anatel", "homologado",
    "smartphone", "celular", "telefone", "notebook", "laptop", "geladeira", "refrigerador", "tv",
    "smart", "televisao", "monitor", "tela", "polegadas", "pol", "led", "processador", "placa", "video",
    "ram", "memoria", "armazenamento", "interno", "interna", "ssd", "hd", "dual", "chip", "5g", "4g",
    "wifi", "bluetooth", "android", "ios", "windows", "home", "x", "127v", "220v", "110v", "bivolt",
    "volts", "v", "frost", "free", "unidade", "un", "cm", "camera", "mp", "bateria", "mah", "nfc", "ia",
    "ai", "geracao", "gen", "full", "uhd", "4k", "8k", "qled", "oled", "hz", "hdmi", "usb", "tipo", "c",
    "modelo", "cozinha", "casa", "intel", "core", "amd", "ryzen", "nvidia", "geforce",
}

# Palavras que, se aparecem ANTES da palavra da categoria, indicam acessório/peça.
ACCESSORY_WORDS = [
    "capa", "capinha", "pelicula", "case", "suporte", "cabo", "carregador", "fonte para", "controle remoto",
    "peca", "pecas", "motoventilador", "prateleira", "porta latas", "porta ovos", "filtro", "borracha",
    "gaxeta", "resistencia", "placa eletronica", "placa de potencia", "tampa", "gaveta", "puxador",
    "adesivo", "skin", "bolsa", "mochila", "alca", "pulseira", "dock", "hub", "adaptador", "lente",
    "protetor", "mangueira", "valvula", "termostato", "compressor", "dobradica", "pe nivelador",
    "cesto", "bandeja", "jarra", "copo", "reparo", "kit reparo", "botao", "knob", "sensor", "bomba",
    "chicote", "display para", "tela para", "touch para", "bateria para", "flex", "carcaca", "aro",
    "cooler para", "dissipador para", "pasta termica", "suporte de parede", "suporte articulado",
    "cartao presente", "gift card", "assinatura", "garantia estendida", "seguro",
    "jogo", "game para", "controle", "headset", "volante", "carregador de", "base para", "stand",
    "protecao", "kit limpeza", "limpador", "refil", "placa", "condensador", "evaporador", "organizador",
    "conector", "modulo", "tubo", "calha", "motor", "ventilador", "trava", "fechadura", "lampada",
    "timer", "interruptor", "chave", "cooler", "cesta", "forma de gelo", "escorredor", "vedacao",
    "kit de pecas", "manual", "etiqueta", "capacitor", "rele", "fusivel", "agitador", "polia", "correia",
]

# Palavras que podem vir antes da palavra da categoria sem descaracterizar o produto
PREFIX_OK = {
    "smart", "console", "novo", "nova", "oferta", "promocao", "black", "friday", "pre", "venda",
    "lancamento", "combo", "kit", "celular", "smartphone", "forno", "eletrico", "eletrica", "apple",
    "gamer", "portatil", "inteligente", "super", "mega", "hd", "galaxy", "sony", "playstation", "xbox",
}

CONDITIONS = [
    ("recondicionado", r"\brecondicionad[oa]s?\b|\brefurbished\b|\brenewed\b|\bremanufaturad"),
    ("usado", r"\busad[oa]s?\b|\bseminov[oa]s?\b|\bsemi-nov[oa]\b|\bpre-?owned\b"),
    ("vitrine", r"\bvitrine\b|\bopen ?box\b|\bmostru[aá]rio\b|\bembalagem danificada\b|\bavariad"),
    ("defeito", r"\bdefeito\b|\bpara retirada de pecas\b|\bsucata\b|\bno estado\b"),
    ("importado", r"\bimportad[oa]\b|\bversao global\b|\bglobal version\b|\bchines\b"),
]

MODEL_CODE_RE = re.compile(r"\b(?=[a-z0-9\-]*[a-z])(?=[a-z0-9\-]*\d)[a-z0-9][a-z0-9\-]{3,17}[a-z0-9]\b")
# Códigos de componentes que NÃO identificam o produto (ex.: o "RTX 4060" de um notebook)
COMPONENT_RE = re.compile(
    r"^(i[3579]-?\d{4,5}[a-z]{0,2}|r[3579]-?\d{4}[a-z]{0,2}|rtx-?\d{4}|gtx-?\d{3,4}|rx-?\d{3,4}[a-z]{0,2}|"
    r"ddr\d|lpddr\d[a-z]?|gddr\d[a-z]?|pcie\d?|m2|nvme|wifi\d[a-z]?|usb\d|hdmi\d|bt\d|"
    r"\d+(gb|tb|mb|mah|w|hz|mp|l|lts|kg|v|pol|cm|mm|ghz|mhz|btus?|k)|"
    r"sd\d+|snapdragon|dimensity\d*|helio[a-z]?\d+|exynos\d+|a\d{2}-?bionic|m\d(pro|max)?|"
    r"\d+x\d+|\d+a|\d+p|full-?hd|ultra-?hd|wi-fi\d?|c\d{2,}|ip6\d|a\d{4}|sm\d+)$"
)


def strip_accents(s: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKD", s) if not unicodedata.combining(c))


def clean(s: str) -> str:
    s = strip_accents(s or "").lower()
    s = s.replace("”", '"').replace("″", '"').replace("''", '"')
    return re.sub(r"\s+", " ", s).strip()


def parse_brl(text: str | None) -> float | None:
    """'R$ 2.549,00' -> 2549.0"""
    if not text:
        return None
    t = re.sub(r"[^\d,\.]", "", str(text))
    if not t:
        return None
    if "," in t:
        t = t.replace(".", "").replace(",", ".")
    elif t.count(".") > 1 or re.search(r"\.\d{3}$", t):
        t = t.replace(".", "")
    try:
        return float(t)
    except ValueError:
        return None


def detect_condition(title: str, hint: str | None = None) -> str:
    if hint:
        return hint
    t = clean(title)
    for name, pat in CONDITIONS:
        if re.search(pat, t):
            return name
    return "novo"


def detect_category(title: str, categories: dict) -> tuple[str | None, int]:
    """Retorna (categoria, posição da palavra-chave) pela palavra-chave que aparece primeiro no título."""
    t = clean(title)
    best: tuple[str | None, int] = (None, 10**9)
    for cat, spec in categories.items():
        if any(re.search(r"\b" + re.escape(clean(kw)) + r"\b", t) for kw in spec.get("exclude", [])):
            continue
        for kw in spec.get("keywords", []):
            # "galaxy s" deve casar com "galaxy s24": após a palavra-chave só não pode vir letra
            m = re.search(r"\b" + re.escape(clean(kw)) + r"(?![a-z])", t)
            if m and m.start() < best[1]:
                best = (cat, m.start())
    return best


def _strip_prefix(t: str) -> str:
    """Remove prefixos de anúncio: '[BLACK FRIDAY] ', 'Oferta: ', 'PRÉ-VENDA - '."""
    t = re.sub(r"^(\s*(\[[^\]]*\]|\([^)]*\)|[a-z\- ]{0,20}:)\s*)+", "", t)
    return re.sub(r"^(aparelho|forno|kit) de ", "", t)


def is_accessory(title: str, cat_pos: int) -> bool:
    t = clean(title)
    for w in ACCESSORY_WORDS:
        m = re.search(r"\b" + re.escape(w) + r"\b", t)
        if m and m.start() < cat_pos:
            return True
    # "... para iPhone 15", "compatível com Galaxy"
    if re.search(r"\bcompativel (com|para)\b|\bp/ ?\w", t):
        return True
    if cat_pos >= 10**9:
        return False
    # "Organizador de Geladeira", "Conector de Celular": a categoria é complemento, não o produto
    return bool(re.search(r"\b(para|de|da|do|com)\b", _strip_prefix(t[:cat_pos])))


def head_ok(title: str, cat_pos: int) -> bool:
    """True se a palavra da categoria é o núcleo do título (início, ou logo após marca/prefixo)."""
    t = clean(title)
    if cat_pos >= 10**9:
        return False
    words = re.findall(r"[a-z0-9\+]+", _strip_prefix(t[:cat_pos]))
    brand_toks = {w for b in BRANDS for w in b.split()}
    return len(words) <= 3 and all(w in PREFIX_OK or w in brand_toks for w in words)


def detect_brand(title: str, given: str | None = None) -> str | None:
    if given:
        b = clean(given)
        return {"redmi": "xiaomi", "poco": "xiaomi", "wd": "western digital", "xpg": "adata"}.get(b, b)
    t = " " + clean(title) + " "
    found = None
    pos = 10**9
    for b in BRANDS:
        m = re.search(r"(?<![a-z0-9])" + re.escape(b) + r"(?![a-z0-9])", t)
        if m and m.start() < pos:
            found, pos = b, m.start()
    if found in ("redmi", "poco"):
        return "xiaomi"
    if found == "iphone":
        return "apple"
    if found is None and re.search(r"\b(iphone|ipad|macbook|airpods|apple watch)\b", t):
        return "apple"
    return {"wd": "western digital", "xpg": "adata"}.get(found, found)


def extract_specs(title: str) -> dict:
    """Especificações numéricas que mudam o preço (armazenamento, RAM, litros, polegadas...)."""
    t = clean(title)
    specs: dict = {}
    sizes = [(float(n.replace(",", ".")), u) for n, u in re.findall(r"(\d+(?:[\.,]\d+)?)\s?(tb|gb)\b", t)]
    gbs = sorted({int(n * 1024) if u == "tb" else int(n) for n, u in sizes})
    ram_m = re.search(r"(\d+)\s?gb\s?(?:de\s)?(?:ram|memoria ram|lpddr|ddr)", t) or re.search(r"\bram\s?(\d+)\s?gb", t)
    if ram_m:
        specs["ram"] = int(ram_m.group(1))
    storage = [g for g in gbs if g >= 32 and g != specs.get("ram")]
    if storage:
        specs["storage"] = max(storage)
    elif gbs and "ram" not in specs and len(gbs) == 1:
        specs["storage"] = gbs[0]
    m = re.search(r"(\d{2,4})\s?(?:l|litros|lts)\b", t)
    if m:
        specs["litros"] = int(m.group(1))
    m = re.search(r"(\d{2}(?:[\.,]\d)?)\s?(?:\"|pol\b|polegadas|”)", t)
    if m:
        specs["pol"] = float(m.group(1).replace(",", "."))
    m = re.search(r"(\d{1,2})\s?kg\b", t)
    if m:
        specs["kg"] = int(m.group(1))
    m = re.search(r"(\d{4,5})\s?btus?\b", t)
    if m:
        specs["btus"] = int(m.group(1))
    m = re.search(r"\b(\d{2,3})\s?(?:un|unidades|pecas|pcs|pack)\b|\bkit (?:com )?(\d{1,3})\b|\b(\d{1,3})\s?x\s", t)
    if m:
        q = int(next(g for g in m.groups() if g))
        if 1 < q <= 100:
            specs["qtd"] = q
    return specs


def model_code(title: str) -> str | None:
    """Código do fabricante (ex.: BRE66AK, SM-S921B, ANV15-52-96AQ). Usa o último candidato do título."""
    t = clean(title)
    t = re.sub(r"(\d)\s?(gb|tb|l|w|v|hz|mah|mp|pol)\b", r"\1\2", t)
    cands = []
    for m in MODEL_CODE_RE.finditer(t):
        tok = m.group(0)
        flat = tok.replace("-", "")
        if COMPONENT_RE.match(flat) or COMPONENT_RE.match(tok):
            continue
        letters = sum(c.isalpha() for c in flat)
        digits = sum(c.isdigit() for c in flat)
        if letters < 2 or digits < 2 or len(flat) < 5:
            continue
        cands.append(flat)
    return cands[-1] if cands else None


def identity_tokens(title: str, brand: str | None) -> set[str]:
    t = clean(title)
    t = re.sub(r"\bwindows \d+\w*|\b\d+a? geracao\b|\b\d+ª\b|\bandroid \d+\b|\bios \d+\b", " ", t)
    t = re.sub(r"(\d+(?:[\.,]\d+)?)\s?(gb|tb|l|litros|lts|kg|btus?|w|hz|mah|mp|pol|polegadas|\")", " ", t)
    toks = re.findall(r"[a-z0-9]+", t)
    out = set()
    for tok in toks:
        if tok in NOISE or tok in COLORS or len(tok) < 2 and not tok.isdigit():
            continue
        if brand and tok == brand.replace(" ", ""):
            continue
        out.add(tok)
    # limita a frase de identificação aos primeiros termos relevantes (títulos longos têm descrição)
    ordered = list(dict.fromkeys(w for w in toks if w in out))
    return set(ordered[:8])


def jaccard(a: set, b: set) -> float:
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)
