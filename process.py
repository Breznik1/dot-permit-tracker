"""
Process permit PDFs in the Submittals folder.

  python process.py --preview     extract + show what was read; writes NOTHING,
                                  moves nothing. Caches results so the real run
                                  doesn't pay to re-read the pages.
  python process.py               commit: write new permits into the log and move
                                  each PDF to Processed/ (reuses the preview cache
                                  when present).
  python process.py <file.pdf>    process one specific PDF (commit).

A failed PDF is left in Submittals (not moved) so you can retry after fixing.
"""
import json
import sys
import traceback
from datetime import datetime
from pathlib import Path

import config
from extract_permits import extract_from_pdf
from reconcile import reconcile_file

CACHE_DIR = config.LOG_DIR / "cache"


def _log_line(msg):
    config.LOG_DIR.mkdir(exist_ok=True)
    stamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    line = f"[{stamp}] {msg}"
    print(line)
    with open(config.LOG_DIR / "run.log", "a", encoding="utf-8") as fh:
        fh.write(line + "\n")


def _cache_path(pdf_path):
    return CACHE_DIR / f"{pdf_path.stem}.json"


def _extract_cached(pdf_path):
    """Extract permits, reusing a cached result for this PDF if one exists."""
    cache = _cache_path(pdf_path)
    if cache.exists():
        _log_line(f"  using cached extraction ({cache.name})")
        return json.loads(cache.read_text(encoding="utf-8"))
    permits = extract_from_pdf(pdf_path, progress=lambda m: _log_line(m.strip()))
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    cache.write_text(json.dumps(permits, indent=2), encoding="utf-8")
    return permits


def _preview(permits):
    """Print a compact, reviewable table of what was read."""
    cols = [("permit_number", 16), ("permit_type", 22), ("description", 30),
            ("property", 30), ("issue_date", 10), ("expiration_date", 10)]
    header = " | ".join(name[:w].ljust(w) for name, w in cols)
    print("\n  " + header)
    print("  " + "-" * len(header))
    for p in permits:
        print("  " + " | ".join(
            str(p.get(name) or "").strip()[:w].ljust(w) for name, w in cols))
    print()


def _unique_dest(name):
    dest = config.PROCESSED_DIR / name
    if not dest.exists():
        return dest
    stem, suffix, n = dest.stem, dest.suffix, 2
    while (config.PROCESSED_DIR / f"{stem} ({n}){suffix}").exists():
        n += 1
    return config.PROCESSED_DIR / f"{stem} ({n}){suffix}"


def process_pdf(pdf_path, preview=False):
    _log_line(f"{'PREVIEW' if preview else 'START'} {pdf_path.name}")
    permits = _extract_cached(pdf_path)
    if not permits:
        _log_line(f"WARNING no permits read from {pdf_path.name}")
        return 0
    _log_line(f"  read {len(permits)} permit(s)")
    _preview(permits)
    if preview:
        _log_line(f"PREVIEW only — nothing written. Cache: {_cache_path(pdf_path).name}")
        return 0
    summary, _ = reconcile_file(permits, progress=lambda m: _log_line(m.strip()))
    pdf_path.rename(_unique_dest(pdf_path.name))
    _cache_path(pdf_path).unlink(missing_ok=True)
    _log_line(f"DONE  {pdf_path.name}: {summary['renewed']} renewed, "
              f"{summary['updated']} updated, {summary['new']} new -> moved to Processed/")
    return summary["renewed"] + summary["updated"] + summary["new"]


def process_all(preview=False):
    config.SUBMITTALS_DIR.mkdir(exist_ok=True)
    config.PROCESSED_DIR.mkdir(exist_ok=True)
    pdfs = sorted(config.SUBMITTALS_DIR.glob("*.pdf"))
    if not pdfs:
        _log_line("no PDFs in Submittals/")
        return
    _log_line(f"found {len(pdfs)} PDF(s){' (preview)' if preview else ''}")
    total = 0
    for pdf in pdfs:
        try:
            total += process_pdf(pdf, preview=preview)
        except Exception:
            _log_line(f"ERROR processing {pdf.name}:\n{traceback.format_exc()}")
    verb = "would add" if preview else "added"
    _log_line(f"ALL DONE: {total} new permit(s) {verb} across {len(pdfs)} file(s)")


if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if a != "--preview"]
    preview = "--preview" in sys.argv
    if args:                                  # a specific PDF path was given
        process_pdf(Path(args[0]), preview=preview)
    else:
        process_all(preview=preview)
