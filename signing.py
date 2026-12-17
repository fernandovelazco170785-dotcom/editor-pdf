"""Firma digital con un certificado .p12/.pfx del propio usuario.

El certificado y su contraseña llegan solo a este servidor local, se usan en memoria
para esta firma y no se guardan, no se registran y no se envían a ningún otro sitio.
La firma no consulta servidores de sellado de tiempo ni de revocación.
"""

from datetime import datetime, timezone
from io import BytesIO
import secrets

from cryptography.hazmat.primitives.serialization import pkcs12
from pyhanko.pdf_utils.incremental_writer import IncrementalPdfFileWriter
from pyhanko.sign import fields, signers
from pyhanko.stamp import TextStampStyle

MAX_CERTIFICATE = 1024 * 1024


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
    now = datetime.now(timezone.utc)
    if cert.not_valid_after_utc < now:
        raise ValueError(f"El certificado venció el {cert.not_valid_after_utc:%d/%m/%Y}.")
    if cert.not_valid_before_utc > now:
        raise ValueError(f"El certificado es válido desde el {cert.not_valid_before_utc:%d/%m/%Y}.")
    return cert


def signer_name(cert) -> str:
    names = cert.subject.get_attributes_for_oid(pkcs12.x509.NameOID.COMMON_NAME)
    return names[0].value if names else cert.subject.rfc4514_string()


def sign_pdf(data: bytes, pfx: bytes, password: str, *, reason: str = "", location: str = "",
             page: int | None = None, box: tuple[float, float, float, float] | None = None) -> bytes:
    """Devuelve el PDF firmado. page y box (en puntos, origen abajo a la izquierda) hacen visible la firma."""
    if not isinstance(password, str) or len(password) > 200:
        raise ValueError("Contraseña del certificado incorrecta.")
    if (not isinstance(reason, str) or not isinstance(location, str)
            or len(reason) > 120 or len(location) > 80):
        raise ValueError("El motivo y el lugar admiten hasta 120 y 80 caracteres.")
    cert = _certificate(pfx, password)
    try:
        signer = signers.SimpleSigner.load_pkcs12_data(pfx, other_certs=[],
                                                       passphrase=password.encode() or None)
    except Exception:
        raise ValueError("No se pudo usar la clave del certificado.") from None
    if signer is None:
        raise ValueError("No se pudo usar la clave del certificado.")
    writer = IncrementalPdfFileWriter(BytesIO(data), strict=False)
    if writer.security_handler is not None:
        raise ValueError("Quita la contraseña del PDF antes de firmarlo.")
    name = "Firma" + datetime.now().strftime("%Y%m%d%H%M%S") + "-" + secrets.token_hex(3)
    spec = None
    if box is not None:
        pages = int(writer.root["/Pages"]["/Count"])
        if type(page) is not int or not 0 <= page < pages:
            raise ValueError(f"Indica una página del 1 al {pages}.")
        if len(box) != 4 or not all(isinstance(v, (int, float)) for v in box) or box[2] - box[0] < 40 or box[3] - box[1] < 20:
            raise ValueError("El recuadro de la firma es demasiado pequeño.")
        spec = fields.SigFieldSpec(sig_field_name=name, on_page=page, box=tuple(float(v) for v in box))
    meta = signers.PdfSignatureMetadata(field_name=name, reason=reason.strip() or None,
                                        location=location.strip() or None, name=signer_name(cert))
    style = TextStampStyle(stamp_text="Firmado digitalmente por:\n%(signer)s\nFecha: %(ts)s",
                           timestamp_format="%d/%m/%Y %H:%M %Z", border_width=1)
    out = BytesIO()
    signers.PdfSigner(meta, signer=signer, stamp_style=style, new_field_spec=spec).sign_pdf(writer, output=out)
    return out.getvalue()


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
