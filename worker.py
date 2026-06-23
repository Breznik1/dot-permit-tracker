"""
DOT Tracker 24/7 worker (runs on Fly.io).

Loop: poll the Dropbox Submittals folder; for each new permit PDF —
  download it -> read permits with Claude -> download the log -> reconcile
  (renewals update existing rows, new ones insert under their section, Expires-in
  formula, exact format) -> upload the log -> back it up -> move the PDF to
  Processed. Idempotent: re-processing a permit just refreshes its row.

Env: ANTHROPIC_API_KEY, DROPBOX_APP_KEY/SECRET/REFRESH_TOKEN, DROPBOX_BASE_PATH,
     POLL_SECONDS (default 60).
"""
import io
import os
import tempfile
import time
import traceback
from datetime import datetime, timezone

import openpyxl

import config
import dropbox_store as store
from extract_permits import extract_from_pdf
from reconcile import reconcile

POLL = int(os.environ.get("POLL_SECONDS", "60"))


def log(msg):
    print(f"[{datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M:%SZ')}] {msg}", flush=True)


def process_one(dbx, entry):
    log(f"START {entry.name}")
    pdf_bytes = store.download(dbx, entry.path_display)
    tmp = tempfile.NamedTemporaryFile(suffix=".pdf", delete=False)
    try:
        tmp.write(pdf_bytes); tmp.close()
        permits = extract_from_pdf(tmp.name, progress=lambda m: log(m.strip()))
    finally:
        os.unlink(tmp.name)

    if not permits:
        log(f"WARNING no permits read from {entry.name} — leaving in Submittals")
        return

    data = store.download(dbx, store.log_path())
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    store.upload(dbx, f"{store.BASE}/Backups/{store.LOG_NAME[:-5]}_{stamp}.xlsx", data)

    wb = openpyxl.load_workbook(io.BytesIO(data))
    ws = wb[config.SHEET_NAME] if config.SHEET_NAME in wb.sheetnames else wb.active
    summary = reconcile(ws, permits, progress=lambda m: log(m.strip()))

    out = io.BytesIO(); wb.save(out)
    store.upload(dbx, store.log_path(), out.getvalue())
    store.move_to_processed(dbx, entry)
    log(f"DONE {entry.name}: {summary}")


def main():
    log(f"DOT Tracker worker up. base={store.BASE!r} poll={POLL}s")
    dbx = store.client()
    log("connected to Dropbox; watching for new permits")
    while True:
        try:
            pdfs = store.list_pdfs(dbx)
            if pdfs:
                log(f"{len(pdfs)} PDF(s) in '{store.SUBMITTALS}'")
            for entry in pdfs:
                try:
                    process_one(dbx, entry)
                except Exception:
                    log(f"ERROR on {entry.name}:\n{traceback.format_exc()}")
        except Exception:
            log(f"poll error:\n{traceback.format_exc()}")
        time.sleep(POLL)


if __name__ == "__main__":
    try:
        main()
    except (KeyboardInterrupt, SystemExit):
        log("shutting down")
