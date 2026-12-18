"""Lectura y firma con el DNIe o un token por medio de su librería PKCS#11.

Sirve cuando el certificado no aparece en «Personal» de Windows, por ejemplo cuando el
DNIe se lee con la librería del fabricante (asepkcs.dll y similares) y no con un
controlador de Windows. Listar certificados no pide el PIN. El PIN solo se usa al firmar,
se entrega a la librería y no se guarda en ningún lado.

Para revisar qué ve Pliego en este equipo, sin PIN y sin firmar nada:

    python firma_pkcs11.py
"""

if __name__ == "__main__":
    import warnings

    warnings.simplefilter("ignore")  # Avisos de librerías que no ayudan en el diagnóstico.

from contextlib import contextmanager
import ctypes
import os
import sys

from cryptography import x509
from cryptography.hazmat.primitives.asymmetric import ec

from firma_windows import CardError, CardSigner, chain_for, describe, ordered

_WINDOWS = sys.platform == "win32"

# Librerías conocidas de DNIe y tokens. Se prueban en este orden si existen.
_KNOWN = ("asepkcs.dll", "bit4xpki.dll", "IDPrimePKCS11.dll", "eTPKCS11.dll", "opensc-pkcs11.dll")

CKR_OK = 0
CKR_CRYPTOKI_ALREADY_INITIALIZED = 0x191
CKF_SERIAL_SESSION = 0x4
CKF_OS_LOCKING_OK = 0x2
CKU_USER = 1
CKO_CERTIFICATE, CKO_PRIVATE_KEY = 1, 3
CKA_CLASS, CKA_LABEL, CKA_VALUE, CKA_ID = 0x0, 0x3, 0x11, 0x102
CKM_RSA_PKCS, CKM_ECDSA = 0x1, 0x1041

# DigestInfo de SHA-256: CKM_RSA_PKCS firma lo que recibe, así que va antepuesto al resumen.
_SHA256_PREFIX = bytes.fromhex("3031300d060960864801650304020105000420")

_MESSAGES = {
    0x0A0: "El PIN no es correcto. Ojo: el DNIe se bloquea después de varios intentos fallidos.",
    0x0A4: "El PIN del DNIe está bloqueado. Desbloquéalo en RENIEC antes de firmar.",
    0x0A1: "El PIN no tiene el formato que pide la tarjeta.",
    0x0A2: "El PIN no tiene el largo que pide la tarjeta.",
    0x0E0: "No hay una tarjeta en el lector.",
    0x0E1: "La tarjeta del lector no se reconoce.",
    0x0B3: "Se quitó la tarjeta mientras se firmaba.",
    0x0B4: "Se quitó la tarjeta mientras se firmaba.",
    0x032: "El lector dejó de responder. Revisa que esté conectado.",
    0x030: "El lector o la tarjeta tuvieron un error. Saca el DNIe, vuelve a ponerlo y prueba otra vez.",
    0x006: "La librería de la tarjeta no pudo firmar con este certificado.",
    0x101: "La tarjeta pide el PIN otra vez. Prueba de nuevo.",
}


class P11Error(CardError):
    """Error de la librería, con el código PKCS#11 y la función que falló."""

    def __init__(self, message: str, code: int, function: str):
        super().__init__(message)
        self.code, self.function = code, function


def _fail(code: int, step: str, function: str = ""):
    message = _MESSAGES.get(code)
    if message is None:
        message = f"La librería de la tarjeta no pudo {step} (código 0x{code:X})."
    raise P11Error(message, code, function)


# Si la búsqueda por clase da uno de estos errores, se revisan todos los objetos uno por uno.
_SEARCH_ERRORS = {0x5, 0x7, 0x12, 0x13, 0xD0, 0xD1}


def _printable(raw: bytes) -> bool:
    return bool(raw) and all(0x20 <= b < 0x7F for b in raw)


def packed_from_info(raw: bytes, ulong: int = ctypes.sizeof(ctypes.c_ulong)) -> bool | None:
    """Deduce el empaquetado de las estructuras a partir de lo que C_GetInfo escribió.

    CK_INFO es: versión (2 bytes), fabricante (32), flags (CK_ULONG), descripción (32), versión.
    Empaquetada a 1 byte, la descripción empieza en 34 + ulong; con alineación natural, los
    flags se alinean y la descripción empieza más adelante. La descripción es texto relleno con
    espacios, así que se mira dónde aparece texto. None si no se puede saber.
    """
    packed = 34 + ulong
    natural = -(-34 // ulong) * ulong + ulong
    if _printable(raw[packed:packed + 4]) and _printable(raw[packed + 28:packed + 32]):
        return True
    if _printable(raw[natural:natural + 4]) and _printable(raw[natural + 28:natural + 32]):
        return False
    return None


class _Pack(ctypes.Structure):
    # Cryptoki en Windows empaqueta las estructuras a 1 byte.
    if _WINDOWS:
        _pack_ = 1


class _Version(_Pack):
    _fields_ = [("major", ctypes.c_ubyte), ("minor", ctypes.c_ubyte)]


class _SlotInfo(_Pack):
    _fields_ = [("description", ctypes.c_char * 64), ("manufacturer", ctypes.c_char * 32),
                ("flags", ctypes.c_ulong), ("hardware", _Version), ("firmware", _Version)]


class _TokenInfo(_Pack):
    _fields_ = [("label", ctypes.c_char * 32), ("manufacturer", ctypes.c_char * 32),
                ("model", ctypes.c_char * 16), ("serial", ctypes.c_char * 16), ("flags", ctypes.c_ulong),
                ("max_sessions", ctypes.c_ulong), ("sessions", ctypes.c_ulong),
                ("max_rw_sessions", ctypes.c_ulong), ("rw_sessions", ctypes.c_ulong),
                ("max_pin", ctypes.c_ulong), ("min_pin", ctypes.c_ulong),
                ("public_memory", ctypes.c_ulong), ("free_public_memory", ctypes.c_ulong),
                ("private_memory", ctypes.c_ulong), ("free_private_memory", ctypes.c_ulong),
                ("hardware", _Version), ("firmware", _Version), ("time", ctypes.c_char * 16)]


def _pair(name: str, fields: list) -> dict:
    """La misma estructura con empaquetado de 1 byte (estándar en Windows) y con el natural."""
    return {True: type(name, (ctypes.Structure,), {"_pack_": 1, "_fields_": fields}),
            False: type(name, (ctypes.Structure,), {"_fields_": fields})}


_ATTRIBUTE = _pair("_Attribute", [("type", ctypes.c_ulong), ("value", ctypes.c_void_p), ("length", ctypes.c_ulong)])
_INIT_ARGS = _pair("_InitArgs", [("create", ctypes.c_void_p), ("destroy", ctypes.c_void_p),
                                 ("lock", ctypes.c_void_p), ("unlock", ctypes.c_void_p),
                                 ("flags", ctypes.c_ulong), ("reserved", ctypes.c_void_p)])
_MECHANISM = _pair("_Mechanism", [("mechanism", ctypes.c_ulong), ("parameter", ctypes.c_void_p),
                                  ("length", ctypes.c_ulong)])


def _text(raw: bytes) -> str:
    return raw.decode("utf-8", "replace").strip(" \x00")


def libraries() -> list[str]:
    """Rutas de librerías PKCS#11 que existen en este equipo; PLIEGO_PKCS11 va primero."""
    found = []
    custom = os.environ.get("PLIEGO_PKCS11", "")
    for path in filter(None, custom.split(os.pathsep)):
        if os.path.isfile(path):
            found.append(path)
    if _WINDOWS:
        system = os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32")
        found += [os.path.join(system, name) for name in _KNOWN if os.path.isfile(os.path.join(system, name))]
    return list(dict.fromkeys(found))


class Library:
    """Una librería PKCS#11 cargada e iniciada."""

    def __init__(self, path: str, locking: bool = False):
        self.path = path
        self.batch = 16
        try:
            self._lib = ctypes.CDLL(path)
        except OSError as error:
            raise CardError(f"No se pudo abrir la librería de la tarjeta ({os.path.basename(path)}).") from error
        rv = self._lib.C_Initialize(None)
        if rv not in (CKR_OK, CKR_CRYPTOKI_ALREADY_INITIALIZED):
            _fail(rv, "iniciarse")
        self._owner = rv == CKR_OK
        # Cryptoki en Windows usa estructuras empaquetadas a 1 byte, pero algunas librerías
        # (como la del lector Bit4id) no: se deduce antes de mandarle ninguna estructura.
        self.packed = self._detect_packing() if _WINDOWS else False
        if locking and self._owner:
            # Algunas librerías solo funcionan bien si se les dice que usen los bloqueos del sistema.
            self._lib.C_Finalize(None)
            args = _INIT_ARGS[self.packed](None, None, None, None, CKF_OS_LOCKING_OK, None)
            rv = self._lib.C_Initialize(ctypes.byref(args))
            if rv not in (CKR_OK, CKR_CRYPTOKI_ALREADY_INITIALIZED):
                self._owner = False
                _fail(rv, "iniciarse")

    def _detect_packing(self) -> bool:
        raw = ctypes.create_string_buffer(b"\0" * 128, 128)
        try:
            if self._lib.C_GetInfo(raw) == CKR_OK:
                found = packed_from_info(raw.raw)
                if found is not None:
                    return found
        except (AttributeError, OSError):
            pass
        return True
    def close(self):
        if self._owner:
            self._lib.C_Finalize(None)
            self._owner = False

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()

    def _call(self, name: str, step: str, *args):
        rv = getattr(self._lib, name)(*args)
        if rv != CKR_OK:
            _fail(rv, step, name)

    def slots(self) -> list[int]:
        count = ctypes.c_ulong()
        self._call("C_GetSlotList", "buscar el lector", ctypes.c_ubyte(1), None, ctypes.byref(count))
        ids = (ctypes.c_ulong * max(count.value, 1))()
        self._call("C_GetSlotList", "buscar el lector", ctypes.c_ubyte(1), ids, ctypes.byref(count))
        return list(ids[:count.value])

    def slot_info(self, slot: int) -> dict:
        info = _SlotInfo()
        self._call("C_GetSlotInfo", "leer el lector", ctypes.c_ulong(slot), ctypes.byref(info))
        return {"description": _text(info.description), "manufacturer": _text(info.manufacturer)}

    def token_info(self, slot: int) -> dict:
        info = _TokenInfo()
        self._call("C_GetTokenInfo", "leer la tarjeta", ctypes.c_ulong(slot), ctypes.byref(info))
        return {"label": _text(info.label), "manufacturer": _text(info.manufacturer),
                "model": _text(info.model), "serial": _text(info.serial)}

    @contextmanager
    def session(self, slot: int):
        handle = ctypes.c_ulong()
        self._call("C_OpenSession", "abrir la tarjeta", ctypes.c_ulong(slot), ctypes.c_ulong(CKF_SERIAL_SESSION),
                   None, None, ctypes.byref(handle))
        try:
            yield handle
        finally:
            self._lib.C_CloseSession(handle)

    def _find(self, session, kind: int | None, cka_id: bytes | None = None) -> list[int]:
        """Objetos de esa clase (y ese CKA_ID); con kind None, todos los objetos visibles."""
        attribute = _ATTRIBUTE[self.packed]
        template, keep = [], []
        if kind is not None:
            value = ctypes.c_ulong(kind)
            keep.append(value)
            template.append(attribute(CKA_CLASS, ctypes.cast(ctypes.byref(value), ctypes.c_void_p),
                                      ctypes.sizeof(value)))
        if cka_id is not None:
            buffer = ctypes.create_string_buffer(cka_id, len(cka_id))
            keep.append(buffer)
            template.append(attribute(CKA_ID, ctypes.cast(buffer, ctypes.c_void_p), len(cka_id)))
        array = (attribute * len(template))(*template) if template else None
        self._call("C_FindObjectsInit", "buscar en la tarjeta", session, array, ctypes.c_ulong(len(template)))
        found = []
        try:
            objects = (ctypes.c_ulong * self.batch)()
            count = ctypes.c_ulong()
            while True:
                try:
                    self._call("C_FindObjects", "buscar en la tarjeta", session, objects,
                               ctypes.c_ulong(self.batch), ctypes.byref(count))
                except P11Error:
                    # Algunas librerías fallan al pedir más cuando ya entregaron todo.
                    if found:
                        break
                    raise
                if not count.value:
                    break
                found += list(objects[:count.value])
        finally:
            self._lib.C_FindObjectsFinal(session)
        return found

    def _attribute(self, session, handle: int, kind: int) -> bytes:
        attribute = _ATTRIBUTE[self.packed](kind, None, 0)
        self._call("C_GetAttributeValue", "leer el certificado", session, ctypes.c_ulong(handle),
                   ctypes.byref(attribute), ctypes.c_ulong(1))
        buffer = ctypes.create_string_buffer(attribute.length)
        attribute.value = ctypes.cast(buffer, ctypes.c_void_p)
        self._call("C_GetAttributeValue", "leer el certificado", session, ctypes.c_ulong(handle),
                   ctypes.byref(attribute), ctypes.c_ulong(1))
        return buffer.raw[:attribute.length]

    def _handles(self, session, kind: int) -> list[int]:
        try:
            return self._handles_once(session, kind)
        except P11Error as error:
            if error.code not in _SEARCH_ERRORS or self.batch == 1:
                raise
        # Otra forma: pedir los objetos de a uno.
        self.batch = 1
        return self._handles_once(session, kind)

    def _handles_once(self, session, kind: int) -> list[int]:
        """Busca por clase; si la librería no acepta esa búsqueda, revisa todos los objetos uno por uno."""
        try:
            return self._find(session, kind)
        except P11Error as error:
            if error.code not in _SEARCH_ERRORS:
                raise
        wanted = []
        for handle in self._find(session, None):
            try:
                if int.from_bytes(self._attribute(session, handle, CKA_CLASS), sys.byteorder) == kind:
                    wanted.append(handle)
            except P11Error:
                continue
        return wanted

    def _login(self, session, pin: str):
        secret = pin.encode("utf-8")
        self._call("C_Login", "abrir la tarjeta con tu PIN", session, ctypes.c_ulong(CKU_USER),
                   ctypes.c_char_p(secret), ctypes.c_ulong(len(secret)))

    def certificates(self, slot: int, pin: str | None = None) -> list[tuple[bytes, bytes, str]]:
        """(certificado DER, CKA_ID, etiqueta) de cada certificado de la tarjeta. Con pin, entra
        primero con el PIN: algunas tarjetas solo dejan ver sus certificados así."""
        with self.session(slot) as session:
            if pin is not None:
                self._login(session, pin)
            try:
                result = []
                for handle in self._handles(session, CKO_CERTIFICATE):
                    der = self._attribute(session, handle, CKA_VALUE)
                    try:
                        label = _text(self._attribute(session, handle, CKA_LABEL))
                    except P11Error:
                        label = ""
                    result.append((der, self._attribute(session, handle, CKA_ID), label))
                return result
            finally:
                if pin is not None:
                    self._lib.C_Logout(session)


    def sign(self, slot: int, cka_id: bytes, pin: str, digest: bytes, ecdsa: bool) -> bytes:
        """Firma el resumen SHA-256 con la clave privada que tiene ese CKA_ID."""
        with self.session(slot) as session:
            self._login(session, pin)
            try:
                keys = self._find(session, CKO_PRIVATE_KEY, cka_id)
                if not keys:
                    raise CardError("La tarjeta no tiene la clave de este certificado.")
                mechanism = _MECHANISM[self.packed](CKM_ECDSA if ecdsa else CKM_RSA_PKCS, None, 0)
                self._call("C_SignInit", "firmar", session, ctypes.byref(mechanism), ctypes.c_ulong(keys[0]))
                data = digest if ecdsa else _SHA256_PREFIX + digest
                size = ctypes.c_ulong()
                self._call("C_Sign", "firmar", session, data, ctypes.c_ulong(len(data)), None, ctypes.byref(size))
                out = ctypes.create_string_buffer(size.value)
                self._call("C_Sign", "firmar", session, data, ctypes.c_ulong(len(data)), out, ctypes.byref(size))
                return out.raw[:size.value]
            finally:
                self._lib.C_Logout(session)


def _key(path: str, slot: int, cka_id: bytes) -> str:
    return f"p11:{os.path.basename(path)}:{slot}:{cka_id.hex()}"


@contextmanager
def _reading(path: str, slot: int):
    """(librería abierta, certificados de la ranura). Si la lectura falla, reintenta iniciando
    la librería con los bloqueos del sistema, que algunas necesitan."""
    try:
        library = Library(path)
        listed = library.certificates(slot)
    except P11Error as error:
        library.close() if "library" in locals() else None
        if error.code not in _SEARCH_ERRORS:
            raise
        library = Library(path, locking=True)
        try:
            listed = library.certificates(slot)
        except BaseException:
            library.close()
            raise
    except BaseException:
        if "library" in locals():
            library.close()
        raise
    try:
        yield library, listed
    finally:
        library.close()


def certificates() -> list[dict]:
    """Certificados para firmar que se ven por PKCS#11, con id «p11:librería:ranura:CKA_ID»."""
    found = []
    for path in libraries():
        try:
            with Library(path) as library:
                slots = library.slots()
        except (CardError, OSError):
            continue
        for slot in slots:
            try:
                with _reading(path, slot) as (_, listed):
                    for der, cka_id, _ in listed:
                        item = describe(der)
                        if item:
                            found.append(dict(item, id=_key(path, slot, cka_id), pin=True))
            except P11Error as error:
                if error.code in _SEARCH_ERRORS:
                    # La tarjeta no deja ver sus certificados sin el PIN: se leen al firmar.
                    found.append(_hidden(path, slot))
            except (CardError, OSError):
                continue
    return ordered(found)


def _hidden(path: str, slot: int) -> dict:
    """Entrada para una tarjeta que solo muestra sus certificados después del PIN."""
    return {"id": _key(path, slot, b""), "name": "Certificado de firma de tu DNIe", "issuer": "",
            "expires": "", "forDocuments": True, "dnie": True, "pin": True, "hidden": True}


def _signing_certificate(listed: list[tuple[bytes, bytes, str]]) -> tuple[bytes, bytes]:
    """El certificado «para firmar» de la tarjeta (en el DNIe, el de firma y no el de identidad)."""
    usable = [dict(item, der=der, cka_id=cka_id) for der, cka_id, _ in listed if (item := describe(der))]
    choice = next((c for c in ordered(usable) if c["forDocuments"]), None)
    if choice is None:
        raise CardError("La tarjeta no tiene un certificado vigente para firmar documentos.")
    return choice["der"], choice["cka_id"]


def _parse(key: str) -> tuple[str, int, bytes]:
    try:
        _, name, slot, cka_id = key.split(":")
        path = next(p for p in libraries() if os.path.basename(p) == name)
        return path, int(slot), bytes.fromhex(cka_id)
    except (ValueError, StopIteration):
        raise CardError("Ese certificado ya no está disponible. Busca tu DNIe otra vez.") from None


@contextmanager
def open_signer(key: str, pin: str):
    """(CardSigner, certificado) para firmar con la tarjeta; el PIN se usa solo al firmar."""
    if not pin:
        raise CardError("Escribe el PIN de tu DNIe para firmar.")
    path, slot, cka_id = _parse(key)
    if not cka_id:
        # Tarjeta que muestra sus certificados solo con el PIN: entra, elige el de firma y firma.
        with Library(path) as library:
            listed = library.certificates(slot, pin)
            der, cka_id = _signing_certificate(listed)
            cert = x509.load_der_x509_certificate(der)
            ecdsa = isinstance(cert.public_key(), ec.EllipticCurvePublicKey)
            chain = chain_for(der, [d for d, _, _ in listed if d != der])
            yield CardSigner(der, lambda digest: library.sign(slot, cka_id, pin, digest, ecdsa), chain), cert
        return
    with _reading(path, slot) as (library, listed):
        der = next((d for d, i, _ in listed if i == cka_id), None)
        if der is None:
            raise CardError("Ese certificado ya no está en la tarjeta. Busca tu DNIe otra vez.")
        cert = x509.load_der_x509_certificate(der)
        ecdsa = isinstance(cert.public_key(), ec.EllipticCurvePublicKey)
        chain = chain_for(der, [d for d, _, _ in listed if d != der])
        yield CardSigner(der, lambda digest: library.sign(slot, cka_id, pin, digest, ecdsa), chain), cert


def _explore(library: Library, slot: int):
    """Para el diagnóstico: cuenta los objetos visibles sin PIN y su clase."""
    try:
        with library.session(slot) as session:
            handles = library._find(session, None)
            classes = []
            for handle in handles:
                try:
                    classes.append(int.from_bytes(library._attribute(session, handle, CKA_CLASS), sys.byteorder))
                except P11Error as error:
                    classes.append(f"error 0x{error.code:X}")
            print(f"    Objetos visibles sin PIN: {len(handles)}, clases {classes}")
    except P11Error as error:
        print(f"    Al listar objetos, {error.function} devolvió 0x{error.code:X}.")


def _retry_with_locking(path: str, slot: int):
    """Para el diagnóstico: vuelve a probar iniciando la librería con bloqueos del sistema."""
    try:
        with Library(path, locking=True) as library:
            listed = library.certificates(slot)
            print(f"    Iniciando con bloqueos del sistema: {len(listed)} certificados.")
    except (CardError, OSError) as error:
        detail = f" ({error.function} devolvió 0x{error.code:X})" if isinstance(error, P11Error) else ""
        print(f"    Iniciando con bloqueos del sistema tampoco funcionó{detail}.")


def _try_with_pin(path: str, slot: int):
    """Para el diagnóstico con --pin: entra con el PIN, lista los certificados y sale. No firma."""
    import getpass
    print("    Ahora pruebo entrar con tu PIN. Escríbelo con cuidado: varios errores seguidos lo bloquean.")
    pin = getpass.getpass("    PIN del DNIe (no se muestra ni se guarda; Enter vacío para saltar): ")
    if not pin:
        print("    Prueba con PIN saltada.")
        return
    try:
        with Library(path) as library:
            listed = library.certificates(slot, pin)
    except (CardError, OSError) as error:
        detail = f" ({error.function} devolvió 0x{error.code:X})" if isinstance(error, P11Error) else ""
        print(f"    Con el PIN tampoco: {error}{detail}")
        return
    finally:
        pin = None
    print(f"    Con el PIN se ven {len(listed)} certificados.")
    _print_certificates(listed)


def _print_certificates(listed):
    if not listed:
        print("    No hay certificados visibles.")
    for der, _, label in listed:
        item = describe(der)
        if item:
            use = "para firmar" if item["forDocuments"] else "para identificarte"
            print(f"    Certificado: {item['name']} · {use} · emitido por {item['issuer']}"
                  f" · vence {item['expires']}")
        else:
            print(f"    Certificado sin uso para firmar: {label}")


def main() -> int:
    """Muestra qué lectores, tarjetas y certificados ve Pliego. No firma. Con --pin, si la tarjeta
    no muestra sus certificados sin el PIN, lo pide (sin guardarlo) para probar."""
    with_pin = "--pin" in sys.argv[1:]
    paths = libraries()
    if not paths:
        print("No encontré ninguna librería de DNIe o token en este equipo.")
        return 1
    for path in paths:
        print(f"Librería: {path}")
        try:
            library = Library(path)
        except CardError as error:
            print(f"  {error}")
            continue
        print(f"  Estructuras: {'empaquetadas a 1 byte' if library.packed else 'con alineación natural'}")
        try:
            with library:
                slots = library.slots()
                if not slots:
                    print("  No ve ninguna tarjeta en el lector.")
                for slot in slots:
                    print(f"  Lector: {library.slot_info(slot)['description']}")
                    try:
                        token = library.token_info(slot)
                        print(f"  Tarjeta: {token['label']} ({token['manufacturer']}, {token['model']})")
                        listed = library.certificates(slot)
                    except OSError as error:
                        print(f"    La librería falló al leer la tarjeta: {error}")
                        continue
                    except CardError as error:
                        print(f"    {error}")
                        if isinstance(error, P11Error):
                            print(f"    Detalle: {error.function} devolvió 0x{error.code:X}.")
                            _explore(library, slot)
                            _retry_with_locking(path, slot)
                            if with_pin and error.code in _SEARCH_ERRORS:
                                _try_with_pin(path, slot)
                        continue
                    _print_certificates(listed)
        except CardError as error:
            print(f"  {error}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
