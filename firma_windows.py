"""Firma con el DNIe, un token o una tarjeta, desde el almacén de certificados de Windows.

El certificado se toma de «Personal» (el mismo que muestra certmgr.msc). Pliego nunca ve
la clave privada ni el PIN: Windows y el controlador del lector piden el PIN en su propia
ventana al momento de firmar, y la firma se calcula dentro de la tarjeta.
"""

from contextlib import contextmanager
from datetime import datetime, timezone
import hashlib
import sys

from asn1crypto import algos as asn1_algos, x509 as asn1_x509
from cryptography import x509
from cryptography.hazmat.primitives.asymmetric import ec, rsa
from cryptography.hazmat.primitives.asymmetric.utils import encode_dss_signature
from cryptography.x509.oid import ExtensionOID, NameOID
from pyhanko.sign import signers
from pyhanko_certvalidator.registry import SimpleCertificateStore

AVAILABLE = sys.platform == "win32"


class CardError(ValueError):
    """Un problema con la tarjeta o el PIN: no tiene sentido seguir con otros PDF."""


def _name(cert, oid=NameOID.COMMON_NAME, issuer=False) -> str:
    name = cert.issuer if issuer else cert.subject
    values = name.get_attributes_for_oid(oid)
    return values[0].value if values else name.rfc4514_string()


def _usage(cert) -> tuple[bool, bool]:
    """(sirve para firmar documentos, sirve para firmar algo). Sin la extensión se admite todo."""
    try:
        usage = cert.extensions.get_extension_for_oid(ExtensionOID.KEY_USAGE).value
    except x509.ExtensionNotFound:
        return True, True
    return usage.content_commitment, usage.content_commitment or usage.digital_signature


def describe(der: bytes) -> dict | None:
    """Datos para la lista de certificados; None si no sirve para firmar."""
    try:
        cert = x509.load_der_x509_certificate(der)
    except ValueError:
        return None
    documents, signs = _usage(cert)
    try:
        if cert.extensions.get_extension_for_oid(ExtensionOID.BASIC_CONSTRAINTS).value.ca:
            return None  # Un certificado de autoridad (CA) no firma documentos de una persona.
    except x509.ExtensionNotFound:
        pass
    key = cert.public_key()
    if not signs or not isinstance(key, (rsa.RSAPublicKey, ec.EllipticCurvePublicKey)):
        return None
    now = datetime.now(timezone.utc)
    if not cert.not_valid_before_utc <= now <= cert.not_valid_after_utc:
        return None
    issuer = _name(cert, issuer=True)
    if _windows_device(issuer):
        return None
    return {
        "id": hashlib.sha1(der).hexdigest().upper(),
        "name": _name(cert),
        "issuer": issuer,
        "expires": cert.not_valid_after_utc.strftime("%d/%m/%Y"),
        "forDocuments": documents,
        "dnie": "RENIEC" in issuer.upper(),
    }


# Certificados que Windows crea solo para el equipo o la cuenta de trabajo; no son de una persona.
_DEVICE_ISSUERS = ("MS-ORGANIZATION-ACCESS", "MS-ORGANIZATION-P2P-ACCESS", "MICROSOFT INTUNE MDM DEVICE CA")


def _windows_device(issuer: str) -> bool:
    return issuer.strip().upper().startswith(_DEVICE_ISSUERS)


def ordered(found: list[dict]) -> list[dict]:
    """Primero el certificado de firma del DNIe (FIR), luego los demás de firma, luego el resto."""
    return sorted(found, key=lambda c: (not c["dnie"], not c["forDocuments"], c["name"].lower()))


class CardSigner(signers.Signer):
    """Firmante de pyHanko que entrega a otra función solo el resumen SHA-256 a firmar."""

    def __init__(self, der: bytes, sign_digest, chain: list[bytes] = ()):
        cert = asn1_x509.Certificate.load(der)
        key = x509.load_der_x509_certificate(der).public_key()
        if isinstance(key, rsa.RSAPublicKey):
            mechanism, self._size, self._curve = "sha256_rsa", key.key_size // 8, 0
        elif isinstance(key, ec.EllipticCurvePublicKey):
            self._curve = (key.curve.key_size + 7) // 8
            mechanism, self._size = "sha256_ecdsa", 2 * self._curve + 8
        else:
            raise CardError("Este certificado usa un tipo de clave que Pliego no admite.")
        registry = SimpleCertificateStore.from_certs([cert] + [asn1_x509.Certificate.load(c) for c in chain])
        super().__init__(signing_cert=cert, cert_registry=registry,
                         signature_mechanism=asn1_algos.SignedDigestAlgorithm({"algorithm": mechanism}))
        self._sign_digest = sign_digest

    async def async_sign_raw(self, data: bytes, digest_algorithm: str, dry_run=False) -> bytes:
        if digest_algorithm != "sha256":
            raise ValueError("La firma con tarjeta usa SHA-256.")
        if dry_run:
            # Solo reserva espacio: aquí no se toca la tarjeta ni se pide el PIN.
            return bytes(self._size)
        raw = self._sign_digest(hashlib.sha256(data).digest())
        if self._curve:
            # Windows entrega r y s pegados; la firma CMS los quiere en DER.
            n = self._curve
            return encode_dss_signature(int.from_bytes(raw[:n], "big"), int.from_bytes(raw[n:], "big"))
        return raw


def chain_for(der: bytes, candidates: list[bytes]) -> list[bytes]:
    """Certificados intermedios y raíz que emitieron este, tomados de la lista dada."""
    pool = []
    for item in candidates:
        try:
            pool.append((item, x509.load_der_x509_certificate(item)))
        except ValueError:
            continue
    current, chain = x509.load_der_x509_certificate(der), []
    for _ in range(6):
        if current.issuer == current.subject:
            break
        parent = next((item for item, cert in pool if cert.subject == current.issuer and item not in chain
                       and _issued(current, cert)), None)
        if parent is None:
            break
        chain.append(parent)
        current = x509.load_der_x509_certificate(parent)
    return chain


def _issued(child, parent) -> bool:
    try:
        child.verify_directly_issued_by(parent)
        return True
    except Exception:  # noqa: BLE001 - firma de otro algoritmo o de otra clave
        return False


# ---- Windows -------------------------------------------------------------------------------

_MESSAGES = {
    0x8010006E: "Cancelaste el ingreso del PIN. No se firmó.",
    0x800704C7: "Cancelaste el ingreso del PIN. No se firmó.",
    0x8010006B: "El PIN no es correcto. No se firmó.",
    0x8010006C: "El PIN de tu DNIe está bloqueado. Desbloquéalo en RENIEC antes de firmar.",
    0x80100069: "Coloca tu DNIe en el lector y vuelve a firmar.",
    0x8010000C: "Coloca tu DNIe en el lector y vuelve a firmar.",
    0x8010002E: "Conecta el lector de tu DNIe y vuelve a firmar.",
    0x80100017: "Conecta el lector de tu DNIe y vuelve a firmar.",
    0x8010001D: "El servicio de tarjetas inteligentes de Windows no está activo.",
    0x80090016: "Windows no encuentra la clave de este certificado. Coloca tu DNIe en el lector.",
    0x8009200B: "Windows no encuentra la clave de este certificado. Coloca tu DNIe en el lector.",
}


def _fail(code: int):
    code &= 0xFFFFFFFF
    raise CardError(_MESSAGES.get(code, f"Windows no pudo firmar con este certificado (código 0x{code:08X})."))


if AVAILABLE:
    import ctypes
    from ctypes import wintypes as W

    class _CERT_CONTEXT(ctypes.Structure):
        _fields_ = [("dwCertEncodingType", W.DWORD), ("pbCertEncoded", ctypes.POINTER(ctypes.c_ubyte)),
                    ("cbCertEncoded", W.DWORD), ("pCertInfo", ctypes.c_void_p), ("hCertStore", ctypes.c_void_p)]

    class _PKCS1_PADDING(ctypes.Structure):
        _fields_ = [("pszAlgId", W.LPCWSTR)]

    _PCERT = ctypes.POINTER(_CERT_CONTEXT)
    _HANDLE = ctypes.c_size_t  # ULONG_PTR: HCRYPTPROV, NCRYPT_KEY_HANDLE, HCRYPTHASH
    _crypt32 = ctypes.WinDLL("crypt32", use_last_error=True)
    _ncrypt = ctypes.WinDLL("ncrypt")
    _advapi32 = ctypes.WinDLL("advapi32", use_last_error=True)

    for _name_, _args, _res in (
        ("CertOpenSystemStoreW", [ctypes.c_void_p, W.LPCWSTR], ctypes.c_void_p),
        ("CertEnumCertificatesInStore", [ctypes.c_void_p, _PCERT], _PCERT),
        ("CertGetCertificateContextProperty", [_PCERT, W.DWORD, ctypes.c_void_p, ctypes.POINTER(W.DWORD)], W.BOOL),
        ("CertDuplicateCertificateContext", [_PCERT], _PCERT),
        ("CertFreeCertificateContext", [_PCERT], W.BOOL),
        ("CertCloseStore", [ctypes.c_void_p, W.DWORD], W.BOOL),
        ("CryptAcquireCertificatePrivateKey", [_PCERT, W.DWORD, ctypes.c_void_p, ctypes.POINTER(_HANDLE),
                                               ctypes.POINTER(W.DWORD), ctypes.POINTER(W.BOOL)], W.BOOL),
    ):
        getattr(_crypt32, _name_).argtypes, getattr(_crypt32, _name_).restype = _args, _res
    _ncrypt.NCryptSignHash.argtypes = [_HANDLE, ctypes.c_void_p, ctypes.c_char_p, W.DWORD,
                                       ctypes.c_char_p, W.DWORD, ctypes.POINTER(W.DWORD), W.DWORD]
    _ncrypt.NCryptSignHash.restype = ctypes.c_long
    _ncrypt.NCryptFreeObject.argtypes, _ncrypt.NCryptFreeObject.restype = [_HANDLE], ctypes.c_long
    for _name_, _args in (
        ("CryptCreateHash", [_HANDLE, ctypes.c_uint, _HANDLE, W.DWORD, ctypes.POINTER(_HANDLE)]),
        ("CryptSetHashParam", [_HANDLE, W.DWORD, ctypes.c_char_p, W.DWORD]),
        ("CryptSignHashW", [_HANDLE, W.DWORD, W.LPCWSTR, W.DWORD, ctypes.c_char_p, ctypes.POINTER(W.DWORD)]),
        ("CryptDestroyHash", [_HANDLE]),
        ("CryptReleaseContext", [_HANDLE, W.DWORD]),
    ):
        getattr(_advapi32, _name_).argtypes, getattr(_advapi32, _name_).restype = _args, W.BOOL

    _KEY_PROV_INFO = 2
    _NCRYPT_KEY_SPEC = 0xFFFFFFFF
    _ACQUIRE_FLAGS = 0x4 | 0x20000  # COMPARE_KEY | PREFER_NCRYPT_KEY
    _BCRYPT_PAD_PKCS1 = 0x2
    _CALG_SHA_256, _HP_HASHVAL = 0x800C, 0x2

    def _store(name: str):
        """Lista de (DER, tiene clave privada) del almacén del usuario."""
        store = _crypt32.CertOpenSystemStoreW(None, name)
        if not store:
            return []
        found, ctx = [], None
        try:
            while True:
                ctx = _crypt32.CertEnumCertificatesInStore(store, ctx)
                if not ctx:
                    break
                der = ctypes.string_at(ctx.contents.pbCertEncoded, ctx.contents.cbCertEncoded)
                size = W.DWORD(0)
                found.append((der, bool(_crypt32.CertGetCertificateContextProperty(
                    ctx, _KEY_PROV_INFO, None, ctypes.byref(size)))))
        finally:
            _crypt32.CertCloseStore(store, 0)
        return found

    def _context(thumbprint: str):
        store = _crypt32.CertOpenSystemStoreW(None, "MY")
        if not store:
            return None
        ctx = None
        try:
            while True:
                ctx = _crypt32.CertEnumCertificatesInStore(store, ctx)
                if not ctx:
                    return None
                der = ctypes.string_at(ctx.contents.pbCertEncoded, ctx.contents.cbCertEncoded)
                if hashlib.sha1(der).hexdigest().upper() == thumbprint:
                    return _crypt32.CertDuplicateCertificateContext(ctx), der
        finally:
            if ctx:
                _crypt32.CertFreeCertificateContext(ctx)
            _crypt32.CertCloseStore(store, 0)

    def _ncrypt_sign(key, digest: bytes, rsa_key: bool) -> bytes:
        padding = _PKCS1_PADDING("SHA256") if rsa_key else None
        pointer = ctypes.byref(padding) if padding else None
        flags = _BCRYPT_PAD_PKCS1 if rsa_key else 0
        size = W.DWORD(0)
        status = _ncrypt.NCryptSignHash(key, pointer, digest, len(digest), None, 0, ctypes.byref(size), flags)
        if status:
            _fail(status)
        out = ctypes.create_string_buffer(size.value)
        status = _ncrypt.NCryptSignHash(key, pointer, digest, len(digest), out, size, ctypes.byref(size), flags)
        if status:
            _fail(status)
        return out.raw[:size.value]

    def _capi_sign(provider, spec: int, digest: bytes) -> bytes:
        handle = _HANDLE(0)
        if not _advapi32.CryptCreateHash(provider, _CALG_SHA_256, 0, 0, ctypes.byref(handle)):
            _fail(ctypes.get_last_error())
        try:
            if not _advapi32.CryptSetHashParam(handle, _HP_HASHVAL, digest, 0):
                _fail(ctypes.get_last_error())
            size = W.DWORD(0)
            if not _advapi32.CryptSignHashW(handle, spec, None, 0, None, ctypes.byref(size)):
                _fail(ctypes.get_last_error())
            out = ctypes.create_string_buffer(size.value)
            if not _advapi32.CryptSignHashW(handle, spec, None, 0, out, ctypes.byref(size)):
                _fail(ctypes.get_last_error())
            # CryptoAPI entrega la firma al revés (little-endian).
            return out.raw[:size.value][::-1]
        finally:
            _advapi32.CryptDestroyHash(handle)


def certificates() -> list[dict]:
    """Certificados de «Personal» con clave privada que sirven para firmar hoy."""
    if not AVAILABLE:
        raise ValueError("La firma con DNIe o token funciona solo cuando Pliego corre en Windows.")
    found = [describe(der) for der, has_key in _store("MY") if has_key]
    return ordered([c for c in found if c])


@contextmanager
def open_signer(thumbprint: str):
    """Entrega (firmante de pyHanko, certificado) y libera la clave al terminar.

    La clave se abre una vez: al firmar varios PDF, Windows suele pedir el PIN una sola vez.
    """
    if not AVAILABLE:
        raise ValueError("La firma con DNIe o token funciona solo cuando Pliego corre en Windows.")
    if not isinstance(thumbprint, str) or len(thumbprint) != 40 or not all(c in "0123456789ABCDEF" for c in thumbprint):
        raise ValueError("Elige el certificado de tu DNIe.")
    found = _context(thumbprint)
    if found is None:
        raise CardError("No encuentro ese certificado. Coloca tu DNIe en el lector y búscalo otra vez.")
    ctx, der = found
    try:
        handle, spec, free = _HANDLE(0), W.DWORD(0), W.BOOL(False)
        if not _crypt32.CryptAcquireCertificatePrivateKey(ctx, _ACQUIRE_FLAGS, None, ctypes.byref(handle),
                                                          ctypes.byref(spec), ctypes.byref(free)):
            _fail(ctypes.get_last_error())
        try:
            cert = x509.load_der_x509_certificate(der)
            rsa_key = isinstance(cert.public_key(), rsa.RSAPublicKey)
            if spec.value == _NCRYPT_KEY_SPEC:
                sign = lambda digest: _ncrypt_sign(handle.value, digest, rsa_key)  # noqa: E731
            elif rsa_key:
                sign = lambda digest: _capi_sign(handle.value, spec.value, digest)  # noqa: E731
            else:
                raise CardError("Este certificado usa un tipo de clave que Pliego no admite.")
            others = [item for item, _ in _store("CA") + _store("Root")]
            yield CardSigner(der, sign, chain_for(der, others)), cert
        finally:
            if free.value:
                if spec.value == _NCRYPT_KEY_SPEC:
                    _ncrypt.NCryptFreeObject(handle.value)
                else:
                    _advapi32.CryptReleaseContext(handle.value, 0)
    finally:
        _crypt32.CertFreeCertificateContext(ctx)
