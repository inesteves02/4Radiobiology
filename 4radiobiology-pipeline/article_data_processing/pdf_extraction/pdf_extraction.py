"""
PDF → (prose, tables) extraction for non-open-access articles.

The classification step fetches open-access articles as JATS XML, but most of
the papers in the manual database are older paywalled journal articles that are
not in PMC and never will be. Those have to be obtained by hand and dropped
into `articles/` as PDFs; this module gives them the same
(prose, [table_strings]) contract that `xml_extraction.parse_jats()` provides,
so the downstream LLM stage cannot tell the two sources apart.

Two deliberate departures from the JATS path, both because a PDF carries no
structure — only glyphs at coordinates:

  • No section whitelist. parse_jats() keeps only Methods/Results/Discussion
    because JATS marks them explicitly. Heading detection on a two-column PDF
    misfires constantly (table cells, running heads and broken equations all
    look like headings), so the whole document is kept instead and the caller's
    character budget does the trimming. Section filtering is applied only as a
    fallback when the text overflows that budget.

  • Tables are found by caption, not by geometry. pdfplumber's ruling-line
    strategy finds nothing in journal PDFs that draw no cell borders, and its
    text strategy shreds two-column pages into a meaningless grid. Anchoring on
    the 'Table N' caption and taking the lines that follow reuses PyMuPDF's
    reading order, which is already correct.

The reference list is always cut: it is the largest low-value block in a
typical article and it is full of *other* papers' author names, titles and
DOIs — exactly the material the extractor must not mistake for this paper's.

Public entry point:
    parse_pdf(pdf_path, max_chars=None) -> (prose_text, [table_strings])
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

# Used only when the document overflows the caller's budget (see module docstring).
KEEP_SECTION_KEYWORDS = ("method", "material", "result", "discussion")

# Where the reference list starts. Matched on its own line.
_REFS_RE = re.compile(
    r"^\s*(?:\d{1,2}[.)]?\s*)?"
    r"(references?|bibliography|literature cited|works cited)\s*$",
    re.I,
)

# A table caption at the start of a line: 'Table 3.', 'Table IV —', 'TABLE 2:',
# and the abbreviated and supplementary forms 'Tab. 3', 'Table1', 'Table S1'.
# Unanchored at the end: a full-width single-column caption can run past 140
# chars, and $ there dropped the whole table.
_TABLE_CAP_RE = re.compile(r"^\s*(tab(?:le|\.|\b)\s*S?[IVXLC0-9]{1,5})\s*[.:—–-]?\s*(.{0,200})", re.I)

# A figure caption ends a table block just as reliably as the next table does.
_FIG_CAP_RE = re.compile(r"^\s*(fig(?:ure)?\.?\s+[0-9IVXLC]{1,4})\b", re.I)

# All-caps or title-case section headings, used only by the overflow fallback.
_SECTION_RE = re.compile(r"^\s{0,6}(?:\d{1,2}[.)]?\s{0,3}){0,3}([A-Z][A-Za-z][^.\n]{2,58})\s*$")

# Running headers/footers and artefacts worth dropping before anything else.
_NOISE_RES = [
    re.compile(r"^\s*\d{1,4}\s*$"),                       # bare page numbers
    re.compile(r"^\s*(?:downloaded|licensed) from\b", re.I),
    re.compile(r"^\s*copyright\b.*\ball rights reserved", re.I),
    re.compile(r"^\s*https?://\S+\s*$", re.I),
    re.compile(r"^\s*doi:\s*\S+\s*$", re.I),
]

# How many lines after a 'Table N' caption may belong to that table.
_TABLE_MAX_LINES = 60


def _clean_lines(text: str) -> list[str]:
    """De-hyphenate across line breaks, drop obvious page furniture."""
    # Join words split by an end-of-line hyphen: "compli-\ncation" -> "complication"
    text = re.sub(r"(\w)-\n(\w)", r"\1\2", text)
    out = []
    for line in text.splitlines():
        line = re.sub(r"[ \t]+", " ", line).rstrip()
        if not line.strip():
            out.append("")
            continue
        if any(rx.match(line) for rx in _NOISE_RES):
            continue
        out.append(line)
    return out


def _cut_references(lines: list[str]) -> list[str]:
    """Drop everything from the last plausible 'References' heading onward.

    The *last* match is used because 'references' also appears in running text
    and in captions; the real list sits at the end. A match in the first third
    of the document is ignored — that is a citation, not the list.
    """
    floor = len(lines) // 3
    for i in range(len(lines) - 1, floor, -1):
        if _REFS_RE.match(lines[i]):
            return lines[:i]
    return lines


def _looks_tabular(line: str) -> bool:
    """A table body line: several numbers, or wide runs of whitespace."""
    if re.search(r"\s{3,}", line):
        return True
    return len(re.findall(r"[-+]?\d+(?:[.,]\d+)?", line)) >= 3


def _harvest_tables(lines: list[str]) -> list[str]:
    """Collect a block of lines after each 'Table N' caption.

    Ends the block at the next table/figure caption, at two consecutive blank
    lines, or after _TABLE_MAX_LINES — whichever comes first. Cells are
    separated on runs of 2+ spaces so the result reads like the JATS path's
    pipe-separated rows.
    """
    tables: list[str] = []
    i = 0
    while i < len(lines):
        m = _TABLE_CAP_RE.match(lines[i])
        if not m:
            i += 1
            continue
        caption = " ".join(x for x in (m.group(1), m.group(2).strip()) if x).strip()
        body, blanks, j = [], 0, i + 1
        while j < len(lines) and len(body) < _TABLE_MAX_LINES:
            line = lines[j]
            if not line.strip():
                blanks += 1
                if blanks >= 2 and body:
                    break
                j += 1
                continue
            if _TABLE_CAP_RE.match(line) or _FIG_CAP_RE.match(line):
                break
            blanks = 0
            body.append(line)
            j += 1

        # Keep only if the block actually looks like data rather than a caption
        # that happened to be followed by prose.
        tabular = [b for b in body if _looks_tabular(b)]
        if len(tabular) >= 2:
            rows = [" | ".join(c.strip() for c in re.split(r"\s{2,}", b) if c.strip())
                    for b in body]
            tables.append((caption + "\n" + "\n".join(r for r in rows if r)).strip())
        i = j if j > i else i + 1
    return tables


def _reduce_to_sections(lines: list[str]) -> list[str]:
    """Overflow fallback: keep the lead plus Methods/Results/Discussion only."""
    sections: list[tuple[str, list[str]]] = [("", [])]
    for line in lines:
        m = _SECTION_RE.match(line)
        if m and len(line.split()) <= 8 and not line.rstrip().endswith((",", ";", ":")):
            sections.append((m.group(1).strip(), []))
        else:
            sections[-1][1].append(line)

    kept = list(sections[0][1])
    matched = False
    for title, body in sections[1:]:
        if any(k in title.lower() for k in KEEP_SECTION_KEYWORDS):
            matched = True
            kept.append(title)
            kept.extend(body)
    return kept if matched else lines


def _page_text(pdf_path: Path) -> str:
    try:
        import fitz  # PyMuPDF
    except ImportError:
        raise RuntimeError(
            "PDF ingestion needs PyMuPDF — install it with 'pip install pymupdf'")

    with fitz.open(pdf_path) as doc:
        if doc.is_encrypted and not doc.authenticate(""):
            raise RuntimeError(f"{pdf_path.name} is encrypted and cannot be read")
        return "\n".join(page.get_text("text") for page in doc)


def parse_pdf(pdf_path, max_chars: int | None = None) -> tuple[str, list[str]]:
    """Parse a PDF article → (prose_text, [table_strings]).

    Same contract as xml_extraction.parse_jats(), so build_article_text() can
    dispatch on file type and everything downstream stays unchanged.

    `max_chars`, when given, is the prose budget that triggers the
    section-filtering fallback. The caller still applies its own final budget.
    """
    pdf_path = Path(pdf_path)
    lines = _cut_references(_clean_lines(_page_text(pdf_path)))

    # Table structure first, caption matching second. The models recover the
    # grid from the rendered page, so they see tables with no ruling lines and
    # tables on a page with no text layer at all - both invisible to
    # _harvest_tables. They return None when unavailable and [] when the
    # document genuinely has none, and only the first of those is a reason to
    # fall back.
    from article_data_processing.pdf_extraction.table_transformer import tatr_tables
    tables = tatr_tables(pdf_path)
    if tables is None:
        tables = _harvest_tables(lines)
    elif not tables:
        # The models found nothing; the heuristic is free and occasionally
        # catches a layout they score below threshold.
        tables = _harvest_tables(lines)

    if max_chars and sum(len(l) + 1 for l in lines) > max_chars:
        lines = _reduce_to_sections(lines)

    prose = "\n".join(l for l in lines if l.strip()).strip()

    if len(prose) < 500 and not tables:
        print(f"  ⚠ {pdf_path.name}: only {len(prose)} chars of text recovered — "
              f"this is probably a scanned/image-only PDF and needs OCR",
              file=sys.stderr)
    return prose, tables


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser(description="PDF → (prose, tables) demo")
    ap.add_argument("pdf", type=Path)
    ap.add_argument("--max-chars", type=int, default=None)
    args = ap.parse_args()
    prose, tables = parse_pdf(args.pdf, args.max_chars)
    print(f"Prose chars : {len(prose):,}")
    print(f"Tables      : {len(tables)} ({sum(len(t) for t in tables):,} chars)")
    print("\n--- first 800 chars of prose ---\n")
    print(prose[:800])
    for i, t in enumerate(tables[:3], 1):
        print(f"\n--- table {i} (first 700 chars) ---\n{t[:700]}")
