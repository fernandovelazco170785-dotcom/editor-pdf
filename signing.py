"""Firma digital con un certificado .p12/.pfx del propio usuario o con su DNIe (ver firma_windows).

El certificado y su contraseña llegan solo a este servidor local, se usan en memoria
para esta firma y no se guardan, no se registran y no se envían a ningún otro sitio.
La firma no consulta servidores de sellado de tiempo ni de revocación.
"""

from datetime import datetime, timezone
from io import BytesIO
from pathlib import PurePath
import secrets
import textwrap
import zipfile

from cryptography.hazmat.primitives.serialization import pkcs12
from pyhanko.pdf_utils.incremental_writer import IncrementalPdfFileWriter
from pyhanko.sign import fields, signers
from pyhanko.pdf_utils import images, layout
from pyhanko.pdf_utils.font.api import FontEngineFactory, ShapeResult
from pyhanko.pdf_utils.font.basic import SimpleFontEngine
from pyhanko.pdf_utils.text import TextBoxStyle
from pyhanko.stamp import TextStampStyle

MAX_CERTIFICATE = 1024 * 1024
MAX_BATCH = 40
MAX_IMAGE = 3 * 1024 * 1024


def _certificate(pfx: bytes, password: str):
    if not pfx or len(pfx) > MAX_CERTIFICATE:
        raise ValueError("Elige un certificado .p12 o .pfx de hasta 1 MB.")
    try:
        key, cert, _ = pkcs12.load_key_and_certificates(pfx, password.encode() or None)
    except ValueError:
        # Sin el mensaje original: puede repetir datos del archivo.
        raise ValueError("No se pudo abrir el certificado. Revisa la contraseña.") from None
    if key is None or cert is None:
        raise ValueError("El archivo no contiene un certificado con su clave privada.")
    _check_dates(cert)
    return cert


def signer_name(cert) -> str:
    names = cert.subject.get_attributes_for_oid(pkcs12.x509.NameOID.COMMON_NAME)
    return names[0].value if names else cert.subject.rfc4514_string()


def _check_text(reason, location):
    if (not isinstance(reason, str) or not isinstance(location, str)
            or len(reason) > 120 or len(location) > 80):
        raise ValueError("El motivo y el lugar admiten hasta 120 y 80 caracteres.")


def _check_dates(cert):
    now = datetime.now(timezone.utc)
    if cert.not_valid_after_utc < now:
        raise ValueError(f"El certificado venció el {cert.not_valid_after_utc:%d/%m/%Y}.")
    if cert.not_valid_before_utc > now:
        raise ValueError(f"El certificado es válido desde el {cert.not_valid_before_utc:%d/%m/%Y}.")


def load_image(raw: bytes | None):
    """Imagen (PNG o JPG) para el recuadro de la firma, como el escudo de la institución."""
    if not raw:
        return None
    if len(raw) > MAX_IMAGE:
        raise ValueError("La imagen del recuadro debe pesar hasta 3 MB.")
    from PIL import Image

    try:
        with Image.open(BytesIO(raw)) as probe:
            if probe.format not in ("PNG", "JPEG"):
                raise ValueError
            probe.verify()
        image = Image.open(BytesIO(raw))
        image.load()
    except Exception:
        raise ValueError("La imagen del recuadro debe ser un PNG o un JPG.") from None
    if image.width * image.height > 25_000_000:
        raise ValueError("La imagen del recuadro es demasiado grande.")
    image.thumbnail((900, 900))
    image = image.convert("RGBA" if "A" in image.getbands() or image.mode == "P" else "RGB")
    # Sin bordes transparentes ni blancos alrededor: así el texto queda pegado al escudo.
    from PIL import ImageChops

    rgba = image.convert("RGBA")
    visible = rgba.getchannel("A").point(lambda v: 255 if v > 8 else 0)
    ink = rgba.convert("L").point(lambda v: 255 if v < 245 else 0)
    box = ImageChops.multiply(visible, ink).getbbox()
    return image.crop(box) if box else image


class _Helvetica(SimpleFontEngine):
    """Helvetica (como Arial, la letra de ReFirma), con el ancho real de cada letra para que el
    texto se ajuste bien al recuadro. Es una de las letras estándar del PDF: no se incrusta."""

    _metrics = None

    def __init__(self, writer):
        super().__init__(writer, "Helvetica", 0.55)

    def shape(self, txt) -> ShapeResult:
        result = super().shape(txt)
        if _Helvetica._metrics is None:
            import pymupdf as fitz
            _Helvetica._metrics = fitz.Font("helv")
        return ShapeResult(graphics_ops=result.graphics_ops,
                           x_advance=_Helvetica._metrics.text_length(txt, fontsize=1), y_advance=0)


class _HelveticaFactory(FontEngineFactory):
    def create_font_engine(self, writer, obj_stream=None):
        return _Helvetica(writer)


def _stamp_text(name: str, reason: str) -> str:
    """Texto del recuadro, como el de ReFirma: nombre del certificado, motivo y fecha con segundos."""
    def lines(text):
        text = " ".join(text.split()).replace("%", "%%")
        return textwrap.wrap(text, 26, break_long_words=True) or [""]
    out = ["Firmado digitalmente por:", *lines(name)]
    if reason.strip():
        out += lines("Motivo: " + reason)
    return "\n".join(out + ["Fecha: %(ts)s"])


def _style(box, image, stamp_text: str) -> TextStampStyle:
    """Texto de la firma; con imagen, la imagen a la izquierda (o arriba si el recuadro es angosto)."""
    text = dict(stamp_text=stamp_text, timestamp_format="%d/%m/%Y %H:%M:%S%z", border_width=0,
                text_box_style=TextBoxStyle(font=_HelveticaFactory(), font_size=10, leading=12,
                                            text_color=(0, 0, 0)))
    shrink = layout.InnerScaling.SHRINK_TO_FIT
    if image is None or box is None:
        return TextStampStyle(**text, inner_content_layout=layout.SimpleBoxLayoutRule(
            x_align=layout.AxisAlignment.ALIGN_MIN, y_align=layout.AxisAlignment.ALIGN_MID,
            margins=layout.Margins.uniform(4), inner_content_scaling=shrink))
    w, h = box[2] - box[0], box[3] - box[1]
    if w >= 1.3 * h:
        # El ancho que de verdad ocupa la imagen, para que el texto vaya pegado a ella, como en ReFirma.
        side = min(w * 0.42, (h - 8) * image.width / image.height)
        picture = layout.Margins(left=4, right=w - 4 - side, top=4, bottom=4)
        words = layout.Margins(left=side + 4, right=4, top=4, bottom=4)
        x_align = layout.AxisAlignment.ALIGN_MIN
    else:
        top = h * 0.55
        picture = layout.Margins(left=4, right=4, top=4, bottom=h - top)
        words = layout.Margins(left=4, right=4, top=top + 2, bottom=4)
        x_align = layout.AxisAlignment.ALIGN_MID
    return TextStampStyle(
        **text, background=images.PdfImage(image), background_opacity=1,
        background_layout=layout.SimpleBoxLayoutRule(x_align=x_align, y_align=layout.AxisAlignment.ALIGN_MID,
                                                     margins=picture, inner_content_scaling=shrink),
        inner_content_layout=layout.SimpleBoxLayoutRule(
            x_align=layout.AxisAlignment.ALIGN_MIN, y_align=layout.AxisAlignment.ALIGN_MID,
            margins=words, inner_content_scaling=shrink))


def _sign_with(data: bytes, signer, cert, *, reason: str = "", location: str = "",
               page: int | None = None, box=None, digest: str | None = None, image=None) -> bytes:
    writer = IncrementalPdfFileWriter(BytesIO(data), strict=False)
    if writer.security_handler is not None:
        raise ValueError("Quita la contraseña del PDF antes de firmarlo.")
    name = "Firma" + datetime.now().strftime("%Y%m%d%H%M%S") + "-" + secrets.token_hex(3)
    spec = None
    if box is not None:
        pages = int(writer.root["/Pages"]["/Count"])
        if type(page) is not int or not 0 <= page < pages:
            raise ValueError(f"Indica una página del 1 al {pages}.")
        if len(box) != 4 or not all(isinstance(v, (int, float)) for v in box) or box[2] - box[0] < 36 or box[3] - box[1] < 18:
            raise ValueError("El recuadro de la firma es demasiado pequeño.")
        spec = fields.SigFieldSpec(sig_field_name=name, on_page=page, box=tuple(float(v) for v in box))
    meta = signers.PdfSignatureMetadata(field_name=name, reason=reason.strip() or None,
                                        location=location.strip() or None, name=signer_name(cert),
                                        md_algorithm=digest,
                                        # PAdES (ETSI.CAdES.detached), el mismo formato que ReFirma.
                                        subfilter=fields.SigSeedSubFilter.PADES)
    style = _style(box, image, _stamp_text(signer_name(cert), reason))
    out = BytesIO()
    signers.PdfSigner(meta, signer=signer, stamp_style=style, new_field_spec=spec).sign_pdf(writer, output=out)
    return out.getvalue()


def sign_pdf(data: bytes, pfx: bytes, password: str, *, reason: str = "", location: str = "",
             page: int | None = None, box: tuple[float, float, float, float] | None = None,
             image=None) -> bytes:
    """Devuelve el PDF firmado. page y box (en puntos, origen abajo a la izquierda) hacen visible la firma."""
    if not isinstance(password, str) or len(password) > 200:
        raise ValueError("Contraseña del certificado incorrecta.")
    _check_text(reason, location)
    cert = _certificate(pfx, password)
    try:
        signer = signers.SimpleSigner.load_pkcs12_data(pfx, other_certs=[],
                                                       passphrase=password.encode() or None)
    except Exception:
        raise ValueError("No se pudo usar la clave del certificado.") from None
    if signer is None:
        raise ValueError("No se pudo usar la clave del certificado.")
    return _sign_with(data, signer, cert, reason=reason, location=location, page=page, box=box, image=image)


def _card_signer(key: str, pin: str = ""):
    """Abre el firmante de la tarjeta.

    Un id «p11:…» se firma con la librería PKCS#11 del DNIe y usa el PIN escrito en Pliego;
    cualquier otro es la huella de un certificado de Windows, que pide el PIN en su ventana.
    """
    if key.startswith("p11:"):
        import firma_pkcs11

        if not isinstance(pin, str) or not pin or len(pin) > 64:
            raise firma_pkcs11.CardError("Escribe el PIN de tu DNIe para firmar.")
        return firma_pkcs11.open_signer(key, pin)
    import firma_windows

    return firma_windows.open_signer(key)


def sign_pdf_card(data: bytes, thumbprint: str, *, reason: str = "", location: str = "",
                  page: int | None = None, box: tuple[float, float, float, float] | None = None,
                  pin: str = "", image=None) -> bytes:
    """Firma con el DNIe o un token: desde el almacén de Windows o con la librería PKCS#11."""
    _check_text(reason, location)
    with _card_signer(thumbprint, pin) as (signer, cert):
        _check_dates(cert)
        return _sign_with(data, signer, cert, reason=reason, location=location, page=page, box=box,
                          digest="sha256", image=image)


def corner_box(data: bytes, page_number: int):
    """Recuadro visible de la firma en la esquina inferior derecha de la página indicada (desde 1; -1 es la última).

    Devuelve el índice de la página y el recuadro en puntos del PDF (origen abajo a la izquierda).
    """
    return place_box(data, page_number)


def place_box(data: bytes, page_number: int, place=None):
    """Recuadro de la firma en la página indicada (desde 1; -1 es la última).

    place es {x, y, w, h} en fracciones de la hoja tal como se ve (0 a 1, desde arriba a la izquierda);
    sin place, va en la esquina inferior derecha. Devuelve el índice de la página y el recuadro
    en puntos del PDF (origen abajo a la izquierda).
    """
    import pymupdf as fitz

    with fitz.open("pdf", data) as doc:
        if doc.needs_pass:
            raise ValueError("Quita la contraseña del PDF antes de firmarlo.")
        number = len(doc) if page_number == -1 else page_number
        if type(number) is not int or not 1 <= number <= len(doc):
            raise ValueError(f"Indica una página del 1 al {len(doc)}.")
        target = doc[number - 1]
        if target.rotation:
            raise ValueError("La página elegida está girada. Elige otra o firma sin recuadro visible.")
        w, h = target.rect.width, target.rect.height
        if place is None:
            visible = fitz.Rect(w - 36 - 210, h - 36 - 64, w - 36, h - 36)
            if visible.x0 < 0 or visible.y0 < 0:
                raise ValueError("La página es demasiado pequeña para un recuadro de firma.")
        else:
            try:
                x, y, bw, bh = (float(place[k]) for k in ("x", "y", "w", "h"))
            except (KeyError, TypeError, ValueError):
                raise ValueError("Indica dónde va el recuadro de la firma.") from None
            if not (0 <= x and 0 <= y and 0 < bw and 0 < bh and x + bw <= 1.0001 and y + bh <= 1.0001):
                raise ValueError("El recuadro de la firma debe quedar dentro de la hoja.")
            visible = fitz.Rect(x * w, y * h, min(x + bw, 1) * w, min(y + bh, 1) * h)
        # Del sistema de PyMuPDF (arriba a la izquierda) al del PDF (abajo a la izquierda, con /CropBox).
        box = visible * ~target.transformation_matrix
        return number - 1, (box.x0, box.y0, box.x1, box.y1)


def _signed_name(name: str, taken: set[str]) -> str:
    stem = PurePath(name.replace("\\", "/")).name
    stem = stem[:-4] if stem.lower().endswith(".pdf") else stem
    stem = "".join(c for c in stem if c.isprintable() and c not in '<>:"/\\|?*').strip(" .") or "documento"
    stem = stem[:120]
    candidate, n = stem + " - firmado.pdf", 2
    while candidate.lower() in taken:
        candidate, n = f"{stem} ({n}) - firmado.pdf", n + 1
    taken.add(candidate.lower())
    return candidate


def sign_batch(files: list[tuple[str, bytes]], pfx: bytes | None, password: str, *, reason: str = "",
               location: str = "", visible: bool = False, page: str = "last", thumbprint: str | None = None,
               image=None, place=None):
    """Firma varios PDF con el mismo certificado y los devuelve en un ZIP.

    Con thumbprint firma con el DNIe o un token en vez de un .p12/.pfx; si el id es «p11:…»,
    password es el PIN del DNIe.
    Devuelve (zip, firmados, fallidos), donde fallidos es una lista de (nombre, motivo).
    Un PDF que no se puede firmar no detiene a los demás; su motivo va en «No firmados.txt».
    Un problema con la tarjeta o el PIN sí detiene todo, para no pedir el PIN una y otra vez.
    """
    if not files:
        raise ValueError("Elige uno o más PDF para firmar.")
    if len(files) > MAX_BATCH:
        raise ValueError(f"Puedes firmar hasta {MAX_BATCH} PDF a la vez.")
    if page not in ("first", "last"):
        raise ValueError("Elige la primera o la última página para el recuadro.")
    _check_text(reason, location)
    if thumbprint is not None:
        import firma_windows

        # Con la librería PKCS#11, «password» es el PIN del DNIe.
        with _card_signer(thumbprint, password) as (signer, cert):
            _check_dates(cert)
            return _batch(files, visible, page, lambda data, where, box: _sign_with(
                data, signer, cert, reason=reason, location=location, page=where, box=box, digest="sha256",
                image=image), firma_windows.CardError, place)
    if not isinstance(password, str) or len(password) > 200:
        raise ValueError("Contraseña del certificado incorrecta.")
    # El certificado se revisa una sola vez: si la clave está mal, no se intenta ningún PDF.
    _certificate(pfx, password)
    return _batch(files, visible, page, lambda data, where, box: sign_pdf(
        data, pfx, password, reason=reason, location=location, page=where, box=box, image=image), (), place)


def _batch(files, visible, page, sign_one, stop=(), place=None):
    out, taken, signed, failed = BytesIO(), set(), 0, []
    with zipfile.ZipFile(out, "w", zipfile.ZIP_STORED) as archive:
        for name, data in files:
            try:
                where = box = None
                if visible:
                    where, box = place_box(data, 1 if page == "first" else -1, place)
                result = sign_one(data, where, box)
            except stop:
                raise
            except ValueError as exc:
                failed.append((name, str(exc)[:200]))
                continue
            except Exception:
                # Sin detalles: el error no debe arrastrar datos del certificado.
                failed.append((name, "No se pudo abrir o firmar este PDF."))
                continue
            archive.writestr(_signed_name(name, taken), result)
            signed += 1
        if failed:
            lines = ["Estos PDF no se firmaron:", ""] + [f"- {n}: {why}" for n, why in failed]
            archive.writestr("No firmados.txt", "\ufeff" + "\r\n".join(lines) + "\r\n")
    return out.getvalue(), signed, failed


_ROOTS = None


def system_roots():
    """Entidades raíz en las que confía el sistema (en Windows, su almacén de certificados). Sin red."""
    global _ROOTS
    if _ROOTS is None:
        try:
            from oscrypto import trust_list
            _ROOTS = [entry[0] for entry in trust_list.get_list()]
        except Exception:
            _ROOTS = []
    return _ROOTS


def _name(name):
    try:
        return name.native.get("common_name") or name.human_friendly
    except Exception:
        return ""


def _date(value):
    return value.astimezone(timezone.utc).isoformat() if value else None


class NoSignatures(ValueError):
    """El PDF no lleva firmas digitales. title y details explican qué tiene en su lugar."""

    def __init__(self, title: str, details: list[str]):
        super().__init__(" ".join([title, *details]))
        self.title, self.details = title, details


def _has_pictures(data: bytes) -> bool:
    import pymupdf as fitz

    try:
        with fitz.open("pdf", data) as doc:
            return any(doc[i].get_images(full=False) for i in range(min(len(doc), 60)))
    except Exception:
        return False


def _no_signatures(reader, data: bytes) -> NoSignatures:
    """Explica por qué no hay nada que verificar: firmas en imagen o un espacio de firma vacío."""
    details = []
    try:
        empty = sum(1 for _ in fields.enumerate_sig_fields(reader, filled_status=False))
    except Exception:
        empty = 0
    if empty:
        details.append("Tiene un espacio para firma digital, pero nadie lo ha firmado todavía."
                       if empty == 1 else f"Tiene {empty} espacios para firma digital, pero ninguno está firmado.")
    if _has_pictures(data):
        details.append("Las firmas o sellos que ves en sus páginas son imágenes: muestran cómo se ve la firma, "
                       "pero no se pueden verificar.")
    else:
        details.append("Si ves una firma en sus páginas, es solo un dibujo y no se puede verificar.")
    details.append("Solo se puede verificar una firma digital hecha con un certificado, "
                   "como las de DNIe, ReFirma o Firma Perú.")
    return NoSignatures("Este PDF no tiene firmas digitales.", details)


MAX_COMPARED_PAGES = 400


def _page_print(page):
    """Huella de lo que se ve en la página, sin anotaciones (los sellos de otras firmas no cuentan)."""
    pix = page.get_pixmap(dpi=40, annots=False)
    return pix.width, pix.height, pix.samples, page.get_text()


def changed_pages(data: bytes, signed_end: int):
    """Páginas (desde 1) que se ven distintas que en la versión firmada, o None si no se pudo comparar.

    La versión firmada está dentro del mismo archivo: son sus primeros signed_end bytes.
    """
    import pymupdf as fitz

    try:
        with fitz.open("pdf", data[:signed_end]) as before, fitz.open("pdf", data) as after:
            if len(before) + len(after) > MAX_COMPARED_PAGES:
                return None
            pages = [n + 1 for n in range(min(len(before), len(after)))
                     if _page_print(before[n]) != _page_print(after[n])]
            return {"changed": pages, "before": len(before), "after": len(after)}
    except Exception:
        return None


def verify_pdf(data: bytes, trust_roots=None) -> list[dict]:
    """Revisa cada firma: si el documento cambió, quién firmó, cuándo y si la entidad emisora es de confianza.

    No consulta servidores: la revocación y los sellos de tiempo externos no se comprueban en línea.
    """
    import logging
    from pyhanko.pdf_utils.reader import PdfFileReader
    from pyhanko.sign.validation import validate_pdf_signature
    from pyhanko_certvalidator import ValidationContext

    for logger in ("pyhanko", "pyhanko_certvalidator"):
        logging.getLogger(logger).setLevel(logging.CRITICAL)
    try:
        reader = PdfFileReader(BytesIO(data), strict=False)
        if reader.security_handler is not None:
            raise ValueError("Este PDF está protegido con contraseña. Quita la protección para revisar sus firmas.")
        embedded = list(reader.embedded_signatures)
    except ValueError:
        raise
    except Exception:
        raise ValueError("No se pudo leer este PDF.") from None
    if not embedded:
        raise _no_signatures(reader, data)
    roots = system_roots() if trust_roots is None else list(trust_roots)
    now = datetime.now(timezone.utc)
    results = []
    for sig in embedded:
        item = {"field": sig.field_name or "", "signer": "", "issuer": "", "signed": None, "reason": "",
                "location": "", "intact": False, "valid": False, "trusted": False, "covers": "unknown",
                "changes": "", "expires": None, "expired": False, "timestamp": False,
                "changed_pages": None, "pages_before": None, "pages_after": None}
        try:
            info = sig.sig_object
            item["reason"] = str(info.get("/Reason", "") or "")[:200]
            item["location"] = str(info.get("/Location", "") or "")[:120]
            status = validate_pdf_signature(sig, ValidationContext(trust_roots=roots, allow_fetching=False))
            cert = status.signing_cert
            item.update(signer=_name(cert.subject), issuer=_name(cert.issuer),
                        signed=_date(status.signer_reported_dt), intact=bool(status.intact),
                        valid=bool(status.intact and status.valid), trusted=bool(status.trusted),
                        expires=_date(cert.not_valid_after), expired=cert.not_valid_after < now,
                        timestamp=status.timestamp_validity is not None)
            coverage = status.coverage.name if status.coverage else ""
            if coverage == "ENTIRE_FILE":
                item["covers"] = "all"
            elif coverage == "ENTIRE_REVISION":
                level = status.modification_level.name if status.modification_level else "OTHER"
                ok = status.docmdp_ok is not False
                item["covers"] = "revision" if ok and level != "OTHER" else "changed"
                item["changes"] = {"LTA_UPDATES": "validation", "FORM_FILLING": "forms",
                                   "ANNOTATIONS": "annotations"}.get(level, "other") if level != "NONE" else ""
            else:
                item["covers"] = "partial"
            if item["covers"] in ("changed", "partial", "revision"):
                byte_range = sig.sig_object["/ByteRange"]
                start, length = int(byte_range[2]), int(byte_range[3])
                diff = changed_pages(data, start + length)
                if diff:
                    item.update(changed_pages=diff["changed"], pages_before=diff["before"],
                                pages_after=diff["after"])
        except Exception:
            item["covers"] = "unreadable"
        results.append(item)
    return results
