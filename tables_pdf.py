"""Detección local de tablas en puntos de la página visible, índices desde cero."""
from bisect import bisect_left, bisect_right
from collections import Counter, defaultdict
from math import isfinite
import re
from statistics import median

import pymupdf as fitz
from PIL import Image, ImageDraw


# Evitar que un plano con miles de trazos se convierta en una hoja de cálculo.
_MAX_CELLS = 4096
_MAX_LINES = 3000
_TOL = 1.8


def _merge(lines):
    """Unifica trazos paralelos cercanos, incluidos los dos lados de un borde grueso."""
    bands = []
    for pos, start, end in sorted(lines):
        # Un borde grueso del escaneo da varias filas de píxeles seguidas: es una sola línea.
        if not bands or pos - bands[-1][-1][0] > _TOL or pos - bands[-1][0][0] > 2.5 * _TOL:
            bands.append([])
        bands[-1].append((pos, start, end))
    merged = []
    for band in bands:
        pos = median(item[0] for item in band)
        for _, a, b in sorted(band, key=lambda item: item[1]):
            if merged and merged[-1][0] == pos and a <= merged[-1][2] + _TOL:
                merged[-1] = (pos, merged[-1][1], max(merged[-1][2], b))
            else:
                merged.append((pos, a, b))
    return merged


def _components(horizontal, vertical):
    """Agrupa líneas por intersección, incluso si hay dos tablas a la misma altura."""
    h, v = _merge(horizontal), _merge(vertical)
    if min(len(h), len(v)) < 3 or len(h) + len(v) > _MAX_LINES:
        return
    xs = [line[0] for line in v]
    graph = defaultdict(set)
    hits = 0
    for row, (y, left, right) in enumerate(h):
        for col in range(bisect_left(xs, left - _TOL), bisect_right(xs, right + _TOL)):
            _, top, bottom = v[col]
            if top - _TOL <= y <= bottom + _TOL:
                graph[row].add(~col)
                graph[~col].add(row)
                hits += 1
                if hits > _MAX_CELLS * 4:
                    return
    # Las rayitas o subrayados que solo cruzan una línea no dividen celdas.
    pending = [k for k, neighbors in graph.items() if len(neighbors) < 2]
    while pending:
        node = pending.pop()
        for adjacent in graph.pop(node, ()):
            graph[adjacent].discard(node)
            if len(graph[adjacent]) == 1:
                pending.append(adjacent)
    while graph:
        pending = [next(iter(graph))]
        hs, vs = [], []
        while pending:
            node = pending.pop()
            if node in graph:
                pending.extend(graph.pop(node))
                if node >= 0:
                    hs.append(h[node])
                else:
                    vs.append(v[~node])
        if len(hs) >= 3 and len(vs) >= 3:
            yield hs, vs


def _borders(lines, pos, coords):
    groups = defaultdict(list)
    for at, start, end in lines:
        groups[at].append((start - _TOL, end + _TOL))
    return [[any(left <= a and right >= b for left, right in groups[p])
             for a, b in zip(coords, coords[1:])] for p in pos]


def _spans(xs, ys, h, v):
    """Conecta posiciones vecinas sin separación. Rechaza huecos y uniones en L."""
    rows, cols = len(ys) - 1, len(xs) - 1
    if cols < 2 or rows < 2 or rows * cols > _MAX_CELLS or cols > 80:
        return
    if any(b - a < 7 for axis in (xs, ys) for a, b in zip(axis, axis[1:])):
        return
    horizontal, vertical = _borders(h, ys, xs), _borders(v, xs, ys)
    if not all(horizontal[0] + horizontal[-1] + vertical[0] + vertical[-1]):
        return
    slots = {(r, c) for r in range(rows) for c in range(cols)}
    spans = []
    for r in range(rows):
        for c in range(cols):
            if (r, c) not in slots:
                continue
            bottom, right = r + 1, c + 1
            while not horizontal[bottom][c]:
                bottom += 1
            while not vertical[right][r]:
                right += 1
            for i in range(r, bottom):
                for j in range(c, right):
                    if ((i, j) not in slots or horizontal[i][j] != (i == r)
                            or vertical[j][i] != (j == c) or horizontal[i+1][j] != (i+1 == bottom)
                            or vertical[j+1][i] != (j+1 == right)):
                        return
                    slots.remove((i, j))
            spans.append((r, c, bottom, right))
    return spans


def _grids(lines):
    for h, v in _components(*lines):
        xs = sorted({line[0] for line in v})
        ys = sorted({line[0] for line in h})
        if spans := _spans(xs, ys, h, v):
            yield xs, ys, spans


def _vector_lines(page):
    h, v = [], []
    matrix = page.rotation_matrix
    if page.rotation in (90, 180):
        matrix.e = page.rect.width
    if page.rotation in (180, 270):
        matrix.f = page.rect.height
    for path in page.get_cdrawings():
        if path.get("stroke_opacity", 1) == 0 or path.get("fill_opacity", 1) == 0:
            continue
        for item in path["items"]:
            if item[0] == "l" and path["type"] != "f":
                a, b = (fitz.Point(pt) * matrix for pt in item[1:])
                if abs(a.x - b.x) <= .75 and abs(a.y - b.y) >= 4:
                    v.append(((a.x + b.x) / 2, min(a.y, b.y), max(a.y, b.y)))
                elif abs(a.y - b.y) <= .75 and abs(a.x - b.x) >= 4:
                    h.append(((a.y + b.y) / 2, min(a.x, b.x), max(a.x, b.x)))
            elif item[0] == "re":
                box = fitz.Rect(item[1]) * matrix
                x0, y0, x1, y1 = box
                if box.height <= 2 and box.width >= 4:
                    h.append(((y0 + y1) / 2, x0, x1))
                elif box.width <= 2 and box.height >= 4:
                    v.append(((x0 + x1) / 2, y0, y1))
                elif path["type"] != "f":
                    h.extend([(y0, x0, x1), (y1, x0, x1)])
                    v.extend([(x0, y0, y1), (x1, y0, y1)])
            if len(h) + len(v) > _MAX_LINES * 4:
                return [], []
    return h, v


def _scan_runs(gray, scale):
    """Las coordenadas de estos segmentos son puntos, incluso al procesar píxeles."""
    width, height = gray.size
    data = gray.tobytes()
    pattern = re.compile(rb"[\x00-\xb8]{%d,}" % max(16, int(scale * 24)))
    runs = []
    for row in range(height):
        off = row * width
        for match in pattern.finditer(data, off, off + width):
            runs.append(((row + .5) / scale, (match.start() - off) / scale, (match.end() - off) / scale))
        if len(runs) > _MAX_LINES * 5:
            return []
    return runs


def _scan_grids(pix, scale):
    if pix.alpha or pix.n not in (1, 3):
        return []
    gray = Image.frombytes("L" if pix.n == 1 else "RGB", (pix.width, pix.height), pix.samples)
    if pix.n == 3:
        gray = gray.convert("L")
    horizontal = _scan_runs(gray, scale)
    if len(horizontal) < 3:
        return []
    vertical = _scan_runs(gray.transpose(Image.Transpose.TRANSPOSE), scale)
    return list(_grids((horizontal, vertical)))


def clean_scan(pix: fitz.Pixmap) -> fitz.Pixmap:
    """Suprime la cuadrícula en una copia para Tesseract, conservando el escaneo."""
    scale = max(1, pix.xres / 72)
    grids = _scan_grids(pix, scale)
    if not grids:
        return pix
    image = Image.frombytes("L" if pix.n == 1 else "RGB", (pix.width, pix.height), pix.samples)
    draw = ImageDraw.Draw(image)
    for xs, ys, spans in grids:
        for r, c, bottom, right in spans:
            x0, x1 = round(xs[c]*scale), round(xs[right]*scale)
            y0, y1 = round(ys[r]*scale), round(ys[bottom]*scale)
            draw.line([(x0, y0), (x1, y0), (x1, y1), (x0, y1), (x0, y0)],
                      fill="white", width=max(3, round(2.4 * scale)))
    result = fitz.Pixmap(pix.colorspace, pix.width, pix.height, image.tobytes(), False)
    result.set_dpi(pix.xres, pix.yres)
    return result


def _bounds(block):
    if block.get("_masks"):
        rect = fitz.Rect()
        for box, _ in block["_masks"]:
            rect |= fitz.Rect(box)
        return rect
    rect = fitz.Rect(0, 0, block["w"], block["h"])
    if block.get("angle"):
        rect *= fitz.Matrix(block["angle"])
    return rect + (block["x"], block["y"], block["x"], block["y"])


def _cy(box):
    return (box.y0 + box.y1) / 2


def _rows(entries):
    """Orden de lectura en coordenadas visibles. Agrupa cambios de estilo en línea."""
    row = []
    for box, block in sorted(entries, key=lambda pair: _cy(pair[0])):
        if row and _cy(box) - _cy(row[0][0]) > .4 * min(box.height, row[0][0].height):
            yield sorted(row, key=lambda pair: pair[0].x0)
            row = []
        row.append((box, block))
    if row:
        yield sorted(row, key=lambda pair: pair[0].x0)


def _cell_text(entries):
    ids, lines = [], []
    for row in _rows(entries):
        text = ""
        previous = None
        for box, block in row:
            ids.append(block["id"])
            if (previous is not None and box.x0 - previous.x1 > .08 * box.height
                    and not text.endswith(" ") and not block["text"].startswith(" ")):
                text += " "
            text += block["text"]
            previous = box
        lines.append(text.strip())
    return dict(ids=ids, text="\n".join(lines))


def _box(x0, y0, x1, y1):
    return dict(x=round(x0, 3), y=round(y0, 3), w=round(x1-x0, 3), h=round(y1-y0, 3))


def _table(grid, entries, method):
    xs, ys, spans = grid
    slots, cells, assigned = {}, [], defaultdict(list)
    for r, c, rb, cr in spans:
        cell = dict(row=r, col=c, rowSpan=rb-r, colSpan=cr-c, **_box(xs[c], ys[r], xs[cr], ys[rb]))
        for row in range(r, rb):
            for col in range(c, cr):
                slots[row, col] = len(cells)
        cells.append(cell)
    for box, block in entries:
        # La caja tipográfica puede exceder la tinta un par de puntos.
        dx = min(2, .15 * box.width)
        dy = min(2, .16 * box.height)
        c0 = max(0, bisect_right(xs, box.x0 + dx) - 1)
        c1 = min(len(xs) - 1, bisect_left(xs, box.x1 - dx))
        r0 = max(0, bisect_right(ys, box.y0 + dy) - 1)
        r1 = min(len(ys) - 1, bisect_left(ys, box.y1 - dy))
        hits = {slots[r, c] for r in range(r0, r1) for c in range(c0, c1)}
        if not hits:
            continue
        if (len(hits) > 1 or box.x0 + dx < xs[0] or box.x1 - dx > xs[-1]
                or box.y0 + dy < ys[0] or box.y1 - dy > ys[-1]):
            # Un mismo identificador no se puede retirar parcialmente al exportar.
            for i in hits:
                cells[i]["locked"] = True
            continue
        assigned[hits.pop()].append((box, block))
    for index, cell in enumerate(cells):
        cell.update(_cell_text(assigned[index]))
    return dict(rows=len(ys)-1, cols=len(xs)-1, **_box(xs[0], ys[0], xs[-1], ys[-1]),
                cells=cells, method=method)


def _runs(entries):
    """Renglones con espacio horizontal suficiente para separar columnas."""
    run = []
    for row in _rows(entries):
        groups = []
        for box, block in row:
            if block.get("angle") or "\n" in block["text"]:
                groups = []
                break
            if groups and box.x0 - groups[-1][0].x1 < max(5, box.height * .55):
                prev, text = groups.pop()
                groups.append((box | prev, text + " " + block["text"]))
            else:
                groups.append((box, block["text"]))
        if run:
            before = run[-1][0][0]
            gap = _cy(row[0][0]) - _cy(before)
            # Una fila intermedia puede tener solo un valor. Nunca inferir una
            # fila final a partir de una nota al pie o de un título aislado.
            sparse = (len(groups) == 1 and len(run[-1]) >= 2 and
                      any(abs(box.x0 - groups[0][0].x0) < .45 * box.height or
                          abs(box.x1 - groups[0][0].x1) < .45 * box.height
                          for box, _ in run[-1]))
            if not (sparse or 2 <= len(groups) <= 80) or gap > 4.25 * max(before.height, row[0][0].height):
                if len(run[-1]) < 2:
                    run.pop()
                if len(run) >= 3:
                    yield run
                run = []
        if 2 <= len(groups) <= 80 or (run and len(groups) == 1):
            run.append(groups)
    if run and len(run[-1]) < 2:
        run.pop()
    if len(run) >= 3:
        yield run


def _column_grid(run, bounds):
    """Deduce separaciones de las filas completas, valida alineaciones y huecos."""
    counts = Counter(map(len, run))
    cols = max((n for n, count in counts.items() if count >= 2), default=0)
    if cols < 2 or max(counts) > cols or cols * len(run) > _MAX_CELLS:
        return
    full = [line for line in run if len(line) == cols]
    if len(full) * 2 < len(run):
        return
    height = median(box.height for row in run for box, _ in row)
    centers = [median(_cy(box) for box, _ in row) for row in run]
    gaps = [b - a for a, b in zip(centers, centers[1:])]
    pitch = median(gaps)
    if min(gaps) < height * .77 or max(gaps) > 1.85 * pitch:
        return
    # También reconoce importes alineados a la derecha y títulos centrados.
    xs = [max(bounds.x0, min(row[0][0].x0 for row in run) - height)]
    for col in range(cols - 1):
        end = max(row[col][0].x1 for row in full)
        start = min(row[col+1][0].x0 for row in full)
        if start - end < max(5, height * .55):
            return
        xs.append((start + end) / 2)
    xs.append(min(bounds.x1, max(row[-1][0].x1 for row in run) + height))
    columns = [[] for _ in range(cols)]
    for row in run:
        occupied = set()
        for box, text in row:
            col = bisect_right(xs, box.x0) - 1
            if col < 0 or col >= cols or col in occupied or box.x1 > xs[col+1] + 1:
                return
            occupied.add(col)
            columns[col].append((box, text))
    for column in columns:
        values = column[1:] if len(column) > 2 else column
        aligned = False
        for anchor in (0, .5, 1):
            positions = [box.x0 + box.width * anchor for box, _ in values]
            if max(positions) - min(positions) <= max(4, height * .45):
                aligned = True
                break
        if not aligned:
            return
    # Dos columnas de prosa son frecuentes. Para aceptar solo dos ejes,
    # exigir datos cuantitativos repetidos en la segunda columna.
    numeric = sum(bool(re.search(r"\d", text)) for column in columns[1:] for _, text in column)
    if cols == 2 and numeric < max(2, len(run) // 2):
        return
    if any(len(text.split()) > 7 or len(text) > 58 for row in run for _, text in row):
        return
    if not numeric and any(len(text.split()) > 4 for row in run for _, text in row):
        return
    ys = [max(bounds.y0, centers[0] - gaps[0] / 2)]
    ys.extend((a + b) / 2 for a, b in zip(centers, centers[1:]))
    ys.append(min(bounds.y1, centers[-1] + gaps[-1] / 2))
    spans = [(r, c, r+1, c+1) for r in range(len(run)) for c in range(cols)]
    return xs, ys, spans


def detect(page: fitz.Page, blocks: list[dict]) -> list[dict]:
    """Encuentra celdas sin cambiar el PDF ni los bloques originales."""
    if len(blocks) > 20_000:
        return []
    entries = []
    for block in blocks:
        box = _bounds(block)
        if not box.is_empty and all(isfinite(x) for x in box) and block["text"].strip():
            entries.append((box, block))
    accepted, regions = [], []
    occupied = 0

    def add(grid, method, ruled=False):
        nonlocal occupied
        xs, ys, spans = grid
        region = fitz.Rect(xs[0], ys[0], xs[-1], ys[-1])
        if (occupied + len(spans) > _MAX_CELLS or len(accepted) >= 64
                or not (page.rect + (-1, -1, 1, 1)).contains(region)
                or any(region.intersects(prev) for prev in regions)):
            return
        table = _table(grid, entries, method)
        if method == "text" and any(cell.get("locked") for cell in table["cells"]):
            return
        # Ruled: the grid comes from lines drawn on the page, not from aligned text.
        table["ruled"] = ruled
        accepted.append(table)
        regions.append(region)
        occupied += len(spans)

    for grid in _grids(_vector_lines(page)):
        add(grid, "lines", True)
    ocr = any(block.get("ocr") for _, block in entries)
    if ocr:
        scale = min(3.5, 5500 / max(page.rect.width, page.rect.height),
                    (9_000_000 / page.rect.get_area()) ** .5)
        pix = page.get_pixmap(matrix=fitz.Matrix(scale, scale), annots=False, colorspace=fitz.csGRAY)
        for grid in _scan_grids(pix, scale):
            add(grid, "ocr", True)
    other = [(box, block) for box, block in entries if not any(box.intersects(r) for r in regions)]
    for run in _runs(other):
        if grid := _column_grid(run, page.rect):
            add(grid, "ocr" if ocr else "text")

    accepted.sort(key=lambda table: (table["y"], table["x"]))
    for i, table in enumerate(accepted):
        table["id"] = f"table-{i}"
    return accepted

