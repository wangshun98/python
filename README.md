# UOB 00918 PCF download

Download the UOB Taiwan ETF PCF JSON for fund `88329556` (ticker `00918`) and cache the raw response locally.

## Run

```bash
python3 download_pcf.py
python3 download_pcf.py --date 2026-12-28
python3 download_pcf.py --date 2026-12-28 --refresh
python3 download_pcf.py --history
```

`--date` defaults to today in Asia/Taipei. The live API expects `pcfDate` as `YYYY/MM/DD`. If that announce date has no PCF (weekend, holiday, or not yet published), the site returns the latest available PCF.

`--history` walks every weekday from 2023-12-01 through today in Asia/Taipei. It skips dates that already have a cache file, waits a random 5 to 15 seconds between live requests, and saves a response only when the payload `announce` date matches the requested date. Holiday or unpublished dates are logged and left uncached. HTTP 403, HTTP 429, or repeated failures stop the run.

## Cache

Each requested date is stored at:

```text
cache/uob_pcf_88329556_YYYY-MM-DD.json
```

A later run for the same date reuses that file unless `--refresh` is passed. Cached JSON is gitignored.

## Pandas

```bash
pip install -r requirements.txt
python3 pcf_to_pandas.py cache/uob_pcf_88329556_2026-12-28.json
python3 pcf_to_pandas.py
```

`pcf_frames()` returns two DataFrames: one summary row for the fund, and one holdings row per `result` item. Dates become pandas timestamps, and quantity, amount, NAV, price, and weight strings become numbers. With no path, the script concatenates every cached PCF file.

## TLS

`www.uobam.com.tw` currently serves only its leaf certificate. The public intermediate CA is included at `certs/chunghwa-telecom-gcc-r46-ov-tls-ca-2025.pem` so verification succeeds when the local trust store does not already have it.
