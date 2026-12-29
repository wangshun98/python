#!/usr/bin/env python3
"""Convert cached UOB 00918 PCF JSON files into pandas DataFrames."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import pandas as pd

from download_pcf import DEFAULT_CACHE_DIR, FUND_ID, parse_ms_date

SUMMARY_DATE_FIELDS = ("announce", "publish", "datadate")
SUMMARY_NUMBER_FIELDS = (
    "basketValue",
    "totalAV",
    "totalIssues",
    "totalIssuesT01",
    "issuesDiff",
    "nav",
    "baseValue",
    "estcValue",
    "basketValueP",
    "diffBasketValue",
    "index_count",
    "index_weight",
    "index_yield",
    "index_coupon",
    "index_duration",
    "index_maturity",
    "bond_count",
    "bond_weight",
    "bond_yield",
    "bond_coupon",
    "bond_duration",
    "bond_maturity",
    "diff_count",
    "diff_weight",
    "diff_yield",
    "diff_coupon",
    "diff_duration",
    "diff_maturity",
)
HOLDING_DATE_FIELDS = ("dataDate",)
HOLDING_NUMBER_FIELDS = (
    "qty",
    "qty_diff",
    "amt",
    "amt_diff",
    "price",
    "rate",
    "weight",
    "multiplier",
)


def parse_number(value: object) -> float | None:
    if value is None or value == "":
        return None
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    text = str(value).replace("NT$", "").replace(",", "").strip()
    if not text:
        return None
    try:
        return float(text)
    except ValueError:
        return None


def load_pcf_json(path: Path) -> dict:
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError(f"{path} does not contain a PCF object")
    return data


def pcf_summary_frame(data: dict, source: Path | None = None) -> pd.DataFrame:
    row = {key: value for key, value in data.items() if key != "result"}
    for field in SUMMARY_DATE_FIELDS:
        row[field] = parse_ms_date(row.get(field))
    for field in SUMMARY_NUMBER_FIELDS:
        if field in row:
            row[field] = parse_number(row.get(field))
    row["holding_count"] = len(data.get("result") or [])
    if source is not None:
        row["source_file"] = str(source)
    frame = pd.DataFrame([row])
    for field in SUMMARY_DATE_FIELDS:
        frame[field] = pd.to_datetime(frame[field])
    for field in SUMMARY_NUMBER_FIELDS:
        if field in frame.columns:
            frame[field] = pd.to_numeric(frame[field], errors="coerce")
    return frame


def pcf_holdings_frame(data: dict) -> pd.DataFrame:
    holdings = pd.DataFrame(data.get("result") or [])
    if holdings.empty:
        return holdings
    holdings.insert(0, "announce", parse_ms_date(data.get("announce")))
    holdings.insert(1, "datadate", parse_ms_date(data.get("datadate")))
    holdings.insert(2, "ticker", data.get("etf002"))
    holdings["announce"] = pd.to_datetime(holdings["announce"])
    holdings["datadate"] = pd.to_datetime(holdings["datadate"])
    for field in HOLDING_DATE_FIELDS:
        if field in holdings.columns:
            holdings[field] = pd.to_datetime(holdings[field].map(parse_ms_date))
    for field in HOLDING_NUMBER_FIELDS:
        if field in holdings.columns:
            holdings[field] = pd.to_numeric(holdings[field].map(parse_number), errors="coerce")
    return holdings


def pcf_frames(data: dict, source: Path | None = None) -> tuple[pd.DataFrame, pd.DataFrame]:
    return pcf_summary_frame(data, source=source), pcf_holdings_frame(data)


def cache_json_paths(cache_dir: Path) -> list[Path]:
    return sorted(cache_dir.glob(f"uob_pcf_{FUND_ID}_*.json"))


def load_cache_frames(cache_dir: Path) -> tuple[pd.DataFrame, pd.DataFrame]:
    summaries: list[pd.DataFrame] = []
    holdings: list[pd.DataFrame] = []
    for path in cache_json_paths(cache_dir):
        summary, holding = pcf_frames(load_pcf_json(path), source=path)
        summaries.append(summary)
        holdings.append(holding)
    summary_df = pd.concat(summaries, ignore_index=True) if summaries else pd.DataFrame()
    holdings_df = pd.concat(holdings, ignore_index=True) if holdings else pd.DataFrame()
    if not summary_df.empty and "announce" in summary_df.columns:
        summary_df = summary_df.sort_values("announce").reset_index(drop=True)
    if not holdings_df.empty and "announce" in holdings_df.columns:
        holdings_df = holdings_df.sort_values(["announce", "kind", "code"]).reset_index(drop=True)
    return summary_df, holdings_df


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Convert UOB 00918 PCF JSON into pandas DataFrames."
    )
    parser.add_argument(
        "json_path",
        nargs="?",
        type=Path,
        help="One PCF JSON file. Default: convert every cache file.",
    )
    parser.add_argument(
        "--cache-dir",
        type=Path,
        default=DEFAULT_CACHE_DIR,
        help=f"Directory of cached PCF JSON files (default: {DEFAULT_CACHE_DIR})",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.json_path is not None:
        summary, holdings = pcf_frames(load_pcf_json(args.json_path), source=args.json_path)
    else:
        summary, holdings = load_cache_frames(args.cache_dir)

    print(f"summary: {summary.shape[0]} rows x {summary.shape[1]} columns")
    print(f"holdings: {holdings.shape[0]} rows x {holdings.shape[1]} columns")
    if not summary.empty:
        cols = [c for c in ("announce", "datadate", "etf002", "nav", "holding_count") if c in summary.columns]
        print(summary[cols].tail(3).to_string(index=False))
    if not holdings.empty:
        cols = [c for c in ("announce", "kind", "code", "cName", "qty", "weight", "amt") if c in holdings.columns]
        print(holdings[cols].head(5).to_string(index=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
