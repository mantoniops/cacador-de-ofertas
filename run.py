"""Caçador de ofertas — ponto de entrada.

Exemplos:
  python run.py --once --dry-run            # uma rodada, sem enviar ao Telegram
  python run.py --once --max-terms 5        # rodada curta (rodízio de 5 termos por loja)
  python run.py --loop                      # roda para sempre (servidor/VM)
  python run.py --once --sources kabum,pelando
"""
from __future__ import annotations

import argparse
import logging
import os
import sys
import time
from pathlib import Path

import yaml

from ofertas import collectors as C
from ofertas.db import DB
from ofertas.http import Http
from ofertas.notify import Notifier
from ofertas.pipeline import run_cycle

ROOT = Path(__file__).resolve().parent


def load_env(path: Path) -> None:
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


def _rotate(p: Path, max_bytes: int = 5_000_000) -> None:
    if p.exists() and p.stat().st_size > max_bytes:
        p.replace(p.with_suffix(p.suffix + ".1"))


def main() -> int:
    ap = argparse.ArgumentParser(description="Detecta ofertas muito abaixo da mediana de mercado.")
    ap.add_argument("--config", default=str(ROOT / "config.yaml"))
    ap.add_argument("--once", action="store_true", help="executa uma rodada e sai")
    ap.add_argument("--loop", action="store_true", help="executa continuamente")
    ap.add_argument("--dry-run", action="store_true", help="não envia ao Telegram nem marca alertas como enviados")
    ap.add_argument("--max-terms", type=int, default=None, help="termos de busca por loja nesta rodada (rodízio)")
    ap.add_argument("--sources", default=None, help="lista de coletores, ex.: kabum,pelando,vtex")
    ap.add_argument("--force", action="store_true", help="ignora o intervalo mínimo de cada fonte")
    ap.add_argument("--test-telegram", default=None, metavar="TEXTO", help="envia uma mensagem de teste e sai")
    ap.add_argument("--log-file", default=None, help="grava o log em arquivo (uso no Agendador do Windows)")
    ap.add_argument("-v", "--verbose", action="store_true")
    a = ap.parse_args()

    if a.log_file:
        # pythonw.exe (sem janela) não tem console: manda saída e log para o arquivo
        Path(a.log_file).parent.mkdir(parents=True, exist_ok=True)
        _rotate(Path(a.log_file))
        sys.stdout = sys.stderr = open(a.log_file, "a", encoding="utf-8", buffering=1)
    elif hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    logging.basicConfig(level=logging.DEBUG if a.verbose else logging.INFO, stream=sys.stderr,
                        format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    load_env(ROOT / ".env")
    cfg = yaml.safe_load(Path(a.config).read_text(encoding="utf-8"))

    data_dir = ROOT / cfg.get("data_dir", "data")
    db = DB(data_dir / "ofertas.db")
    http = Http(min_delay=cfg.get("http", {}).get("min_delay_seconds", 2.0))
    cols = C.build(cfg)
    if a.sources:
        wanted = {s.strip() for s in a.sources.split(",")}
        cols = [c for c in cols if c.name in wanted or c.name.split(":")[0] in wanted]
    notifier = Notifier(cfg.get("alerts", {}), str(data_dir), dry_run=a.dry_run, db=db)
    max_terms = a.max_terms or cfg.get("max_terms_per_cycle")

    if a.test_telegram:
        ok = notifier._post(a.test_telegram)
        print("mensagem de teste:", "enviada" if ok else "FALHOU")
        return 0 if ok else 1

    if not a.loop:
        run_cycle(cfg, db, http, cols, notifier, dry_run=a.dry_run, max_terms=max_terms, force=a.force)
        db.prune(cfg["baseline"].get("keep_days", 180))
        db.commit()
        return 0

    while True:
        try:
            run_cycle(cfg, db, http, cols, notifier, dry_run=a.dry_run, max_terms=max_terms)
            db.prune(cfg["baseline"].get("keep_days", 180))
            db.commit()
        except Exception:  # noqa: BLE001
            logging.exception("rodada falhou")
        time.sleep(60)


if __name__ == "__main__":
    raise SystemExit(main())
