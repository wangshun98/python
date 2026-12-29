# UOB 00918 PCF download

Download the UOB Taiwan ETF PCF JSON for fund `88329556` (ticker `00918`) and cache the raw response locally.

## Run

```bash
python3 download_pcf.py
python3 download_pcf.py --date 2026-12-28
python3 download_pcf.py --date 2026-12-28 --refresh
```

`--date` defaults to today in Asia/Taipei. The live API expects `pcfDate` as `YYYY/MM/DD`. If that announce date has no PCF (weekend, holiday, or not yet published), the site returns the latest available PCF.

## Cache

Each requested date is stored at:

```text
cache/uob_pcf_88329556_YYYY-MM-DD.json
```

A later run for the same date reuses that file unless `--refresh` is passed. Cached JSON is gitignored.

## TLS

`www.uobam.com.tw` currently serves only its leaf certificate. The public intermediate CA is included at `certs/chunghwa-telecom-gcc-r46-ov-tls-ca-2025.pem` so verification succeeds when the local trust store does not already have it.
