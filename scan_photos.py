"""Fotos del celular a PDF: recorta la hoja, la endereza y la limpia antes de armar el PDF."""

import io

import cv2 as cv
import numpy as np
import pymupdf as fitz
from PIL import Image, ImageOps, UnidentifiedImageError

MAX_PHOTOS = 60
MAX_PIXELS = 36_000_000
LONG_SIDE = 3508  # A4 a 300 ppp
MODES = ("color", "gray", "bw", "original")
PAGES = {"a4": (595.276, 841.89), "letter": (612.0, 792.0)}


def load(raw: bytes) -> np.ndarray:
    """Lee una foto JPG o PNG en RGB, girada según su orientación EXIF."""
    try:
        with Image.open(io.BytesIO(raw)) as im:
            if im.format not in ("JPEG", "PNG"):
                raise ValueError("Usa fotos JPG o PNG.")
            if im.width * im.height > MAX_PIXELS:
                raise ValueError("Cada foto puede tener hasta 36 megapíxeles.")
            im = ImageOps.exif_transpose(im).convert("RGB")
            return np.asarray(im).copy()
    except (UnidentifiedImageError, OSError) as exc:
        raise ValueError("Una de las fotos no se pudo leer. Usa fotos JPG o PNG.") from exc


def _order(points: np.ndarray) -> np.ndarray:
    """Esquinas en orden: arriba-izquierda, arriba-derecha, abajo-derecha, abajo-izquierda."""
    pts = points.reshape(4, 2).astype(np.float32)
    s = pts.sum(axis=1)
    d = np.diff(pts, axis=1).ravel()
    return np.array([pts[np.argmin(s)], pts[np.argmin(d)], pts[np.argmax(s)], pts[np.argmax(d)]], np.float32)


def _touches(approx, w, h, margin) -> bool:
    """Una esquina en el borde de la foto indica que la región se mezcló con la mesa."""
    pts = approx.reshape(4, 2)
    return bool(((pts[:, 0] <= margin) | (pts[:, 0] >= w - 1 - margin)
                 | (pts[:, 1] <= margin) | (pts[:, 1] >= h - 1 - margin)).any())


def _quad(contours, shape):
    h, w = shape[:2]
    area = h * w
    margin = 0.01 * max(h, w)
    for contour in sorted(contours, key=cv.contourArea, reverse=True)[:8]:
        if cv.contourArea(contour) < 0.2 * area:
            break
        hull = cv.convexHull(contour)
        peri = cv.arcLength(hull, True)
        for tolerance in (0.02, 0.03, 0.05):
            approx = cv.approxPolyDP(hull, tolerance * peri, True)
            # Una "hoja" que ocupa casi toda la foto suele ser el propio borde de la imagen.
            quad = cv.contourArea(approx)
            # La región tiene que ser de verdad un cuadrilátero, no una mancha que lo envuelve.
            if (len(approx) == 4 and cv.isContourConvex(approx) and 0.2 * area <= quad <= 0.97 * area
                    and cv.contourArea(contour) >= 0.85 * quad and not _touches(approx, w, h, margin)):
                return approx
    return None


def find_page(rgb: np.ndarray):
    """Busca las cuatro esquinas de la hoja. Devuelve None si no hay una hoja clara."""
    h, w = rgb.shape[:2]
    scale = min(1.0, 1000 / max(h, w))
    small = cv.resize(rgb, (max(1, round(w * scale)), max(1, round(h * scale))), interpolation=cv.INTER_AREA)
    gray = cv.GaussianBlur(cv.cvtColor(small, cv.COLOR_RGB2GRAY), (5, 5), 0)
    kernel = np.ones((5, 5), np.uint8)
    # 1) La hoja es más clara que la mesa.
    _, bright = cv.threshold(gray, 0, 255, cv.THRESH_BINARY + cv.THRESH_OTSU)
    bright = cv.morphologyEx(bright, cv.MORPH_CLOSE, kernel, iterations=3)
    contours, _ = cv.findContours(bright, cv.RETR_EXTERNAL, cv.CHAIN_APPROX_SIMPLE)
    quad = _quad(contours, small.shape)
    if quad is None:
        # 2) Bordes de la hoja.
        edges = cv.dilate(cv.Canny(gray, 50, 150), kernel, iterations=2)
        contours, _ = cv.findContours(edges, cv.RETR_EXTERNAL, cv.CHAIN_APPROX_SIMPLE)
        quad = _quad(contours, small.shape)
    if quad is None:
        return None
    return _order(quad) / scale


def flatten(rgb: np.ndarray, corners: np.ndarray) -> np.ndarray:
    tl, tr, br, bl = corners
    width = round(max(np.linalg.norm(tr - tl), np.linalg.norm(br - bl)))
    height = round(max(np.linalg.norm(bl - tl), np.linalg.norm(br - tr)))
    target = np.array([[0, 0], [width - 1, 0], [width - 1, height - 1], [0, height - 1]], np.float32)
    matrix = cv.getPerspectiveTransform(corners.astype(np.float32), target)
    return cv.warpPerspective(rgb, matrix, (width, height), flags=cv.INTER_CUBIC, borderMode=cv.BORDER_REPLICATE)


def _even(channel: np.ndarray) -> np.ndarray:
    """Aclara el papel y quita sombras dividiendo por el fondo estimado."""
    h, w = channel.shape
    scale = min(1.0, 800 / max(h, w))
    small = cv.resize(channel, (max(1, round(w * scale)), max(1, round(h * scale))), interpolation=cv.INTER_AREA)
    background = cv.medianBlur(cv.dilate(small, np.ones((7, 7), np.uint8)), 21)
    background = cv.resize(background, (w, h), interpolation=cv.INTER_LINEAR).astype(np.float32)
    even = channel.astype(np.float32) / np.maximum(background, 1) * 255
    return np.clip(even, 0, 255).astype(np.uint8)


def enhance(rgb: np.ndarray, mode: str) -> np.ndarray:
    if mode == "original":
        return rgb
    if mode == "color":
        return np.dstack([_even(rgb[:, :, i]) for i in range(3)])
    gray = _even(cv.cvtColor(rgb, cv.COLOR_RGB2GRAY))
    if mode == "gray":
        return gray
    _, bw = cv.threshold(gray, 0, 255, cv.THRESH_BINARY + cv.THRESH_OTSU)
    return bw


def prepare(raw: bytes, mode: str = "color", crop: bool = True) -> tuple[np.ndarray, bool]:
    """Devuelve la imagen lista y si se encontró y recortó una hoja."""
    if mode not in MODES:
        raise ValueError("Elige color, grises, blanco y negro u original.")
    rgb = load(raw)
    found = False
    if crop:
        corners = find_page(rgb)
        if corners is not None:
            rgb = flatten(rgb, corners)
            found = True
    h, w = rgb.shape[:2]
    if max(h, w) > LONG_SIDE:
        f = LONG_SIDE / max(h, w)
        rgb = cv.resize(rgb, (round(w * f), round(h * f)), interpolation=cv.INTER_AREA)
    return enhance(rgb, mode), found


def _encode(image: np.ndarray, mode: str) -> bytes:
    if mode == "bw":
        out = io.BytesIO()
        Image.fromarray(image).convert("1").save(out, "PNG", optimize=True)
        return out.getvalue()
    pixels = image if image.ndim == 2 else cv.cvtColor(image, cv.COLOR_RGB2BGR)
    ok, data = cv.imencode(".jpg", pixels, [cv.IMWRITE_JPEG_QUALITY, 85])
    if not ok:
        raise ValueError("No se pudo preparar una de las fotos.")
    return data.tobytes()


def photos_to_pdf(photos: list[bytes], options: dict) -> bytes:
    """Arma un PDF con una página por foto, en el orden recibido."""
    if not photos:
        raise ValueError("Elige al menos una foto.")
    if len(photos) > MAX_PHOTOS:
        raise ValueError(f"Puedes convertir hasta {MAX_PHOTOS} fotos a la vez.")
    mode = options.get("mode", "color")
    crop = options.get("crop", True) is not False
    size = options.get("size", "a4")
    if size not in (*PAGES, "fit"):
        raise ValueError("Elige A4, Carta o el tamaño de la foto.")
    with fitz.open() as doc:
        for raw in photos:
            image, found = prepare(raw, mode, crop)
            h, w = image.shape[:2]
            if size == "fit":
                # Como si la foto estuviera a 200 ppp.
                pw, ph = w * 72 / 200, h * 72 / 200
                rect = fitz.Rect(0, 0, pw, ph)
            else:
                pw, ph = PAGES[size]
                if w > 1.15 * h:
                    pw, ph = ph, pw
                # Una hoja recortada llena la página aunque la foto la haya deformado un poco;
                # cualquier otra foto se centra sin deformarla.
                if found and abs((w / h) / (pw / ph) - 1) < 0.25:
                    rect = fitz.Rect(0, 0, pw, ph)
                else:
                    f = min(pw / w, ph / h)
                    dw, dh = w * f, h * f
                    rect = fitz.Rect((pw - dw) / 2, (ph - dh) / 2, (pw + dw) / 2, (ph + dh) / 2)
            page = doc.new_page(width=pw, height=ph)
            page.insert_image(rect, stream=_encode(image, mode))
        return doc.tobytes(garbage=3, deflate=True)
