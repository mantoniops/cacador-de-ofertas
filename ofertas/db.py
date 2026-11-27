"""Banco SQLite com o histórico de preços, produtos, vendedores e alertas enviados."""
from __future__ import annotations

import json
import sqlite3
import time
from datetime import datetime, timezone
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS products (
    key TEXT PRIMARY KEY,
    brand TEXT,
    category TEXT,
    title TEXT,
    tokens TEXT,
    specs TEXT,
    model_code TEXT,
    ean TEXT,
    created_at REAL
);
CREATE INDEX IF NOT EXISTS ix_products_brand_cat ON products(brand, category);
CREATE INDEX IF NOT EXISTS ix_products_ean ON products(ean);

CREATE TABLE IF NOT EXISTS listings (
    uid TEXT PRIMARY KEY,
    product_key TEXT,
    source TEXT,
    store TEXT,
    title TEXT,
    url TEXT,
    seller_id TEXT,
    seller_name TEXT,
    first_seen REAL,
    last_seen REAL,
    last_price REAL
);

CREATE TABLE IF NOT EXISTS observations (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    uid TEXT,
    product_key TEXT,
    store TEXT,
    price REAL,
    ts REAL,
    day TEXT
);
CREATE INDEX IF NOT EXISTS ix_obs_product_ts ON observations(product_key, ts);
CREATE INDEX IF NOT EXISTS ix_obs_uid_ts ON observations(uid, ts);

CREATE TABLE IF NOT EXISTS sellers (
    key TEXT PRIMARY KEY,
    store TEXT,
    seller_id TEXT,
    name TEXT,
    first_seen REAL,
    last_seen REAL,
    listings TEXT,
    info TEXT,
    cnpj TEXT,
    cnpj_data TEXT,
    cnpj_checked_at REAL
);

CREATE TABLE IF NOT EXISTS state (
    k TEXT PRIMARY KEY,
    v TEXT
);

CREATE TABLE IF NOT EXISTS alerts (
    uid TEXT,
    price_bucket INTEGER,
    tier TEXT,
    ts REAL,
    payload TEXT,
    PRIMARY KEY (uid, price_bucket)
);
"""


def _day(ts: float) -> str:
    return datetime.fromtimestamp(ts, tz=timezone.utc).strftime("%Y-%m-%d")


class DB:
    def __init__(self, path: str | Path):
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(str(path))
        self.conn.row_factory = sqlite3.Row
        self.conn.executescript(SCHEMA)
        self.conn.execute("PRAGMA journal_mode=WAL")

    def commit(self) -> None:
        self.conn.commit()

    # ---------- produtos ----------
    def get_product(self, key: str):
        return self.conn.execute("SELECT * FROM products WHERE key=?", (key,)).fetchone()

    def product_by_ean(self, ean: str):
        return self.conn.execute("SELECT * FROM products WHERE ean=?", (ean,)).fetchone()

    def candidates(self, brand: str | None, category: str | None):
        return self.conn.execute(
            "SELECT * FROM products WHERE IFNULL(brand,'')=IFNULL(?, '') AND IFNULL(category,'')=IFNULL(?, '')",
            (brand, category),
        ).fetchall()

    def upsert_product(self, key, brand, category, title, tokens, specs, model_code, ean):
        self.conn.execute(
            """INSERT INTO products(key, brand, category, title, tokens, specs, model_code, ean, created_at)
               VALUES(?,?,?,?,?,?,?,?,?)
               ON CONFLICT(key) DO UPDATE SET ean=COALESCE(products.ean, excluded.ean)""",
            (key, brand, category, title, json.dumps(sorted(tokens)), json.dumps(specs), model_code, ean, time.time()),
        )

    # ---------- anúncios e observações ----------
    def last_price(self, uid: str):
        row = self.conn.execute("SELECT last_price, last_seen FROM listings WHERE uid=?", (uid,)).fetchone()
        return (row["last_price"], row["last_seen"]) if row else (None, None)

    def record(self, offer) -> None:
        now = offer.collected_at
        self.conn.execute(
            """INSERT INTO listings(uid, product_key, source, store, title, url, seller_id, seller_name,
                                    first_seen, last_seen, last_price)
               VALUES(?,?,?,?,?,?,?,?,?,?,?)
               ON CONFLICT(uid) DO UPDATE SET product_key=excluded.product_key, title=excluded.title,
                   url=excluded.url, last_seen=excluded.last_seen, last_price=excluded.last_price,
                   seller_id=excluded.seller_id, seller_name=excluded.seller_name""",
            (offer.uid, offer.product_key, offer.source, offer.store, offer.title, offer.url,
             offer.seller_id, offer.seller_name, now, now, offer.effective_price),
        )
        self.conn.execute(
            "INSERT INTO observations(uid, product_key, store, price, ts, day) VALUES(?,?,?,?,?,?)",
            (offer.uid, offer.product_key, offer.store, offer.effective_price, now, _day(now)),
        )

    def history(self, product_key: str, since_ts: float):
        """Menor preço por anúncio por dia (evita que um anúncio coletado muitas vezes domine a mediana)."""
        return self.conn.execute(
            """SELECT uid, store, day, MIN(price) AS price, MAX(ts) AS ts
               FROM observations WHERE product_key=? AND ts>=?
               GROUP BY uid, day""",
            (product_key, since_ts),
        ).fetchall()

    def all_time_min(self, product_key: str, exclude_uid: str, exclude_since: float):
        row = self.conn.execute(
            """SELECT MIN(price) AS m FROM observations
               WHERE product_key=? AND NOT (uid=? AND ts>=?)""",
            (product_key, exclude_uid, exclude_since),
        ).fetchone()
        return row["m"] if row else None

    # ---------- vendedores ----------
    def seller(self, key: str):
        return self.conn.execute("SELECT * FROM sellers WHERE key=?", (key,)).fetchone()

    def touch_seller(self, key, store, seller_id, name, listing_uid, info) -> None:
        row = self.seller(key)
        now = time.time()
        if row is None:
            self.conn.execute(
                """INSERT INTO sellers(key, store, seller_id, name, first_seen, last_seen, listings, info)
                   VALUES(?,?,?,?,?,?,?,?)""",
                (key, store, seller_id, name, now, now, json.dumps([listing_uid]), json.dumps(info or {})),
            )
            return
        listings = set(json.loads(row["listings"] or "[]"))
        if len(listings) < 500:
            listings.add(listing_uid)
        merged = {**json.loads(row["info"] or "{}"), **(info or {})}
        self.conn.execute(
            "UPDATE sellers SET last_seen=?, name=COALESCE(?, name), listings=?, info=? WHERE key=?",
            (now, name, json.dumps(sorted(listings)), json.dumps(merged), key),
        )

    def save_cnpj(self, key: str, cnpj: str, data: dict | None) -> None:
        self.conn.execute(
            "UPDATE sellers SET cnpj=?, cnpj_data=?, cnpj_checked_at=? WHERE key=?",
            (cnpj, json.dumps(data) if data is not None else None, time.time(), key),
        )

    # ---------- alertas ----------
    def already_alerted(self, uid: str, bucket: int) -> bool:
        return self.conn.execute(
            "SELECT 1 FROM alerts WHERE uid=? AND price_bucket<=?", (uid, bucket)
        ).fetchone() is not None

    def save_alert(self, uid: str, bucket: int, tier: str, payload: dict) -> None:
        self.conn.execute(
            "INSERT OR REPLACE INTO alerts(uid, price_bucket, tier, ts, payload) VALUES(?,?,?,?,?)",
            (uid, bucket, tier, time.time(), json.dumps(payload, ensure_ascii=False)),
        )

    # ---------- estado entre execuções (rodízio de termos, última coleta) ----------
    def get_state(self, k: str, default=None):
        row = self.conn.execute("SELECT v FROM state WHERE k=?", (k,)).fetchone()
        return json.loads(row["v"]) if row else default

    def set_state(self, k: str, v) -> None:
        self.conn.execute("INSERT OR REPLACE INTO state(k, v) VALUES(?, ?)", (k, json.dumps(v)))

    def prune(self, keep_days: int) -> None:
        cutoff = time.time() - keep_days * 86400
        self.conn.execute("DELETE FROM observations WHERE ts<?", (cutoff,))
