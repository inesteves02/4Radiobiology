"""
Table structure recognition for PDF articles, using Table Transformer (TATR).

`pdf_extraction._harvest_tables()` finds tables by matching a 'Table N' caption
in the text layer and slicing the lines beneath it. That works on a clean
single-column PDF and fails on everything else: a table drawn without ruling
lines, a two-column page whose glyph order interleaves two tables, and - most
often in this corpus - a scanned page with no text layer for a caption to be
matched in at all.

This module recovers the table *grid* instead of guessing at it, with the two
DETR checkpoints Microsoft trained on PubTables-1M: a million tables taken from
PubMed Central articles. That is the same literature the open-access half of
this pipeline already reads as JATS XML, so the paywalled PDFs handled here are
the same kind of document the models were fitted on.

Both models run on a rendered page image, which is what makes a scanned article
work at all. Cell *text* still comes from the PDF's own text layer wherever the
page has one - it is exact, and OCR is not - falling back to Tesseract per cell
only when the page carries no words.

Cost: the two models are ~110M parameters each and run on CPU in a few seconds
per page, which is deliberate. The GPUs on this cluster are shared and vLLM
already sizes its allocation off whatever the co-tenants leave free (see
run_pipeline.sh), so a table model competing for that memory would be a bad
trade. Weights are downloaded once into HF_HOME.

Public entry point:
    tatr_tables(pdf_path) -> [table_string] | None
        None = the models or their dependencies are unavailable; the caller
               should fall back to the caption heuristic.
        []   = they ran, and this document has no tables.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

DETECTION_MODEL = "microsoft/table-transformer-detection"
STRUCTURE_MODEL = "microsoft/table-transformer-structure-recognition"

# 150 dpi: enough for the structure model to separate adjacent rules, cheap
# enough to render a 12-page article in a couple of seconds.
RENDER_DPI = 150
_ZOOM = RENDER_DPI / 72.0

# Detection is the cheaper mistake to make conservatively: a missed table falls
# back to the caption heuristic, while a false one injects noise straight into
# the tables-only Pass 3.
DETECT_THRESHOLD = 0.80
STRUCTURE_THRESHOLD = 0.60

# The structure model was trained with a margin around the table; cropping
# tight to the detected box costs it the outermost row and column.
CROP_PAD_PX = 12

# A caption sits above its table; look no further up than this, in PDF points.
CAPTION_LOOKUP_PT = 90

_CAPTION_RE = re.compile(r"^\s*(tab(?:le|\.|\b)\s*S?[IVXLC0-9]{1,5})\s*[.:—–-]?\s*(.{0,200})", re.I)

_models = {}


def _load():
    """Load and cache both checkpoints. Returns None if they are unavailable."""
    if "loaded" in _models:
        return _models["loaded"]
    try:
        import torch
        from transformers import AutoImageProcessor, TableTransformerForObjectDetection
    except ImportError:
        print("  ⚠ torch/transformers not installed - table-structure "
              "recognition disabled, falling back to caption matching "
              "(pip install torch transformers).", file=sys.stderr)
        _models["loaded"] = None
        return None
    try:
        bundle = {"torch": torch}
        for key, name in (("detect", DETECTION_MODEL), ("structure", STRUCTURE_MODEL)):
            bundle[key + "_proc"] = AutoImageProcessor.from_pretrained(name)
            model = TableTransformerForObjectDetection.from_pretrained(name)
            model.eval()
            bundle[key] = model
    except Exception as e:
        print(f"  ⚠ could not load Table Transformer ({e}) - falling back "
              f"to caption matching.", file=sys.stderr)
        _models["loaded"] = None
        return None
    _models["loaded"] = bundle
    return bundle


def _detect(bundle, image, model_key, threshold):
    """Run one DETR pass; yield (label, [x0, y0, x1, y1]) for each box kept."""
    torch = bundle["torch"]
    proc, model = bundle[model_key + "_proc"], bundle[model_key]
    inputs = proc(images=image, return_tensors="pt")
    with torch.no_grad():
        outputs = model(**inputs)
    sizes = torch.tensor([[image.height, image.width]])
    result = proc.post_process_object_detection(
        outputs, threshold=threshold, target_sizes=sizes)[0]
    for label, box in zip(result["labels"], result["boxes"]):
        yield model.config.id2label[int(label)], [float(v) for v in box]


def _cells_from_structure(rows, cols):
    """Intersect the row bands with the column bands to get a cell grid."""
    rows = sorted(rows, key=lambda b: b[1])
    cols = sorted(cols, key=lambda b: b[0])
    grid = []
    for r in rows:
        line = []
        for c in cols:
            x0, y0 = max(r[0], c[0]), max(r[1], c[1])
            x1, y1 = min(r[2], c[2]), min(r[3], c[3])
            line.append((x0, y0, x1, y1) if x1 > x0 and y1 > y0 else None)
        grid.append(line)
    return grid


def _text_from_layer(words, rect):
    """Join the text-layer words whose centre falls inside `rect` (PDF points)."""
    x0, y0, x1, y1 = rect
    inside = [w for w in words
              if x0 <= (w[0] + w[2]) / 2 <= x1 and y0 <= (w[1] + w[3]) / 2 <= y1]
    inside.sort(key=lambda w: (round(w[1], 1), w[0]))
    return " ".join(w[4] for w in inside).strip()


def _text_from_ocr(image, box):
    """OCR one cell crop - only reached on a page with no text layer at all."""
    try:
        import pytesseract
    except ImportError:
        return ""
    x0, y0, x1, y1 = (int(v) for v in box)
    if x1 - x0 < 4 or y1 - y0 < 4:
        return ""
    try:
        # psm 7: the crop is a single text line, which is what a cell usually is.
        txt = pytesseract.image_to_string(image.crop((x0, y0, x1, y1)), config="--psm 7")
    except Exception:
        return ""
    return " ".join(txt.split())


def _caption_above(words, table_rect):
    """The 'Table N ...' line closest above the table, or '' if there is none."""
    _, y0, _, _ = table_rect
    band = [w for w in words if y0 - CAPTION_LOOKUP_PT <= w[3] <= y0 + 2]
    lines = {}
    for w in band:
        lines.setdefault(round(w[1], 0), []).append(w)
    for key in sorted(lines, reverse=True):          # nearest line upward first
        text = " ".join(w[4] for w in sorted(lines[key], key=lambda w: w[0])).strip()
        m = _CAPTION_RE.match(text)
        if m:
            return " ".join(x for x in (m.group(1), m.group(2).strip()) if x).strip()
    return ""


def tatr_tables(pdf_path) -> list[str] | None:
    """Recover every table in `pdf_path` as 'caption + pipe-separated rows'.

    Returns None when the models are unavailable, so the caller can fall back
    to the caption heuristic; an empty list means they ran and found nothing."""
    bundle = _load()
    if bundle is None:
        return None
    try:
        import fitz  # PyMuPDF
        from PIL import Image
    except ImportError:
        print("  ⚠ PyMuPDF/Pillow not installed - table-structure "
              "recognition disabled.", file=sys.stderr)
        return None

    name = Path(pdf_path).name
    out: list[str] = []
    try:
        with fitz.open(pdf_path) as doc:
            for pageno, page in enumerate(doc, 1):
                pix = page.get_pixmap(matrix=fitz.Matrix(_ZOOM, _ZOOM))
                image = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
                words = page.get_text("words")   # [] on a scanned page

                for label, box in _detect(bundle, image, "detect", DETECT_THRESHOLD):
                    if label != "table":
                        # 'table rotated' needs deskewing before the structure
                        # model means anything; leave it to the caption
                        # heuristic rather than emit a garbled grid.
                        print(f"  ℹ {name} p{pageno}: skipping a rotated table.",
                              file=sys.stderr)
                        continue

                    pad = CROP_PAD_PX
                    crop_box = (max(0, box[0] - pad), max(0, box[1] - pad),
                                min(image.width, box[2] + pad),
                                min(image.height, box[3] + pad))
                    crop = image.crop(crop_box)

                    rows, cols = [], []
                    for slabel, sbox in _detect(bundle, crop, "structure",
                                                STRUCTURE_THRESHOLD):
                        absolute = [sbox[0] + crop_box[0], sbox[1] + crop_box[1],
                                    sbox[2] + crop_box[0], sbox[3] + crop_box[1]]
                        if slabel == "table row":
                            rows.append(absolute)
                        elif slabel == "table column":
                            cols.append(absolute)
                    if len(rows) < 2 or len(cols) < 2:
                        continue

                    lines = []
                    for line in _cells_from_structure(rows, cols):
                        cells = []
                        for cell in line:
                            if cell is None:
                                cells.append("")
                            elif words:
                                cells.append(_text_from_layer(
                                    words, tuple(v / _ZOOM for v in cell)))
                            else:
                                cells.append(_text_from_ocr(image, cell))
                        if any(cells):
                            lines.append(" | ".join(cells))
                    if len(lines) < 2:
                        continue

                    caption = (_caption_above(words, tuple(v / _ZOOM for v in box))
                               if words else "")
                    out.append(((caption or f"Table (page {pageno})")
                                + "\n" + "\n".join(lines)).strip())
    except Exception as e:
        print(f"  ⚠ table-structure recognition failed on {name} ({e}) - "
              f"falling back to caption matching.", file=sys.stderr)
        return None
    return out


if __name__ == "__main__":
    import argparse
    # journal tables are full of ligatures and Greek; the Windows console is cp1252
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description="Table Transformer -> table blocks")
    ap.add_argument("pdf", type=Path)
    args = ap.parse_args()
    found = tatr_tables(args.pdf)
    if found is None:
        print("models unavailable")
    else:
        print(f"{len(found)} table(s)")
        for t in found:
            print("-" * 60)
            print(t)
