"""Herramientas de documento de Pliego. Todas operan sobre copias en memoria."""

from contextlib import contextmanager
from difflib import SequenceMatcher
import io
from math import cos, radians, sin
import re
from unicodedata import normalize
import zipfile

import pymupdf as fitz


def _selection(value, count):
    """Páginas físicas en el orden indicado, sin aplicar dos veces una acción."""
    if not isinstance(value, str):
        raise ValueError("Indica las páginas con números y comas, por ejemplo 1-3,5.")
    if not value.strip():
        return list(range(count))
    chosen = {}
    for chunk in value.split(","):
        group = re.fullmatch(r"\s*([0-9]{1,10})(?:\s*[-–—]\s*([0-9]{1,10}))?\s*", chunk)
        if not group:
            raise ValueError("Rango de páginas incorrecto. Prueba con 1-3,5.")
        start = int(group[1])
        end = int(group[2] or group[1])
        if not 1 <= start <= end <= count:
            raise ValueError(f"Usa páginas del 1 al {count} e intervalos en orden ascendente.")
        for index in range(start - 1, end):
            chosen[index] = None
    return list(chosen)


def _signed(doc, data):
    if doc.xref_get_key(doc.pdf_catalog(), "Perms/DocMDP")[0] != "null":
        return True
    # Una firma puede existir sin widget visible, incluso en una revisión previa.
    if re.search(rb"/ByteRange\s*\[\s*0\s+\d+\s+\d+\s+\d+\s*\]", data):
        return True
    if doc.is_form_pdf:
        for page in doc:
            for field in page.widgets():
                # Un campo de firma aún vacío también puede tener SigFlags=3.
                if field.field_type == fitz.PDF_WIDGET_TYPE_SIGNATURE and field.is_signed:
                    return True
    return False


@contextmanager
def _open(data, password="", *, additional=False, compare=False):
    if not data or not isinstance(data, bytes) or b"%PDF-" not in data[:1024]:
        raise ValueError("Elige un segundo PDF válido." if additional else "El archivo no es un PDF válido.")
    try:
        doc = fitz.open("pdf", data)
    except (RuntimeError, ValueError) as exc:
        raise ValueError("No se pudo leer el PDF. Comprueba que no esté dañado.") from exc
    with doc:
        encrypted = doc.xref_get_key(-1, "Encrypt")[0] != "null"
        if additional and encrypted:
            raise ValueError("El segundo PDF está cifrado. Usa una copia sin protección.")
        if encrypted:
            # No consultar needs_pass tras authenticate en MuPDF 1.26.
            auth = doc.authenticate(password)
            if not auth:
                raise ValueError("El PDF está cifrado. Comprueba la contraseña de apertura.")
            permission = fitz.PDF_PERM_COPY if compare else fitz.PDF_PERM_MODIFY
            if not auth & 4 and not doc.permissions & permission:
                raise ValueError("Los permisos de este PDF requieren la contraseña de propietario.")
        if not doc.page_count:
            raise ValueError("El PDF no tiene páginas.")
        if not compare and _signed(doc, data):
            raise ValueError("La operación invalidaría una firma digital. Usa una copia sin firmar.")
        yield doc, encrypted


def _save(doc, password, encrypted, *, new_password=None, compress=False):
    params = dict(garbage=4, deflate=True, encryption=fitz.PDF_ENCRYPT_KEEP)
    if compress:
        params.update(deflate_images=True, deflate_fonts=True, use_objstms=1)
    if new_password is not None:
        if encrypted:
            raise ValueError("El PDF ya está cifrado. Se conserva su contraseña actual.")
        if (not isinstance(new_password, str) or not new_password.strip() or
                "\x00" in new_password or len(new_password) > 40 or
                len(new_password.encode("utf-8")) > 127):
            raise ValueError("Escribe una contraseña de apertura de 1 a 40 caracteres.")
        params.update(encryption=fitz.PDF_ENCRYPT_AES_256, user_pw=new_password,
                      owner_pw=new_password)
    result = doc.tobytes(**params)
    if encrypted or new_password is not None:
        with fitz.open("pdf", result) as check:
            if (check.xref_get_key(-1, "Encrypt")[0] == "null" or
                    not check.authenticate(new_password or password) or
                    (encrypted and check.permissions != doc.permissions)):
                raise ValueError("No se pudo conservar la protección del PDF. El original sigue intacto.")
    return result


# Pasos para llegar a un tamaño: cada uno baja la resolución y la calidad de las imágenes.
# No se baja de 96 ppp para que un escaneo siga siendo legible.
SHRINK_STEPS = ((150, 75), (130, 65), (110, 55), (96, 45))


def _resample_images(doc, dpi, quality):
    """Vuelve a guardar en JPEG las fotos y escaneos a la resolución indicada, según el tamaño en que se ven."""
    from PIL import Image

    shown, skip = {}, set()
    for page in doc:
        for info in page.get_images(full=True):
            xref = info[0]
            # Con transparencia o en blanco y negro puro se dejan como están: JPEG no les conviene.
            if info[1] or info[4] == 1:
                skip.add(xref)
                continue
            for r in page.get_image_rects(xref):
                wide = max(r.width, r.height)
                if xref not in shown or wide > shown[xref][1]:
                    shown[xref] = (page, wide)
    for xref, (page, wide) in shown.items():
        if xref in skip or wide <= 0:
            continue
        pix = fitz.Pixmap(doc, xref)
        if pix.alpha:
            continue
        if pix.n not in (1, 3):
            pix = fitz.Pixmap(fitz.csRGB, pix)
        image = Image.frombytes("L" if pix.n == 1 else "RGB", (pix.width, pix.height), pix.samples)
        scale = min(1, dpi / (max(pix.width, pix.height) / (wide / 72)))
        if scale < 1:
            image = image.resize((max(1, round(pix.width * scale)), max(1, round(pix.height * scale))),
                                 Image.LANCZOS)
        out = io.BytesIO()
        image.save(out, "JPEG", quality=quality, optimize=True)
        if out.tell() < len(doc.xref_stream_raw(xref) or b""):
            page.replace_image(xref, stream=out.getvalue())


def _shrink(data, limit, best):
    """Prueba pasos cada vez más fuertes y se queda con el primero que entra en el límite, o el más pequeño."""
    for dpi, quality in SHRINK_STEPS:
        with fitz.open("pdf", data) as doc:
            _resample_images(doc, dpi, quality)
            result = _save(doc, "", False, compress=True)
        if len(result) < len(best):
            best = result
        if len(best) <= limit:
            break
    return best


MAX_OUTLINE = 500


def _outline(entries, pages):
    """Valida el índice (marcadores) que se escribe en el PDF: nivel, título y página desde 1."""
    if not isinstance(entries, list) or len(entries) > MAX_OUTLINE:
        raise ValueError(f"El índice admite hasta {MAX_OUTLINE} entradas.")
    toc, previous = [], 0
    for n, entry in enumerate(entries, 1):
        if not isinstance(entry, dict):
            raise ValueError("Entrada del índice incorrecta.")
        level, title, page = entry.get("level"), entry.get("title"), entry.get("page")
        if not isinstance(title, str) or not " ".join(title.split()):
            raise ValueError(f"La entrada {n} del índice no tiene título.")
        title = normalize("NFC", " ".join(title.split()))
        if len(title) > 200:
            raise ValueError(f"El título de la entrada {n} supera los 200 caracteres.")
        if type(page) is not int or not 1 <= page <= pages:
            raise ValueError(f"La entrada {n} del índice debe ir a una página del 1 al {pages}.")
        # Cada entrada puede bajar como mucho un nivel respecto a la anterior.
        if type(level) is not int or not 1 <= level <= min(previous + 1, 6):
            raise ValueError(f"La entrada {n} del índice no puede ir a ese nivel; súbela un nivel.")
        toc.append([level, title, page])
        previous = level
    return toc


def _number(page, label, position):
    w, h = page.rect.width, page.rect.height
    unit = fitz.get_text_length(label, fontname="helv", fontsize=1)
    size = min(10.5, .1 * h, .8 * w / unit)
    margin = min(32, w * .07)
    length = unit * size
    x = {"left": margin, "center": (w - length) / 2, "right": w - margin - length}[position]
    origin = fitz.Point(x, h - min(22, h * .075)) * page.derotation_matrix
    page.wrap_contents()
    page.insert_text(origin, label, fontname="helv", fontsize=size, rotate=page.rotation,
                     color=(.18, .22, .28))


def _watermark(page, text, opacity, font):
    w, h = page.rect.width, page.rect.height
    angle = 30
    s, c = sin(radians(angle)), cos(radians(angle))
    length = font.text_length(text, fontsize=1)
    height = font.ascender - font.descender
    size = min(.17 * min(w, h), .8 * w / (length * c + height * s),
               .8 * h / (length * s + height * c))
    baseline = fitz.Point((w - length * size) / 2, (h + size * (font.ascender + font.descender)) / 2)
    turn = (fitz.Matrix(1, 0, 0, 1, -w / 2, -h / 2) * fitz.Matrix(-angle) *
            fitz.Matrix(1, 0, 0, 1, w / 2, h / 2))
    # Aplicar la diagonal sobre las coordenadas visibles y compensar el
    # desplazamiento adicional de TextWriter en páginas recortadas.
    inverse, rotation = page.derotation_matrix, page.rotation
    if rotation:
        page.set_rotation(0)
    try:
        page.wrap_contents()
        writer = fitz.TextWriter(page.rect, color=(.22, .27, .37))
        writer.append(baseline, text, font=font, fontsize=size)
        crop = page.cropbox_position
        offset = fitz.Matrix(1, 0, 0, 1, -crop.x, -crop.y - page.mediabox.y0)
        matrix = writer.ctm * turn * inverse * ~page.transformation_matrix * offset
        writer.write_text(page, opacity=opacity, matrix=matrix)
    finally:
        if rotation:
            page.set_rotation(rotation)


def _band(page, text, top, align, font):
    """Escribe una línea de encabezado (top) o pie, con Unicode y en la orientación visible."""
    w, h = page.rect.width, page.rect.height
    length = font.text_length(text, fontsize=1)
    size = min(9.0, .06 * h, .86 * w / length)
    margin = min(32, w * .07)
    x = {"left": margin, "center": (w - length * size) / 2, "right": w - margin - length * size}[align]
    y = min(24, h * .08) + size * font.ascender if top else h - min(22, h * .075)
    inverse, rotation = page.derotation_matrix, page.rotation
    if rotation:
        page.set_rotation(0)
    try:
        page.wrap_contents()
        writer = fitz.TextWriter(page.rect, color=(.18, .22, .28))
        writer.append(fitz.Point(x, y), text, font=font, fontsize=size)
        crop = page.cropbox_position
        offset = fitz.Matrix(1, 0, 0, 1, -crop.x, -crop.y - page.mediabox.y0)
        writer.write_text(page, matrix=writer.ctm * inverse * ~page.transformation_matrix * offset)
    finally:
        if rotation:
            page.set_rotation(rotation)


def _fill(template, page, total, today):
    """Sustituye {pagina}, {total} y {fecha} en el texto del encabezado o pie."""
    return (template.replace("{pagina}", str(page)).replace("{página}", str(page))
            .replace("{total}", str(total)).replace("{fecha}", today))


def _lines(doc, index):
    if index >= doc.page_count:
        return []
    raw = doc[index].get_text("text", sort=True)
    return [normalize("NFC", " ".join(line.split())) for line in raw.splitlines() if line.strip()]


# Comparación visual: resolución del análisis, de las vistas que se envían y cuántas vistas como máximo.
VISUAL_DPI, VIEW_DPI, VISUAL_PAGES, VISUAL_VIEWS = 50, 60, 300, 24


def _gray(page, dpi):
    import numpy as np
    pix = page.get_pixmap(dpi=dpi, colorspace=fitz.csGRAY, annots=True)
    return np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width)


def _changed_zones(page_a, page_b):
    """Zonas que se ven distintas entre dos páginas del mismo tamaño, en fracciones del ancho y el alto."""
    import cv2
    import numpy as np
    a, b = _gray(page_a, VISUAL_DPI), _gray(page_b, VISUAL_DPI)
    if a.shape != b.shape:
        return [[0, 0, 1, 1]]
    mask = (cv2.absdiff(a, b) > 48).astype(np.uint8)
    if not mask.any():
        return []
    grown = cv2.dilate(mask, np.ones((3, 3), np.uint8), iterations=4)
    count, _, stats, _ = cv2.connectedComponentsWithStats(grown)
    h, w = mask.shape
    zones = []
    for x, y, bw, bh, _ in stats[1:count]:
        if mask[y:y + bh, x:x + bw].sum() < 3:
            continue
        zones.append([round(float(v), 4) for v in
                      (max(0, x - 2) / w, max(0, y - 2) / h, min(w, x + bw + 2) / w, min(h, y + bh + 2) / h)])
    zones.sort(key=lambda z: (z[1], z[0]))
    return zones[:12]


def _view(page, zones):
    """Vista JPEG pequeña de la página con las zonas marcadas en rojo, como data URL."""
    import base64
    from PIL import Image, ImageDraw
    pix = page.get_pixmap(dpi=VIEW_DPI, annots=True)
    image = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
    draw = ImageDraw.Draw(image)
    for x0, y0, x1, y1 in zones:
        draw.rectangle((x0 * pix.width, y0 * pix.height, x1 * pix.width, y1 * pix.height),
                       outline=(220, 38, 38), width=2)
    out = io.BytesIO()
    image.save(out, "JPEG", quality=72)
    return "data:image/jpeg;base64," + base64.b64encode(out.getvalue()).decode()


def _compare(original, other):
    """Las adiciones corresponden al segundo PDF. Se ignoran espacios de maquetación.

    Además del texto, cada página se compara por cómo se ve: zones marca lo que cambió aunque no sea texto,
    como una firma, un sello, una tabla o una imagen.
    """
    result = {"pages": [], "total": 0, "truncated": False}
    remaining, views = 180_000, 0
    for i in range(max(len(original), len(other))):
        old, new = _lines(original, i), _lines(other, i)
        both = i < min(len(original), len(other))
        zones = _changed_zones(original[i], other[i]) if both and i < VISUAL_PAGES else []
        if old == new and both and not zones:
            continue
        result["total"] += 1
        if remaining <= 0 or len(result["pages"]) >= 250:
            result["truncated"] = True
            continue
        changes = {"number": i + 1, "added": [], "removed": [], "zones": zones}
        if zones and views < VISUAL_VIEWS:
            changes["before"], changes["after"] = _view(original[i], zones), _view(other[i], zones)
            views += 1
        result["pages"].append(changes)
        for op, a, b, c, d in SequenceMatcher(None, old, new).get_opcodes():
            if op == "equal":
                continue
            for kind, lines, start, end in (("removed", old, a, b), ("added", new, c, d)):
                for index in range(start, end):
                    if remaining <= 0 or len(changes[kind]) >= 100:
                        result["truncated"] = True
                        break
                    line = lines[index]
                    limit = min(remaining, 1200)
                    if len(line) > limit:
                        line = line[:limit - 1] + "…"
                        result["truncated"] = True
                    changes[kind].append(line)
                    remaining -= len(line)
    return result


_PATTERNS = {
    # DNI peruano: ocho dígitos solos.
    "dni": re.compile(r"(?<!\d)\d{8}(?!\d)"),
    "email": re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+"),
}


def _plain(text):
    return " ".join(normalize("NFC", text).casefold().split())


_COLORS = {"yellow": (1, .86, .1), "green": (.55, .9, .45), "pink": (1, .6, .8), "blue": (.55, .8, 1)}


def _variants(terms):
    # search_for solo ignora mayúsculas sin tilde: se buscan también las formas usuales.
    return dict.fromkeys(v for t in terms for v in (t, t.lower(), t.upper(), t.title(), t.capitalize()))


def _highlight(doc, indices, options):
    """Resalta el texto buscado con anotaciones estándar; la nota opcional se ve en cualquier lector."""
    terms, color = options.get("terms", []), options.get("color", "yellow")
    note, author = options.get("note", ""), options.get("author", "")
    if (not isinstance(terms, list) or len(terms) > 30 or not all(isinstance(t, str) for t in terms)
            or color not in _COLORS or not isinstance(note, str) or not isinstance(author, str)):
        raise ValueError("Opciones de resaltado incorrectas.")
    terms = list(dict.fromkeys(t for t in (normalize("NFC", " ".join(t.split())) for t in terms) if t))
    if not terms:
        raise ValueError("Escribe el texto que quieres resaltar.")
    if any(len(t) < 2 or len(t) > 100 for t in terms) or len(note) > 500 or len(author) > 60:
        raise ValueError("El texto admite de 2 a 100 caracteres y la nota hasta 500.")
    note, author = normalize("NFC", note.strip()), normalize("NFC", " ".join(author.split()))
    total = 0
    for i in indices:
        page = doc[i]
        found = {}
        for v in _variants(terms):
            for quad in page.search_for(v, quads=True):
                found.setdefault(tuple(round(c, 2) for c in quad.rect), quad)
        for quad in found.values():
            annot = page.add_highlight_annot(quad)
            annot.set_colors(stroke=_COLORS[color])
            if note or author:
                annot.set_info(content=note, title=author)
            annot.update()
            total += 1
    if not total:
        raise ValueError("No se encontró ese texto en las páginas elegidas. Si es un escaneo, reconoce el texto con OCR primero.")


def _redact(doc, indices, options):
    """Tacha de verdad: borra el texto, la imagen debajo y los datos repetidos fuera de la página."""
    terms, patterns = options.get("terms", []), options.get("patterns", [])
    if (not isinstance(terms, list) or not isinstance(patterns, list) or len(terms) > 30
            or not all(isinstance(t, str) for t in terms) or any(p not in _PATTERNS for p in patterns)):
        raise ValueError("Opciones de tachado incorrectas.")
    terms = list(dict.fromkeys(t for t in (normalize("NFC", " ".join(t.split())) for t in terms) if t))
    if any(len(t) < 2 or len(t) > 100 for t in terms):
        raise ValueError("Cada texto a tachar debe tener de 2 a 100 caracteres.")
    if not terms and not patterns:
        raise ValueError("Escribe el texto a tachar o elige DNI o correos.")
    regex = [_PATTERNS[p] for p in dict.fromkeys(patterns)]
    wanted = [_plain(t) for t in terms]

    def leftover(text):
        plain = _plain(text)
        return any(t in plain for t in wanted) or any(r.search(text) for r in regex)

    total = 0
    for i in indices:
        page = doc[i]
        for widget in page.widgets() or []:
            if leftover(str(widget.field_value or "")):
                raise ValueError(f"La página {i + 1} tiene un campo de formulario con ese dato. "
                                 "Bórralo del campo y vuelve a tachar.")
        boxes = list({tuple(box): box for v in _variants(terms) for box in page.search_for(v)}.values())
        for word in page.get_text("words"):
            if any(r.search(word[4]) for r in regex):
                boxes.append(fitz.Rect(word[:4]))
        for annot in list(page.annots() or []):
            info = annot.info
            if leftover(info.get("content", "") + " " + info.get("title", "")):
                page.delete_annot(annot)
        for box in boxes:
            page.add_redact_annot(box, fill=(0, 0, 0))
        if boxes:
            page.apply_redactions(images=fitz.PDF_REDACT_IMAGE_PIXELS)
            total += len(boxes)
        if leftover(page.get_text()):
            raise ValueError(f"No se pudo tachar todo en la página {i + 1}: el texto está partido en "
                             "varias líneas o con otro espaciado. Tacha esa parte por separado.")
    if not total:
        raise ValueError("No se encontró ese texto en las páginas elegidas. Si es un escaneo, reconoce el texto con OCR primero.")
    # El mismo dato puede repetirse en las propiedades del archivo y en los marcadores.
    def scrub(text):
        for t in terms:
            text = re.sub(re.escape(t), "█████", text, flags=re.IGNORECASE)
        for r in regex:
            text = r.sub("█████", text)
        return text
    meta = doc.metadata or {}
    clean = {k: scrub(v) for k, v in meta.items() if isinstance(v, str) and k in
             ("title", "author", "subject", "keywords", "creator", "producer")}
    if any(clean[k] != meta.get(k) for k in clean):
        doc.set_metadata(clean)
    toc = doc.get_toc(simple=False)
    if any(leftover(entry[1]) for entry in toc):
        doc.set_toc([[e[0], scrub(e[1]), *e[2:]] for e in toc])
    if leftover(doc.get_xml_metadata() or ""):
        doc.del_xml_metadata()


def _groups(options, count):
    """Partes para dividir: cada N páginas o intervalos separados por punto y coma."""
    mode = options.get("mode", "every")
    if mode == "every":
        size = options.get("every")
        if type(size) is not int or not 1 <= size < count:
            raise ValueError(f"Indica cada cuántas páginas cortar, del 1 al {count - 1}.")
        groups = [list(range(i, min(i + size, count))) for i in range(0, count, size)]
    elif mode == "ranges":
        text = options.get("ranges")
        if not isinstance(text, str) or not text.strip():
            raise ValueError("Escribe las partes separadas por punto y coma, por ejemplo 1-3; 4-6.")
        groups = [_selection(part, count) for part in text.split(";") if part.strip()]
        if len(groups) < 2 and groups[0] == list(range(count)):
            raise ValueError("Esa parte es el PDF entero. Indica al menos dos partes.")
    else:
        raise ValueError("Opciones de división incorrectas.")
    if len(groups) > 500:
        raise ValueError("Se pueden crear hasta 500 partes.")
    return groups


def _split(data, password, encrypted, options, count):
    archive = io.BytesIO()
    with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as zipped:
        for n, group in enumerate(_groups(options, count), 1):
            with _open(data, password) as (part, _):
                if part.is_form_pdf:
                    # Igual que al extraer: copiar las páginas conserva los campos.
                    if encrypted:
                        raise ValueError("No se puede dividir este formulario sin perder su cifrado.")
                    with fitz.open() as selected:
                        for i in group:
                            selected.insert_pdf(part, from_page=i, to_page=i)
                        piece = _save(selected, "", False)
                else:
                    part.select(group)
                    piece = _save(part, password, encrypted)
            contiguous = group == list(range(group[0], group[-1] + 1))
            label = (f"pagina {group[0] + 1}" if len(group) == 1 else
                     f"paginas {group[0] + 1}-{group[-1] + 1}" if contiguous else f"{len(group)} paginas")
            zipped.writestr(f"Parte {n:02d} - {label}.pdf", piece)
    return archive.getvalue()


def _empty(page) -> bool:
    return not (page.get_text().strip() or page.get_images() or page.get_drawings()
                or page.first_annot or page.first_widget)


def process(data: bytes, action: str, options: dict, extra: bytes | None = None,
            password: str = "") -> bytes | dict:
    """Genera un PDF o, para compare, las diferencias textuales por página."""
    if not isinstance(options, dict):
        raise ValueError("Opciones de documento incorrectas.")
    compare = action == "compare"
    with _open(data, password, compare=compare) as (doc, encrypted):
        if action in ("merge", "compare", "photos"):
            with _open(extra, additional=True, compare=compare) as (other, _):
                if compare:
                    return _compare(doc, other)
                # Fotos sobre un PDF nuevo en blanco: el resultado son solo las fotos.
                if action == "photos" and len(doc) == 1 and not encrypted and _empty(doc[0]):
                    return extra
                # after = número de páginas tras las que se inserta: 0 al principio y, por defecto, al final.
                after = options.get("after", len(doc))
                if type(after) is not int or not 0 <= after <= len(doc):
                    raise ValueError(f"Indica una posición del 0 al {len(doc)} para insertar el PDF.")
                doc.insert_pdf(other, start_at=after if after < len(doc) else -1)
        elif action == "outline-read":
            return {"entries": [{"level": lvl, "title": title, "page": page}
                                for lvl, title, page in doc.get_toc(simple=True)]}
        elif action == "outline":
            doc.set_toc(_outline(options.get("entries"), len(doc)))
        elif action == "pdfa":
            import pdfa_export
            return pdfa_export.convert(data, encrypted, options.get("mode", "text"), password)
        elif action == "split":
            return _split(data, password, encrypted, options, len(doc))
        elif action == "protect":
            return _save(doc, password, encrypted, new_password=options.get("password") or "")
        elif action == "compress":
            target = options.get("target_kb") or 0
            if type(target) is not int or not 0 <= target <= 1024 * 1024:
                raise ValueError("Indica el tamaño máximo en KB, por ejemplo 2048 para 2 MB.")
            # rewrite_images puede perder referencias a fuentes al conservar
            # el cifrado en MuPDF 1.26. En estos archivos solo se usa Deflate.
            images = not encrypted and any(doc.get_page_images(i) for i in range(len(doc)))
            if images:
                doc.rewrite_images(dpi_threshold=240, dpi_target=180, quality=85, bitonal=False)
            compact = _save(doc, password, encrypted, compress=True)
            best = compact if len(compact) < len(data) else data
            if target and images and len(best) > target * 1024:
                best = _shrink(data, target * 1024, best)
            return best
        elif action in ("extract", "rotate", "number", "watermark", "headerfooter", "redact", "highlight"):
            indices = _selection(options.get("range", ""), len(doc))
            if action == "extract":
                if indices == list(range(len(doc))):
                    return data
                # select() elimina el árbol AcroForm en MuPDF 1.26. Copiar las
                # páginas restaura los campos solo en el documento de destino.
                if doc.is_form_pdf:
                    if encrypted:
                        raise ValueError("No se pueden extraer páginas de este formulario sin perder su cifrado.")
                    with fitz.open() as selected:
                        for i in indices:
                            selected.insert_pdf(doc, from_page=i, to_page=i)
                        return _save(selected, "", False)
                doc.select(indices)
            elif action == "redact":
                _redact(doc, indices, options)
            elif action == "highlight":
                _highlight(doc, indices, options)
            elif action == "rotate":
                degrees = options.get("degrees")
                if type(degrees) is not int or degrees % 90:
                    raise ValueError("El giro debe ser un múltiplo entero de 90 grados.")
                for i in indices:
                    page = doc[i]
                    page.set_rotation((page.rotation + degrees) % 360)
            elif action == "headerfooter":
                header, footer = options.get("header", ""), options.get("footer", "")
                align, today = options.get("align", "center"), options.get("date", "")
                if (not isinstance(header, str) or not isinstance(footer, str) or not isinstance(today, str)
                        or align not in ("left", "center", "right")):
                    raise ValueError("Opciones de encabezado y pie incorrectas.")
                header, footer = (normalize("NFC", " ".join(t.split())) for t in (header, footer))
                if not header and not footer:
                    raise ValueError("Escribe el texto del encabezado, del pie o de ambos.")
                if len(header) > 200 or len(footer) > 200 or len(today) > 40:
                    raise ValueError("El encabezado y el pie admiten hasta 200 caracteres.")
                font = fitz.Font("helv")
                for i in indices:
                    for template, top in ((header, True), (footer, False)):
                        if template:
                            _band(doc[i], _fill(template, i + 1, len(doc), today), top, align, font)
            elif action == "number":
                start, position = options.get("start", 1), options.get("position", "center")
                if type(start) is not int or position not in ("left", "center", "right"):
                    raise ValueError("Indica un número entero y una posición de pie de página.")
                for n, i in enumerate(indices, start):
                    _number(doc[i], str(n), position)
            else:
                text, opacity = options.get("text"), options.get("opacity", .2)
                if not isinstance(text, str) or not text.strip():
                    raise ValueError("Escribe el texto de la marca de agua.")
                if not isinstance(opacity, (float, int)) or not .05 <= opacity <= .8:
                    raise ValueError("La opacidad debe estar entre el 5 % y el 80 %.")
                text = normalize("NFC", " ".join(text.split()))
                font = fitz.Font("hebo")
                for i in indices:
                    _watermark(doc[i], text, opacity, font)
        else:
            raise ValueError("Operación de PDF no reconocida.")
        return _save(doc, password, encrypted)
