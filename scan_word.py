"""Word a partir de una página escaneada, con el aspecto del documento original.

El OCR entrega renglones sueltos, y en un texto justificado incluso pedazos de renglón.
Aquí se vuelven a unir y se arman párrafos con su alineación, sangría (también la
francesa de "Asunto : ..."), interlineado, espacio entre párrafos, tamaño, negrita y
subrayado. Cada página es una sección de Word del mismo tamaño y márgenes que el
escaneo, y el pie de página va en el pie de Word.

Lo que no es texto (membrete, logos, sellos, firmas, fotos) se recorta del escaneo y se
coloca en el mismo lugar de la página, delante del texto. Si una firma o un sello pisa
un texto, el texto queda editable y en el recorte se borra para que no salga dos veces.
Solo se arman como tabla las que tienen líneas dibujadas.
"""

from dataclasses import dataclass, field
from difflib import SequenceMatcher
import io
import re
from statistics import median

import cv2
import numpy as np
import pymupdf as fitz
from docx.enum.section import WD_SECTION
from docx.enum.table import WD_CELL_VERTICAL_ALIGNMENT, WD_ROW_HEIGHT_RULE, WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_TAB_ALIGNMENT
from docx.oxml import OxmlElement, parse_xml
from docx.oxml.ns import nsdecls, qn
from docx.shared import Pt, RGBColor
from PIL import Image

import ocr_es

FONT = "Arial"
LEADING = 1.15  # alto de renglón de Arial en interlineado sencillo
CAP = .19       # distancia del borde superior del renglón al tope de las mayúsculas
INK_DPI, PICTURE_DPI = 250, 200
_LIST = re.compile(r"^(?:\d{1,3}(?:\.\d{1,3})*[.)\-]?|[a-zA-Z][.)]|[IVXLC]{1,5}[.)]|[-•▪●◦*–>»➢✓]"
                   r"|\([a-z0-9]{1,2}\)|\([ivx]{1,4}\))$")
_ALIGN = {"left": WD_ALIGN_PARAGRAPH.LEFT, "center": WD_ALIGN_PARAGRAPH.CENTER,
          "right": WD_ALIGN_PARAGRAPH.RIGHT, "justify": WD_ALIGN_PARAGRAPH.JUSTIFY}


_TALL = set("ABCDEFGHIJKLMNOPQRSTUVWXYZÑbdfhklt0123456789ÁÉÍÓÚáéíóúñ%&/?¿!¡$#@")
_LOW = set("gjpqyQ,;()[]{}ç")
_ACCENT = set("ÁÉÍÓÚÑÜ")


def _clean(value):
    return re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff\ufffe\uffff]", "", str(value or ""))


def _union(rects):
    area = fitz.Rect(rects[0])
    for rect in rects[1:]:
        area |= rect
    return area


@dataclass
class Word:
    rect: fitz.Rect
    text: str
    size: float = 11.0
    bold: bool = False
    stroke: float = 0.0


@dataclass
class Line:
    parts: list            # grupos de palabras separados por tabulación
    color: str
    underline: bool = False
    marker: object = None  # viñeta dibujada a la izquierda: (caja, "dot" o "arrow")

    @property
    def size(self):
        return median([w.size for w in self.words for _ in range(max(1, len(w.text)))])

    @property
    def height(self):
        """Tamaño según el alto del renglón y las letras que tiene (con o sin "g", "p", "y")."""
        text = self.text
        # El alto que se mide es el de la palabra típica: una sola mayúscula con tilde
        # ("Única") no hace más alto todo el renglón.
        accents = sum(bool(_ACCENT & set(w.text)) for w in self.words)
        top = .9 if 2 * accents > len(self.words) else .73 if _TALL & set(text) else .53
        bottom = .21 if _LOW & set(text) else 0
        # Las cajas del OCR traen un margen de 8,5 % del alto, entre 0,75 y 1,5 puntos.
        h = median(w.rect.height for w in self.words)
        raw = h / 1.17
        if raw * .085 < .75:
            raw = h - 1.5
        elif raw * .085 > 1.5:
            raw = h - 3
        return raw / (top + bottom)

    @property
    def words(self):
        return [w for part in self.parts for w in part]

    @property
    def rect(self):
        return _union([w.rect for w in self.words])

    @property
    def text(self):
        return "\t".join(" ".join(w.text for w in part) for part in self.parts)

    @property
    def bold(self):
        return all(w.bold for w in self.words)


@dataclass
class Paragraph:
    lines: list
    align: str = "left"
    indent: float = 0.0
    first: float = 0.0
    tabs: list = field(default_factory=list)
    size: float = 11.0
    breaks: bool = False
    number: object = None  # lista de Word: (numId, posición del número, de la sangría)

    @property
    def rect(self):
        return _union([line.rect for line in self.lines])


@dataclass
class Region:
    rect: fitz.Rect
    solid: bool
    overlay: bool = False


class _Scan:
    """La página como imagen: tinta, manchas de color y grosor de los trazos."""

    def __init__(self, page):
        pix = page.get_pixmap(dpi=INK_DPI, annots=False, alpha=False)
        rgb = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width, pix.n)[..., :3]
        gray = cv2.cvtColor(np.ascontiguousarray(rgb), cv2.COLOR_RGB2GRAY)
        self.paper = max(1.0, float(np.percentile(gray, 85)))
        self.paper_rgb = np.maximum(1.0, np.percentile(rgb.reshape(-1, 3), 85, axis=0))
        saturation = rgb.max(axis=2).astype(np.int16) - rgb.min(axis=2)
        self.ink = (gray < self.paper * .62).astype(np.uint8)
        self.mark = ((gray < self.paper * .86) | (saturation > 60)).astype(np.uint8)
        self.kernel = np.ones((3, 3), np.uint8)
        self.scale = pix.width / page.rect.width
        self.height, self.width = gray.shape

    def box(self, rect):
        s = self.scale
        return (max(0, int(rect.x0 * s)), max(0, int(rect.y0 * s)),
                min(self.width, int(np.ceil(rect.x1 * s))), min(self.height, int(np.ceil(rect.y1 * s))))

    def stroke(self, rect):
        """Grosor del trazo en puntos (tinta entre medio contorno): la negrita es más gruesa."""
        x0, y0, x1, y1 = self.box(rect)
        ink = self.ink[y0:y1, x0:x1]
        area = int(ink.sum())
        if area < 12:
            return 0.0
        edge = int((ink - cv2.erode(ink, self.kernel)).sum())
        return 2 * area / max(1, edge) / self.scale

    def underline(self, rect, size):
        """Una raya continua al pie del renglón."""
        area = fitz.Rect(rect.x0 + 1, rect.y1 - .3 * rect.height, rect.x1 - 1, rect.y1 + .3 * size)
        x0, y0, x1, y1 = self.box(area)
        if x1 - x0 < 8 or y1 <= y0:
            return False
        return bool((self.ink[y0:y1, x0:x1].mean(axis=1) > .85).any())


# Renglones -----------------------------------------------------------------------------

def _fragments(segments):
    out = []
    for _, kind, value, *_ in segments:
        if kind != "text":
            continue
        text = " ".join(_clean(value.get("text")).split())
        if not text:
            continue
        tokens = text.split(" ")
        masks = value.get("_masks") or []
        size = float(value.get("size") or 11)
        if len(masks) == len(tokens):
            words = [Word(fitz.Rect(box), token, size) for (box, *_), token in zip(masks, tokens)]
        else:
            # Texto sin cajas por palabra: se reparten según el largo de cada palabra.
            rect = fitz.Rect(value["x"], value["y"], value["x"] + value["w"], value["y"] + value["h"])
            unit = rect.width / max(1, len(text))
            words, x = [], rect.x0
            for token in tokens:
                words.append(Word(fitz.Rect(x, rect.y0, x + unit * len(token), rect.y1), token, size))
                x += unit * (len(token) + 1)
        out.append((words, size, value.get("color") or "#000000"))
    return out


def _rows(fragments):
    """Pedazos a la misma altura forman un renglón."""
    rows = []
    for frag in sorted(fragments, key=lambda f: _union([w.rect for w in f[0]]).y0):
        rect = _union([w.rect for w in frag[0]])
        center = (rect.y0 + rect.y1) / 2
        for row in reversed(rows[-4:]):
            ref = max(row, key=lambda f: len(f[0]))
            ref_rect = _union([w.rect for w in ref[0]])
            if abs((ref_rect.y0 + ref_rect.y1) / 2 - center) < .45 * min(ref_rect.height, rect.height):
                row.append(frag)
                break
        else:
            rows.append([frag])
    return rows


def _lines(segments):
    rows = _rows(_fragments(segments))
    starts = [min(_union([w.rect for w in f[0]]).x0 for f in row) for row in rows]
    lines = []
    for n, row in enumerate(rows):
        row.sort(key=lambda f: f[0][0].rect.x0)
        weights = [(f[1], len("".join(w.text for w in f[0]))) for f in row]
        size = median([s for s, k in weights for _ in range(max(1, k))])
        colors = [f[2] for f in row for _ in f[0]]
        parts = [list(row[0][0])]
        for frag in row[1:]:
            gap = frag[0][0].rect.x0 - parts[-1][-1].rect.x1
            x = frag[0][0].rect.x0
            aligned = any(abs(x - s) < 3 for i, s in enumerate(starts) if i != n)
            if gap > 2.2 * size or (gap > .55 * size and aligned):
                parts.append(list(frag[0]))
            else:
                parts[-1].extend(frag[0])
        # Signos sueltos en los bordes del renglón son ruido del escaneo.
        while len(parts) > 1 and not any(c.isalnum() for w in parts[0] for c in w.text):
            parts.pop(0)
        while len(parts) > 1 and not any(c.isalnum() for w in parts[-1] for c in w.text):
            parts.pop()
        line = Line(parts, max(set(colors), key=colors.count))
        if _keep(line):
            lines.append(line)
    return lines


_REGULAR, _BOLD = fitz.Font("helv"), fitz.Font("hebo")


def _fit(line):
    """Tamaño de Arial que da a cada palabra el ancho que tiene en el escaneo.

    Se mide palabra por palabra, sin los espacios, que en un texto justificado se estiran.
    """
    words = [w for w in line.words if len(w.text) > 1]
    length = sum((_BOLD if w.bold else _REGULAR).text_length(w.text, 1) for w in words)
    if length < 2.5:
        return None
    # Las cajas del OCR traen alrededor de un punto de margen a cada lado.
    return sum(max(1.0, w.rect.width - 2) for w in words) / length


def _resize(line):
    size = _fit(line)
    if size:
        for w in line.words:
            w.size = size


def _keep(line):
    text = line.text
    letters = sum(c.isalnum() for c in text)
    if not letters:
        return False
    color = line.color if re.fullmatch("#[0-9a-fA-F]{6}", line.color or "") else "#000000"
    light = sum(int(color[i:i + 2], 16) for i in (1, 3, 5)) / 3
    # Marcas sueltas, sombras y lo que trasluce del reverso de la hoja.
    return not (light > 175 or (letters <= 2 and len(text.strip()) <= 3 and light > 110))


def _styles(lines, scan):
    """Negrita por palabra y subrayado por renglón, medidos en la tinta del escaneo."""
    for line in lines:
        _resize(line)
    ratios = []
    for line in lines:
        for w in line.words:
            w.stroke = scan.stroke(w.rect)
            if sum(c.isalpha() for c in w.text) >= 3 and w.stroke:
                ratios.append(w.stroke / line.size)
    base = median(ratios) if ratios else 0
    for line in lines:
        words = line.words
        for w in words:
            # Las mayúsculas tienen trazos más densos: piden más para contar como negrita.
            limit = 1.35 if w.text.isupper() else 1.18
            w.bold = bool(base and w.stroke and w.stroke / line.size > limit * base)
        # Palabras cortas ("de", "N°", ":") siguen a las vecinas: su trazo se mide mal.
        for i, w in enumerate(words):
            if sum(c.isalpha() for c in w.text) < 3:
                near = [words[j].bold for j in (i - 1, i + 1) if 0 <= j < len(words)
                        and sum(c.isalpha() for c in words[j].text) >= 3]
                if near:
                    w.bold = all(near)
        line.underline = scan.underline(line.rect, line.size)
        if any(w.bold for w in words):
            _resize(line)  # la negrita es más ancha: el tamaño se mide otra vez con ella


def _text_mask(scan, lines):
    mask = np.zeros((scan.height, scan.width), np.uint8)
    for line in lines:
        pad = max(1.0, .12 * line.size)
        for word in line.words:
            x0, y0, x1, y1 = scan.box(word.rect + (-pad, -pad, pad, pad))
            mask[y0:y1, x0:x1] = 1
    return mask


# Lo que el OCR suele leer en lugar de una viñeta redonda (•) o de flecha (➢).
_DOTS, _ARROWS = set("•·eoO°©®¢*"), set("➢>»›‣►")


def _read_markers(lines):
    """Viñetas que el OCR leyó como una letra suelta ("e", "o", ">") separada del texto."""
    for line in lines:
        words = line.words
        if len(words) < 2 or len(words[0].text) != 1 or words[0].text not in _DOTS | _ARROWS:
            continue
        first, second = words[0], words[1]
        size = line.size
        if second.rect.x0 - first.rect.x1 < .7 * size or first.rect.width > .9 * size:
            continue
        line.parts[0].remove(first)
        if not line.parts[0]:
            line.parts.pop(0)
        line.marker = (first.rect, "arrow" if first.text in _ARROWS else "dot")


def _markers(scan, lines):
    """Viñetas (➢, •) que el OCR no lee: una mancha chica justo antes del renglón."""
    text = _text_mask(scan, lines)
    loose = scan.ink & (1 - text)
    for line in lines:
        if line.marker:
            continue
        size, rect = line.size, line.rect
        window = fitz.Rect(rect.x0 - 3.2 * size, rect.y0, rect.x0 - .25 * size, rect.y1)
        x0, y0, x1, y1 = scan.box(window)
        if x1 - x0 < 3 or y1 - y0 < 3:
            continue
        count, _, stats, _ = cv2.connectedComponentsWithStats(loose[y0:y1, x0:x1])
        blobs = sorted((st for st in stats[1:count]), key=lambda st: -st[4])
        # Motas de polvo junto a la viñeta no cuentan.
        blobs = [st for st in blobs if st[4] >= .3 * blobs[0][4]] if blobs else []
        if len(blobs) != 1 or blobs[0][4] < 12:
            continue
        bx, by, bw, bh, area = blobs[0]
        box = fitz.Rect(x0 + bx, y0 + by, x0 + bx + bw, y0 + by + bh) / scan.scale
        if not (.3 * size <= box.height <= 1.1 * size and box.width <= 1.2 * size):
            continue
        if box.y0 <= window.y0 + .3 or box.y1 >= window.y1 - .3:
            continue  # tocaría el renglón de arriba o de abajo: no es una viñeta
        fill = area / max(1, bw * bh)
        line.marker = (box, "dot" if fill > .62 and .7 < bw / bh < 1.4 else "arrow")


# Imágenes ------------------------------------------------------------------------------

def _regions(page, scan, lines, tables):
    text = _text_mask(scan, lines)
    for line in lines:
        if line.marker:
            x0, y0, x1, y1 = scan.box(line.marker[0] + (-1, -1, 1, 1))
            text[y0:y1, x0:x1] = 1
    for rect in tables:
        x0, y0, x1, y1 = scan.box(rect + (-3, -3, 3, 3))
        text[y0:y1, x0:x1] = 1
    k = max(3, round(2.2 * scan.scale))
    solid = cv2.morphologyEx(scan.mark, cv2.MORPH_OPEN, np.ones((k, k), np.uint8))
    for rect in tables:
        x0, y0, x1, y1 = scan.box(rect + (-3, -3, 3, 3))
        solid[y0:y1, x0:x1] = 0
    loose = scan.ink & (1 - text)
    marks = loose | solid
    grow = max(3, round(5 * scan.scale))
    count, labels, stats, _ = cv2.connectedComponentsWithStats(cv2.dilate(marks, np.ones((grow, grow), np.uint8)))
    page_area = page.rect.get_area()
    regions = []
    for i in range(1, count):
        x, y, cw, ch, _ = stats[i]
        own = (labels[y:y + ch, x:x + cw] == i) & (marks[y:y + ch, x:x + cw] > 0)
        ys, xs = np.nonzero(own)
        if not len(xs):
            continue
        rect = fitz.Rect(x + xs.min(), y + ys.min(), x + xs.max() + 1, y + ys.max() + 1) / scan.scale
        ink = own.sum() / scan.scale ** 2
        if rect.width < 12 or rect.height < 10 or ink < 20:
            continue
        if max(rect.width / rect.height, rect.height / rect.width) > 18:
            continue  # rayas sueltas
        margin = 6
        edge = (rect.x0 < margin or rect.y0 < margin or rect.x1 > page.rect.width - margin
                or rect.y1 > page.rect.height - margin)
        if edge and min(rect.width, rect.height) < 30:
            continue  # sombra del borde del papel
        if rect.get_area() > .85 * page_area:
            continue
        sx0, sy0, sx1, sy1 = scan.box(rect)
        if rect.get_area() > .3 * page_area and scan.ink[sy0:sy1, sx0:sx1].mean() < .004:
            continue  # hoja en blanco con manchas del papel
        fill = float(solid[sy0:sy1, sx0:sx1].mean()) if sx1 > sx0 and sy1 > sy0 else 0
        regions.append(Region(rect + (-2, -2, 2, 2) & page.rect, fill > .12))
    return _merge(regions)


def _merge(regions):
    merged = True
    while merged:
        merged = False
        for i in range(len(regions)):
            for j in range(i + 1, len(regions)):
                if (regions[i].rect + (-4, -4, 4, 4)).intersects(regions[j].rect):
                    regions[i].rect |= regions[j].rect
                    regions[i].solid = regions[i].solid or regions[j].solid
                    regions.pop(j)
                    merged = True
                    break
            if merged:
                break
    return regions


def _letterhead(page, scan, regions, lines):
    """El membrete de arriba va entero como imagen, con el texto que tenga al lado."""
    top = [r for r in regions if r.solid and r.rect.y1 < .2 * page.rect.height]
    if not top:
        return regions, lines
    band = _union([r.rect for r in top])
    x0, y0, x1, y1 = scan.box(fitz.Rect(.02 * page.rect.width, band.y0, .98 * page.rect.width, band.y1))
    ys, xs = np.nonzero(scan.mark[y0:y1, x0:x1])
    if len(xs):
        band |= fitz.Rect(x0 + xs.min(), y0 + ys.min(), x0 + xs.max() + 1, y0 + ys.max() + 1) / scan.scale
    inside = [line for line in lines if band.y0 - 2 <= (line.rect.y0 + line.rect.y1) / 2 <= band.y1 + 2]
    for line in inside:
        band |= line.rect
    rest = [r for r in regions if not r.rect.intersects(band)]
    return [Region(band + (-2, -2, 2, 2) & page.rect, True)] + rest, [l for l in lines if l not in inside]


def _absorb(regions, lines):
    """Texto dentro de un logo o una foto es parte de la imagen; junto a una firma, se queda.

    Un logo con su nombre al lado ("Perú Responde") se toma entero: las palabras pegadas a
    una imagen sólida, a la misma altura y más bajas que ella, pasan a la imagen.
    """
    solid = [r for r in regions if r.solid]
    changed = True
    while changed:
        changed = False
        for line in lines:
            for part in line.parts:
                for word in list(part):
                    area = word.rect.get_area() or 1
                    for r in solid:
                        inside = (word.rect & r.rect).get_area() > .4 * area
                        high = min(word.rect.y1, r.rect.y1) - max(word.rect.y0, r.rect.y0)
                        beside = (high > .6 * word.rect.height and r.rect.height > 1.3 * word.rect.height
                                  and min(abs(word.rect.x0 - r.rect.x1), abs(r.rect.x0 - word.rect.x1)) < 1.2 * word.size)
                        if inside or beside:
                            part.remove(word)
                            r.rect |= word.rect
                            changed = True
                            break
            line.parts = [part for part in line.parts if part]
    kept = [line for line in lines if line.parts and _keep(line)]
    for region in regions:
        region.overlay = any(region.rect.intersects(line.rect) for line in kept)
    return kept


def _crop(page, scan, region, lines):
    pix = page.get_pixmap(dpi=PICTURE_DPI, clip=region.rect, alpha=False, annots=False)
    rgb = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width, pix.n)[..., :3]
    # El papel del escaneo pasa a blanco para que no se vea un recuadro gris.
    rgb = np.clip(rgb.astype(np.float32) * 255 / scan.paper_rgb, 0, 255)
    if not region.overlay:
        return _png(rgb.astype(np.uint8))
    light = rgb.mean(axis=2)
    alpha = np.clip((250 - light) * 1.7, 0, 255)
    a = np.maximum(alpha[..., None] / 255, 1e-3)
    color = np.clip((rgb - (1 - a) * 255) / a, 0, 255)
    sx, sy = pix.width / region.rect.width, pix.height / region.rect.height
    for line in lines:
        for word in line.words:
            box = (word.rect + (-1, -1, 1, 1)) & region.rect
            if box.is_empty:
                continue
            x0, y0 = int((box.x0 - region.rect.x0) * sx), int((box.y0 - region.rect.y0) * sy)
            x1, y1 = int(np.ceil((box.x1 - region.rect.x0) * sx)), int(np.ceil((box.y1 - region.rect.y0) * sy))
            alpha[y0:y1, x0:x1] = 0
    return _png(np.dstack([color, alpha]).astype(np.uint8))


def _png(array):
    out = io.BytesIO()
    Image.fromarray(array).save(out, "PNG", optimize=True)
    return out.getvalue()


def _float(paragraph, data, rect, order):
    """Imagen delante del texto, fija en su lugar de la página."""
    inline = paragraph.add_run().add_picture(io.BytesIO(data), width=Pt(rect.width), height=Pt(rect.height))._inline
    emu = lambda value: str(int(round(value * 12700)))  # noqa: E731
    anchor = parse_xml(
        f'<wp:anchor {nsdecls("wp")} distT="0" distB="0" distL="0" distR="0" simplePos="0" '
        f'relativeHeight="{251658240 + order}" behindDoc="0" locked="0" layoutInCell="1" allowOverlap="1">'
        '<wp:simplePos x="0" y="0"/>'
        f'<wp:positionH relativeFrom="page"><wp:posOffset>{emu(rect.x0)}</wp:posOffset></wp:positionH>'
        f'<wp:positionV relativeFrom="page"><wp:posOffset>{emu(rect.y0)}</wp:posOffset></wp:positionV>'
        f'<wp:extent cx="{emu(rect.width)}" cy="{emu(rect.height)}"/>'
        '<wp:effectExtent l="0" t="0" r="0" b="0"/><wp:wrapNone/></wp:anchor>')
    anchor.append(inline.docPr)
    frame = inline.find(qn("wp:cNvGraphicFramePr"))
    anchor.append(frame if frame is not None else OxmlElement("wp:cNvGraphicFramePr"))
    anchor.append(inline.graphic)
    inline.getparent().replace(inline, anchor)


# Párrafos ------------------------------------------------------------------------------

def _paragraphs(lines, left, right):
    width = max(1.0, right - left)
    paragraphs = []
    for line in lines:
        prev = paragraphs[-1] if paragraphs else None
        if prev and _continues(prev, line, left, right, width) and not _stacked(paragraphs, line, left, right, width):
            prev.lines.append(line)
        else:
            paragraphs.append(Paragraph([line]))
    for p in paragraphs:
        # Dentro del párrafo, un espacio grande del texto justificado es un espacio, no una
        # tabulación: las tabulaciones solo tienen sentido en el primer renglón.
        for line in p.lines[1:]:
            if len(line.parts) > 1:
                line.parts = [[w for part in line.parts for w in part]]
        _shape(p, left, right, width)
    return paragraphs


def _stacked(paragraphs, line, left, right, width):
    """Renglones sueltos uno debajo de otro (cargo, dependencia, firma) no se unen.

    Debajo de un renglón corto, otro que empieza en el mismo sitio y no llega justo al
    margen derecho es otro dato del bloque ("Coordinador Académico…" y "Escuela
    Superior…"), aunque sea largo. Un párrafo justificado llega al margen.
    """
    prev = paragraphs[-1]
    if len(prev.lines) != 1 or len(paragraphs) < 2:
        return False
    above, first = paragraphs[-2].lines[-1], prev.lines[0]
    size = first.size
    pitch, before = line.rect.y0 - first.rect.y0, first.rect.y0 - above.rect.y0
    return (abs(above.rect.x0 - first.rect.x0) < .9 * size and abs(pitch - before) < .35 * size
            and right - above.rect.x1 > .1 * width and right - first.rect.x1 > .015 * width)


def _centered(line, left, right):
    width = right - left
    return (abs((line.rect.x0 + line.rect.x1) / 2 - (left + right) / 2) < .035 * width
            and line.rect.x0 - left > .06 * width and len(line.parts) == 1)


def _continues(p, line, left, right, width):
    last, first = p.lines[-1], p.lines[0]
    size = last.size
    if abs(line.height - last.height) > .25 * last.height:
        return False
    pitch = line.rect.y0 - last.rect.y0
    if pitch > 1.85 * size or pitch < .8 * size:
        return False
    if p.breaks or (len(p.lines) == 1 and _centered(last, left, right) and _centered(line, left, right)
                    and right - last.rect.x1 > .1 * width):
        # Renglones centrados uno debajo de otro: un párrafo con saltos de línea.
        if _centered(line, left, right) and (len(p.lines) == 1 or abs(pitch - (last.rect.y0 - p.lines[-2].rect.y0)) < .35 * size):
            p.breaks = True
            return True
        return False
    if len(p.lines) > 1:
        before = p.lines[-1].rect.y0 - p.lines[-2].rect.y0
        if abs(pitch - before) > .35 * size:
            return False
    if line.marker or (_LIST.match(line.parts[0][0].text) and len(line.words) > 1):
        return False
    # El renglón anterior tiene que llegar al margen derecho: si se cortó antes, ahí acabó el párrafo.
    if right - last.rect.x1 > .1 * width:
        return False
    # Un título en negrita y el texto normal que sigue son párrafos distintos. Si un
    # renglón tiene solo unas palabras en negrita, la negrita sigue dentro del párrafo.
    plain = lambda l: not any(w.bold for w in l.words)  # noqa: E731
    if ((line.bold and plain(last)) or (last.bold and plain(line))) and len(line.words) > 2 and len(last.words) > 2:
        return False
    x = line.rect.x0
    if len(p.lines) > 1:
        return abs(x - p.lines[1].rect.x0) < .9 * size
    if x <= first.rect.x0 + .9 * size:
        return True
    # Sangría francesa: sigue debajo del texto que viene después de "Asunto :" o de "a.".
    marks = [part[0].rect.x0 for part in first.parts[1:]]
    marks += [w.rect.x0 for w in first.parts[0][1:4] if w.rect.x0 - first.rect.x0 > 1.5 * size]
    return any(abs(x - m) < .9 * size for m in marks)


def _shape(p, left, right, width):
    first, rest = p.lines[0], p.lines[1:]
    center = (left + right) / 2
    if p.breaks:
        p.align = "center"
        return
    if first.marker:
        # Viñeta colgada: la viñeta a la izquierda y el texto alineado en la sangría.
        p.indent = max(0.0, (rest[0].rect.x0 if rest else first.rect.x0) - left)
        p.first = first.marker[0].x0 - left - p.indent
        if rest and sum(right - l.rect.x1 < .05 * width for l in p.lines[:-1]) >= .5 * len(rest):
            p.align = "justify"
        return
    if rest:
        p.indent = max(0.0, rest[0].rect.x0 - left)
        p.first = first.rect.x0 - left - p.indent
        if p.first < -1.5:
            # Sangría francesa: el texto que sigue a "Asunto :" o a "a." arranca en una tabulación.
            target = rest[0].rect.x0
            for k, part in enumerate(first.parts):
                for i, word in enumerate(part):
                    if i and abs(word.rect.x0 - target) < .9 * first.size:
                        first.parts[k:k + 1] = [part[:i], part[i:]]
                        break
                else:
                    continue
                break
        full = sum(right - l.rect.x1 < .05 * width for l in p.lines[:-1])
        centered = all(abs((l.rect.x0 + l.rect.x1) / 2 - center) < .03 * width for l in p.lines)
        if centered and any(l.rect.x0 - left > .06 * width for l in p.lines):
            p.align, p.indent, p.first = "center", 0.0, 0.0
        elif full >= .5 * len(rest):
            p.align = "justify"
    else:
        mid = (first.rect.x0 + first.rect.x1) / 2
        if abs(mid - center) < .035 * width and first.rect.x0 - left > .08 * width and len(first.parts) == 1:
            p.align = "center"
        elif right - first.rect.x1 < .02 * width and first.rect.x0 - left > .45 * width and len(first.parts) == 1:
            p.align = "right"
        else:
            p.indent = max(0.0, first.rect.x0 - left)
            p.first = min(0.0, first.rect.x0 - left - p.indent)
    # Tabulaciones donde empieza cada columna del primer renglón.
    for part in first.parts[1:]:
        p.tabs.append(part[0].rect.x0 - left)


def _size(value):
    return max(6.0, min(40.0, round(value * 2) / 2))


def _color(value):
    if not re.fullmatch("#[0-9a-fA-F]{6}", value or ""):
        return None
    r, g, b = (int(value[i:i + 2], 16) for i in (1, 3, 5))
    # El negro escaneado sale gris: va en negro. Un color vivo (un título en azul) se respeta.
    if max(r, g, b) - min(r, g, b) < 70:
        return None
    return RGBColor(r, g, b)


def _runs(p):
    """Texto del párrafo en tramos con la misma negrita, uniendo los renglones."""
    runs = []

    def add(text, bold):
        if runs and runs[-1][1] == bold:
            runs[-1][0] += text
        else:
            runs.append([text, bold])

    previous = None
    for n, line in enumerate(p.lines):
        for k, part in enumerate(line.parts):
            for i, word in enumerate(part):
                text = word.text
                if previous is not None:
                    if n and not k and not i and p.breaks:
                        add("\n", previous.bold and word.bold)
                    elif k and not i:
                        add("\t", previous.bold and word.bold)
                    elif n and not k and not i and previous.text.endswith("-") and text[:1].islower():
                        runs[-1][0] = runs[-1][0][:-1]
                    else:
                        add(" ", previous.bold and word.bold)
                add(text, word.bold)
                previous = word
    return runs


def _spacing(p, single):
    if len(p.lines) > 1:
        size = p.size
        pitch = median(b.rect.y0 - a.rect.y0 for a, b in zip(p.lines, p.lines[1:]))
        return max(.85, min(2.5, round(pitch / (LEADING * size) * 20) / 20))
    return single


def _write_paragraph(target, p, left, right, single, before, page_width):
    paragraph = target.add_paragraph()
    fmt = paragraph.paragraph_format
    fmt.alignment = _ALIGN[p.align]
    fmt.left_indent = Pt(round(p.indent, 1)) if p.indent > 1.5 else None
    fmt.first_line_indent = Pt(round(p.first, 1)) if abs(p.first) > 1.5 else None
    if len(p.lines) > 1:
        # Un párrafo más angosto o más ancho que la columna conserva su borde derecho.
        edge = right - max(l.rect.x1 for l in p.lines[:-1])
        if abs(edge) > 3 and p.align != "center":
            fmt.right_indent = Pt(round(edge, 1))
    elif p.align == "left":
        # Un renglón suelto no debe partirse en dos: se le da un poco más de ancho si lo necesita.
        line = p.lines[0]
        need = line.rect.x0 + line.rect.width * max(1.0, p.size / line.size) * 1.03 + 3
        need = min(need, page_width - 6)
        if need > right:
            fmt.right_indent = Pt(round(right - need, 1))
    fmt.space_before = Pt(max(0, min(200, round(before, 1))))
    fmt.space_after = Pt(0)
    fmt.line_spacing = _spacing(p, single)
    fmt.widow_control = False
    for tab in p.tabs:
        fmt.tab_stops.add_tab_stop(Pt(round(max(0, tab), 1)), WD_TAB_ALIGNMENT.LEFT)
    if p.number:
        numbering = paragraph._p.get_or_add_pPr().get_or_add_numPr()
        numbering.get_or_add_ilvl().val = 0
        numbering.get_or_add_numId().val = p.number
    elif p.first < -1.5 and not p.tabs:
        fmt.tab_stops.add_tab_stop(Pt(round(p.indent, 1)), WD_TAB_ALIGNMENT.LEFT)
    size = p.size
    color = _color(p.lines[0].color)
    underline = all(l.underline for l in p.lines)
    marker = p.lines[0].marker
    if marker:
        run = paragraph.add_run()
        run.font.size = Pt(size)
        if marker[1] == "dot":
            run.text, run.font.name = "•", FONT
        else:
            # ➢ como lo guarda Word en sus viñetas: el carácter D8 de Wingdings.
            sym = OxmlElement("w:sym")
            sym.set(qn("w:font"), "Wingdings")
            sym.set(qn("w:char"), "F0D8")
            run._r.append(sym)
        paragraph.add_run("\t")
    for text, bold in _runs(p):
        run = paragraph.add_run(text)
        run.font.name = FONT
        run.font.size = Pt(size)
        run.bold = bold or None
        run.underline = underline or None
        if color is not None:
            run.font.color.rgb = color
    return paragraph


def _top(p):
    return p.lines[0].rect.y0


def _bottom(p, single):
    """Dónde termina el último renglón según Word: tope del renglón más su alto."""
    return p.lines[-1].rect.y0 - CAP * p.size + LEADING * p.size * _spacing(p, single)


def _sized(paragraphs, body, spread=.18, force=False):
    """Tamaños parecidos al del cuerpo son el mismo: el OCR los mide con un poco de error.

    El tamaño sale del ancho de las palabras, para que los renglones corten donde
    cortaban. Lo que se aleja (un título grande, una nota) conserva su tamaño.
    """
    for p in paragraphs:
        size = median(l.size for l in p.lines)
        near = abs(size - body) < spread * body
        p.size = body if near or force else _size(size)



# Listas ------------------------------------------------------------------------------

# Cómo escribe Word cada clase de número: formato y texto del nivel.
_FORMATS = {"decimal": "decimal", "lower": "lowerLetter", "upper": "upperLetter",
            "roman": "upperRoman", "lroman": "lowerRoman"}
_ROMAN = {"I": 1, "V": 5, "X": 10, "L": 50, "C": 100}
# Lo que el OCR suele leer en lugar de una "I" romana: "l", "1", "|".
_LIKE_I = str.maketrans({"l": "I", "1": "I", "|": "I", "i": "I"})


def _roman(text):
    total, last = 0, 0
    for c in reversed(text):
        value = _ROMAN.get(c)
        if value is None:
            return None
        total += -value if value < last else value
        last = max(last, value)
    return total if 0 < total < 40 else None


def _candidates(text):
    """Las lecturas posibles de un número de lista: (clase, sufijo, prefijo, valor, dudosa)."""
    found = []
    # "I" sin punto: el OCR a veces no ve el punto de un número romano de capítulo.
    if re.fullmatch(r"[IVXl]{1,4}", text) and (value := _roman(text.translate(_LIKE_I))):
        return [("roman", ".", "", value, True)]
    # "1.2" (el OCR a veces lee "1,2"): número de apartado con el del capítulo delante.
    if m := re.fullmatch(r"(\d{1,2})[.,](\d{1,2})\.?", text):
        found.append(("sub", "", m[1] + ".", int(m[2]), "," in text))
        return found
    m = re.fullmatch(r"([0-9A-Za-z|]{1,4})([.)])", text)
    if not m:
        return found
    body, suffix = m[1], m[2]
    if body.isdigit() and len(body) <= 2:
        found.append(("decimal", suffix, "", int(body), False))
    if len(body) == 1 and body.isalpha():
        low = body.lower()
        kind = "lower" if body.islower() else "upper"
        found.append((kind, suffix, "", ord(low) - 96, False))
        # El OCR confunde "c." con "C." y "o." con "O.": vale la otra caja si la lista la sigue.
        found.append(("upper" if kind == "lower" else "lower", suffix, "", ord(low) - 96, True))
    roman = body.translate(_LIKE_I)
    if set(roman) <= set("IVXL") and (value := _roman(roman)) and (body.isupper() or (set(body) <= set("lI1|i") and not set(body) <= set("ivx"))):
        found.append(("roman", suffix, "", value, roman != body))
    if set(body) <= set("ivx") and (value := _roman(body.upper())):
        found.append(("lroman", suffix, "", value, False))
    return found


def _item(p, left):
    """Número o viñeta con que empieza el párrafo, y dónde está; None si no es de lista."""
    first = p.lines[0]
    if first.marker:
        box, kind = first.marker
        return dict(x=box.x0, text=first.rect.x0, kinds=[(kind, "", "", 0, False)], bold=False)
    head = first.parts[0]
    kinds = _candidates(head[0].text)
    if not kinds:
        return None
    if len(head) > 1:
        # En un renglón corto el número no queda separado por tabulación, pero sí por
        # un espacio más ancho que el de entre palabras. Una raya suelta en medio es ruido.
        rest = next((i for i, w in enumerate(head) if i and any(c.isalnum() for c in w.text)), None)
        if rest is None and len(first.parts) > 1:
            first.parts[0] = head[:1]
        elif rest is None or head[rest].rect.x0 - head[0].rect.x1 < .7 * first.size:
            return None
        else:
            first.parts[0:1] = [head[:1], head[rest:]]
            p.tabs = [head[rest].rect.x0 - left] + p.tabs
    elif len(first.parts) < 2:
        return None
    # Una raya suelta entre el número y el texto es ruido del escaneo.
    while len(first.parts) > 2 and not any(c.isalnum() for w in first.parts[1] for c in w.text):
        first.parts.pop(1)
        p.tabs = p.tabs[1:]
    text = first.parts[1]
    while len(text) > 1 and not any(c.isalnum() for c in text[0].text):
        text.pop(0)
        if p.tabs:
            p.tabs[0] = text[0].rect.x0 - left
    # Un romano sin punto solo cuenta en un título en negrita, como "I   ANTECEDENTES".
    bare = kinds[0][0] == "roman" and not head[0].text.endswith((".", ")"))
    if bare and not all(w.bold for w in text[:3]):
        return None
    word = first.parts[0][0]
    return dict(x=word.rect.x0, text=first.parts[1][0].rect.x0, kinds=kinds, bold=word.bold, word=word)


def _key(kind):
    return kind[:3]


def _numbering(document, group, size):
    """Una lista de Word (abstractNum + num) con la sangría y el número del original."""
    numbering = document.part.numbering_part.element
    ids = [int(e.get(qn("w:abstractNumId"))) for e in numbering.findall(qn("w:abstractNum"))]
    nums = [int(e.get(qn("w:numId"))) for e in numbering.findall(qn("w:num"))]
    abstract_id, num_id = max(ids, default=0) + 1, max(nums, default=0) + 1
    kind, suffix, prefix = group["key"]
    left = round(group["indent"] * 20)
    hanging = max(0, round((group["indent"] - group["first"]) * 20))
    font, text, fmt = FONT, "", "bullet"
    if kind == "arrow":
        font, text = "Wingdings", "\uf0d8"
    elif kind == "dot":
        text = "•"
    else:
        fmt = _FORMATS.get(kind, "decimal")
        text = f"{prefix}%1{suffix}"
    bold = "<w:b/>" if group["bold"] else ""
    xml = (
        f'<w:abstractNum {nsdecls("w")} w:abstractNumId="{abstract_id}">'
        '<w:multiLevelType w:val="singleLevel"/>'
        f'<w:lvl w:ilvl="0"><w:start w:val="{group.get("start", 1)}"/><w:numFmt w:val="{fmt}"/>'
        f'<w:lvlText w:val="{text}"/><w:lvlJc w:val="left"/>'
        f'<w:pPr><w:tabs><w:tab w:val="num" w:pos="{left}"/></w:tabs>'
        f'<w:ind w:left="{left}" w:hanging="{hanging}"/></w:pPr>'
        f'<w:rPr><w:rFonts w:ascii="{font}" w:hAnsi="{font}" w:cs="{font}"/>{bold}'
        f'<w:sz w:val="{round(size * 2)}"/></w:rPr></w:lvl></w:abstractNum>'
    )
    element = parse_xml(xml)
    group["level"] = element.find(qn("w:lvl"))
    first_num = numbering.find(qn("w:num"))
    if first_num is not None:
        first_num.addprevious(element)
    else:
        numbering.append(element)
    numbering.append(parse_xml(f'<w:num {nsdecls("w")} w:numId="{num_id}"><w:abstractNumId w:val="{abstract_id}"/></w:num>'))
    return num_id


def _reformat(group, kind):
    """Cambia el tipo de número de una lista que empezó con una lectura dudosa."""
    group["key"] = _key(kind)
    level = group.get("level")
    if level is None:
        return
    name, suffix, prefix = group["key"]
    level.find(qn("w:numFmt")).set(qn("w:val"), _FORMATS.get(name, "decimal"))
    level.find(qn("w:lvlText")).set(qn("w:val"), f"{prefix}%1{suffix}")


def _anchor(groups, item, x):
    """Cuánto se corrió esta hoja respecto de las anteriores, según la lista que sigue."""
    best = None
    for g in groups:
        for kind in item["kinds"]:
            key = _key(kind)
            if key != g["key"] and key not in g["maybe"]:
                continue
            bullet = kind[0] in ("arrow", "dot")
            if not bullet and kind[3] != g["value"] + 1:
                continue
            gap = abs(g["x"] - x)
            if gap < 40 and (best is None or gap < abs(best - x)):
                best = g["x"]
    return None if best is None else best - x


def _begun(prev, item, x):
    """El número anterior a este, escrito después de una tabulación en el párrafo de arriba."""
    for part in prev.lines[0].parts[1:]:
        word = part[0]
        if abs(word.rect.x0 - x) > 9:
            continue
        for kind in item["kinds"]:
            if kind[0] in ("arrow", "dot") or kind[4]:
                continue
            if any(_key(k) == _key(kind) and k[3] == kind[3] - 1 for k in _candidates(word.text)):
                return kind
    return None


def _align_first(prev, x, text, left):
    """El "1)" de "Anexos :  1) ..." lleva su texto a la misma altura que el de "2)"."""
    parts = prev.lines[0].parts
    for k, part in enumerate(parts[1:], 1):
        if abs(part[0].rect.x0 - x) > 9:
            continue
        if len(part) > 1 and part[1].rect.x0 - part[0].rect.x1 < 3 * prev.size and part[1].rect.x0 < text + 9:
            parts[k:k + 1] = [part[:1], part[1:]]
            prev.tabs.insert(min(k, len(prev.tabs)), text - left)
        return


def _after(p, prev, left):
    """Un "b." seguido de un espacio común, debajo de "Referencia:  a. ...": es la lista de arriba."""
    first = p.lines[0]
    head = first.parts[0]
    kinds = _candidates(head[0].text)
    if not kinds or len(head) < 2 or not any(c.isalnum() for c in head[1].text):
        return None
    kind = _begun(prev, dict(kinds=kinds), head[0].rect.x0)
    if not kind:
        return None
    first.parts[0:1] = [head[:1], head[1:]]
    p.tabs = [head[1].rect.x0 - left] + p.tabs
    return dict(x=head[0].rect.x0, text=head[1].rect.x0, kinds=[kind], bold=head[0].bold, word=head[0])


def _lists(document, paragraphs, left, size):
    """Numeración y viñetas como listas de Word que siguen solas al escribir.

    Una lista sigue mientras el número siguiente aparece a la misma altura de margen,
    aunque haya párrafos sin número en medio o salte de hoja. Termina cuando un párrafo
    empieza más afuera, o cuando a su altura empieza otra lista del mismo tipo. Se vuelve
    lista de Word la que empieza en 1 (o en viñeta), y la que empezó en el párrafo de
    arriba después de una tabulación: "Anexos :  1) ..." y debajo "2)" sigue con 2, 3...
    """
    groups = document.__dict__.setdefault("pliego_lists", [])
    tol = 9.0
    found = [(p, _item(p, left)) for p in paragraphs if p.align not in ("center", "right") and not p.breaks]
    # El escáner corre cada hoja distinto: el primer número de la hoja que sigue una
    # lista de antes dice cuánto se corrió.
    offset = next((o for p, item in found if item and (o := _anchor(groups, item, item["x"] - left)) is not None), 0.0)
    before = None
    for p, item in found:
        prev, before = before, p
        if not item and prev is not None:
            item = _after(p, prev, left)
        x = (item["x"] if item else min(l.rect.x0 for l in p.lines)) - left + offset
        # Lo que empieza más afuera cierra las listas de más adentro.
        groups[:] = [g for g in groups if g["x"] <= x + tol]
        if not item:
            continue
        group, value = None, None
        for g in groups:
            if abs(g["x"] - x) > tol:
                continue
            for kind in item["kinds"]:
                # Un primer número dudoso ("1." o "I.") se decide con el segundo ("ll.").
                if _key(kind) != g["key"] and _key(kind) not in g["maybe"]:
                    continue
                if kind[0] in ("arrow", "dot") or kind[3] == g["value"] + 1 or kind[4]:
                    if _key(kind) != g["key"]:
                        _reformat(g, kind)
                    group, value = g, g["value"] + 1
                    break
            if group:
                break
        if group is None:
            starts = [k for k in item["kinds"] if k[3] in (0, 1)]
            # "Anexos :  1) ..." y debajo "2)": la lista empezó dentro del párrafo de arriba.
            begun = None if starts or prev is None else _begun(prev, item, x - offset + left)
            if begun:
                starts = [begun]
                _align_first(prev, item["x"], item["text"], left)
            kind = starts[0] if starts else item["kinds"][0]
            # Una lista nueva del mismo tipo a la misma altura reemplaza a la anterior.
            groups[:] = [g for g in groups if abs(g["x"] - x) > tol or g["key"] != _key(kind)]
            group = dict(key=_key(kind), x=x, value=kind[3], bold=item["bold"], num=None,
                         indent=item["text"] - left, first=item["x"] - left,
                         maybe={_key(k) for k in starts} - {_key(kind)}, start=max(1, kind[3]))
            if starts:
                group["num"] = _numbering(document, group, size)
            groups.append(group)
        else:
            group["value"] = value
            group["maybe"] = set()
        if group["num"] is None:
            continue
        # El número lo pone Word: se quita del texto, con la tabulación que lo seguía.
        first = p.lines[0]
        if first.marker:
            first.marker = None
        else:
            first.parts.pop(0)
            p.tabs = p.tabs[1:]
        p.indent, p.first = group["indent"], group["first"] - group["indent"]
        p.number = group["num"]


# Tablas --------------------------------------------------------------------------------

def _indent(table, value):
    element = OxmlElement("w:tblInd")
    element.set(qn("w:w"), str(int(round(value * 20))))
    element.set(qn("w:type"), "dxa")
    table._tbl.tblPr.append(element)


def _write_table(document, meta, values, scan, left, body):
    info = meta.get("table")
    sizes = [float(b.get("size") or body) for b in meta.get("blocks", [])]
    size = _size(median(sizes) if sizes else body * .95)
    if not info or not info.get("cells"):
        table = document.add_table(rows=0, cols=max(len(r) for r in values))
        table.style = "Table Grid"
        for n, row in enumerate(values):
            for cell, text in zip(table.add_row().cells, row):
                run = cell.paragraphs[0].add_run(_clean(text))
                run.bold = n == 0
                run.font.name, run.font.size = FONT, Pt(size)
        return table
    rows, cols = info["rows"], info["cols"]
    table = document.add_table(rows=rows, cols=cols)
    table.style = "Table Grid"
    table.autofit = False
    table.alignment = WD_TABLE_ALIGNMENT.LEFT
    _indent(table, info["x"] - left)
    starts = [None] * (cols + 1)
    heights = [0.0] * rows
    for c in info["cells"]:
        starts[c["col"]] = c["x"] if starts[c["col"]] is None else min(starts[c["col"]], c["x"])
        end = c["col"] + c["colSpan"]
        starts[end] = c["x"] + c["w"] if starts[end] is None else max(starts[end], c["x"] + c["w"])
        if c["rowSpan"] == 1:
            heights[c["row"]] = max(heights[c["row"]], c["h"])
    starts[0], starts[-1] = info["x"], info["x"] + info["w"]
    for i in range(1, cols):
        if starts[i] is None:
            starts[i] = starts[i - 1] + (starts[-1] - starts[i - 1]) / (cols - i + 1)
    widths = [max(12.0, b - a) for a, b in zip(starts, starts[1:])]
    for row, height in zip(table.rows, heights):
        if height:
            row.height, row.height_rule = Pt(height), WD_ROW_HEIGHT_RULE.AT_LEAST
        for cell, width in zip(row.cells, widths):
            cell.width = Pt(width)
    for c in info["cells"]:
        cell = table.cell(c["row"], c["col"])
        if c["rowSpan"] > 1 or c["colSpan"] > 1:
            cell = cell.merge(table.cell(c["row"] + c["rowSpan"] - 1, c["col"] + c["colSpan"] - 1))
        cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER
        text = _clean(c.get("text", "")).strip()
        inner = fitz.Rect(c["x"], c["y"], c["x"] + c["w"], c["y"] + c["h"]) + (3, 3, -3, -3)
        align = WD_ALIGN_PARAGRAPH.LEFT
        bold = False
        if text and not inner.is_empty:
            x0, y0, x1, y1 = scan.box(inner)
            ys, xs = np.nonzero(scan.ink[y0:y1, x0:x1])
            if len(xs):
                ink = fitz.Rect(x0 + xs.min(), y0 + ys.min(), x0 + xs.max(), y0 + ys.max()) / scan.scale
                if (abs((ink.x0 + ink.x1) / 2 - (inner.x0 + inner.x1) / 2) < .08 * inner.width
                        and ink.x0 - inner.x0 > .12 * inner.width):
                    align = WD_ALIGN_PARAGRAPH.CENTER
                bold = bool(scan.base and scan.stroke(ink) / size > 1.3 * scan.base)
        for n, part in enumerate(text.split("\n") if text else [""]):
            paragraph = cell.paragraphs[0] if n == 0 else cell.add_paragraph()
            paragraph.alignment = align
            paragraph.paragraph_format.space_after = Pt(0)
            paragraph.paragraph_format.space_before = Pt(0)
            if part:
                run = paragraph.add_run(part)
                run.font.name, run.font.size = FONT, Pt(size)
                run.bold = bold or None
    return table


# Página ---------------------------------------------------------------------------------

def _footer(page, scan, regions, lines):
    """El pie (dirección, teléfono, logo, rúbrica) va como una sola imagen al fondo de la hoja.

    Es letra chica, donde el OCR se equivoca más, y suele ser siempre el mismo: copiarlo
    tal cual se ve mejor que reescribirlo. Debajo de esa franja no se escribe texto.
    """
    height = page.rect.height
    # El pie empieza en el mayor hueco entre renglones dentro del último 16 % de la hoja.
    start = len(lines)
    while start and lines[start - 1].rect.y0 > .84 * height:
        start -= 1
    best, cut = 0.0, len(lines)
    for i in range(max(start, 1), len(lines)):
        gap = lines[i].rect.y0 - max(l.rect.y1 for l in lines[:i])
        if gap > best and gap >= .5 * min(lines[i].size, lines[i - 1].size):
            best, cut = gap, i
    if start == 0 and lines and lines[0].rect.y0 > .84 * height:
        cut = 0
    # El pie va en letra más chica que el cuerpo. Si el hueco mayor quedó antes de un
    # renglón de cuerpo (un punto "a." al final de la hoja), el pie empieza en el hueco
    # antes de la letra chica, y ese renglón sigue siendo texto. Una firma con su nombre
    # (más a la derecha y en letra algo menor) sí va con el pie, como imagen.
    body_size = median([l.size for l in lines] or [11])
    small = [i for i in range(max(start, 1), len(lines)) if lines[i].size < .85 * body_size
             and lines[i].rect.y0 - max(l.rect.y1 for l in lines[:i]) >= .5 * lines[i].size]
    low = [r for r in regions if r.rect.y0 > .86 * height]
    if cut < len(lines) and lines[cut].size >= .92 * body_size and lines[cut].rect.x0 < .4 * page.rect.width:
        if small:
            cut = max(small, key=lambda i: lines[i].rect.y0 - max(l.rect.y1 for l in lines[:i]))
        elif low and min(r.rect.y0 for r in low) >= max(l.rect.y1 for l in lines) - 1:
            # El pie quedó entero como imagen: todo el texto de encima es cuerpo.
            cut = len(lines)
    footer, body = lines[cut:], lines[:cut]
    if not footer and not low:
        return regions, lines, None
    band = _union([l.rect for l in footer] + [r.rect for r in low])
    band.y1 = max(band.y1, height * .97)
    x0, y0, x1, y1 = scan.box(fitz.Rect(.02 * page.rect.width, band.y0, .98 * page.rect.width, band.y1))
    ys, xs = np.nonzero(scan.mark[y0:y1, x0:x1])
    if len(xs):
        band = fitz.Rect(x0 + xs.min(), y0 + ys.min(), x0 + xs.max() + 1, y0 + ys.max() + 1) / scan.scale | band
    band.y1 = min(band.y1, max([l.rect.y1 for l in footer] + [r.rect.y1 for r in low]) + 2)
    rest = [r for r in regions if not r.rect.intersects(band)]
    joined = _union([band] + [r.rect for r in regions if r.rect.intersects(band)])
    return [Region(joined + (-2, -2, 2, 2) & page.rect, True)] + rest, body, joined


def _margins(page, lines):
    starts = sorted(l.rect.x0 for l in lines)
    wide = [l.rect.x1 for l in lines if len(l.words) >= 6] or [l.rect.x1 for l in lines]
    # El margen es donde empieza el renglón más a la izquierda: un título "I." suelto
    # está en el margen aunque el cuerpo vaya más adentro. Lo que queda muy a la
    # izquierda del resto es una mancha del escaneo, no texto.
    usual = starts[max(0, int(len(starts) * .05))] if starts else 72
    left = min((x for x in starts if x >= usual - 45), default=usual)
    right = float(np.percentile(wide, 90)) if wide else page.rect.width - 72
    left = max(18.0, min(150.0, left))
    right = max(page.rect.width - 150.0, min(page.rect.width - 18.0, right))
    return left, right


def _same_margins(document, left, right, measured=True):
    """Margen de la hoja y el que lleva en Word, igual para todas las hojas del documento.

    El escáner corre cada hoja unos puntos, y una hoja sin títulos en el margen parece
    tener el margen más adentro. El borde derecho del texto justificado sí es fijo: con
    él se sabe cuánto se corrió la hoja, y el margen es el mismo de las otras hojas.
    Devuelve el margen medido en esta hoja (izquierdo y derecho) y el que va en Word.
    """
    seen = document.__dict__.setdefault("pliego_margins", [])
    if not measured:
        return left, right, left, right
    # Primero el documento de la hoja anterior: un PDF suele traer varios seguidos, y
    # dos documentos pueden tener casi el mismo borde derecho.
    near = sorted(seen, key=lambda r: (r is not seen[-1], abs(r["right"] - right)))
    for reference in near:
        if abs(reference["right"] - right) >= 15:
            continue
        shift = right - reference["right"]
        expected = reference["left"] + shift
        if left < expected - 15:
            continue  # Otro documento dentro del mismo PDF, con otros márgenes.
        if left < expected - 3:
            reference["left"] = left - shift
        elif left > expected + 10:
            # Hoja sin nada en el margen: se mide desde donde estaría.
            left = expected
        seen.remove(reference)
        seen.append(reference)
        return left, right, reference["left"], reference["right"]
    seen.append(dict(left=left, right=right))
    return left, right, left, right


def write(document, page, segments, number):
    """Escribe una página escaneada como una sección de Word."""
    scan = _Scan(page)
    lines = _lines(segments)
    _styles(lines, scan)
    # Lo que el OCR leyó mal ("Esperanzay", "llícito"), con las palabras de todo el documento.
    counts = document.__dict__.get("pliego_words") or ocr_es.vocabulary(l.text for l in lines)
    for n, line in enumerate(lines):
        # La última palabra del renglón sigue en el renglón de abajo ("Practica / Profesional").
        follow = lines[n + 1].words[0].text if n + 1 < len(lines) else ""
        ocr_es.fix_words(line.words, counts, follow)
    scan.base = median([w.stroke / l.size for l in lines for w in l.words
                        if w.stroke and sum(c.isalpha() for c in w.text) >= 3] or [0])
    tables = [(meta["rect"], meta, rows) for _, kind, rows, *rest in segments
              if kind == "table" for meta in (rest[0] if rest else {"rect": None},) if meta.get("rect")]
    loose_tables = [rows for _, kind, rows, *rest in segments if kind == "table" and not (rest and rest[0].get("rect"))]

    # Donde el OCR mezcló renglones (una rúbrica sobre el pie, por ejemplo) sale una caja
    # mucho más alta que la letra: esa zona va como imagen para no escribir texto revuelto.
    usual = median([w.rect.height for l in lines for w in l.words] or [12])
    broken = [l for l in lines if median(w.rect.height for w in l.words) > 2 * usual]
    lines = [l for l in lines if l not in broken]
    _read_markers(lines)
    _markers(scan, lines)
    regions = _regions(page, scan, lines, [t[0] for t in tables])
    regions = _merge(regions + [Region(l.rect + (-2, -2, 2, 2) & page.rect, True) for l in broken])
    regions, lines = _letterhead(page, scan, regions, lines)
    lines = _absorb(regions, lines)
    lines.sort(key=lambda l: (l.rect.y0, l.rect.x0))
    regions, body, foot = _footer(page, scan, regions, lines)

    section = document.sections[0] if number == 0 else document.add_section(WD_SECTION.NEW_PAGE)
    section.page_width, section.page_height = Pt(page.rect.width), Pt(page.rect.height)
    left, right = _margins(page, body or lines)
    left, right, margin, edge = _same_margins(document, left, right, bool(body or lines))
    section.left_margin = Pt(round(margin, 1))
    section.right_margin = Pt(round(max(12.0, page.rect.width - edge), 1))
    section.header.is_linked_to_previous = False
    section.footer.is_linked_to_previous = False
    section.header_distance = section.footer_distance = Pt(6)
    body_size = _size(median([l.size for l in body for _ in l.words] or [11]))
    if number == 0:
        style = document.styles["Normal"]
        style.font.name, style.font.size = FONT, Pt(body_size)
        style.paragraph_format.space_after = Pt(0)
        style.paragraph_format.space_before = Pt(0)

    paragraphs = _paragraphs(body, left, right)
    _sized(paragraphs, body_size)
    _lists(document, paragraphs, left, body_size)
    multi = [_spacing(p, 1.0) for p in paragraphs if len(p.lines) > 1]
    single = median(multi) if multi else 1.0

    flow = [(_top(p), "text", p) for p in paragraphs]
    flow += [(rect.y0, "table", (meta, rows)) for rect, meta, rows in tables]
    flow.sort(key=lambda item: item[0])
    top = flow[0][0] - (CAP * flow[0][2].size if flow[0][1] == "text" else 0) if flow else 36
    section.top_margin = Pt(max(12.0, round(top, 1)))
    bottom = page.rect.height - foot.y0 + 2 if foot else 14
    section.bottom_margin = Pt(max(12.0, round(bottom, 1)))

    # Renglones centrados al tope de la hoja (el lema del año, por ejemplo): si se repiten
    # en otras hojas, al final van al encabezado de Word.
    head = []
    for _, kind, value in flow[:3]:
        if kind != "text" or value.align != "center" or value.number or _top(value) > .2 * page.rect.height:
            break
        head.append(value)
    if len(head) == len(flow):
        head = []
    written = []
    first_paragraph, previous, last_paragraph = None, None, None
    for y, kind, value in flow:
        if kind == "text":
            before = 0.0 if previous is None else _top(value) - CAP * value.size - previous
            last_paragraph = _write_paragraph(document, value, left, right, single, before, page.rect.width)
            written.append(last_paragraph)
            if value not in head:
                first_paragraph = first_paragraph or last_paragraph
            previous = _bottom(value, single)
        else:
            meta, rows = value
            if last_paragraph is not None and previous is not None:
                last_paragraph.paragraph_format.space_after = Pt(max(0, min(200, round(meta["rect"].y0 - previous, 1))))
            elif previous is None and first_paragraph is None:
                first_paragraph = document.add_paragraph()
                first_paragraph.paragraph_format.line_spacing = Pt(1)
            _write_table(document, meta, rows, scan, left, body_size)
            last_paragraph = None
            previous = meta["rect"].y1
            written.append(None)
    for rows in loose_tables:
        _write_table(document, {}, rows, scan, left, body_size)
    if first_paragraph is None:
        first_paragraph = written[0] if written and written[0] is not None else document.add_paragraph()
    if head and written[len(head)] is not None:
        after = flow[len(head)][2]
        document.__dict__.setdefault("pliego_heads", []).append(dict(
            section=len(document.sections) - 1, paragraphs=written[:len(head)], next=written[len(head)],
            text=" ".join(" ".join(l.text for l in p.lines) for p in head),
            top=_top(head[0]) - CAP * head[0].size, body=_top(after) - CAP * after.size))

    order = number * 100
    for n, region in enumerate(sorted(regions, key=lambda r: (r.rect.y0, r.rect.x0))):
        _float(first_paragraph, _crop(page, scan, region, lines), region.rect, order + n)


def _plain(text):
    return re.sub(r"[^a-z0-9ñ]+", " ", text.lower().translate(str.maketrans("áéíóúü", "aeiouu"))).strip()


def finish(document):
    """Lo que se repite al tope de varias hojas va al encabezado de Word de cada una.

    Así el lema del año o el nombre de la oficina queda una vez por hoja, fuera del
    texto, como en el original, y no se mueve al editar el cuerpo.
    """
    heads = document.__dict__.pop("pliego_heads", [])
    repeated = [h for h in heads
                if any(o["section"] != h["section"]
                       and SequenceMatcher(None, _plain(h["text"]), _plain(o["text"])).ratio() > .8 for o in heads)]
    sections = document.sections
    for h in repeated:
        section = sections[h["section"]]
        header = section.header._element
        for old in list(header):
            if old.tag in (qn("w:p"), qn("w:tbl")):
                header.remove(old)
        for paragraph in h["paragraphs"]:
            header.append(paragraph._p)
        h["paragraphs"][0].paragraph_format.space_before = Pt(0)
        section.header_distance = Pt(max(6.0, round(h["top"], 1)))
        section.top_margin = Pt(max(12.0, round(h["body"], 1)))
        h["next"].paragraph_format.space_before = Pt(0)


def vocabulary(document, segments):
    """Las palabras de todo el documento, para corregir el OCR de cada hoja con ellas."""
    texts = [value.get("text") for _, kind, value, *_ in segments if kind == "text"]
    document.__dict__["pliego_words"] = ocr_es.vocabulary(texts)
