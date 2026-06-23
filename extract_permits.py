"""
Extract permit records from a (scanned) PDF using Claude.

Scanned PDFs are images, so each page is rendered to a JPEG with PyMuPDF and read
by Claude's vision model. NYC permits are multi-page documents whose FIRST page
("cover page") carries all the data; the following pages are stipulations. So we
read ONE page at a time and keep only the records from cover pages — that way a
3-page permit yields exactly one clean record instead of three fragments.

Pages are read in parallel (config.MAX_WORKERS) for speed, then returned in page
order.
"""
import base64
import json
import sys
from concurrent.futures import ThreadPoolExecutor, as_completed

import fitz  # PyMuPDF
from anthropic import Anthropic

import config

client = Anthropic()  # uses ANTHROPIC_API_KEY from the environment

SYSTEM_PROMPT = """You are a precise data-entry assistant for a NYC real-estate \
developer's construction permit log. You are shown ONE scanned page from a packet \
of NYC permits (DOT, DOB, DEP, FDNY).

Each permit is a multi-page document. Only its FIRST/COVER page shows the full \
header block: the permit number, permit type, issued date, "valid from / to" \
dates, the permittee name, and the job address.

- If THIS page is such a cover page, return exactly one permit record.
- If it is a continuation/stipulation page, a transmittal or cover letter, an \
index, or blank, return {"permits": []}.

Return ONLY JSON: {"permits": [ {record} ]} or {"permits": []}. The record keys:

  - agency:          issuing agency as a short code: "DOT", "DOB", "DEP", "FDNY" \
(normalize "NYC DOT" / "Dept of Transportation" -> "DOT", etc.)
  - permit_number:   the PERMIT # exactly as printed, in full (e.g. "M02-2026159-C92")
  - previous_permit_number: the "PREVIOUS #" / prior permit this one renews, exactly \
as printed (e.g. "M02-2026061-D92"); null if the page shows none
  - permit_type:     the document's CATEGORY / banner title, e.g. \
"BUILDING OPERATION PERMIT", "SIDEWALK CONSTRUCTION PERMIT", "FOUNDATION"
  - description:     the specific "PERMIT TYPE" field value, e.g. \
"0201 - PLACE MATERIAL ON STREET", "0202 - CROSSING SIDEWALK"
  - property:        the job-site address, concise: house number + street, with the \
cross streets if shown, e.g. "100-110 Main Street (E 1 St - E 2 St)"
  - issue_date:      ISSUED DATE, formatted YYYY-MM-DD
  - valid_from:      PERMIT VALID FROM date, YYYY-MM-DD
  - expiration_date: the "TO" / expiration date, YYYY-MM-DD
  - issued_to:       the permittee NAME the permit was granted to
  - license_no:      LICENSE # if shown, else null (use null, never the text "None")
  - comments:        brief: previous permit #, tracking #, sequence #, and any notable \
stipulation (e.g. work embargoes). Keep under ~200 chars.

Rules:
- Dates MUST be YYYY-MM-DD or null. Convert any printed format.
- Transcribe permit numbers character-for-character; do not normalize or shorten them.
- Keep permit_type (the banner category) and description (the specific code) in the \
correct fields — do not swap them.
- Output JSON only — no prose, no markdown fences."""


def render_pages(pdf_path, dpi=config.RENDER_DPI):
    """Return a list of (page_index, jpeg_bytes) for every page of the PDF."""
    doc = fitz.open(pdf_path)
    zoom = dpi / 72.0
    matrix = fitz.Matrix(zoom, zoom)
    try:
        return [(i, doc.load_page(i).get_pixmap(matrix=matrix).tobytes("jpeg"))
                for i in range(doc.page_count)]
    finally:
        doc.close()


def _image_block(jpeg_bytes):
    return {
        "type": "image",
        "source": {
            "type": "base64",
            "media_type": "image/jpeg",
            "data": base64.standard_b64encode(jpeg_bytes).decode("ascii"),
        },
    }


def _parse_json(text):
    text = text.strip()
    if text.startswith("```"):
        text = text.split("```", 2)[1]
        if text.lstrip().lower().startswith("json"):
            text = text.lstrip()[4:]
    start, end = text.find("{"), text.rfind("}")
    if start == -1 or end == -1:
        return []
    try:
        return json.loads(text[start:end + 1]).get("permits", [])
    except json.JSONDecodeError:
        return []


def _extract_page(jpeg_bytes):
    """Return the permit record(s) on a single page (usually 0 or 1)."""
    resp = client.messages.create(
        model=config.MODEL,
        max_tokens=config.MAX_TOKENS,
        system=SYSTEM_PROMPT,
        messages=[{"role": "user", "content": [
            {"type": "text", "text": "Read this single permit-packet page."},
            _image_block(jpeg_bytes),
        ]}],
    )
    text = "".join(b.text for b in resp.content if b.type == "text")
    return _parse_json(text)


def extract_from_pdf(pdf_path, progress=print):
    """Return a list of permit dicts extracted from the PDF at pdf_path."""
    pages = render_pages(pdf_path)
    progress(f"  rendered {len(pages)} page(s) at {config.RENDER_DPI} DPI; "
             f"reading with {config.MAX_WORKERS} workers")

    results = [None] * len(pages)
    done = 0
    with ThreadPoolExecutor(max_workers=config.MAX_WORKERS) as pool:
        futures = {pool.submit(_extract_page, jpg): idx
                   for idx, (_, jpg) in enumerate(pages)}
        for fut in as_completed(futures):
            idx = futures[fut]
            try:
                results[idx] = fut.result()
            except Exception as exc:  # noqa: BLE001 - record and continue
                results[idx] = []
                progress(f"  page {idx + 1}: ERROR {exc}")
            done += 1
            if done % 10 == 0 or done == len(pages):
                progress(f"  read {done}/{len(pages)} pages")

    permits = []
    for idx, recs in enumerate(results):
        for r in (recs or []):
            r["_page"] = idx + 1
            permits.append(r)
    progress(f"  found {len(permits)} permit cover page(s)")
    return permits


if __name__ == "__main__":
    if len(sys.argv) != 2:
        print("usage: python extract_permits.py <path-to-pdf>")
        raise SystemExit(1)
    print(json.dumps({"permits": extract_from_pdf(sys.argv[1])}, indent=2))
