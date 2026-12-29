#!/usr/bin/env python3
"""Download UOB Taiwan ETF 00918 PCF JSON and cache it locally."""

from __future__ import annotations

import argparse
import json
import random
import ssl
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

FUND_ID = "88329556"
PCF_URL = "https://www.uobam.com.tw/json/reply/WebSitePcfRequest"
TAIPEI = timezone(timedelta(hours=8))
HISTORY_START = date(2023, 12, 1)
DEFAULT_CACHE_DIR = Path(__file__).resolve().parent / "cache"
INTERMEDIATE_CA = (
    Path(__file__).resolve().parent
    / "certs"
    / "chunghwa-telecom-gcc-r46-ov-tls-ca-2025.pem"
)
USER_AGENT = "Mozilla/5.0 (compatible; uob-pcf-download/1.0)"
MIN_DELAY_SECONDS = 5
MAX_DELAY_SECONDS = 15
MAX_ATTEMPTS_PER_DATE = 3
MAX_CONSECUTIVE_FAILURES = 3
STOP_HTTP_STATUSES = {403, 429}


class DownloadError(Exception):
    def __init__(self, message: str, status: int | None = None) -> None:
        super().__init__(message)
        self.status = status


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


def parse_ms_date(value: object) -> date | None:
    if not isinstance(value, str) or not value.startswith("/Date(") or not value.endswith(")/"):
        return None
    inner = value[6:-2]
    if "+" in inner:
        millis_text = inner.split("+", 1)[0]
        offset_text = inner.split("+", 1)[1]
        sign = 1
    elif inner.count("-") >= 1 and not inner.startswith("-"):
        millis_text, offset_text = inner.split("-", 1)
        sign = -1
    elif inner.startswith("-") and "-" in inner[1:]:
        # Negative milliseconds with a negative offset, e.g. -62135596800000-0000
        rest = inner[1:]
        millis_text = "-" + rest.split("-", 1)[0]
        offset_text = rest.split("-", 1)[1]
        sign = -1
    else:
        millis_text = inner
        offset_text = "0000"
        sign = 1
    try:
        millis = int(millis_text)
        hours = int(offset_text[:2] or "0")
        minutes = int(offset_text[2:4] or "0")
    except ValueError:
        return None
    offset = timezone(sign * timedelta(hours=hours, minutes=minutes))
    return datetime.fromtimestamp(millis / 1000, offset).date()


def response_announce_date(data: dict) -> date | None:
    return parse_ms_date(data.get("announce"))


def fetch_pcf(pcf_date: date) -> tuple[bytes, dict]:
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
    except urllib.error.HTTPError as exc:
        raise DownloadError(f"HTTP {exc.code} for {pcf_date.isoformat()}", status=exc.code) from exc
    except urllib.error.URLError as exc:
        raise DownloadError(f"download failed for {pcf_date.isoformat()}: {exc}") from exc

    try:
        data = json.loads(payload.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise DownloadError(f"response was not JSON for {pcf_date.isoformat()}: {exc}") from exc

    status = data.get("responseStatus") if isinstance(data, dict) else None
    if isinstance(status, dict) and status.get("errorCode"):
        message = status.get("message") or status.get("errorCode")
        raise DownloadError(f"PCF API error for {pcf_date.isoformat()}: {message}")
    if not isinstance(data, dict) or data.get("fundID") != FUND_ID:
        raise DownloadError(f"PCF API returned an unexpected payload for {pcf_date.isoformat()}")
    return payload, data


def wait_between_requests() -> int:
    delay = random.randint(MIN_DELAY_SECONDS, MAX_DELAY_SECONDS)
    print(f"waiting {delay}s before next live request", flush=True)
    time.sleep(delay)
    return delay


def weekdays(start: date, end: date) -> list[date]:
    days: list[date] = []
    current = start
    while current <= end:
        if current.weekday() < 5:
            days.append(current)
        current += timedelta(days=1)
    return days


def download_one(cache_dir: Path, requested: date, refresh: bool) -> str:
    path = cache_path(cache_dir, requested)
    if path.is_file() and not refresh:
        print(f"reused cache: {path}", flush=True)
        print(f"date: {requested.isoformat()}", flush=True)
        return "reused"

    payload, _data = fetch_pcf(requested)
    cache_dir.mkdir(parents=True, exist_ok=True)
    path.write_bytes(payload)
    print(f"wrote cache: {path}", flush=True)
    print(f"date: {requested.isoformat()}", flush=True)
    return "downloaded"


def download_history(cache_dir: Path) -> int:
    end = taipei_today()
    targets = weekdays(HISTORY_START, end)
    downloaded = 0
    reused = 0
    skipped = 0
    errors: list[str] = []
    consecutive_failures = 0
    live_request_made = False
    stopped_reason: str | None = None

    print(
        f"history download: {HISTORY_START.isoformat()} through {end.isoformat()} "
        f"({len(targets)} weekdays)",
        flush=True,
    )

    for requested in targets:
        path = cache_path(cache_dir, requested)
        if path.is_file():
            reused += 1
            print(f"reused cache: {path}", flush=True)
            continue

        last_error: DownloadError | None = None
        payload: bytes | None = None
        data: dict | None = None
        for attempt in range(1, MAX_ATTEMPTS_PER_DATE + 1):
            if live_request_made:
                wait_between_requests()
            live_request_made = True
            try:
                payload, data = fetch_pcf(requested)
                last_error = None
                break
            except DownloadError as exc:
                last_error = exc
                print(
                    f"error {requested.isoformat()} attempt {attempt}/{MAX_ATTEMPTS_PER_DATE}: {exc}",
                    flush=True,
                )
                if exc.status in STOP_HTTP_STATUSES:
                    stopped_reason = f"stopped after HTTP {exc.status} on {requested.isoformat()}"
                    errors.append(str(exc))
                    break
        if stopped_reason:
            break
        if last_error is not None or payload is None or data is None:
            consecutive_failures += 1
            message = str(last_error) if last_error else f"no payload for {requested.isoformat()}"
            errors.append(message)
            print(f"failed {requested.isoformat()}: {message}", flush=True)
            if consecutive_failures >= MAX_CONSECUTIVE_FAILURES:
                stopped_reason = (
                    f"stopped after {consecutive_failures} consecutive failed dates"
                )
                break
            continue

        consecutive_failures = 0
        announce = response_announce_date(data)
        if announce != requested:
            skipped += 1
            announce_text = announce.isoformat() if announce else "unknown"
            print(
                f"skipped {requested.isoformat()}: response announce {announce_text} "
                f"does not match requested date",
                flush=True,
            )
            continue

        cache_dir.mkdir(parents=True, exist_ok=True)
        path.write_bytes(payload)
        downloaded += 1
        print(f"wrote cache: {path}", flush=True)

    print(f"downloaded: {downloaded}", flush=True)
    print(f"reused: {reused}", flush=True)
    print(f"skipped: {skipped}", flush=True)
    print(f"errors: {len(errors)}", flush=True)
    for message in errors:
        print(f"  {message}", flush=True)
    print(f"cache dir: {cache_dir}", flush=True)
    if stopped_reason:
        print(stopped_reason, flush=True)
        return 1
    return 0 if not errors else 1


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
        "--history",
        action="store_true",
        help=(
            "Download every weekday from 2023-12-01 through today (Asia/Taipei). "
            "Skips existing cache files and dates whose PCF does not match."
        ),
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
    if args.history:
        if args.date is not None or args.refresh:
            print("--history cannot be combined with --date or --refresh", file=sys.stderr)
            return 2
        return download_history(args.cache_dir)

    requested = args.date or taipei_today()
    try:
        download_one(args.cache_dir, requested, args.refresh)
    except DownloadError as exc:
        print(str(exc), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
