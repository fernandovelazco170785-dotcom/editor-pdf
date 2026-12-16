"""Edición de texto digital. Coordenadas visibles en puntos desde arriba a la izquierda.

Las operaciones mutan la copia de trabajo, nunca el archivo del usuario. Los
rectángulos privados se calculan al importar, no a partir del bloque desplazado.
"""

from collections import Counter
from functools import lru_cache
from itertools import groupby
from math import atan2, degrees, isfinite
import os
from pathlib import Path
import re
from statistics import median
import unicodedata

import pymupdf as fitz
from fontTools.ttLib import TTFont


_PREFERRED = ("Arial", "Times New Roman", "Georgia", "Segoe UI", "Calibri", "Verdana",
              "Trebuchet MS", "Courier New", "Consolas", "Century Gothic", "Arial Narrow")
_BUILTINS = {
    "Arial": ("helv", "hebo", "heit", "hebi"),
    "Times New Roman": ("tiro", "tibo", "tiit", "tibi"),
    "Courier New": ("cour", "cobo", "coit", "cobi"),
}
_SPANISH = {ord(c) for c in "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789"
                            "ñÑÁÉÍÓÚáéíóúÜü¿¡€"}


def _name_key(name):
    return re.sub(r"[^a-z0-9]", "", name.split("+")[-1].lower())


def _font_catalog():
    """Lee las cuatro variantes de cada familia sin aceptar rutas del documento."""
    roots = [Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts"]
    if os.environ.get("LOCALAPPDATA"):
        roots.append(Path(os.environ["LOCALAPPDATA"]) / "Microsoft/Windows/Fonts")
    candidates = {}
    for root in roots:
        for path in sorted(root.glob("*.ttf")):
            try:
                if path.is_symlink() or path.stat().st_size > 40 * 1024 ** 2:
                    continue
                with TTFont(path, lazy=True) as ttf:
                    if "glyf" not in ttf or "fvar" in ttf or "OS/2" not in ttf:
                        continue
                    metrics = ttf["OS/2"]
                    # OpenType OS/2.fsType 0 y 8 permiten incrustación editable.
                    # La igualdad exacta excluye también la prohibición de subconjuntos.
                    if metrics.fsType not in (0, 8):
                        continue
                    family = ttf["name"].getDebugName(1)
                    if not family or not re.fullmatch(r"[\w .-]{1,80}", family):
                        continue
                    bold = bool(metrics.fsSelection & 32)
                    italic = bool(metrics.fsSelection & (1 | 512))
                    slot = int(bold) + 2 * int(italic)
                    rank = abs(metrics.usWeightClass - (700 if bold else 400))
                    variants = candidates.setdefault(family, {})
                    if slot not in variants or rank < variants[slot][0]:
                        variants[slot] = (rank, path, ttf["name"].getDebugName(6))
            except Exception:
                # Las fuentes instaladas por terceros pueden tener tablas incompletas.
                continue
    families, aliases = {}, {}
    for name, variants in candidates.items():
        if len(variants) < 4:
            continue
        paths = tuple(variants[i][1] for i in range(4))
        try:
            for path in paths:
                with TTFont(path, lazy=True) as ttf:
                    if not _SPANISH.issubset(ttf.getBestCmap()):
                        break
            else:
                families[name] = paths
                for face, (_, _, postscript) in variants.items():
                    if postscript:
                        aliases[_name_key(postscript)] = (name, face)
        except Exception:
            continue
    return families, aliases


_FACES, _POSTSCRIPT = _font_catalog()
FONT_FAMILIES = [f for f in _PREFERRED if f in _FACES or f in _BUILTINS]
FONT_FAMILIES += sorted(_FACES.keys() - set(FONT_FAMILIES), key=str.casefold)
_PREFIXES = sorted(((_name_key(f), f) for f in FONT_FAMILIES), key=lambda pair: -len(pair[0]))
_FLAGS = (fitz.TEXTFLAGS_DICT & ~fitz.TEXT_PRESERVE_IMAGES
          & ~fitz.TEXT_PRESERVE_LIGATURES & ~fitz.TEXT_CID_FOR_UNKNOWN_UNICODE)
_ALIGNMENTS = {"left": 0, "center": .5, "right": 1}


@lru_cache(maxsize=48)
def _font(family, bold, italic):
    family = family if family in FONT_FAMILIES else "Arial"
    face = int(bool(bold)) + 2 * int(bool(italic))
    if family in _FACES:
        return fitz.Font(fontfile=str(_FACES[family][face]))
    return fitz.Font(_BUILTINS[family][face])


def _rotation(page):
    # En PyMuPDF 1.26 la traslación de rotation_matrix sigue en unidades del
    # CropBox, mientras que get_text y get_pixmap ya incorporan /UserUnit.
    matrix = page.rotation_matrix
    if page.rotation in (90, 180):
        matrix.e = page.rect.width
    if page.rotation in (180, 270):
        matrix.f = page.rect.height
    return matrix


def _style(span):
    name, flags = span["font"], span["flags"]
    key = _name_key(name)
    family, slot = _POSTSCRIPT.get(key, (None, 0))
    if not family:
        family = next((f for prefix, f in _PREFIXES if prefix and key.startswith(prefix)), None)
    if not family:
        # Las fuentes base 14 de MuPDF se incrustan como Nimbus en lugar de
        # Helvetica, Times o Courier. Reconocerlas por nombre antes que por
        # las banderas, que en NimbusSans marcan serifa por error.
        if key.startswith(("helvetica", "nimbussans", "arial")):
            family = "Arial"
        elif key.startswith(("nimbusmono", "courier")) or flags & fitz.TEXT_FONT_MONOSPACED:
            family = "Courier New"
        elif key.startswith(("nimbusroman", "times")) or flags & fitz.TEXT_FONT_SERIFED:
            family = "Times New Roman"
        else:
            family = "Arial"
    return {
        "originalFont": name, "font": family, "size": round(span["size"], 3),
        "bold": bool(slot & 1 or flags & fitz.TEXT_FONT_BOLD or "bold" in key or "black" in key),
        "italic": bool(slot & 2 or flags & fitz.TEXT_FONT_ITALIC or "italic" in key or "oblique" in key),
        # Los trazos decorativos del original permanecen como vectores.
        "underline": False, "strike": False,
        "color": f'#{span["color"]:06x}',
    }


def _text_spacing(span, rotation, direction):
    """Distingue el espaciado constante de las letras de un espacio entre palabras."""
    chars = span["chars"]
    if rotation.a and rotation.c:
        boxes = [(fitz.recover_char_quad(direction, span, c) * rotation).rect for c in chars]
        start, end, sign = 0, 2, 1
    else:
        boxes = [c["bbox"] for c in chars]
        axis = 0 if rotation.a else 1
        sign = rotation.a or rotation.c
        start, end = (axis, axis + 2) if sign > 0 else (axis + 2, axis)
    actual = [b for b, c in zip(boxes, chars) if not c["synthetic"]]
    gaps = [sign * (b[start] - a[end]) for a, b in zip(actual, actual[1:])]
    spacing = 0
    if len(gaps) >= 2:
        typical = median(gaps)
        tolerance = .02 + .002 * span["size"]
        matches = sum(abs(g - typical) < tolerance for g in gaps)
        if tolerance < abs(typical) < .5 * span["size"] and matches >= len(gaps) * .8:
            spacing = round(typical, 3)
    if spacing:
        chars = [c for c, b in zip(chars, boxes) if not c["synthetic"]
                 or abs(b[end] - b[start]) > spacing + tolerance]
    return "".join(c["c"] for c in chars).replace("\u00a0", " "), spacing


def _piece(span, local, angle, direction, vertical):
    if not span.get("alpha", 255) or span["size"] < 0.1:
        return None
    text, spacing = _text_spacing(span, local, direction)
    if not text.strip():
        return None
    oblique = angle % 90 != 0
    box = ((fitz.recover_quad(direction, span) * local).rect if oblique
           else fitz.Rect(span["bbox"]) * local)
    if box.is_empty or box.is_infinite:
        return None
    origin = fitz.Point(span["origin"]) * local
    size = span["size"]
    if oblique or vertical:
        # Un rectángulo que abarca una línea diagonal alcanzaría los renglones
        # vecinos. Retirar cada glifo desde un punto interior de su cuadrilátero.
        stripes = []
        for ch in span["chars"]:
            if ch["synthetic"]:
                continue
            r = fitz.Rect(ch["bbox"])
            x, y = (r.x0 + r.x1) / 2, (r.y0 + r.y1) / 2
            d = max(.01, min(size * .025, r.width / 4, r.height / 4))
            stripes.append([x - d, y - d, x + d, y + d])
    else:
        # Interceptar el interior sin tocar las métricas de filas adyacentes.
        mid = origin.y - .32 * size
        delta = min(box.width * .08, size * .025)
        stripe = fitz.Rect(box.x0 + delta, mid - .045 * size,
                           box.x1 - delta, mid + .045 * size) * ~local
        stripes = [list(stripe)]
    return {
        "text": text, "x": origin.x, "base": origin.y,
        "width": box.x1 - origin.x, "style": dict(_style(span), letterSpacing=spacing, angle=angle),
        "stripes": stripes,
    }


def _aligned(parts):
    """Un margen común permite reconocer el párrafo incluso si está centrado."""
    first = parts[0]
    for align, factor in _ALIGNMENTS.items():
        anchor = first["x"] + first["width"] * factor
        if all(abs(p["x"] + p["width"] * factor - anchor) < first["style"]["size"] * .18
               for p in parts[1:]):
            return align
    return None


def _can_join(parts, item):
    first, last = parts[0], parts[-1]
    size = first["style"]["size"]
    gap = item["base"] - last["base"]
    if item["style"] != first["style"] or not .98 * size <= gap <= 1.75 * size:
        return False
    if len(parts) > 1 and abs(gap - (parts[1]["base"] - first["base"])) > .065 * size:
        return False
    return (not re.match(r"^\s*(?:[•●▪–-]|\d+[.)])\s+", item["text"])
            and _aligned([*parts, item]) is not None)


def _block(parts, right):
    first = parts[0]
    style = first["style"]
    size = style["size"]
    step = (parts[-1]["base"] - first["base"]) / (len(parts) - 1) if len(parts) > 1 else 1.2 * size
    step = max(size, step)
    font = _font(style["font"], style["bold"], style["italic"])
    width = max(max(p["width"], font.text_length(p["text"], fontsize=size)
                    + style["letterSpacing"] * len(p["text"])) for p in parts)
    align = _aligned(parts)
    width += max(1.25, size * .05)
    x = first["x"] + (first["width"] - width) * _ALIGNMENTS[align]
    if right is not None:
        width = min(right - x, width)
    origin = fitz.Point(x, first["base"] - .35 * size - step / 2) * fitz.Matrix(style["angle"])
    return {
        **style, "text": "\n".join(p["text"] for p in parts),
        "x": round(origin.x, 3), "y": round(origin.y, 3),
        "w": round(max(1, width), 3), "h": round(len(parts) * step, 3),
        "align": align, "lineHeight": round(step / size, 4),
        "_rects": [rect for p in parts for rect in p["stripes"]],
    }


def _page_text(page):
    # Widgets have their own editable layer. Their appearance streams would
    # otherwise appear a second time in normal text, TXT exports and AI input.
    if not page.parent.is_form_pdf:
        return page.get_text("rawdict", flags=_FLAGS)
    original = page.rotation
    try:
        if original:
            page.set_rotation(0)
        display = page.get_displaylist(annots=False)
        return fitz.TextPage(display.get_textpage(_FLAGS)).extractRAWDICT()
    finally:
        if original:
            page.set_rotation(original)


def extract(page: fitz.Page) -> list[dict]:
    """Devuelve cajas locales y ángulo CSS horario alrededor de la esquina x,y."""
    rotation = _rotation(page)
    result = []
    group = []
    for block in _page_text(page)["blocks"]:
        for j, line in enumerate(block.get("lines", [])):
            dx, dy = line["dir"]
            # Trabajar con las líneas horizontales en su propio eje, incluidos
            # los giros de página. Al final _block devuelve el ancla visible.
            angle = round(degrees(atan2(dx * rotation.b + dy * rotation.d,
                                        dx * rotation.a + dy * rotation.c)), 3)
            if angle == -180:
                angle = 180
            local = rotation * fitz.Matrix(-angle) if angle else rotation
            parts = [part for span in line["spans"]
                     if (part := _piece(span, local, angle, line["dir"], line["wmode"]))]
            # MuPDF a veces corta un párrafo en varios bloques si el interlineado
            # supera 1,5. Permitir la continuación para renglones de cuerpo largo.
            short_row = not j and group and group[-1]["width"] < group[-1]["style"]["size"] * 8
            if group and (short_row or len(parts) != 1 or not _can_join(group, parts[0])):
                result.append(_block(group, None if group[0]["style"]["angle"] else page.rect.width))
                group = []
            if len(parts) == 1:
                group.append(parts[0])
            else:
                for i, part in enumerate(parts):
                    right = parts[i+1]["x"] if i+1 < len(parts) else (None if angle else page.rect.width)
                    result.append(_block([part], right))
    if group:
        result.append(_block(group, None if group[0]["style"]["angle"] else page.rect.width))
    # Mantener los identificadores anteriores de los proyectos horizontales.
    counts = Counter()
    for block in result:
        prefix = "r" if block["angle"] else "t"
        block["id"] = f"{prefix}{counts[prefix]}"
        counts[prefix] += 1
    return result


def _letters(text):
    return Counter(ch for ch in text if not ch.isspace())


def remove(page: fitz.Page, originals: list[dict]) -> None:
    """Suprime texto digital y conserva fondos. Trabajar sobre una copia descartable."""
    if not originals:
        return
    if any(page.annots(types=[fitz.PDF_ANNOT_REDACT])):
        raise ValueError("Hay marcas de censura pendientes en esta página. Resuélvelas antes de editarla.")
    expected = _letters(page.get_text("text", flags=_FLAGS))
    doc = page.parent
    # apply_redactions también retira enlaces sobre el texto. Guardar la matriz
    # de anotaciones para conservar acciones, enlaces y widgets sin reconstruirlos.
    kind, annotations = doc.xref_get_key(page.xref, "Annots")
    if kind == "xref":
        annotations = doc.xref_object(int(annotations.split()[0]))
    for original in originals:
        expected.subtract(_letters(original["text"]))
        for rect in original["_rects"]:
            page.add_redact_annot(fitz.Rect(rect), fill=False, cross_out=False)
    page.apply_redactions(images=fitz.PDF_REDACT_IMAGE_NONE, graphics=fitz.PDF_REDACT_LINE_ART_NONE,
                          text=fitz.PDF_REDACT_TEXT_REMOVE)
    if kind in ("array", "xref"):
        doc.xref_set_key(page.xref, "Annots", annotations)
    if _letters(page.get_text("text", flags=_FLAGS)) != expected:
        raise ValueError("El texto se superpone con otros caracteres y no se puede separar sin alterar la página.")


def _hidden_runs(span, masks, rotation):
    # Una capa de OCR puede juntar dos columnas en el mismo span. Agrupar
    # solamente palabras consecutivas que coincidan con las máscaras editadas.
    run, region = [], fitz.Rect()
    for blank, chars in groupby(span["chars"], key=lambda c: c["c"].isspace()):
        if blank:
            continue
        word, box = [], fitz.Rect()
        for ch in chars:
            word.append(ch["c"])
            box |= fitz.Rect(ch["bbox"])
        box *= rotation
        if any(mask.intersects(box) and
               (mask & box).get_area() > .3 * min(mask.get_area(), box.get_area())
               for mask in masks):
            region |= box
            run.extend(word)
        elif run:
            yield "".join(run), region
            run, region = [], fitz.Rect()
    if run:
        yield "".join(run), region


def remove_invisible(page: fitz.Page, originals: list[dict]) -> None:
    """Retira solo las palabras de la capa OCR previa correspondientes a las máscaras editadas."""
    masks = [fitz.Rect(box) for original in originals for box, _ in original["_masks"]]
    if not masks:
        return
    rotation = _rotation(page)
    inverse = ~rotation
    targets, visible = [], []
    for block in _page_text(page)["blocks"]:
        for line in block.get("lines", []):
            for span in line["spans"]:
                if span.get("alpha", 255):
                    visible.append(fitz.Rect(span["bbox"]))
                    continue
                for text, box in _hidden_runs(span, masks, rotation):
                    inset = min(box.width * .08, .2)
                    middle = (box.y0 + box.y1) / 2
                    delta = box.height * .035
                    stripe = fitz.Rect(box.x0 + inset, middle - delta,
                                       box.x1 - inset, middle + delta) * inverse
                    targets.append({"text": text, "_rects": [stripe]})
    if any(rect.intersects(t["_rects"][0]) for rect in visible for t in targets):
        raise ValueError("La capa OCR se cruza con texto visible y no se puede separar.")
    remove(page, targets)


def _number(value, lower, upper):
    n = float(value)
    if not isfinite(n) or not lower <= n <= upper:
        raise ValueError("Medidas de texto no válidas.")
    return n


def _paragraph_ends(text, lines):
    """Ubica los saltos explícitos de párrafo entre los ajustes de línea del navegador."""
    ends = {len(lines) - 1}
    pos = 0
    for i, line in enumerate(lines):
        start = text.find(line.strip(" "), pos)
        if start < 0:
            continue
        pos = start + len(line.strip(" "))
        while pos < len(text) and text[pos] in " \t":
            pos += 1
        if text[pos:pos+1] == "\n":
            ends.add(i)
            pos += 1
    return ends


def _line(writer, text, x, y, font, size, spacing, extra):
    # Euclid uses one CID for the interpunct and the multiplication dot.
    # A separate font for the interpunct preserves both Unicode values even
    # in the same line, without rewriting the mathematical symbol globally.
    if "·" in text and font.has_glyph(183) and font.has_glyph(183) == font.has_glyph(0x22C5):
        for part in re.split("(·)", text):
            if not part:
                continue
            if part == "·":
                writer.append((x, y), part, font=fitz.Font("helv"), fontsize=size)
            else:
                _line(writer, part, x, y, font, size, spacing, extra)
            x += font.text_length(part, fontsize=size) + spacing * len(part) + extra * part.count(" ")
        return
    if not spacing and not extra:
        writer.append((x, y), text, font=font, fontsize=size)
        return
    # El TextWriter guarda avances por glifo en el propio operador TJ de PDF.
    chunks = text if spacing else re.findall(r"[^ ]+ ?| ", text)
    for chunk in chunks:
        _, end = writer.append((x, y), chunk, font=font, fontsize=size)
        x = end.x + spacing + (extra if chunk.endswith(" ") else 0)


def _draw_block(page, block, inverse, fonts, invisible):
    lines = block.get("lines")
    if lines is None:
        lines = block["text"].split("\n")
    if not isinstance(lines, list) or any(not isinstance(line, str) for line in lines):
        raise ValueError("Se esperaba una lista de líneas de texto.")
    if not any(lines):
        return
    size = _number(block["size"], .1, 5000)
    width = _number(block["w"], 0, 1000000)
    x, y = (_number(block[key], -1000000, 1000000) for key in ("x", "y"))
    angle = _number(block.get("angle", 0), -float("inf"), float("inf")) % 360
    if angle:
        # CSS transform-origin: 0 0. Se aplica a glifos y trazos por igual.
        anchor = fitz.Matrix(1, 0, 0, 1, x, y)
        inverse = ~anchor * fitz.Matrix(angle) * anchor * inverse
    step = size * _number(block.get("lineHeight", 1.2), .2, 10)
    spacing = _number(block.get("letterSpacing", 0), -500, 500)
    font = _font(block["font"], bool(block.get("bold")), bool(block.get("italic")))
    fonts[font.name] = font
    if not re.fullmatch(r"#[0-9a-fA-F]{6}", block["color"]):
        raise ValueError("Color de texto no válido.")
    color = tuple(c / 255 for c in bytes.fromhex(block["color"][1:]))
    align = block.get("align", "left")
    if align not in _ALIGNMENTS and align != "justify":
        raise ValueError("Alineación no válida.")
    ends = _paragraph_ends(block.get("text", ""), lines) if align == "justify" else set()
    writer = fitz.TextWriter(page.rect, color=color)
    for i, line in enumerate(lines):
        if not line:
            continue
        line = unicodedata.normalize("NFC", line.replace("\t", "    "))
        base = y + step * (i + .5) + .35 * size
        length = font.text_length(line, fontsize=size) + len(line) * spacing
        start = x + _ALIGNMENTS.get(align, 0) * (width - length)
        spaces = line.rstrip().count(" ")
        extra = 0
        if align == "justify" and spaces and i not in ends:
            extra = max(0, width - length) / spaces
        _line(writer, line, start, base, font, size, spacing, extra)
        for decoration, offset in (("underline", .1), ("strike", -.29)):
            if not invisible and block.get(decoration):
                ly = base + size * offset
                page.draw_line(fitz.Point(start, ly) * inverse,
                               fitz.Point(start + length + extra * spaces, ly) * inverse,
                               color=color, width=size * .055)
    # TextWriter incluye un desplazamiento propio de CropBox. Compensarlo
    # resulta imprescindible cuando los márgenes de recorte son asimétricos.
    crop = page.cropbox_position
    offset = fitz.Matrix(1, 0, 0, 1, -crop.x, -crop.y - page.mediabox.y0)
    matrix = writer.ctm * inverse * ~page.transformation_matrix * offset
    writer.write_text(page, matrix=matrix, render_mode=3 if invisible else 0)


def _utf16_destination(match):
    # MuPDF 1.26 puede escribir directamente valores UCS-4 de cinco o seis
    # dígitos. Las entradas de destino de ToUnicode representan UTF-16BE.
    scalar = int(match.group(1), 16)
    if 0x10000 <= scalar <= 0x10ffff:
        return b"<" + chr(scalar).encode("utf-16-be").hex().encode("ascii") + b">"
    return match.group(0)


def _map_spaces(page, first_xref, fonts):
    """Algunas fuentes asignan el mismo glifo a un espacio y a un espacio fijo.

    Al invertir ese mapa, MuPDF puede convertir los espacios en U+00A0 y los
    guiones en U+00AD, lo que impide buscar la frase original. Solo corregimos
    los mapas creados en esta escritura, nunca los del documento de entrada.
    """
    doc = page.parent
    seen = set()
    for xref, _, _, name, *_ in page.get_fonts():
        if xref < first_xref or name not in fonts or xref in seen:
            continue
        seen.add(xref)
        kind, ref = doc.xref_get_key(xref, "ToUnicode")
        if kind != "xref" or (obj := int(ref.split()[0])) < first_xref:
            continue
        original = data = doc.xref_stream(obj)
        data = re.sub(rb"<([0-9a-fA-F]{5,6})>(?=\s*$)", _utf16_destination, data, flags=re.M)
        font = fonts[name]
        # Segoe UI también comparte la pareja de paréntesis con U+FD3E y U+FD3F.
        left, right = font.has_glyph(40), font.has_glyph(41)
        if left and left == font.has_glyph(0xfd3e) and right == font.has_glyph(0xfd3f) == left + 1:
            pair = f"<{left:04x}> <{right:04x}> ".encode()
            data = data.replace(pair + b"<fd3e>", pair + b"<0028>")
        # Palatino Linotype comparte el guion con U+2011 dentro de un bfrange.
        # El resto del intervalo conserva sus destinos originales.
        hyphen = font.has_glyph(45)
        if hyphen and hyphen == font.has_glyph(0x2011):
            group = f"<{hyphen:04x}> <{hyphen + 4:04x}> ".encode()
            data = data.replace(group + b"<2011>", group + b"[<002d> <2012> <2013> <2014> <2015>]")
        for char, equivalents in ((" ", "\u00a0"), ("-", "\u00ad\u2010\u2011"), (";", "\u037e"),
                                  ("·", "\ua78f\u2219")):
            gid = font.has_glyph(ord(char))
            for equivalent in equivalents:
                if gid and gid == font.has_glyph(ord(equivalent)):
                    source = f"<{gid:04x}> <{ord(equivalent):04x}>\n".encode()
                    target = f"<{gid:04x}> <{ord(char):04x}>\n".encode()
                    data = data.replace(source, target)
        if data != original:
            doc.update_stream(obj, data)


def draw(page: fitz.Page, edits: list[dict], invisible: bool = False) -> None:
    """Dibuja texto seleccionable o una capa OCR invisible sobre la imagen original."""
    if not edits:
        return
    fonts = {}
    first_xref = page.parent.xref_length()
    rotation, inverse = page.rotation, ~_rotation(page)
    if rotation:
        page.set_rotation(0)
    try:
        page.wrap_contents()
        for block in edits:
            _draw_block(page, block, inverse, fonts, invisible)
        _map_spaces(page, first_xref, fonts)
    finally:
        if rotation:
            page.set_rotation(rotation)
