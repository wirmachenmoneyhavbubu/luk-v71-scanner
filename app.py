from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import httpx
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from luk_engine import LukConfig, LukMarketScanner

BASE_DIR = Path(__file__).resolve().parent
STATIC_DIR = BASE_DIR / "static"
PINE_FILE = BASE_DIR / "luk_v71_pine_screener.pine"
SETTINGS_FILE = BASE_DIR / "scanner_settings.json"

app = FastAPI(title="Luk v7.1 Live Market Scanner")
scanner = LukMarketScanner()

# Merkt sich bereits gemeldete Signale (verhindert doppelte Push-Nachrichten im Auto-Pilot)
_notified_keys: set[str] = set()


class ScanRequest(BaseModel):
    timeframes: list[str] = Field(default_factory=lambda: ["1d", "15m"])
    risk_pct: float = 0.3
    account_size: float = 50000.0
    max_stop_adr: float = 1.0
    max_stop_pct: float = 6.0
    min_adr_pct: float = 5.0
    min_dol_vol_m: float = 100.0
    min_mom_3m6m: float = 25.0
    min_rs: float = 60.0
    min_cr_pct: float = 55.0
    max_cluster_abr: float = 3.0
    max_ext9_abr: float = 1.5
    max_1y_perf: float = 500.0
    mkt_mode: str = "flex"
    avwap_mode: str = "auto"
    intra_trend_mode: str = "luk_mtf"
    only_confirmed: bool = False
    enable_21_bounce: bool = True
    use_avwap_break: bool = True
    require_vwap_intra: bool = True
    require_prev_high: bool = True
    use_sec_filter: bool = False
    use_iwm_filter: bool = False
    include_shorts: bool = False
    bench_sym: str = "QQQ"
    breadth_sym: str = "IWM"
    sector_sym: str = "SOXX"
    max_candidates: int = 240
    force_refresh_daily: bool = False
    custom_tickers: str = ""
    # Optionaler Push-Alert (Discord Webhook oder Telegram)
    discord_webhook: str = ""
    telegram_bot_token: str = ""
    telegram_chat_id: str = ""


class WebhookTestRequest(BaseModel):
    discord_webhook: str = ""
    telegram_bot_token: str = ""
    telegram_chat_id: str = ""


def _send_push_notifications(new_hits: list[dict[str, Any]], req: ScanRequest) -> int:
    if not new_hits:
        return 0
    has_discord = bool(req.discord_webhook.strip())
    has_tg = bool(req.telegram_bot_token.strip() and req.telegram_chat_id.strip())
    if not has_discord and not has_tg:
        return 0

    lines = ["🚨 **LUK v7.1 LIVE SCANNER – NEUES EINSTIEGS-SIGNAL!** 🚨"]
    for h in new_hits[:8]:
        tv_url = f"https://www.tradingview.com/chart/?symbol={h['tv_symbol']}"
        lines.append(
            f"• **{h['symbol']}** (`{h['timeframe']}`) — **{h['badge']}**\n"
            f"  Entry: `${h['price']}` | Stop (LoD): `${h['stop_lod']}` (`{h['stop_pct']}%` / `{h['stop_adr']}x ADR`)\n"
            f"  Size ({req.risk_pct}% Risk): `{h['shares']} Stk.` (`{h['pos_pct_account']}%`) | "
            f"+3R: `${h['target_3r']}` | +5R: `${h['target_5r']}` | RS: `{h['rs_score']}`\n"
            f"  Chart: {tv_url}"
        )
    msg = "\n".join(lines)
    sent = 0

    if has_discord:
        try:
            r = httpx.post(req.discord_webhook.strip(), json={"content": msg[:1990]}, timeout=10.0)
            if r.status_code < 300:
                sent += 1
        except Exception:
            pass

    if has_tg:
        try:
            tg_url = f"https://api.telegram.org/bot{req.telegram_bot_token.strip()}/sendMessage"
            plain = msg.replace("**", "").replace("`", "")
            r = httpx.post(
                tg_url,
                json={"chat_id": req.telegram_chat_id.strip(), "text": plain[:4000], "disable_web_page_preview": True},
                timeout=10.0,
            )
            if r.status_code < 300:
                sent += 1
        except Exception:
            pass
    return sent


@app.get("/")
def serve_index() -> FileResponse:
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/api/pine-screener", response_class=PlainTextResponse)
def get_pine_screener_code() -> str:
    if PINE_FILE.exists():
        return PINE_FILE.read_text(encoding="utf-8")
    return "// Datei nicht gefunden"


@app.get("/api/settings")
def load_saved_settings() -> dict[str, Any]:
    if SETTINGS_FILE.exists():
        try:
            return json.loads(SETTINGS_FILE.read_text(encoding="utf-8"))
        except Exception:
            return {}
    return {}


@app.post("/api/scan")
def api_run_scan(req: ScanRequest) -> dict[str, Any]:
    # Speichere letzte Einstellungen lokal für Komfort beim nächsten Start
    try:
        SETTINGS_FILE.write_text(json.dumps(req.model_dump(), indent=2), encoding="utf-8")
    except Exception:
        pass

    cfg = LukConfig(
        bench_sym=req.bench_sym,
        breadth_sym=req.breadth_sym,
        sector_sym=req.sector_sym,
        risk_pct=req.risk_pct,
        account_size=req.account_size,
        max_stop_adr=req.max_stop_adr,
        max_stop_pct=req.max_stop_pct,
        min_adr_pct=req.min_adr_pct,
        avwap_mode=req.avwap_mode,
        intra_trend_mode=req.intra_trend_mode,
        enable_21_bounce=req.enable_21_bounce,
        include_shorts=req.include_shorts,
        only_confirmed=req.only_confirmed,
        use_avwap_break=req.use_avwap_break,
        require_vwap_intra=req.require_vwap_intra,
        require_prev_high=req.require_prev_high,
        min_dol_vol_m=req.min_dol_vol_m,
        min_mom_3m6m=req.min_mom_3m6m,
        min_cr_pct=req.min_cr_pct,
        max_cluster_abr=req.max_cluster_abr,
        max_ext9_abr=req.max_ext9_abr,
        max_1y_perf=req.max_1y_perf,
        min_rs=req.min_rs,
        mkt_mode=req.mkt_mode,
        use_sec_filter=req.use_sec_filter,
        use_iwm_filter=req.use_iwm_filter,
        max_candidates=req.max_candidates,
    )

    tfs = [tf for tf in req.timeframes if tf in ("1d", "1h", "15m", "5m")]
    if not tfs:
        tfs = ["1d"]

    custom_list = [x.strip() for x in req.custom_tickers.replace("\n", ",").split(",") if x.strip()] if req.custom_tickers.strip() else None

    try:
        res = scanner.run_scan(
            timeframes=tfs,
            cfg=cfg,
            force_refresh_daily=req.force_refresh_daily,
            custom_tickers=custom_list,
        )
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc

    # Prüfe auf brandneue Kauf-/Short-Signale für Push & Audio-Trigger
    new_buy_hits: list[dict[str, Any]] = []
    for item in res["results"]:
        if item["category"] in ("BUY_APLUS", "BUY_SETUP_A", "BUY_SETUP_B"):
            sig_key = f"{item['symbol']}_{item['timeframe']}_{item['bar_time']}_{item['category']}"
            item["is_new_alert"] = sig_key not in _notified_keys
            if sig_key not in _notified_keys:
                _notified_keys.add(sig_key)
                new_buy_hits.append(item)
        else:
            item["is_new_alert"] = False

    pushed = _send_push_notifications(new_buy_hits, req)
    res["new_alerts_count"] = len(new_buy_hits)
    res["push_sent"] = pushed
    return res


@app.post("/api/test-webhook")
def api_test_webhook(req: WebhookTestRequest) -> dict[str, Any]:
    dummy_req = ScanRequest(
        discord_webhook=req.discord_webhook,
        telegram_bot_token=req.telegram_bot_token,
        telegram_chat_id=req.telegram_chat_id,
    )
    sample = [
        {
            "symbol": "NVDA",
            "tv_symbol": "NASDAQ:NVDA",
            "timeframe": "15m",
            "badge": "KAUF A+ (TEST-NACHRICHT)",
            "price": 142.50,
            "stop_lod": 140.80,
            "stop_pct": 1.19,
            "stop_adr": 0.42,
            "shares": 88,
            "pos_pct_account": 25.1,
            "target_3r": 147.60,
            "target_5r": 151.00,
            "rs_score": 91.5,
        }
    ]
    sent = _send_push_notifications(sample, dummy_req)
    return {"ok": sent > 0, "sent_channels": sent}


app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")
