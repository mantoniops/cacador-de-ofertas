"""Testes das regras centrais. Rodar: python -m unittest discover -s tests -v"""
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from ofertas import matcher, normalize as N, trust  # noqa: E402
from ofertas.db import DB  # noqa: E402
from ofertas.models import Offer  # noqa: E402
from ofertas.pipeline import classify, price_bucket, run_cycle  # noqa: E402
from ofertas.scoring import build_baseline, score  # noqa: E402

CFG = yaml.safe_load((ROOT / "config.yaml").read_text(encoding="utf-8"))
DAY = 86400


def rows(prices, stores=None, start=None, uid_prefix="x"):
    """Cria linhas de histórico: um ponto por dia, alternando lojas."""
    start = start or time.time() - 40 * DAY
    stores = stores or ["A", "B", "C"]
    out = []
    for i, p in enumerate(prices):
        st = stores[i % len(stores)]
        out.append({"uid": f"{uid_prefix}{st}", "store": st, "day": f"d{i}", "price": p, "ts": start + i * DAY})
    return out


class TestNormalize(unittest.TestCase):
    def test_parse_brl(self):
        self.assertEqual(N.parse_brl("R$\xa02.549,00"), 2549.0)
        self.assertEqual(N.parse_brl("15,10"), 15.10)
        self.assertEqual(N.parse_brl("1.299"), 1299.0)

    def test_category_and_accessory(self):
        cats = CFG["categories"]
        for title, cat, acc in [
            ("Geladeira Brastemp Frost Free Inverse 500 Litros Inox BRE66AK", "geladeira", False),
            ("Prateleira de Porta para Geladeira Brastemp - W10616024", "geladeira", True),
            ("Capa Capinha Silicone para iPhone 15 Pro", "smartphone", True),
            ("Película de Vidro 3D Galaxy S24", "smartphone", True),
            ("Smartphone Samsung Galaxy S24 256GB 8GB RAM Preto", "smartphone", False),
            ("Jogo EA Sports FC 25 PS5", "console", True),
            ("Notebook Gamer Acer Nitro V15, Intel Core i9-13900H, 16GB RAM, SSD 512GB, RTX 4060", "notebook", False),
            ("Fone de Ouvido Xiaomi Redmi Buds 6", "fone", False),
            ("TV Box 4K Android", None, False),
            # falsos positivos reais da 1ª rodada
            ("Condensador com Tubo Calha Geladeira Electrolux", "geladeira", True),
            ("Organizador de Geladeira Electrolux Experience 0,7L", "geladeira", True),
            ("Conector De Celular Para Carga Motorola Moto G Xt1033", "smartphone", True),
            ("Placa Potência Geladeira Electrolux - RFE38", "geladeira", True),
            ("Console para Máquina de Lavar Brastemp - W11372394", "lava_roupas", True),
            ("Console PlayStation 5 Slim 1TB Edição Digital", "console", False),
            # produtos legítimos que não podem cair no filtro
            ("Apple iPhone 15 (128 GB) - Preto", "smartphone", False),
            ("Placa de Vídeo RTX 4060 Gigabyte Windforce 8GB", "placa_de_video", False),
            ("Aparelho de Ar Condicionado Split Inverter LG 12000 BTUs", "ar_condicionado", False),
            ("[BLACK FRIDAY] Smart TV Samsung 55\" Crystal UHD 4K", "tv", False),
            ("Máquina de Lavar Brastemp 12kg", "lava_roupas", False),
        ]:
            c, pos = N.detect_category(title, cats)
            self.assertEqual(c, cat, title)
            if c:
                self.assertEqual(N.is_accessory(title, pos), acc, title)

    def test_condition(self):
        self.assertEqual(N.detect_condition("iPhone 13 128GB Recondicionado"), "recondicionado")
        self.assertEqual(N.detect_condition("Notebook Dell Seminovo"), "usado")
        self.assertEqual(N.detect_condition("Geladeira Consul Nova"), "novo")

    def test_specs_and_model(self):
        s = N.extract_specs("Smartphone Samsung Galaxy S24 256GB 8GB RAM")
        self.assertEqual(s.get("storage"), 256)
        self.assertEqual(s.get("ram"), 8)
        self.assertEqual(N.model_code("Geladeira Brastemp 500 Litros Inox - BRE66AK"), "bre66ak")
        self.assertEqual(N.model_code("Notebook Acer Nitro V15 i9-13900H 16GB RTX 4060 - ANV15-52-96AQ"), "anv155296aq")
        self.assertIsNone(N.model_code("Smartphone Samsung Galaxy S24 256GB"))


class TestMatcher(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = DB(Path(self.tmp.name) / "t.db")

    def tearDown(self):
        self.db.conn.close()
        self.tmp.cleanup()

    def _key(self, title, store="A"):
        o = Offer(source="t", store=store, title=title, price=1000, url="u", listing_id=title)
        classify(o, CFG)
        return matcher.resolve(self.db, o)

    def test_same_product_across_stores(self):
        a = self._key("Smartphone Samsung Galaxy S24 256GB 8GB RAM Preto")
        b = self._key("Celular Samsung Galaxy S24 5G 256GB Cinza", "B")
        self.assertEqual(a, b)

    def test_variants_differ(self):
        a = self._key("Smartphone Samsung Galaxy S24 256GB")
        self.assertNotEqual(a, self._key("Smartphone Samsung Galaxy S24 Ultra 256GB"))
        self.assertNotEqual(a, self._key("Smartphone Samsung Galaxy S24 128GB"))
        self.assertNotEqual(a, self._key("Smartphone Samsung Galaxy S23 256GB"))


class TestScoring(unittest.TestCase):
    sc = CFG["scoring"]
    bc = CFG["baseline"]

    def base(self, prices, **kw):
        return build_baseline(rows(prices), "novo", self.bc, kw.get("atm", min(prices)))

    def test_uses_median_not_list_price(self):
        b = self.base([1000, 1010, 990, 1005, 2000, 995])  # um "de R$ 2000" isolado não move a mediana
        self.assertAlmostEqual(b.median, 1002.5)
        self.assertEqual(b.source, "historico")

    def test_normal_price_is_nothing(self):
        b = self.base([1000, 1010, 990, 1005, 995, 1000])
        self.assertEqual(score(960, b, self.sc).tier, "nada")

    def test_good_and_excellent(self):
        b = self.base([1000, 1010, 990, 1005, 995, 1000])
        self.assertEqual(score(720, b, self.sc).tier, "boa")
        self.assertEqual(score(580, b, self.sc).tier, "excelente")

    def test_bug_decimal_error(self):
        b = self.base([3899, 3950, 3920, 3880, 3999, 3900])
        s = score(389.90, b, self.sc, category_floor=1300)
        self.assertEqual(s.tier, "bug")
        self.assertTrue(any("1/10" in x for x in s.bug_signals))

    def test_own_recent_drop_excluded(self):
        now = time.time()
        r = rows([1000, 1000, 1000, 1000, 1000, 1000])
        r.append({"uid": "alvo", "store": "A", "day": "hoje", "price": 300, "ts": now - 3600})
        b = build_baseline(r, "alvo", self.bc, 1000, now)
        self.assertEqual(b.median, 1000)

    def test_no_reference_only_own_listing_drop(self):
        b = build_baseline([], "x", self.bc, None)
        # preço baixo sozinho (peça, item barato) não basta sem referência
        self.assertEqual(score(390, b, self.sc, category_floor=1300).tier, "nada")
        # o mesmo anúncio visto há 1h a R$ 4.000 e agora a R$ 399: bug
        s = score(399, b, self.sc, category_floor=1300, prev_price=4000, prev_seen=time.time() - 3600)
        self.assertEqual(s.tier, "bug")
        # queda comum de 30% no anúncio não é bug
        self.assertEqual(score(2800, b, self.sc, prev_price=4000, prev_seen=time.time() - 3600).tier, "nada")

    def test_sudden_drop(self):
        b = self.base([1000, 1010, 990, 1005, 995, 1000])
        s = score(450, b, self.sc, prev_price=1000, prev_seen=time.time() - 3600)
        self.assertEqual(s.tier, "bug")


class TestTrust(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = DB(Path(self.tmp.name) / "t.db")
        self.http = mock.Mock()

    def tearDown(self):
        self.db.conn.close()
        self.tmp.cleanup()

    def offer(self, **kw):
        d = dict(source="kabum", store="KaBuM", title="Notebook X", price=1000, url="u", listing_id="1")
        d.update(kw)
        return Offer(**d)

    def test_first_party(self):
        t = trust.evaluate(self.offer(first_party=True), self.db, self.http, CFG["trust"])
        self.assertEqual(t.score, 88)

    def test_unknown_store_blocked(self):
        t = trust.evaluate(self.offer(store="Loja do Zé Ofertas"), self.db, self.http, CFG["trust"])
        self.assertFalse(t.store_known)

    def test_old_active_cnpj_seller(self):
        self.http.get_json.return_value = {"cnpj": "02593449000136", "descricao_situacao_cadastral": "ATIVA",
                                           "data_inicio_atividade": "1998-06-18"}
        o = self.offer(first_party=False, seller_id="2266", seller_name="Oficina dos Bits",
                       seller_info={"cnpj": "02.593.449/0001-36", "pj": True})
        t = trust.evaluate(o, self.db, self.http, CFG["trust"])
        self.assertGreaterEqual(t.score, 60)

    def test_new_company_seller_low(self):
        recent = time.strftime("%Y-%m-%d", time.localtime(time.time() - 60 * DAY))
        self.http.get_json.return_value = {"cnpj": "11111111000111", "descricao_situacao_cadastral": "ATIVA",
                                           "data_inicio_atividade": recent}
        o = self.offer(first_party=False, seller_id="9", seller_name="Mega Ofertas",
                       seller_info={"cnpj": "11.111.111/0001-11", "pj": True})
        t = trust.evaluate(o, self.db, self.http, CFG["trust"])
        self.assertLess(t.score, 60)


class FakeCollector:
    name = "fake"
    terms = ["x"]
    last_run = 0.0
    _term_cursor = 0

    def __init__(self, offers):
        self.offers = offers

    def due(self):
        return True

    def collect(self, http, max_terms=None):
        return self.offers

    def enrich(self, o, http):
        pass


class TestPipeline(unittest.TestCase):
    def test_end_to_end_bug_alert_and_scam_suppressed(self):
        tmp = tempfile.TemporaryDirectory()
        db = DB(Path(tmp.name) / "t.db")
        title = "Geladeira Brastemp Frost Free Inverse 500 Litros Inox BRE66AK"
        # 10 dias de histórico em 3 lojas, ~R$ 4.000
        for d in range(10):
            for i, st in enumerate(["Brastemp", "Magalu", "Casas Bahia"]):
                o = Offer(source=f"s{i}", store=st, title=title, price=4000 + 30 * i, url="u", listing_id="L",
                          collected_at=time.time() - (10 - d) * DAY)
                classify(o, CFG)
                o.product_key = matcher.resolve(db, o)
                db.record(o)
        db.commit()
        good = Offer(source="vtex:brastemp", store="Brastemp", title=title, price=399.0, url="https://b/x",
                     listing_id="L2", first_party=True)
        scam = Offer(source="kabum", store="KaBuM", title=title, price=1500.0, url="https://k/x",
                     listing_id="L3", first_party=False, seller_id="77", seller_name="Novo Vendedor",
                     seller_info={"pj": False})
        notifier = mock.Mock()
        notifier.send.return_value = True
        stats = run_cycle(CFG, db, mock.Mock(), [FakeCollector([good, scam])], notifier)
        self.assertEqual(notifier.send.call_count, 1)
        sent = notifier.send.call_args[0]
        self.assertEqual(sent[0].listing_id, "L2")
        self.assertEqual(sent[1].tier, "bug")
        self.assertEqual(stats.get("golpe_provavel_suprimido"), 1)
        # não repete o mesmo alerta na rodada seguinte
        good.collected_at = scam.collected_at = time.time()
        run_cycle(CFG, db, mock.Mock(), [FakeCollector([good])], notifier)
        self.assertEqual(notifier.send.call_count, 1)
        db.conn.close()
        tmp.cleanup()

    def test_price_bucket_monotonic(self):
        self.assertLess(price_bucket(900), price_bucket(1000))
        self.assertEqual(price_bucket(1000), price_bucket(1001))


if __name__ == "__main__":
    unittest.main()
