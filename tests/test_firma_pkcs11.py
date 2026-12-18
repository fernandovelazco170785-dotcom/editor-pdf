"""Firma con la librería PKCS#11 del DNIe, probada con SoftHSM como tarjeta de software.

Se salta si SoftHSM (softhsm2-util) y pkcs11-tool (OpenSC) no están instalados.
"""

import io
import json
import os
import shutil
import subprocess
import tempfile
import unittest
import unittest.mock
import zipfile

from cryptography.hazmat.primitives import serialization

from app import app
import firma_pkcs11
import firma_windows
import signing
from tests.test_firma_tarjeta import card, check, der
from tests.test_signing import document

_MODULES = ("/usr/lib/softhsm/libsofthsm2.so", "/usr/lib/x86_64-linux-gnu/softhsm/libsofthsm2.so",
            "/usr/local/lib/softhsm/libsofthsm2.so")
MODULE = next((m for m in _MODULES if os.path.isfile(m)), None)
PIN = "123456"


@unittest.skipUnless(MODULE and shutil.which("softhsm2-util") and shutil.which("pkcs11-tool"),
                     "Hace falta SoftHSM y OpenSC")
class Pkcs11Test(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.folder = tempfile.mkdtemp()
        conf = os.path.join(cls.folder, "softhsm2.conf")
        os.mkdir(os.path.join(cls.folder, "tokens"))
        with open(conf, "w") as f:
            f.write(f"directories.tokendir = {cls.folder}/tokens\nobjectstore.backend = file\nlog.level = ERROR\n")
        cls.env = {k: os.environ.get(k) for k in ("SOFTHSM2_CONF", "PLIEGO_PKCS11")}
        os.environ["SOFTHSM2_CONF"] = conf
        os.environ["PLIEGO_PKCS11"] = MODULE
        subprocess.run(["softhsm2-util", "--init-token", "--free", "--label", "DNIe PRUEBA",
                        "--pin", PIN, "--so-pin", "12345678"], check=True, capture_output=True)
        cls.rsa_key, cls.fir, cls.ca = card()
        cls.aut_key, cls.aut, _ = card(name="VELAZCO CARRILLO FERNANDO AUT 00000000", usage="autenticación")
        cls.ec_key, cls.ec, cls.ec_ca = card(name="Prueba EC FIR", kind="ec")
        for key_id, key, cert in (("01", cls.rsa_key, cls.fir), ("02", cls.aut_key, cls.aut), ("03", cls.ec_key, cls.ec)):
            cls._write(key_id, "privkey", key.private_bytes(serialization.Encoding.DER, serialization.PrivateFormat.PKCS8,
                                                            serialization.NoEncryption()))
            cls._write(key_id, "cert", der(cert))
        cls._write("09", "cert", der(cls.ca))

    @classmethod
    def _write(cls, key_id, kind, data):
        path = os.path.join(cls.folder, f"{kind}-{key_id}.der")
        with open(path, "wb") as f:
            f.write(data)
        subprocess.run(["pkcs11-tool", "--module", MODULE, "--login", "--pin", PIN, "--write-object", path,
                        "--type", kind, "--id", key_id, "--label", f"{kind}{key_id}"], check=True, capture_output=True)

    @classmethod
    def tearDownClass(cls):
        for name, value in cls.env.items():
            if value is None:
                os.environ.pop(name, None)
            else:
                os.environ[name] = value
        shutil.rmtree(cls.folder, ignore_errors=True)

    def found(self):
        return {c["name"]: c for c in firma_pkcs11.certificates()}

    def test_lists_card_certificates_without_pin(self):
        listed = firma_pkcs11.certificates()
        # El de autenticación va al final; el certificado de la CA no se ofrece.
        self.assertEqual([c["name"] for c in listed], ["Prueba EC FIR", "VELAZCO CARRILLO FERNANDO FIR 00000000",
                                                      "VELAZCO CARRILLO FERNANDO AUT 00000000"])
        fir = listed[1]
        self.assertTrue(fir["dnie"] and fir["forDocuments"] and fir["pin"])
        self.assertTrue(fir["id"].startswith("p11:libsofthsm2.so:") and fir["id"].endswith(":01"))

    def test_rsa_and_ecdsa_sign_valid_pdfs_with_the_pin(self):
        for name, root in (("VELAZCO CARRILLO FERNANDO FIR 00000000", self.ca), ("Prueba EC FIR", self.ec_ca)):
            with self.subTest(name=name):
                signed = signing.sign_pdf_card(document(), self.found()[name]["id"], pin=PIN, reason="Conformidad",
                                               page=0, box=(300, 60, 520, 130))
                status = check(signed, root)
                self.assertTrue(status.intact and status.valid and status.trusted)

    def test_wrong_or_missing_pin_is_a_clear_error(self):
        key = self.found()["VELAZCO CARRILLO FERNANDO FIR 00000000"]["id"]
        with self.assertRaisesRegex(firma_windows.CardError, "PIN no es correcto"):
            signing.sign_pdf_card(document(), key, pin="000000")
        with self.assertRaisesRegex(firma_windows.CardError, "Escribe el PIN"):
            signing.sign_pdf_card(document(), key, pin="")
        with self.assertRaisesRegex(firma_windows.CardError, "ya no está disponible"):
            signing.sign_pdf_card(document(), "p11:otra.dll:0:01", pin=PIN)

    def test_falls_back_when_the_library_rejects_the_search(self):
        with firma_pkcs11.Library(MODULE) as library:
            slot = library.slots()[0]
            find = library._find

            def picky(session, kind, cka_id=None):
                if kind is not None and cka_id is None:
                    raise firma_pkcs11.P11Error("falla", 0x5, "C_FindObjectsInit")
                return find(session, kind, cka_id)
            library._find = picky
            listed = library.certificates(slot)
        self.assertEqual(len(listed), 4)  # Los tres de la tarjeta y el de la CA.

    def test_card_that_hides_certificates_until_the_pin_signs_with_its_signing_certificate(self):
        original = firma_pkcs11.Library.certificates

        def hides(library, slot, pin=None):
            listed = original(library, slot, pin)
            if pin is None and listed:
                raise firma_pkcs11.P11Error("falla", 0x5, "C_FindObjects")
            return listed
        with unittest.mock.patch.object(firma_pkcs11.Library, "certificates", hides):
            listed = firma_pkcs11.certificates()
            self.assertEqual(len(listed), 1)
            self.assertTrue(listed[0]["hidden"] and listed[0]["pin"] and listed[0]["forDocuments"])
            key = listed[0]["id"]
            signed = signing.sign_pdf_card(document(), key, pin=PIN, page=0, box=(300, 60, 520, 130))
            self.assertTrue(check(signed, self.ec_ca).valid)  # El primero «para firmar», no el AUT.
            with self.assertRaisesRegex(firma_windows.CardError, "PIN no es correcto"):
                signing.sign_pdf_card(document(), key, pin="000000")

    def test_real_library_reports_natural_layout_on_linux(self):
        import ctypes
        with firma_pkcs11.Library(MODULE) as library:
            raw = ctypes.create_string_buffer(128)
            self.assertEqual(library._lib.C_GetInfo(raw), 0)
            self.assertIs(firma_pkcs11.packed_from_info(raw.raw), False)

    def test_api_lists_and_signs_with_the_pin(self):
        client, headers = app.test_client(), {"X-Pliego": "1"}
        original = firma_windows.AVAILABLE
        firma_windows.AVAILABLE = False
        self.addCleanup(setattr, firma_windows, "AVAILABLE", original)
        listed = client.post("/api/card-certificates", headers=headers).get_json()
        self.assertEqual(listed["notice"], "")
        key = listed["certificates"][0]["id"]
        files = [("Acta.pdf", document(1)), ("Acta.pdf", document(2))]
        form = lambda pin: dict(options=json.dumps(dict(source="card", certificate=key, visible=True)),  # noqa: E731
                                password=pin, file=[(io.BytesIO(data), name) for name, data in files])
        res = client.post("/api/sign-batch", headers=headers, data=form(PIN))
        self.assertEqual(res.status_code, 200, res.get_json(silent=True))
        self.assertEqual(res.headers["X-Signed"], "2")
        with zipfile.ZipFile(io.BytesIO(res.data)) as archive:
            self.assertTrue(check(archive.read("Acta - firmado.pdf"), self.ca).valid)
        res = client.post("/api/sign-batch", headers=headers, data=form("999999"))
        self.assertEqual(res.status_code, 422)
        self.assertIn("PIN no es correcto", res.get_json()["error"])


class PackingTest(unittest.TestCase):
    """CK_INFO con descripción de texto: empaquetado a 1 byte o alineación natural."""

    @staticmethod
    def info(ulong, packed):
        start = 34 if packed else -(-34 // ulong) * ulong
        raw = bytearray(128)
        raw[0:2] = b"\x02\x28"
        raw[2:34] = b"Fabricante".ljust(32)
        raw[start:start + ulong] = bytes(ulong)  # flags en cero
        raw[start + ulong:start + ulong + 32] = b"Libreria PKCS11".ljust(32)
        return bytes(raw)

    def test_detects_windows_layouts(self):
        self.assertTrue(firma_pkcs11.packed_from_info(self.info(4, True), 4))
        self.assertFalse(firma_pkcs11.packed_from_info(self.info(4, False), 4))
        self.assertTrue(firma_pkcs11.packed_from_info(self.info(8, True), 8))
        self.assertFalse(firma_pkcs11.packed_from_info(self.info(8, False), 8))
        self.assertIsNone(firma_pkcs11.packed_from_info(bytes(128), 4))


class LibrariesTest(unittest.TestCase):
    def test_only_existing_libraries_are_listed(self):
        original = os.environ.get("PLIEGO_PKCS11")
        os.environ["PLIEGO_PKCS11"] = os.pathsep.join([__file__, "/no/existe.dll"])
        try:
            self.assertEqual(firma_pkcs11.libraries(), [__file__])
        finally:
            if original is None:
                os.environ.pop("PLIEGO_PKCS11")
            else:
                os.environ["PLIEGO_PKCS11"] = original
