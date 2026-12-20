"""
JATS XML + figure-image extraction (replaces the PDF→text conversion step).

Open-access articles are fetched by the classification step as clean JATS
full-text XML (`articles/PMID_<pmid>.xml`) plus their figure images
(`articles/PMID_<pmid>_img/`). This module turns that pair into the
(text, tables_str) prompt the LLM data-extraction stage consumes — the same
contract the old `extract_pdf_text_smart()` provided — but sourced from
structured XML instead of a re-parsed PDF:

  • body prose   : article title + abstract + section titles/paragraphs
  • tables       : each <table-wrap> rendered as pipe-separated rows
  • figures      : OCR of each figure image (dose-response curves, plots),
                   appended to the prose with per-figure markers

Public entry point:
    build_article_text(xml_path, img_dir=None, max_chars=50000) -> (text, tables)
"""

import io
import re
import sys
from pathlib import Path
from xml.etree import ElementTree as ET

# Budgeting knobs — mirror the old pdf_conversion_smart values so the LLM sees
# a comparably sized prompt and the same prose/table trade-off.
PROSE_FLOOR     = 8000
HEADER_OVERHEAD = 200

# Tables are kept in NTCP-relevance order when the budget is tight.
NTCP_KEYWORDS = (
    "d50", "td50", "lkb", "lyman", "seriality", "ntcp", "tcp", "gamma", "γ",
    "table", "toxicity", "results", "fitting", "model", "likelihood",
    "endpoint", "complication", "95%", "ci", "auc", "grade", "parameter",
)

IMAGE_EXTS = (".jpg", ".jpeg", ".png", ".gif", ".tif", ".tiff", ".bmp")
# OCR shorter than this is noise from a decorative image, not a figure.
OCR_MIN_CHARS   = 20
# Smallest side, in pixels, an embedded PDF image must have to be a figure
# rather than a logo, a rule or a publisher mark.
MIN_FIGURE_PX   = 200
# An OCR block whose text opens a line with a 'Table N' caption is a picture
# of a table, and belongs in the tables block rather than in the prose.
_OCR_TABLE_RE   = re.compile(r"^\s*table\s+[IVXLC0-9]{1,5}\b", re.I | re.M)


# ─────────────────────────────────────────────────────────────────
# JATS helpers
# ─────────────────────────────────────────────────────────────────
def _local(tag: str) -> str:
    """Strip an XML namespace from a tag: '{ns}sec' → 'sec'."""
    return tag.split("}", 1)[-1] if "}" in tag else tag


def _iter_local(root, name: str):
    """Yield all descendants whose local tag name == `name`."""
    for el in root.iter():
        if _local(el.tag) == name:
            yield el


def _text_of(el) -> str:
    """All text inside an element (incl. inline markup), whitespace-collapsed."""
    txt = "".join(el.itertext())
    return re.sub(r"[ \t]+", " ", txt).strip()


def _render_table_wrap(tw) -> str:
    """Render a <table-wrap> as 'label caption' + pipe-separated cell rows."""
    label = next((_text_of(e) for e in _iter_local(tw, "label")), "")
    cap   = next((_text_of(e) for e in _iter_local(tw, "caption")), "")
    rows = []
    for tr in _iter_local(tw, "tr"):
        cells = [_text_of(c) for c in tr if _local(c.tag) in ("td", "th")]
        if any(cells):
            rows.append(" | ".join(cells))
    head = " ".join(x for x in (label, cap) if x)
    return (head + "\n" + "\n".join(rows)).strip()


# Body sections whose prose we keep. Matching is case-insensitive and
# substring-based so real-world heading variants are caught:
#   "Materials and Methods" / "Patients and Methods" / "Methodology" → method/material
#   "Results" / "Results and Discussion"                             → result
#   "Discussion" / "Discussion and Conclusions"                      → discussion
# The abstract is always kept (added separately, below). Introduction,
# Conclusion, Acknowledgments, etc. are dropped — they rarely carry NTCP
# parameters and eat the character budget, pushing Results/Discussion past it.
KEEP_SECTION_KEYWORDS = ("method", "material", "result", "discussion")


def _section_title(sec) -> str:
    """First <title> directly under a <sec> (the section heading)."""
    for child in sec:
        if _local(child.tag) == "title":
            return _text_of(child)
    return ""


def _keep_section(title: str) -> bool:
    tl = title.lower()
    return any(k in tl for k in KEEP_SECTION_KEYWORDS)


def parse_jats(xml_text: str) -> tuple[str, list[str]]:
    """Parse JATS XML → (prose_text, [table_strings]).

    Prose = article title + abstract + the Methods/Results/Discussion sections
    (see KEEP_SECTION_KEYWORDS), in document order, excluding text that lives
    inside <table-wrap> or <fig> (handled as tables / figure-OCR respectively).
    If no section headings match (unusual structure), fall back to keeping the
    whole body so we never lose content."""
    root = ET.fromstring(xml_text)

    # Tables first, so we can exclude their text from the prose stream.
    tables = [s for s in (_render_table_wrap(tw)
                          for tw in _iter_local(root, "table-wrap")) if s]

    # Mark every element living inside a table-wrap or fig so prose skips it.
    skip: set[int] = set()
    for container in ("table-wrap", "fig"):
        for c in _iter_local(root, container):
            for d in c.iter():
                skip.add(id(d))

    # Article title + abstract lead the prose.
    lead = []
    title = next((_text_of(e) for e in _iter_local(root, "article-title")), "")
    if title:
        lead.append(title)
    for ab in _iter_local(root, "abstract"):
        t = _text_of(ab)
        if t:
            lead.append(t)

    body = next(_iter_local(root, "body"), None)

    def _collect(src) -> list[str]:
        out: list[str] = []
        for el in src.iter():
            if id(el) in skip:
                continue
            if _local(el.tag) in ("title", "p"):
                t = _text_of(el)
                if t:
                    out.append(t)
        return out

    chunks: list[str] = []
    if body is not None:
        # Keep only top-level sections whose heading matches the whitelist.
        for sec in (el for el in body if _local(el.tag) == "sec"):
            if _keep_section(_section_title(sec)):
                chunks.extend(_collect(sec))

    # Fallback: no <body>, no <sec>, or no heading matched → keep everything,
    # exactly as before, so unusual article structures never yield empty prose.
    if not chunks:
        chunks = _collect(body if body is not None else root)

    prose = "\n".join(lead + chunks)
    return prose, tables


# ─────────────────────────────────────────────────────────────────
# Figure-image OCR
# ─────────────────────────────────────────────────────────────────
def _load_ocr():
    """Return (pytesseract, PIL.Image) or None if OCR is unavailable."""
    try:
        import pytesseract
        from PIL import Image
        return pytesseract, Image
    except ImportError:
        print("  ⚠ pytesseract/Pillow not installed — skipping figure OCR "
              "(pip install pytesseract pillow; needs the tesseract binary).",
              file=sys.stderr)
        return None


def _ocr_text(pytesseract, img) -> str:
    """OCR one image and normalise it; '' if the result is too short to be real."""
    txt = re.sub(r"\n{2,}", "\n", pytesseract.image_to_string(img)).strip()
    return txt if len(txt) >= OCR_MIN_CHARS else ""


def ocr_pdf_figures(pdf_path) -> str:
    """OCR the raster figures embedded in a PDF (Tesseract via pytesseract).

    An open-access article gets its figures as separate files scraped from PMC
    during classification; a hand-supplied PDF carries them inside the document
    instead, so there is no `_img/` directory for ocr_images() to read. The
    images are pulled out here with PyMuPDF and put through exactly the same OCR,
    so a paywalled paper's dose-response curves reach the model the same way an
    open-access one's do. Returns '' if PyMuPDF or OCR is unavailable, or if the
    PDF holds no image big enough to be a figure."""
    ocr = _load_ocr()
    if ocr is None:
        return ""
    pytesseract, Image = ocr
    try:
        import fitz  # PyMuPDF
    except ImportError:
        print("  ⚠ PyMuPDF not installed — skipping PDF figure OCR "
              "(pip install pymupdf).", file=sys.stderr)
        return ""

    name = Path(pdf_path).name
    out, seen = [], set()
    try:
        with fitz.open(pdf_path) as doc:
            for pageno, page in enumerate(doc, 1):
                for xref in (im[0] for im in page.get_images(full=True)):
                    # the same figure is often referenced from several pages
                    if xref in seen:
                        continue
                    seen.add(xref)
                    try:
                        blob = doc.extract_image(xref)["image"]
                        img = Image.open(io.BytesIO(blob))
                        # logos, rules and publisher marks are small; a plot is not
                        if min(img.size) < MIN_FIGURE_PX:
                            continue
                        txt = _ocr_text(pytesseract, img)
                    except Exception as e:
                        print(f"  ⚠ OCR failed on {name} image {xref}: {e}",
                              file=sys.stderr)
                        continue
                    if txt:
                        out.append(f"--- FIGURE p{pageno} #{xref} (OCR) ---\n{txt}")
    except Exception as e:
        print(f"  ⚠ Could not read images from {name}: {e}", file=sys.stderr)
        return ""
    return "\n\n".join(out)


def ocr_images(img_dir) -> str:
    """OCR every figure image in `img_dir` (Tesseract via pytesseract).

    Returns the recovered text with per-figure markers, or '' if there are no
    images / OCR is unavailable. Short / empty OCR results are dropped."""
    if not img_dir:
        return ""
    d = Path(img_dir)
    if not d.is_dir():
        return ""
    ocr = _load_ocr()
    if ocr is None:
        return ""
    pytesseract, Image = ocr

    out = []
    for p in sorted(d.iterdir()):
        if p.suffix.lower() not in IMAGE_EXTS:
            continue
        try:
            txt = _ocr_text(pytesseract, Image.open(p))
        except Exception as e:
            print(f"  ⚠ OCR failed on {p.name}: {e}", file=sys.stderr)
            continue
        if txt:
            out.append(f"--- FIGURE {p.name} (OCR) ---\n{txt}")
    return "\n\n".join(out)


# ─────────────────────────────────────────────────────────────────
# Budgeting (mirrors pdf_conversion_smart._build_prompt)
# ─────────────────────────────────────────────────────────────────
def _score_table(t: str) -> int:
    tl = t.lower()
    return sum(tl.count(k) for k in NTCP_KEYWORDS)


def _budget(prose: str, tables: list[str], max_chars: int) -> tuple[str, str]:
    table_budget = max(0, max_chars - PROSE_FLOOR - HEADER_OVERHEAD)
    ordered = sorted(enumerate(tables), key=lambda it: (-_score_table(it[1]), it[0]))
    kept_idx, used = set(), 0
    for i, t in ordered:
        if used + len(t) + 1 <= table_budget:
            kept_idx.add(i)
            used += len(t) + 1
    kept = [t for i, t in enumerate(tables) if i in kept_idx]
    tables_str = "\n\n".join(kept)

    text_budget = max(PROSE_FLOOR, max_chars - len(tables_str) - HEADER_OVERHEAD)
    prose = prose[:text_budget]

    full = prose + "\n\n=== TABLES (complete) ===\n" + tables_str
    if len(full) > max_chars:
        full = full[:max_chars]
    return full, tables_str


# ─────────────────────────────────────────────────────────────────
# Public entry point
# ─────────────────────────────────────────────────────────────────
def build_article_text(
    xml_path,
    img_dir=None,
    max_chars: int = 50000,
) -> tuple[str, str]:
    """Build the (text, tables_str) prompt for one article.

    Accepts either a JATS XML file (open-access, fetched by the classification
    step) or a PDF (non-OA paper supplied by hand — see pdf_extraction). Both
    produce the same (prose, tables) pair, so everything downstream is unaware
    of which source an article came from.

    `text` is budgeted prose + tables + figure-OCR (capped at max_chars);
    `tables_str` is the table block alone, fed to the tables-only Pass 3."""
    path = Path(xml_path)
    if path.suffix.lower() == ".pdf":
        # Imported lazily so an extraction-only environment without PyMuPDF
        # can still process XML.
        from article_data_processing.pdf_extraction.pdf_extraction import parse_pdf
        prose, tables = parse_pdf(path, max_chars=max_chars)
    else:
        xml_text = path.read_text(encoding="utf-8", errors="replace")
        prose, tables = parse_jats(xml_text)

    ocr = ocr_images(img_dir)
    if not ocr and path.suffix.lower() == ".pdf":
        # A hand-supplied PDF has no scraped _img/ directory: its figures live
        # inside the file, so pull them out and OCR them the same way.
        ocr = ocr_pdf_figures(path)

    # An OCR'd image that carries a 'Table N' caption is a table picture, not a
    # figure: a scanned paper has no text layer for _harvest_tables to find, so
    # this is the only way such a table reaches the tables-only Pass 3. The
    # caption is required rather than guessed at, because a misrouted plot would
    # put OCR noise into the block that pass trusts most.
    if ocr:
        figures, table_shots = [], []
        for block in ocr.split("\n\n"):
            (table_shots if _OCR_TABLE_RE.search(block) else figures).append(block)
        if table_shots:
            tables = list(tables) + table_shots
        if figures:
            prose = f"{prose}\n\n=== FIGURES (OCR) ===\n" + "\n\n".join(figures)

    return _budget(prose, tables, max_chars)


# ─────────────────────────────────────────────────────────────────
# CLI demo
# ─────────────────────────────────────────────────────────────────
if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser(description="JATS XML → (text, tables) demo")
    ap.add_argument("xml", type=Path)
    ap.add_argument("--img-dir", type=Path, default=None)
    ap.add_argument("--max-chars", type=int, default=50000)
    args = ap.parse_args()

    img_dir = args.img_dir
    if img_dir is None:
        guess = args.xml.with_name(args.xml.stem + "_img")
        img_dir = guess if guess.is_dir() else None

    text, tables = build_article_text(args.xml, img_dir, args.max_chars)
    print(f"Prose+tables chars : {len(text):,}")
    print(f"Tables-only chars  : {len(tables):,}")
    print("\n--- first 1500 chars of text ---\n")
    print(text[:1500])
