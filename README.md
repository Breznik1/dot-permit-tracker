# Permit Tracker (DOT Tracker)

Drop a permit PDF into the Dropbox **"Drop new permits here"** folder → it's read
(even scanned), matched against the existing log, and the log is updated
automatically — in the exact same format. Renewals update their existing row in place
(new number + dates + Expires-in); genuinely new permits are inserted under their
property section.

```
Dropbox: /Your Team Folder/Your Project/DOT Tracker/
   Drop new permits here/   <- drop permit PDFs here
   Already added to log/    <- PDFs move here once added to the log
   Backups/                 <- log is backed up here before every change
   Permit Log.xlsx
```

## Two ways it runs

- **24/7 on Fly.io (the goal):** a worker polls Dropbox and processes drops with no
  PC involved. Deploy steps + the credentials it needs are in **`SETUP_FLY.md`**.
- **Locally (testing / fallback):** `python process.py --preview` to see what a PDF
  reads (writes nothing), then `python process.py` to apply. Operates on the same
  Dropbox-synced folder, so results sync everywhere.

## How a packet is reconciled (`reconcile.py`)

1. **Renewal** — extracted permit's *Previous #* matches an existing permit number →
   that existing row is updated in place (renewed number, new dates, Expires-in).
2. **Same number** already present → that row is refreshed.
3. **New** — inserted at the end of its property section (auto-detected).
4. Expires-in is a live formula: `Expired` when past, day-count when valid, blank if
   no date. Item numbering, formula chains, and merged section headers are repaired
   after inserts.

## Reading (`extract_permits.py`)

Scanned pages are rendered (PyMuPDF) and read one cover page at a time by Claude
**Sonnet 4.6** (vision), so multi-page permits yield one clean record each. ~$1–2 per
~100-permit packet.

## Files

| File | Purpose |
|------|---------|
| `config.py` | Paths, column layout, model settings |
| `extract_permits.py` | Scanned PDF → permit records (Claude vision) |
| `reconcile.py` | The merge engine (renewals / inserts / formats) + local file wrapper |
| `process.py` / `watch.py` | Local run / local folder-watch |
| `worker.py` | The 24/7 Fly service loop |
| `dropbox_store.py` | Dropbox API access |
| `get_dropbox_token.py` | One-time: get a Dropbox refresh token |
| `Dockerfile`, `fly.toml`, `SETUP_FLY.md` | Deployment |

## Notes

- The canonical log now lives in **Dropbox** (above). The old OneDrive Desktop file is
  legacy.
- `update_log.py` is retained for its date/parse helpers used by `reconcile.py`.
