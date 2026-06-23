"""
Permit Tracker configuration.

Everything that depends on your specific permit-log layout lives here, so the
rest of the code never needs editing. If the spreadsheet columns change, or you
switch to a different project's log, update this file only.
"""
import os
from pathlib import Path

# ---------------------------------------------------------------------------
# Paths
# ---------------------------------------------------------------------------
BASE_DIR = Path(__file__).resolve().parent

# Canonical data lives in Dropbox so the cloud service and every machine share it.
# The path below is the LOCAL Dropbox-synced folder (used only by local runs); the
# Fly worker uses the Dropbox API paths from DROPBOX_BASE_PATH instead.
# Point DOT_TRACKER_DIR at your local "DOT Tracker" folder.
DOT_TRACKER    = Path(os.environ.get("DOT_TRACKER_DIR", str(Path.home() / "Dropbox" / "DOT Tracker")))
SUBMITTALS_NAME = "Drop new permits here"     # folder you drop NEW permit PDFs into
PROCESSED_NAME  = "Already added to log"       # PDFs move here once added to the log
SUBMITTALS_DIR = DOT_TRACKER / SUBMITTALS_NAME
PROCESSED_DIR  = DOT_TRACKER / PROCESSED_NAME
LOG_DIR        = BASE_DIR / "logs"            # run logs + timestamped backups + extraction cache

# The live permit log the tool reads and updates — the Dropbox copy.
# Backed up to logs\ before every write. Close it in Excel before a local run.
LOG_PATH = DOT_TRACKER / os.environ.get("LOG_NAME", "Permit Log.xlsx")

# ---------------------------------------------------------------------------
# Workbook layout  (match these to your permit-log spreadsheet)
# ---------------------------------------------------------------------------
SHEET_NAME      = os.environ.get("SHEET_NAME", "Permit Log")
HEADER_ROW      = 4      # row containing the column titles
DATA_START_ROW  = 5      # first row of permit data
DATE_FORMAT     = 'mm"-"dd"-"yy'   # Excel number format for the three date columns

# Map each logical field to its 1-based spreadsheet column.
# (A=1, B=2, ... M=13)
COLUMNS = {
    "item":            1,   # A  sequential counter (auto-filled, not extracted)
    "agency":          2,   # B  e.g. DOB, DEP, FDNY
    "permit_number":   3,   # C
    "permit_type":     4,   # D  e.g. FOUNDATION, PLUMBING
    "description":     5,   # E
    "property":        6,   # F  address
    "issue_date":      7,   # G
    "valid_from":      8,   # H
    "expiration_date": 9,   # I
    "expires_in":     10,   # J  computed from expiration_date (not extracted)
    "issued_to":      11,   # K
    "license_no":     12,   # L
    "comments":       13,   # M
}

# Date columns (get DATE_FORMAT applied and are parsed to real dates).
DATE_FIELDS = ["issue_date", "valid_from", "expiration_date"]

# Fields the AI extracts from the PDF (everything except the auto-filled ones).
EXTRACTED_FIELDS = [
    "agency", "permit_number", "permit_type", "description", "property",
    "issue_date", "valid_from", "expiration_date", "issued_to",
    "license_no", "comments",
]

# Duplicate detection: a permit already in the log if these fields all match
# (case-insensitive). Permit numbers repeat across properties, so we key on both.
DEDUP_FIELDS = ["permit_number", "property"]

# What to do when an extracted permit matches one already in the log (on DEDUP_FIELDS):
#   "update" -> refresh that row's dates, "Expires in", and other fields in place,
#               keeping the same row and format (does not erase fields with blanks)
#   "skip"   -> leave the existing row untouched
#   "add"    -> append anyway (may create duplicates)
DUPLICATE_BEHAVIOR = "update"

# ---------------------------------------------------------------------------
# Claude API
# ---------------------------------------------------------------------------
# Scanned/photographed pages -> use Sonnet (strong vision reader). Reads
# ANTHROPIC_API_KEY from the environment.
MODEL = "claude-sonnet-4-6"
MAX_TOKENS = 4000
RENDER_DPI = 170             # image resolution for scanned pages (150-200 is plenty for text)
MAX_WORKERS = 4              # pages read in parallel (speed); lower if you hit rate limits

# Multi-page permits: each permit is a multi-page document whose FIRST page
# carries all the data; later pages are stipulations. We read one page at a time
# and keep only the records from cover pages, so 3-page permits don't fragment.
