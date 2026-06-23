"""
Watch the Submittals folder and process new permit PDFs automatically.

Leave this running in a terminal (or set it up as a startup task). It polls every
few seconds; whenever PDFs appear and finish copying, it processes them. No extra
packages required.

  python watch.py
"""
import time

import config
from process import process_all, _log_line

POLL_SECONDS = 5


def _stable(path, prev_sizes):
    """A file is ready once its size stops changing between polls (copy finished)."""
    try:
        size = path.stat().st_size
    except OSError:
        return False
    ready = prev_sizes.get(path.name) == size
    prev_sizes[path.name] = size
    return ready


def main():
    config.SUBMITTALS_DIR.mkdir(exist_ok=True)
    _log_line(f"watching {config.SUBMITTALS_DIR} (every {POLL_SECONDS}s) — Ctrl+C to stop")
    sizes = {}
    while True:
        pdfs = list(config.SUBMITTALS_DIR.glob("*.pdf"))
        if pdfs and all(_stable(p, sizes) for p in pdfs):
            process_all()
            sizes.clear()
        time.sleep(POLL_SECONDS)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\nstopped.")
