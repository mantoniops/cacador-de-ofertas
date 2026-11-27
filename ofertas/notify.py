"""Envio de alertas: Telegram (gratuito) + console + arquivo JSONL."""
from __future__ import annotations

import html
import json
import logging
import os
import shutil
import subprocess
import time
from pathlib import Path

import requests

log = logging.getLogger(__name__)

HEAD = {"bug": "🐛 POSSÍVEL BUG DE PREÇO", "excelente": "🔥 OFERTA EXCELENTE", "boa": "🟢 BOA OFERTA"}


def brl(v: float | None) -> str:
    if v is None:
        return "?"
    return "R$ " + f"{v:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


def format_alert(o, s, base, tr, scam: bool) -> str:
    e = html.escape
    lines = [f"<b>{HEAD.get(s.tier, s.tier.upper())}</b>"]
    if scam:
        lines[0] = "⚠️ <b>RISCO DE GOLPE</b> (preço muito baixo + vendedor pouco confiável)"
    lines.append(f"<b>{e(o.title[:180])}</b>")
    price = f"💰 <b>{brl(o.effective_price)}</b>"
    if base.median:
        price += f"  (mediana {brl(base.median)}, <b>-{s.discount:.0%}</b>)"
    lines.append(price)
    if o.list_price and o.list_price > o.effective_price:
        lines.append(f"<i>\"De\" anunciado: {brl(o.list_price)} (ignorado no cálculo)</i>")
    seller = o.seller_name or ("própria loja" if o.first_party else "vendedor não identificado")
    lines.append(f"🏪 {e(o.store)} · {e(seller)} · confiança <b>{tr.score}/100</b> ({tr.label})")
    if o.via_aggregator:
        lines.append(f"📣 encontrada via {e(o.source)}")
    for r in s.reasons:
        lines.append(f"• {e(r)}")
    for b in s.bug_signals:
        lines.append(f"🐛 {e(b)}")
    for r in tr.reasons[:6]:
        lines.append(f"🔎 {e(r)}")
    if o.seller_info.get("coupon"):
        lines.append(f"🎟️ cupom: <code>{e(str(o.seller_info['coupon']))}</code>")
    lines.append(f"Confiança da referência: {s.confidence} ({base.source})")
    lines.append(e(o.url))
    if s.tier == "bug":
        lines.append("<i>Preço com erro grosseiro pode ser cancelado pela loja.</i>")
    return "\n".join(lines)


class Notifier:
    def __init__(self, cfg: dict, data_dir: str, dry_run: bool = False, db=None):
        self.cfg = cfg
        self.dry = dry_run
        self.db = db
        self.token = os.getenv("TELEGRAM_BOT_TOKEN")
        self.chat = os.getenv("TELEGRAM_CHAT_ID") or (db.get_state("telegram_chat_id") if db else None)
        self.jsonl = Path(data_dir) / "alertas.jsonl"
        self.jsonl.parent.mkdir(parents=True, exist_ok=True)
        if self.token and not self.chat:
            self._discover_chat()

    def _discover_chat(self) -> None:
        """Sem TELEGRAM_CHAT_ID: usa a conversa privada de quem deu /start no bot e guarda no banco."""
        api = f"https://api.telegram.org/bot{self.token}"
        try:
            me = requests.get(f"{api}/getMe", timeout=20).json()
            if not me.get("ok"):
                log.warning("Telegram: token recusado (%s). Confira o secret TELEGRAM_BOT_TOKEN.", me.get("description"))
                return
            log.info("Telegram: token pertence ao bot @%s", me["result"].get("username"))
            r = requests.get(f"{api}/getUpdates", timeout=20).json()
        except (requests.RequestException, ValueError) as e:
            log.warning("Telegram: não foi possível ler /start: %s", e)
            return
        if not r.get("ok"):
            log.warning("Telegram: getUpdates falhou (%s)", r.get("description"))
            return
        for u in reversed(r.get("result", [])):
            chat = (u.get("message") or {}).get("chat") or {}
            if chat.get("type") == "private":
                self.chat = str(chat["id"])
                if self.db:
                    self.db.set_state("telegram_chat_id", self.chat)
                    self.db.commit()
                log.info("Telegram: conversa encontrada; alertas serão enviados para ela")
                if not self.dry:
                    self._post("✅ Caçador de ofertas conectado. Você receberá aqui as ofertas muito abaixo da mediana.")
                return
        log.warning("Telegram: nenhum /start encontrado; abra o bot e toque em Iniciar")

    def _relay(self, text: str) -> bool:
        """Sem token local: pede ao GitHub (workflow notificar.yml) para enviar com os secrets do repositório."""
        gh = shutil.which("gh") or r"C:\Program Files\GitHub CLI\gh.exe"
        repo = self.cfg.get("relay_github")
        if not repo or not Path(gh).exists() and not shutil.which("gh"):
            return False
        try:
            r = subprocess.run([gh, "workflow", "run", "notificar.yml", "-R", repo, "-f", f"texto={text[:4000]}"],
                               capture_output=True, text=True, timeout=60,
                               creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        except (OSError, subprocess.TimeoutExpired) as e:
            log.warning("relay GitHub falhou: %s", e)
            return False
        if r.returncode != 0:
            log.warning("relay GitHub falhou: %s", (r.stderr or r.stdout).strip()[:300])
            return False
        return True

    @property
    def can_deliver(self) -> bool:
        return bool(self.token and self.chat) or bool(self.cfg.get("relay_github"))

    def _post(self, text: str) -> bool:
        if not self.token:
            return self._relay(text)
        try:
            r = requests.post(f"https://api.telegram.org/bot{self.token}/sendMessage", timeout=20, json={
                "chat_id": self.chat, "text": text, "parse_mode": "HTML", "disable_web_page_preview": False})
        except requests.RequestException as e:
            log.warning("falha ao enviar ao Telegram: %s", e)
            return False
        if r.status_code != 200:
            log.warning("Telegram respondeu %s: %s", r.status_code, r.text[:200])
            return False
        return True

    def send(self, o, s, base, tr, scam=False) -> bool:
        text = format_alert(o, s, base, tr, scam)
        print("\n" + "=" * 70 + "\n" + _plain(text))
        with self.jsonl.open("a", encoding="utf-8") as f:
            f.write(json.dumps({
                "ts": time.time(), "tier": s.tier, "scam": scam, "title": o.title, "store": o.store,
                "price": o.effective_price, "median": base.median, "discount": s.discount,
                "trust": tr.score, "url": o.url, "source": o.source, "dry_run": self.dry,
            }, ensure_ascii=False) + "\n")
        if self.dry:
            return True
        if not self.can_deliver:
            # sem destino: NÃO marca como enviado, para alertar de novo quando o Telegram estiver ligado
            log.warning("alerta não enviado: Telegram não configurado")
            return False
        return self._post(text)


def _plain(text: str) -> str:
    import re
    return html.unescape(re.sub(r"</?(b|i|code)>", "", text))
