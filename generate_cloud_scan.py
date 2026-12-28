"""
Wird alle 15 Min. automatisch in der Cloud (GitHub Actions) ausgeführt
und speichert den kompletten Multi-Timeframe US-Markt-Scan (1D, 1H, 15m, 5m)
als JSON für die mobile Handy-Web-App (GitHub Pages).
"""
from __future__ import annotations

import json
from pathlib import Path

from luk_engine import LukConfig, LukMarketScanner


def main() -> None:
    out_dir = Path(__file__).resolve().parent / "static"
    out_dir.mkdir(parents=True, exist_ok=True)

    scanner = LukMarketScanner()
    # Scanne ab ADR >= 4.0% über alle 4 Zeitrahmen inkl. Shorts,
    # damit man am Handy in Echtzeit zwischen 4%, 5%, 6%, 7% ADR und 1D/1H/15m/5m umschalten kann!
    cfg = LukConfig(
        min_adr_pct=4.0,
        max_stop_adr=1.5,
        max_stop_pct=8.0,
        include_shorts=True,
        max_candidates=220,
    )
    data = scanner.run_scan(["1d", "1h", "15m", "5m"], cfg, force_refresh_daily=True)
    data["cloud_mode"] = True

    out_file = out_dir / "latest_scan.json"
    out_file.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    print(f"Cloud-Scan gespeichert: {len(data['results'])} Setups in {data['elapsed_sec']}s -> {out_file}")


if __name__ == "__main__":
    main()
