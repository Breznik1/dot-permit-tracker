"""
Reconcile extracted permits into the permit log the way it is maintained by hand.

Rules (proven against the 06-2026 DOT renewal packet):
  - RENEWAL: a permit whose `previous_permit_number` matches an existing permit's
    number -> UPDATE that existing row in place (renewed number + new dates +
    Expires-in formula). All other columns (property text, type, comments,
    formatting) are preserved.
  - SAME NUMBER already in the log -> update that row the same way.
  - GENUINELY NEW -> insert at the end of its property section.

After inserting rows, openpyxl does NOT fix shifted formula references or merged
section headers, so we repair both:
  - Item column (A): re-point `=A{r-1}+1` chains.
  - Expires-in (J): re-point to each row's own expiration cell.
  - Section header merges (A:M): drop orphaned blanks, re-merge titles at their
    current rows.

`reconcile(ws, records)` mutates the worksheet and returns a summary dict.
"""
import re

import config
from openpyxl.utils import get_column_letter
from update_log import _parse_date, _clean

C = config.COLUMNS
AGENCIES = {"dob", "dot", "dep", "fdny"}
EXP_L = get_column_letter(C["expiration_date"])


def _norm(v):
    return str(v).strip().lower() if v not in (None, "") else ""


def expires_formula(row):
    """Live Expires-in: 'Expired' when past, day-count when valid, blank if no date."""
    return f'=IF({EXP_L}{row}="","",IF({EXP_L}{row}<TODAY(),"Expired",{EXP_L}{row}-TODAY()))'


def _clean_worktype(text):
    """Shorten a DOT permit-type string to match the log's format:
    '0410 - PED RAMP REPLACE/MODIFY/INSTALL GENERAL CONTRACTOR' -> 'PED RAMP REPLACE/MODIFY/INSTALL'."""
    s = (text or "").strip()
    s = re.sub(r"^\s*\d{3,4}\s*-\s*", "", s)                       # drop leading "0410 - "
    s = re.sub(r"\s+(GENERAL CONTRACTOR|GC)\s*$", "", s, flags=re.I)  # drop trailing GC
    return s.strip() or None


def _is_data(ws, r):
    return (_norm(ws.cell(row=r, column=C["agency"]).value) in AGENCIES
            and ws.cell(row=r, column=C["permit_number"]).value not in (None, ""))


_HEADER_WORDS = {"item", "agency", "permit number", "permit type", "description",
                 "property", "issue date", "valid from", "expiration date",
                 "expires in", "issued to", "license no.", "comments"}


def _label(ws, r):
    """Return a section-label string if row r is a label row, else None.

    Labels can sit in any column (DOT sections use col A, FDNY/DEP use col G).
    A label is alphabetic text — not a permit row, not a formula/number, not a header.
    """
    if (ws.cell(row=r, column=C["permit_number"]).value not in (None, "")
            or _norm(ws.cell(row=r, column=C["agency"]).value) in AGENCIES):
        return None
    for c in range(1, C["comments"] + 1):
        v = ws.cell(row=r, column=c).value
        if isinstance(v, str):
            s = v.strip()
            if s and not s.startswith("=") and any(ch.isalpha() for ch in s) \
                    and s.lower() not in _HEADER_WORDS:
                return s
    return None


def detect_sections(ws):
    """List of {title, title_row, data_end} for each labelled section (in order).

    data_end is the last row of the section's CONTIGUOUS data block (stops at the
    first blank/non-data row after data begins), so a section never absorbs the
    rows of the section below it.
    """
    titles = [(r, _label(ws, r)) for r in range(config.HEADER_ROW + 1, ws.max_row + 1)]
    titles = [(r, lbl) for r, lbl in titles if lbl]
    bounds = [r for r, _ in titles] + [ws.max_row + 1]
    out = []
    for i, (tr, lbl) in enumerate(titles):
        data_end, seen, prop = tr, False, None
        for r in range(tr + 1, bounds[i + 1]):
            if _is_data(ws, r):
                data_end, seen = r, True
                if prop is None:
                    prop = ws.cell(row=r, column=C["property"]).value
            elif seen:
                break
        out.append({"title": lbl, "title_row": tr, "data_end": data_end, "prop": prop})
    return out


def route_section(agency, prop, sections):
    """Pick the section a NEW permit belongs to, by agency + property."""
    a, p = _norm(agency), str(prop or "").lower()
    titled = {s["title"].lower(): s for s in sections}

    def find(*subs):
        for sub in subs:
            for t, s in titled.items():
                if sub in t:
                    return s
        return None

    if a == "dot":
        if "111" in p:
            return find("east 111")
        if "110" in p:
            return find("east 110")
        return find("3rd avenue", "3rd ave")
    if a == "fdny":
        return find("fdny")
    if a == "dep":
        return find("dep")
    return None


def _write_dates(ws, row, rc):
    for f in ("issue_date", "valid_from", "expiration_date"):
        dt = _parse_date(rc.get(f))
        if dt is not None:
            cell = ws.cell(row=row, column=C[f])
            cell.value = dt
            cell.number_format = config.DATE_FORMAT
    ws.cell(row=row, column=C["expires_in"], value=expires_formula(row))


def _update_in_place(ws, row, rc):
    """Renewal/same-number: refresh number + dates + Expires-in; preserve other cols."""
    ws.cell(row=row, column=C["permit_number"], value=_clean(rc.get("permit_number")))
    _write_dates(ws, row, rc)


def _write_new_row(ws, row, rc, section_prop=None):
    """Write a NEW permit row in the log's format: work-type name in Permit Type,
    'N/A' in Description, the section's short street in Property."""
    ws.cell(row=row, column=C["item"], value=f"=A{row - 1}+1")
    work_type = _clean_worktype(rc.get("description")) or _clean(rc.get("permit_type"))
    ws.cell(row=row, column=C["agency"], value=_clean(rc.get("agency")))
    ws.cell(row=row, column=C["permit_number"], value=_clean(rc.get("permit_number")))
    ws.cell(row=row, column=C["permit_type"], value=work_type)
    ws.cell(row=row, column=C["description"], value="N/A")
    ws.cell(row=row, column=C["property"], value=section_prop or _clean(rc.get("property")))
    ws.cell(row=row, column=C["issued_to"], value=_clean(rc.get("issued_to")))
    ws.cell(row=row, column=C["license_no"], value=_clean(rc.get("license_no")))
    ws.cell(row=row, column=C["comments"], value=_clean(rc.get("comments")))
    _write_dates(ws, row, rc)


def _repair_after_insert(ws, from_row, merged_titles):
    # 1) re-point shifted Item (A) and Expires-in (J) formulas
    for r in range(from_row, ws.max_row + 1):
        if _is_data(ws, r):
            a = ws.cell(row=r, column=C["item"]).value
            if isinstance(a, str) and a.startswith("="):
                ws.cell(row=r, column=C["item"], value=f"=A{r - 1}+1")
            j = ws.cell(row=r, column=C["expires_in"]).value
            if isinstance(j, str) and "TODAY()" in j:
                ws.cell(row=r, column=C["expires_in"], value=expires_formula(r))
    # 2) drop orphaned blank A:M merges, re-merge each title at its current row
    for m in list(ws.merged_cells.ranges):
        if (m.min_col == 1 and m.max_col >= C["comments"] and m.min_row == m.max_row
                and ws.cell(row=m.min_row, column=1).value in (None, "")):
            ws.unmerge_cells(str(m))
    present = {str(m) for m in ws.merged_cells.ranges}
    end_col = get_column_letter(C["comments"])
    for text in merged_titles:
        trow = next((r for r in range(config.HEADER_ROW, ws.max_row + 1)
                     if ws.cell(row=r, column=1).value == text), None)
        if trow and f"A{trow}:{end_col}{trow}" not in present:
            ws.merge_cells(start_row=trow, start_column=1, end_row=trow, end_column=C["comments"])


def reconcile(ws, records, progress=lambda *_: None):
    """Apply renewals/updates/inserts to the worksheet. Returns a summary dict."""
    sections = detect_sections(ws)
    by_number = {}
    for r in range(config.DATA_START_ROW, ws.max_row + 1):
        if _is_data(ws, r):
            by_number.setdefault(_norm(ws.cell(row=r, column=C["permit_number"]).value), r)

    merged_titles = set()
    for m in ws.merged_cells.ranges:
        if m.min_col == 1 and m.max_col >= C["comments"] and m.min_row == m.max_row:
            v = ws.cell(row=m.min_row, column=1).value
            if v not in (None, ""):
                merged_titles.add(str(v))

    renewed = updated = 0
    inserts = []   # (target_section_or_None, record)
    for rc in records:
        prev, num = _norm(_clean(rc.get("previous_permit_number"))), _norm(rc.get("permit_number"))
        if prev and prev in by_number:
            _update_in_place(ws, by_number[prev], rc); renewed += 1
        elif num in by_number:
            _update_in_place(ws, by_number[num], rc); updated += 1
        else:
            inserts.append((route_section(rc.get("agency"), rc.get("property"), sections), rc))

    new_count = len(inserts)
    if inserts:
        # group by section insert point (end of section data, or end of sheet)
        last_data = max((r for r in range(config.DATA_START_ROW, ws.max_row + 1) if _is_data(ws, r)),
                        default=config.HEADER_ROW)
        groups = {}   # insert_at -> [(section, record), ...]
        for sec, rc in inserts:
            at = (sec["data_end"] + 1) if sec else (last_data + 1)
            groups.setdefault(at, []).append((sec, rc))
        min_insert = min(groups)
        # insert bottom-up so earlier (lower) insert points stay valid
        for at in sorted(groups, reverse=True):
            items = groups[at]
            ws.insert_rows(at, amount=len(items))
            for i, (sec, rc) in enumerate(items):
                _write_new_row(ws, at + i, rc, section_prop=(sec.get("prop") if sec else None))
        _repair_after_insert(ws, min_insert, merged_titles)

    summary = {"renewed": renewed, "updated": updated, "new": new_count,
               "total": len(records)}
    progress(f"  renewed {renewed}, updated {updated}, new {new_count}")
    return summary


def reconcile_file(records, progress=print):
    """Local wrapper: back up LOG_PATH, reconcile in place, save. Returns (summary, backup)."""
    import shutil
    from datetime import datetime
    import openpyxl

    config.LOG_DIR.mkdir(exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    backup = config.LOG_DIR / f"{config.LOG_PATH.stem}_backup_{stamp}{config.LOG_PATH.suffix}"
    shutil.copy2(config.LOG_PATH, backup)
    progress(f"  backup -> {backup.name}")

    wb = openpyxl.load_workbook(config.LOG_PATH)
    ws = wb[config.SHEET_NAME] if config.SHEET_NAME in wb.sheetnames else wb.active
    summary = reconcile(ws, records, progress)
    wb.save(config.LOG_PATH)
    return summary, backup
