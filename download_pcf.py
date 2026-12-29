#!/usr/bin/env python3
"""Download UOB Taiwan ETF 00918 PCF JSON and cache it locally."""

from __future__ import annotations

import argparse
import json
import ssl
import sys
import urllib.error
import urllib.parse
import urllib.request
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

FUND_ID = "88329556"
PCF_URL = "https://www.uobam.com.tw/json/reply/WebSitePcfRequest"
TAIPEI = timezone(timedelta(hours=8))
DEFAULT_CACHE_DIR = Path(__file__).resolve().parent / "cache"
INTERMEDIATE_CA = (
    Path(__file__).resolve().parent
    / "certs"
    / "chunghwa-telecom-gcc-r46-ov-tls-ca-2025.pem"
)
USER_AGENT = "Mozilla/5.0 (compatible; uob-pcf-download/1.0)"


def parse_cli_date(value: str) -> date:
    text = value.strip()
    for fmt in ("%Y-%m-%d", "%Y/%m/%d", "%Y%m%d"):
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    raise argparse.ArgumentTypeError(
        f"invalid date {value!r}; use YYYY-MM-DD, YYYY/MM/DD, or YYYYMMDD"
    )


def taipei_today() -> date:
    return datetime.now(TAIPEI).date()


def cache_path(cache_dir: Path, requested: date) -> Path:
    return cache_dir / f"uob_pcf_{FUND_ID}_{requested.isoformat()}.json"


def ssl_context() -> ssl.SSLContext:
    context = ssl.create_default_context()
    # uobam.com.tw serves only the leaf cert; some CA bundles lack this intermediate.
    if INTERMEDIATE_CA.is_file():
        context.load_verify_locations(cafile=str(INTERMEDIATE_CA))
    return context


def fetch_pcf(pcf_date: date) -> bytes:
    query = urllib.parse.urlencode(
        {"fundID": FUND_ID, "pcfDate": pcf_date.strftime("%Y/%m/%d")}
    )
    request = urllib.request.Request(
        f"{PCF_URL}?{query}",
        headers={"User-Agent": USER_AGENT, "Accept": "application/json"},
    )
    try:
        with urllib.request.urlopen(request, context=ssl_context(), timeout=30) as response:
            payload = response.read()
    except urllib.error.URLError as exc:
        raise SystemExit(f"download failed: {exc}") from exc

    try:
        data = json.loads(payload.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise SystemExit(f"response was not JSON: {exc}") from exc

    status = data.get("responseStatus") if isinstance(data, dict) else None
    if isinstance(status, dict) and status.get("errorCode"):
        message = status.get("message") or status.get("errorCode")
        raise SystemExit(f"PCF API error: {message}")
    if not isinstance(data, dict) or data.get("fundID") != FUND_ID:
        raise SystemExit("PCF API returned an unexpected payload")
    return payload


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Download UOB 00918 PCF JSON (fundID 88329556) and cache it locally."
    )
    parser.add_argument(
        "--date",
        type=parse_cli_date,
        default=None,
        help="PCF announce date (YYYY-MM-DD). Default: today in Asia/Taipei.",
    )
    parser.add_argument(
        "--refresh",
        action="store_true",
        help="Re-download even if a cache file for that date already exists.",
    )
    parser.add_argument(
        "--cache-dir",
        type=Path,
        default=DEFAULT_CACHE_DIR,
        help=f"Directory for cached JSON files (default: {DEFAULT_CACHE_DIR})",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    requested = args.date or taipei_today()
    path = cache_path(args.cache_dir, requested)

    if path.is_file() and not args.refresh:
        print(f"reused cache: {path}")
        print(f"date: {requested.isoformat()}")
        return 0

    payload = fetch_pcf(requested)
    args.cache_dir.mkdir(parents=True, exist_ok=True)
    path.write_bytes(payload)
    print(f"wrote cache: {path}")
    print(f"date: {requested.isoformat()}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
