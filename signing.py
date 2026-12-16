"""Firma digital con un certificado .p12/.pfx del propio usuario.

El certificado y su contraseña llegan solo a este servidor local, se usan en memoria
para esta firma y no se guardan, no se registran y no se envían a ningún otro sitio.
La firma no consulta servidores de sellado de tiempo ni de revocación.
"""

from datetime import datetime, timezone
from io import BytesIO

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
    name = "Firma" + datetime.now().strftime("%Y%m%d%H%M%S")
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
