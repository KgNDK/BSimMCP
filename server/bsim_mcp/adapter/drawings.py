"""Read floor plans (PDF, PNG, JPG) so Claude can see them: each page as an image, and from a
vector PDF also the text with positions, the scale (1:100) and the room labels with areas
('Kontor 1.12 / 19,6 m²').

Images go to Claude as they are; Claude reads the drawing itself. The text from a vector PDF is
exact, whereas what is read from an image is not: use the room labels and areas as reference
values, and the image for what has no text (layout, window positions).
"""

from __future__ import annotations

import re
from pathlib import Path

PT_MM = 25.4 / 72  # one PDF point in mm
PDF_SUFFIXES = (".pdf",)
IMAGE_SUFFIXES = (".png", ".jpg", ".jpeg", ".tif", ".tiff", ".bmp")
MAX_PAGES = 4  # pages rendered per call
DEFAULT_MAX_PX = 1568  # longest image edge: larger images are scaled down by the client anyway
MAX_TEXT_LINES = 400

AREA_RE = re.compile(r"(\d{1,4}(?:[.,]\d{1,2})?)\s*m\s*(?:²|2\b|\^2)", re.I)
SCALE_RE = re.compile(r"\b(?:M|mål(?:forhold)?|scale)?\s*1\s*:\s*(\d{2,4})\b", re.I)


class DrawingError(Exception):
    pass


def _num(s: str) -> float:
    return float(s.replace(",", "."))


def _parse_pages(pages: str | list[int] | None, n: int) -> list[int]:
    """1-based page numbers: None = the first MAX_PAGES, '2-4', '1,3' or a list."""
    if pages in (None, "", "all"):
        return list(range(1, min(n, MAX_PAGES) + 1))
    if isinstance(pages, int):
        pages = [pages]
    if isinstance(pages, str):
        out = []
        for part in pages.split(","):
            part = part.strip()
            if "-" in part:
                a, b = part.split("-", 1)
                out += list(range(int(a), int(b) + 1))
            elif part:
                out.append(int(part))
        pages = out
    bad = [p for p in pages if not 1 <= p <= n]
    if bad:
        raise DrawingError(f"Page(s) {bad} do not exist; the file has {n} page(s)")
    if len(pages) > MAX_PAGES:
        raise DrawingError(f"At most {MAX_PAGES} pages per call (asked for {len(pages)}); ask again for the rest")
    return list(pages)


def _region_box(region, w: float, h: float):
    """region = [x0, y0, x1, y1] as fractions of the page (0-1, from the top left)."""
    if not region:
        return None
    if len(region) != 4 or not all(0 <= float(v) <= 1 for v in region) or region[0] >= region[2] or region[1] >= region[3]:
        raise DrawingError("region must be [x0, y0, x1, y1] as fractions 0-1 of the page, from the top left, x0<x1, y0<y1")
    return (region[0] * w, region[1] * h, region[2] * w, region[3] * h)


def _room_labels(lines: list[dict]) -> list[dict]:
    """Area labels ('19,6 m²') with the room name: the rest of the same line, or the nearest line
    just above it that overlaps horizontally."""
    out = []
    for i, ln in enumerate(lines):
        m = AREA_RE.search(ln["text"])
        if not m:
            continue
        name = (ln["text"][:m.start()] + ln["text"][m.end():]).strip(" :-–/|")
        if not name:
            h = ln["bottom"] - ln["top"]
            above = [o for o in lines if o is not ln and not AREA_RE.search(o["text"])
                     and 0 <= ln["top"] - o["bottom"] <= 3 * h and o["x0"] < ln["x1"] and o["x1"] > ln["x0"]]
            above.sort(key=lambda o: ln["top"] - o["bottom"])
            # a label is often two lines (name, number) above the area
            name = " ".join(o["text"] for o in sorted(above[:2], key=lambda o: o["top"]))
        out.append({"name": name or None, "area_m2": _num(m.group(1)),
                    "x_mm": round(ln["x0"] * PT_MM), "y_mm": round(ln["top"] * PT_MM)})
    return out


def _text_lines(page, box) -> list[dict]:
    """Words joined into lines. Words on the same height are only one line when they are close:
    labels of two rooms side by side stay apart (a gap wider than twice the text height)."""
    p = page.crop(box) if box else page
    try:
        words = p.extract_words(keep_blank_chars=False, use_text_flow=False, extra_attrs=["size"])
    except Exception:  # noqa: BLE001 - malformed content stream
        return []
    words.sort(key=lambda w: (round(w["top"]), w["x0"]))
    lines: list[dict] = []
    for w in words:
        h = w["bottom"] - w["top"]
        last = next((l for l in reversed(lines) if abs(l["top"] - w["top"]) <= 0.4 * h), None)
        if last is not None and 0 <= w["x0"] - last["x1"] <= 2 * h:
            last["text"] += " " + w["text"]
            last["x1"], last["bottom"] = w["x1"], max(last["bottom"], w["bottom"])
        else:
            lines.append({"text": w["text"], "x0": w["x0"], "x1": w["x1"], "top": w["top"], "bottom": w["bottom"]})
    return sorted(lines, key=lambda l: (l["top"], l["x0"]))


def _render(pdf, index: int, box, max_px: int, target: Path) -> tuple[int, int]:
    page = pdf[index]
    w, h = page.get_size()
    cw, ch = (box[2] - box[0], box[3] - box[1]) if box else (w, h)
    scale = max_px / max(cw, ch)
    img = page.render(scale=scale).to_pil()
    if box:
        img = img.crop(tuple(round(v * scale) for v in box))
    img.save(target, "PNG", optimize=True)
    return img.size


def read(path: str | Path, pages=None, region=None, max_px: int = DEFAULT_MAX_PX,
         out_dir: str | Path | None = None, text: bool = True) -> dict:
    """Render the pages (or a region of them) as PNG and read the text of a vector PDF."""
    p = Path(path).expanduser()
    if not p.is_file():
        raise DrawingError(f"File not found: {p}")
    suffix = p.suffix.lower()
    if suffix in (".dwg", ".dxf", ".rvt"):
        raise DrawingError(f"{suffix} cannot be read here: print the plan to PDF (vector PDF keeps the text), "
                           "or for a model use IFC (read_ifc)")
    if suffix not in PDF_SUFFIXES + IMAGE_SUFFIXES:
        raise DrawingError(f"Not a drawing: {p.name} (PDF or {', '.join(IMAGE_SUFFIXES)})")
    max_px = max(400, min(int(max_px), 4000))
    out_dir = Path(out_dir).expanduser() if out_dir else p.parent / f"{p.stem}_sider"
    try:
        out_dir.mkdir(parents=True, exist_ok=True)
    except OSError:
        import tempfile
        out_dir = Path(tempfile.mkdtemp(prefix="bsim_drawing_"))
    tag = "" if not region else "_udsnit_" + "-".join(f"{float(v):.2f}" for v in region)
    if suffix in IMAGE_SUFFIXES:
        from PIL import Image
        img = Image.open(p)
        box = _region_box(region, *img.size)
        if box:
            img = img.crop(tuple(round(v) for v in box))
        img.thumbnail((max_px, max_px))
        target = out_dir / f"{p.stem}{tag}.png"
        img.convert("RGB").save(target, "PNG", optimize=True)
        return {"file": str(p), "kind": "image", "pages": [{"page": 1, "image": str(target), "pixels": list(img.size)}],
                "notes": ["An image has no text layer: read names and areas from the image; numbers read this way "
                          "are less certain than from a vector PDF."]}

    import pdfplumber
    import pypdfium2 as pdfium
    out_pages, notes = [], []
    try:
        doc = pdfium.PdfDocument(str(p))
        plumb = pdfplumber.open(str(p))
    except Exception as e:  # noqa: BLE001
        raise DrawingError(f"Could not read {p.name} as PDF: {e}") from e
    try:
        n = len(doc)
        wanted = _parse_pages(pages, n)
        for no in wanted:
            pg = plumb.pages[no - 1]
            box = _region_box(region, float(pg.width), float(pg.height))
            target = out_dir / f"{p.stem}_s{no}{tag}.png"
            size = _render(doc, no - 1, box, max_px, target)
            info = {"page": no, "image": str(target), "pixels": list(size),
                    "size_mm": [round(float(pg.width) * PT_MM), round(float(pg.height) * PT_MM)]}
            if box:
                info["region_mm"] = [round(v * PT_MM) for v in box]
            if text:
                lines = _text_lines(pg, box)
                all_text = " ".join(l["text"] for l in lines)
                scales = sorted({int(m.group(1)) for m in SCALE_RE.finditer(all_text)})
                info["scale"] = [f"1:{s}" for s in scales] or None
                info["rooms"] = _room_labels(lines)
                info["text_lines"] = len(lines)
                info["text"] = [{"text": l["text"], "x_mm": round(l["x0"] * PT_MM), "y_mm": round(l["top"] * PT_MM)}
                                for l in lines[:MAX_TEXT_LINES]]
                if len(lines) > MAX_TEXT_LINES:
                    info["text_cut"] = f"{len(lines) - MAX_TEXT_LINES} more lines; ask for a region to see them"
                if not lines:
                    info["note"] = "No text layer on this page (scanned or flattened): read it from the image."
            out_pages.append(info)
        if n > len(wanted) and not pages:
            notes.append(f"The file has {n} pages; pages {wanted[0]}-{wanted[-1]} are shown. Ask for others with pages.")
    finally:
        plumb.close()
        doc.close()
    notes.append("Text, scale and room areas come from the PDF's text layer (exact as drawn). For details, ask "
                 "again with region=[x0, y0, x1, y1] (fractions of the page) to get a sharper image of a part.")
    return {"file": str(p), "kind": "pdf", "page_count": n, "pages": out_pages, "notes": notes}
