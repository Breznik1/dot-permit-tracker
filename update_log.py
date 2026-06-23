"""
Write extracted permit records into the Excel permit log.

- Appends new permits below the existing data.
- Skips permits already present (matched on DEDUP_FIELDS) so re-running a PDF
  doesn't create duplicates.
- Parses dates to real Excel dates and applies the log's date format.
- Computes the "Expires in" column from the expiration date.
- Backs up the workbook (timestamped) before every write.
"""
import shutil
from datetime import date, datetime

import openpyxl

import config


_BLANKS = {"", "none", "n/a", "na", "null", "n\\a"}


def _clean(v):
    """Normalize placeholder strings ('None', 'N/A', ...) to a real blank."""
    if v is None:
        return None
    s = str(v).strip()
    return None if s.lower() in _BLANKS else s


def _norm(v):
    return str(v).strip().lower() if v is not None else ""


def _parse_date(value):
    """Return a datetime for an 'YYYY-MM-DD' string, else None."""
    if value in (None, ""):
        return None
    if isinstance(value, (datetime, date)):
        return datetime(value.year, value.month, value.day)
    for fmt in ("%Y-%m-%d", "%m/%d/%Y", "%m-%d-%Y", "%m/%d/%y"):
        try:
            return datetime.strptime(str(value).strip(), fmt)
        except ValueError:
            continue
    return None


def _expires_in(expiration_dt, today=None):
    """Mirror the 'Expires in' column: 'Expired' or 'N days' (None if no date)."""
    if expiration_dt is None:
        return None
    today = today or date.today()
    days = (expiration_dt.date() - today).days
    return "Expired" if days < 0 else f"{days} days"


def _existing_index(ws):
    """Map each dedup key already in the log to its row number (first match)."""
    index = {}
    cols = [config.COLUMNS[f] for f in config.DEDUP_FIELDS]
    for r in range(config.DATA_START_ROW, ws.max_row + 1):
        if ws.cell(row=r, column=config.COLUMNS["permit_number"]).value in (None, ""):
            continue
        key = tuple(_norm(ws.cell(row=r, column=c).value) for c in cols)
        index.setdefault(key, r)
    return index


def _by_number(ws):
    """Map each normalized permit number already in the log to its row number."""
    out = {}
    col = config.COLUMNS["permit_number"]
    for r in range(config.DATA_START_ROW, ws.max_row + 1):
        num = ws.cell(row=r, column=col).value
        if num not in (None, ""):
            out.setdefault(_norm(num), r)
    return out


def _write_fields(ws, row, p, overwrite_blanks):
    """Write a permit's fields into a row.

    overwrite_blanks=True  (new rows):    write every field, blank included.
    overwrite_blanks=False (updates):     only overwrite with non-blank new values,
                                          so an existing value is never erased by a
                                          field the new read happened to miss.
    Always recomputes 'Expires in' from whatever expiration ends up in the row.
    """
    for field in config.EXTRACTED_FIELDS:
        cell = ws.cell(row=row, column=config.COLUMNS[field])
        if field in config.DATE_FIELDS:
            dt = _parse_date(p.get(field))
            if dt is not None:
                cell.value = dt
                cell.number_format = config.DATE_FORMAT
            elif overwrite_blanks:
                cell.value = None
        else:
            val = _clean(p.get(field))
            if val is not None or overwrite_blanks:
                cell.value = val

    exp_dt = _parse_date(ws.cell(row=row, column=config.COLUMNS["expiration_date"]).value)
    ws.cell(row=row, column=config.COLUMNS["expires_in"], value=_expires_in(exp_dt))


def _last_data_row(ws):
    last = config.HEADER_ROW
    for r in range(config.DATA_START_ROW, ws.max_row + 1):
        if ws.cell(row=r, column=config.COLUMNS["permit_number"]).value not in (None, ""):
            last = r
    return last


def _backup(path):
    config.LOG_DIR.mkdir(exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    dest = config.LOG_DIR / f"{path.stem}_backup_{stamp}{path.suffix}"
    shutil.copy2(path, dest)
    return dest


def update_log(permits, progress=print):
    """Add new permits and refresh existing ones.

    For each extracted permit (DUPLICATE_BEHAVIOR "update"):
      1. Same permit already in the log (matched on DEDUP_FIELDS) -> refresh that row
         in place (dates, "Expires in", fields), same row and format.
      2. Renewal -> the permit's "previous_permit_number" matches an existing row's
         permit number -> update that row in place to the renewed number + new dates.
      3. Otherwise -> append a new row.
    Under "skip", step 1 leaves the row untouched and renewals fall through to a new
    row; under "add", everything appends. Returns (added, updated, skipped, backup).
    (updated includes renewals; the progress line breaks them out.)
    """
    backup = _backup(config.LOG_PATH)
    progress(f"  backup -> {backup.name}")

    wb = openpyxl.load_workbook(config.LOG_PATH)
    ws = wb[config.SHEET_NAME] if config.SHEET_NAME in wb.sheetnames else wb.active

    index = _existing_index(ws)        # (permit#, property) -> row
    by_number = _by_number(ws)         # normalized permit# -> row
    row = _last_data_row(ws)
    last_item = ws.cell(row=row, column=config.COLUMNS["item"]).value
    item = last_item if isinstance(last_item, int) else 0

    updating = config.DUPLICATE_BEHAVIOR == "update"
    added = refreshed = renewed = skipped = 0

    for p in permits:
        key = tuple(_norm(p.get(f)) for f in config.DEDUP_FIELDS)

        # 1) the exact same permit is already in the log
        if key in index and config.DUPLICATE_BEHAVIOR != "add":
            if updating:
                _write_fields(ws, index[key], p, overwrite_blanks=False)
                refreshed += 1
            else:  # "skip"
                skipped += 1
            continue

        # 2) renewal: this permit's previous-# matches an existing permit's number
        prev = _norm(_clean(p.get("previous_permit_number")))
        if updating and prev and prev in by_number:
            r = by_number.pop(prev)
            _write_fields(ws, r, p, overwrite_blanks=False)   # changes that row to the new #
            by_number[_norm(p.get("permit_number"))] = r
            index[key] = r
            renewed += 1
            continue

        # 3) brand-new permit
        row += 1
        item += 1
        ws.cell(row=row, column=config.COLUMNS["item"], value=item)
        _write_fields(ws, row, p, overwrite_blanks=True)
        index.setdefault(key, row)
        by_number[_norm(p.get("permit_number"))] = row
        added += 1

    wb.save(config.LOG_PATH)
    progress(f"  added {added}, refreshed {refreshed}, renewed {renewed}, skipped {skipped}")
    return added, refreshed + renewed, skipped, backup
