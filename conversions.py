"""Local document conversion from the same PDF revision used for printing."""

import io
import math
import re
import zipfile

import pymupdf as fitz
from docx import Document
from docx.enum.section import WD_SECTION
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.shared import Pt, RGBColor
from openpyxl import Workbook
from openpyxl.drawing.image import Image
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

import embedded
import forms_pdf
import motor
import ocr_local
import pdf_tools
import scan_word
import tables_pdf

MIME = {
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "txt": "text/plain; charset=utf-8",
    "png": "image/png",
    "jpg": "image/jpeg",
    "zip": "application/zip",
}


def _clean(value):
    return re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff\ufffe\uffff]", "", str(value or ""))


def _raster(page, kind, dpi, clip=None):
    area = (clip or page.rect) & page.rect
    scale = min(dpi / 72, 10000 / max(area.width, area.height), math.sqrt(32_000_000 / area.get_area()))
    pix = page.get_pixmap(matrix=fitz.Matrix(scale, scale), clip=area, alpha=False)
    return pix.tobytes("jpeg" if kind == "jpg" else "png", jpg_quality=94)


def _pictures(doc, indices, kind, dpi):
    if dpi not in (96, 150, 300):
        raise ValueError("Elige una resolución de 96, 150 o 300 ppp.")
    if len(indices) == 1:
        return _raster(doc[indices[0]], kind, dpi), MIME[kind]
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as archive:
        for i in indices:
            archive.writestr(f"Pagina-{i + 1:04d}.{kind}", _raster(doc[i], kind, dpi))
    return out.getvalue(), MIME["zip"]


def _grids(page, blocks):
    result = []
    # Strict lines recover thin borders in office documents, including cells
    # that have a colored fill. The fallback also handles OCR and aligned text.
    if not page.rotation:
        try:
            for table in page.find_tables(strategy="lines_strict").tables:
                if (
                    table.row_count >= 2
                    and table.col_count >= 2
                    and table.row_count * table.col_count <= 4096
                ):
                    values = table.extract()
                    if any(any(row) for row in values):
                        result.append((fitz.Rect(table.bbox), values, None))
        except (ValueError, RuntimeError, IndexError, TypeError, ZeroDivisionError):
            pass
    for table in tables_pdf.detect(page, blocks):
        rect = tables_pdf._bounds(table)
        if any(rect.intersects(other) for other, *_ in result):
            continue
        if any(c.get("locked") for c in table["cells"]):
            continue
        values = [[""] * table["cols"] for _ in range(table["rows"])]
        for c in table["cells"]:
            values[c["row"]][c["col"]] = c["text"]
        if any(any(row) for row in values):
            result.append((rect, values, table))
    return result


def _scanned(blocks):
    texts = [b for b in blocks if str(b.get("text", "")).strip()]
    return bool(texts) and sum(bool(b.get("ocr")) for b in texts) >= 0.6 * len(texts)


def _segments(page, blocks, pictures, recognized=False):
    if not blocks:
        blocks = [
            dict(id=str(i), x=x, y=y, w=r - x, h=b - y, text=text, angle=0)
            for i, (x, y, r, b, text, _, kind) in enumerate(page.get_text("blocks", sort=True))
            if kind == 0 and text.strip()
        ]
    # Also handle a scan with a digital page number or a newly added text box.
    # OCR is local and temporary; never change the editor's recognition state.
    images = page.get_image_info()
    coverage = (
        sum((fitz.Rect(item["bbox"]) * motor._rotation(page) & page.rect).get_area() for item in images)
        / page.rect.get_area()
    )
    if not recognized and (coverage >= 0.25 or (not blocks and (images or page.get_contents()))):
        try:
            found = ocr_local.recognize(page)
            if blocks:
                found = ocr_local.mixed_scan(page, found, blocks)
            blocks = list(blocks)
            for line in found:
                pos = next((n for n, b in enumerate(blocks) if b["y"] > line["y"]), len(blocks))
                blocks.insert(pos, line)
        except (ValueError, RuntimeError) as exc:
            raise ValueError(
                f"No se pudo reconocer la página {page.number + 1}. Revisa el escaneo."
            ) from exc
    # Keep the user's reading order. Insert each table in place of its text.
    grids = _grids(page, blocks)
    scanned = pictures and _scanned(blocks)
    if scanned:
        # In Word, a scan keeps only tables drawn with lines. Text aligned in
        # columns (a justified paragraph, "Asunto: ...") stays as paragraphs.
        grids = [g for g in grids if g[2] is not None and g[2].get("ruled")]
    by_id = {b.get("id"): b for b in blocks}

    def table(n):
        rect, rows, info = grids[n]
        ids = {i for c in (info or {}).get("cells", []) for i in c.get("ids", [])}
        return (rect.y0, "table", rows, {"rect": rect, "table": info,
                                         "blocks": [by_id[i] for i in ids if i in by_id]})

    included = set()
    segments = []
    for block in blocks:
        box = tables_pdf._bounds(block)
        middle = (box.tl + box.br) * 0.5
        found = next((n for n, (area, *_) in enumerate(grids) if middle in area), None)
        if found is None:
            segments.append((box.y0, "text", block))
        elif found not in included:
            included.add(found)
            segments.append(table(found))
    for n in range(len(grids)):
        if n not in included:
            segments.append(table(n))
    if pictures and not scanned:
        seen = set()
        for item in embedded.placements(page):
            rect = tables_pdf._bounds(item) & page.rect
            key = tuple(round(x) for x in rect)
            if min(rect.width, rect.height) < 2 or key in seen:
                continue
            if blocks and rect.get_area() > 0.8 * page.rect.get_area():
                continue
            seen.add(key)
            pos = next((j for j, s in enumerate(segments) if s[0] > rect.y0), len(segments))
            segments.insert(pos, (rect.y0, "picture", rect))
    fields = (
        [
            [f["label"] or f["name"], f["value"]]
            for f in forms_pdf.extract(page)
            if f["kind"] != "unsupported"
        ]
        if page.parent.is_form_pdf
        else []
    )
    if fields:
        segments.append((page.rect.height, "table", [["Campo", "Valor"], *fields]))
    return segments


def _word(document, page, segments, number=0):
    texts = [value for _, kind, value, *_ in segments if kind == "text"]
    photos = sum(value.get_area() for _, kind, value, *_ in segments if kind == "picture")
    if _scanned(texts) or (not texts and photos > .5 * page.rect.get_area()):
        scan_word.write(document, page, segments, number)
        document.pliego_scan = True
        return
    if number:
        if getattr(document, "pliego_scan", False):
            # After a scanned page with its own size and margins, go back to the usual page.
            section = document.add_section(WD_SECTION.NEW_PAGE)
            section.page_width, section.page_height = Pt(612), Pt(792)
            section.left_margin = section.right_margin = Pt(54)
            section.top_margin = section.bottom_margin = Pt(44)
            section.footer.is_linked_to_previous = False
            document.pliego_scan = False
        else:
            document.add_page_break()
    if not segments:
        segments = [(0, "picture", page.rect)]
    for _, kind, value, *_ in segments:
        if kind == "picture":
            width = min(value.width, 468, 630 * value.width / value.height)
            document.add_picture(io.BytesIO(_raster(page, "png", 150, value)), width=Pt(width))
        elif kind == "table":
            table = document.add_table(rows=0, cols=len(value[0]))
            table.style = "Table Grid"
            for n, row in enumerate(value):
                for cell, text in zip(table.add_row().cells, row):
                    run = cell.paragraphs[0].add_run(_clean(text))
                    run.bold = n == 0
                    run.font.size = Pt(9)
            document.add_paragraph()
        else:
            paragraph = document.add_paragraph()
            run = paragraph.add_run(_clean(value["text"]).strip())
            run.bold, run.italic = bool(value.get("bold")), bool(value.get("italic"))
            run.font.size = Pt(min(36, max(8, value.get("size", 11))))
            color = value.get("color", "")
            if re.fullmatch("#[0-9a-fA-F]{6}", color) and color.lower() != "#ffffff":
                run.font.color.rgb = RGBColor.from_string(color[1:])


def _rows(segments):
    for _, kind, value, *_ in segments:
        if kind == "table":
            yield [[_clean(cell) for cell in row] for row in value]
        elif kind == "text":
            yield [[_clean(value["text"]).strip()]]


def _excel(sheet, segments):
    groups = list(_rows(segments))
    width = max((len(g[0]) for g in groups), default=1)
    sheet.sheet_view.showGridLines = False
    for n in range(1, width + 1):
        sheet.column_dimensions[get_column_letter(n)].width = 32 if width > 1 else 95
    line = 1
    for group in groups:
        for n, row in enumerate(group):
            heading = len(group) > 1 and n == 0
            if len(row) == 1 and width > 1:
                sheet.merge_cells(start_row=line, end_row=line, start_column=1, end_column=width)
            for col, value in enumerate(row, 1):
                cell = sheet.cell(line, col, value)
                # Values from PDFs are literal content, including leading "=".
                cell.data_type = "s"
                cell.alignment = Alignment(wrap_text=True, vertical="center")
                cell.font = Font(
                    name="Calibri", size=11, bold=heading, color="FFFFFF" if heading else "193452"
                )
                if heading or n % 2:
                    cell.fill = PatternFill("solid", fgColor="21436D" if heading else "EDF3FA")
            span = 29 if len(row) > 1 else (90 if width == 1 else width * 29)
            lines = max(
                sum(max(1, math.ceil(len(part) / span)) for part in text.split("\n")) for text in row
            )
            sheet.row_dimensions[line].height = min(400, 17 * lines + 9)
            line += 1
        if len(group) > 1:
            line += 1


def _word_page(word, page, new_page):
    # Use a single inline image per paragraph, with space for the baseline.
    p = word.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.page_break_before = new_page
    p.paragraph_format.space_after = p.paragraph_format.space_before = Pt(0)
    p.paragraph_format.line_spacing = 1
    scale = min(576 / page.rect.width, 740 / page.rect.height)
    p.add_run().add_picture(
        io.BytesIO(_raster(page, "png", 150)),
        width=Pt(page.rect.width * scale),
        height=Pt(page.rect.height * scale),
    )


def _excel_page(sheet, page):
    image = Image(io.BytesIO(_raster(page, "png", 96)))
    scale = min(1, 660 / image.width, 900 / image.height)
    image.width, image.height = image.width * scale, image.height * scale
    sheet.add_image(image, get_column_letter(sheet.max_column + 2) + "1")


def convert(doc, req):
    kind = req["format"]
    indices = pdf_tools._selection(req.get("range", ""), len(doc))
    if kind in ("png", "jpg"):
        return _pictures(doc, indices, kind, req.get("dpi", 150))
    if kind not in ("txt", "docx", "xlsx"):
        raise ValueError("Formato de exportación desconocido.")
    out = io.BytesIO()
    layout = kind == "docx" and req.get("wordView") == "layout"
    if kind == "docx":
        word = Document()
        word.styles["Normal"].paragraph_format.space_after = Pt(4)
        section = word.sections[0]
        section.left_margin = section.right_margin = Pt(54)
        section.top_margin = section.bottom_margin = Pt(44)
        if layout:
            section.page_width, section.page_height = Pt(612), Pt(792)
            section.left_margin = section.right_margin = Pt(16)
            section.top_margin = section.bottom_margin = Pt(16)
    if kind == "xlsx":
        book = Workbook()
        book.remove(book.active)
    ready = {}
    if kind == "docx" and not layout:
        # Primero se lee todo: las palabras del documento entero ayudan a corregir el OCR.
        for i in indices:
            recognized = bool(req.get("pages") and req["pages"][i].get("ocr"))
            ready[i] = _segments(doc[i], req["content"][i], True, recognized)
        scan_word.vocabulary(word, [s for segments in ready.values() for s in segments])
    for n, i in enumerate(indices):
        page = doc[i]
        if layout:
            _word_page(word, page, n > 0)
            continue
        recognized = bool(req.get("pages") and req["pages"][i].get("ocr"))
        segments = ready.pop(i) if i in ready else _segments(page, req["content"][i], kind == "docx", recognized)
        if kind == "docx":
            _word(word, page, segments, n)
        elif kind == "xlsx":
            sheet = book.create_sheet(f"Página {i + 1}")
            _excel(sheet, segments)
            _excel_page(sheet, page)
        else:
            lines = ["\t".join(row) for group in _rows(segments) for row in group]
            text = ("\ufeff" if not n else "\n\n") + f"Página {i + 1}\n\n"
            text += "\n".join(lines) if lines else "[Sin texto reconocido]"
            out.write(text.encode("utf-8"))
    if kind == "docx":
        scan_word.finish(word)
        word.save(out)
    if kind == "xlsx":
        book.save(out)
    return out.getvalue(), MIME[kind]


MAX_BATCH = 20


def _batch_name(name, ext, taken):
    stem = name.replace("\\", "/").rsplit("/", 1)[-1]
    stem = stem[:-4] if stem.lower().endswith(".pdf") else stem
    stem = "".join(c for c in stem if c.isprintable() and c not in '<>:"/\\|?*').strip(" .") or "documento"
    stem = stem[:120]
    candidate, n = f"{stem}.{ext}", 2
    while candidate.lower() in taken:
        candidate, n = f"{stem} ({n}).{ext}", n + 1
    taken.add(candidate.lower())
    return candidate


def convert_batch(files, req):
    """Convierte varios PDF al mismo formato y los devuelve en un ZIP.

    Devuelve (zip, convertidos, fallidos), donde fallidos es una lista de (nombre, motivo).
    Un PDF que no se puede convertir no detiene a los demás; su motivo va en
    «No convertidos.txt». Cada PDF se convierte entero, con OCR en las hojas escaneadas.
    """
    kind = req.get("format")
    if kind not in ("docx", "xlsx", "txt"):
        raise ValueError("Elige Word, Excel o texto para convertir varios PDF.")
    if not files:
        raise ValueError("Elige uno o más PDF para convertir.")
    if len(files) > MAX_BATCH:
        raise ValueError(f"Puedes convertir hasta {MAX_BATCH} PDF a la vez.")
    out, taken, done, failed = io.BytesIO(), set(), 0, []
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, data in files:
            try:
                if b"%PDF-" not in data[:1024]:
                    raise ValueError("No es un archivo PDF.")
                with fitz.open("pdf", data) as doc:
                    if doc.needs_pass:
                        raise ValueError("Tiene contraseña. Ábrelo en Pliego para convertirlo.")
                    if not doc.permissions & fitz.PDF_PERM_COPY:
                        raise ValueError("El PDF no permite copiar su contenido.")
                    if len(doc) < 1:
                        raise ValueError("No tiene páginas.")
                    content, _ = convert(doc, {"format": kind, "wordView": req.get("wordView", "editable"),
                                               "content": [[] for _ in doc]})
            except ValueError as exc:
                failed.append((name, str(exc)[:200]))
                continue
            except Exception:  # noqa: BLE001 - un PDF dañado no detiene a los demás
                failed.append((name, "No se pudo abrir o convertir este PDF."))
                continue
            archive.writestr(_batch_name(name, kind, taken), content)
            done += 1
        if failed:
            lines = ["Estos PDF no se convirtieron:", ""] + [f"- {n}: {why}" for n, why in failed]
            archive.writestr("No convertidos.txt", "\ufeff" + "\r\n".join(lines) + "\r\n")
    return out.getvalue(), done, failed
