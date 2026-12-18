"""Firma con DNIe o token: el firmante solo recibe el resumen SHA-256, como haría la tarjeta.

En Linux la «tarjeta» es una clave de software. En Windows, con PLIEGO_PRUEBA_TARJETA=1 y un
certificado de prueba en «Personal», también se firma de verdad con el almacén de Windows.
"""

from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
import io
import json
import os
import sys
import unittest
import zipfile

from asn1crypto import x509 as asn1_x509
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec, padding, rsa
from cryptography.hazmat.primitives.asymmetric.utils import Prehashed, decode_dss_signature
from cryptography.x509.oid import NameOID
from pyhanko.pdf_utils.reader import PdfFileReader
from pyhanko.sign.validation import validate_pdf_signature
from pyhanko_certvalidator import ValidationContext

from app import app
import firma_windows
import signing
from tests.test_signing import document


def _name(text):
    return x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, text)])


def card(name="VELAZCO CARRILLO FERNANDO FIR 00000000", issuer=None, kind="rsa", usage="firma", days=30):
    """Certificado de prueba emitido por una CA de prueba. Devuelve (clave, certificado, CA)."""
    ca_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    now = datetime.now(timezone.utc)
    ca_name = _name(issuer or "ECEP-RENIEC CA Class 1 PRUEBA")
    ca = (x509.CertificateBuilder().subject_name(ca_name).issuer_name(ca_name).public_key(ca_key.public_key())
          .serial_number(x509.random_serial_number()).not_valid_before(now - timedelta(days=1))
          .not_valid_after(now + timedelta(days=365))
          .add_extension(x509.BasicConstraints(ca=True, path_length=None), critical=True)
          .sign(ca_key, hashes.SHA256()))
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048) if kind == "rsa" \
        else ec.generate_private_key(ec.SECP256R1())
    flags = dict(digital_signature=usage != "ninguno", content_commitment=usage == "firma", key_encipherment=False,
                 data_encipherment=False, key_agreement=False, key_cert_sign=False, crl_sign=False,
                 encipher_only=False, decipher_only=False)
    cert = (x509.CertificateBuilder().subject_name(_name(name)).issuer_name(ca_name).public_key(key.public_key())
            .serial_number(x509.random_serial_number()).not_valid_before(now - timedelta(days=1))
            .not_valid_after(now + timedelta(days=days))
            .add_extension(x509.KeyUsage(**flags), critical=True)
            .sign(ca_key, hashes.SHA256()))
    return key, cert, ca


def der(cert):
    return cert.public_bytes(serialization.Encoding.DER)


def digest_signer(key, calls=None):
    """Imita a Windows: recibe el resumen y devuelve la firma (r||s en ECDSA)."""
    def sign(digest):
        if calls is not None:
            calls.append(digest)
        assert len(digest) == 32
        if isinstance(key, rsa.RSAPrivateKey):
            return key.sign(digest, padding.PKCS1v15(), Prehashed(hashes.SHA256()))
        r, s = decode_dss_signature(key.sign(digest, ec.ECDSA(Prehashed(hashes.SHA256()))))
        return r.to_bytes(32, "big") + s.to_bytes(32, "big")
    return sign


def check(data, root):
    [embedded] = PdfFileReader(io.BytesIO(data)).embedded_signatures
    trust = asn1_x509.Certificate.load(der(root))
    return validate_pdf_signature(embedded, ValidationContext(trust_roots=[trust], allow_fetching=False))


class CardSignerTest(unittest.TestCase):
    def test_rsa_and_ecdsa_cards_sign_valid_pdfs(self):
        for kind in ("rsa", "ec"):
            with self.subTest(kind=kind):
                key, cert, ca = card(kind=kind)
                calls = []
                signer = firma_windows.CardSigner(der(cert), digest_signer(key, calls), [der(ca)])
                signed = signing._sign_with(document(), signer, cert, reason="Conformidad", page=0,
                                            box=(300, 60, 520, 130), digest="sha256")
                status = check(signed, ca)
                self.assertTrue(status.intact and status.valid and status.trusted)
                self.assertEqual(status.coverage.name, "ENTIRE_FILE")
                # La tarjeta firma una sola vez: el cálculo de espacio no la toca.
                self.assertEqual(len(calls), 1)

    def test_chain_comes_from_the_store(self):
        _, cert, ca = card()
        _, other, other_ca = card(issuer="Otra CA")
        self.assertEqual(firma_windows.chain_for(der(cert), [der(other_ca), der(other), der(ca)]), [der(ca)])
        self.assertEqual(firma_windows.chain_for(der(cert), [der(other_ca)]), [])

    def test_list_shows_signing_certificates_first(self):
        _, fir, _ = card()
        _, aut, _ = card(name="VELAZCO CARRILLO FERNANDO AUT 00000000", usage="autenticación")
        _, other, _ = card(name="Otro firmante", issuer="Empresa CA")
        _, none, _ = card(name="Cifrado", usage="ninguno")
        _, old, _ = card(name="Vencido", days=-1)
        found = [firma_windows.describe(der(c)) for c in (other, aut, none, fir, old)]
        self.assertIsNone(found[2])
        self.assertIsNone(found[4])
        listed = firma_windows.ordered([c for c in found if c])
        self.assertEqual([c["name"] for c in listed], ["VELAZCO CARRILLO FERNANDO FIR 00000000",
                                                      "VELAZCO CARRILLO FERNANDO AUT 00000000", "Otro firmante"])
        self.assertTrue(listed[0]["dnie"] and listed[0]["forDocuments"])
        self.assertFalse(listed[1]["forDocuments"])
        self.assertEqual(len(listed[0]["id"]), 40)

    def test_list_hides_windows_work_account_certificates(self):
        _, device, _ = card(name="5fe5b3a4-5d64-4d49-baac-b07f424e85e2", issuer="MS-Organization-Access")
        _, p2p, _ = card(name="Equipo", issuer="MS-Organization-P2P-Access [2026]")
        self.assertIsNone(firma_windows.describe(der(device)))
        self.assertIsNone(firma_windows.describe(der(p2p)))


class CardApiTest(unittest.TestCase):
    def setUp(self):
        self.client = app.test_client()
        self.headers = {"X-Pliego": "1"}
        self.key, self.cert, self.ca = card()
        self.thumb = firma_windows.describe(der(self.cert))["id"]
        self.calls = []
        originals = (firma_windows.AVAILABLE, firma_windows.certificates, firma_windows.open_signer)

        @contextmanager
        def fake_open(thumbprint):
            if thumbprint != self.thumb:
                raise firma_windows.CardError("No encuentro ese certificado.")
            yield firma_windows.CardSigner(der(self.cert), self.sign_digest, [der(self.ca)]), self.cert

        firma_windows.AVAILABLE = True
        firma_windows.certificates = lambda: [firma_windows.describe(der(self.cert))]
        firma_windows.open_signer = fake_open
        self.sign_digest = digest_signer(self.key, self.calls)

        def restore():
            firma_windows.AVAILABLE, firma_windows.certificates, firma_windows.open_signer = originals
        self.addCleanup(restore)

    def post(self, route, status=200, **kwargs):
        response = self.client.post("/api/" + route, headers=self.headers, **kwargs)
        self.assertEqual(response.status_code, status, response.get_json(silent=True))
        return response

    def test_lists_certificates(self):
        found = self.post("card-certificates").get_json()
        self.assertEqual([c["id"] for c in found["certificates"]], [self.thumb])
        # Con el FIR del DNIe a la vista, el AUT (para identificarte) no se ofrece para firmar.
        _, aut, _ = card(name="VELAZCO CARRILLO FERNANDO AUT 00000000", usage="autenticación")
        firma_windows.certificates = lambda: [firma_windows.describe(der(self.cert)), firma_windows.describe(der(aut))]
        found = self.post("card-certificates").get_json()
        self.assertEqual([c["id"] for c in found["certificates"]], [self.thumb])
        firma_windows.certificates = lambda: [firma_windows.describe(der(aut))]
        self.assertEqual(len(self.post("card-certificates").get_json()["certificates"]), 1)
        firma_windows.certificates = lambda: []
        self.assertIn("Coloca tu DNIe", self.post("card-certificates").get_json()["notice"])
        firma_windows.AVAILABLE = False
        self.assertIn("Windows", self.post("card-certificates").get_json()["notice"])

    def test_card_seen_by_windows_is_not_listed_again_by_pkcs11(self):
        import firma_pkcs11
        from unittest import mock
        mine = firma_windows.describe(der(self.cert))
        same = dict(mine, id="p11:lib.dll:0:01", pin=True)
        hidden = dict(id="p11:lib.dll:1:", name="Certificado de firma de tu DNIe", issuer="", expires="",
                      forDocuments=True, dnie=True, pin=True, hidden=True)
        with mock.patch.object(firma_pkcs11, "certificates", lambda: [same, hidden]):
            listed = self.post("card-certificates").get_json()["certificates"]
            self.assertEqual([c["id"] for c in listed], [self.thumb])
            firma_windows.certificates = lambda: []
            listed = self.post("card-certificates").get_json()["certificates"]
            self.assertEqual([c["id"] for c in listed], [same["id"], hidden["id"]])

    def test_signs_the_open_document_without_certificate_file(self):
        doc = self.post("open", data=dict(file=(io.BytesIO(document()), "Oficio.pdf"))).get_json()
        self.addCleanup(self.post, "close", 204, json={"keys": [doc["key"]]})
        pages = [dict(src=i, hidden=[], items=[], w=p["w"], h=p["h"]) for i, p in enumerate(doc["pages"])]
        options = dict(source="card", certificate=self.thumb, visible=True, page=1, reason="Visto bueno")
        signed = self.post("sign", data=dict(key=doc["key"], options=json.dumps(options),
                                             pages=(io.BytesIO(json.dumps(pages).encode()), "pages"))).data
        self.assertTrue(check(signed, self.ca).valid)
        self.assertEqual(len(self.calls), 1)

    def test_batch_signs_with_the_card_and_stops_on_card_errors(self):
        files = [("Acta.pdf", document(1)), ("roto.pdf", b"no es un pdf"), ("Acta.pdf", document(2))]
        form = lambda thumb: dict(options=json.dumps(dict(source="card", certificate=thumb, visible=True)),  # noqa: E731
                                  file=[(io.BytesIO(data), name) for name, data in files])
        res = self.post("sign-batch", data=form(self.thumb))
        self.assertEqual((res.headers["X-Signed"], res.headers["X-Failed"]), ("2", "1"))
        with zipfile.ZipFile(io.BytesIO(res.data)) as archive:
            self.assertEqual(archive.namelist(), ["Acta - firmado.pdf", "Acta (2) - firmado.pdf", "No firmados.txt"])
            self.assertTrue(check(archive.read("Acta - firmado.pdf"), self.ca).valid)
        self.assertIn("No encuentro", self.post("sign-batch", 422, data=form("A" * 40)).get_json()["error"])

        def cancelled(digest):
            raise firma_windows.CardError("Cancelaste el ingreso del PIN. No se firmó.")
        self.sign_digest = cancelled
        error = self.post("sign-batch", 422, data=form(self.thumb)).get_json()["error"]
        self.assertEqual(error, "Cancelaste el ingreso del PIN. No se firmó.")


@unittest.skipUnless(sys.platform == "win32" and os.environ.get("PLIEGO_PRUEBA_TARJETA"),
                     "Solo en Windows con un certificado de prueba en «Personal»")
class WindowsStoreTest(unittest.TestCase):
    """Firma de verdad con el almacén de Windows (clave de software o tarjeta)."""

    def test_every_test_certificate_signs(self):
        found = [c for c in firma_windows.certificates() if c["name"].startswith("Prueba Pliego")]
        self.assertGreaterEqual(len(found), 1)
        for item in found:
            with self.subTest(name=item["name"]):
                signed = signing.sign_pdf_card(document(), item["id"], reason="Prueba", page=0,
                                               box=(300, 60, 520, 130))
                [embedded] = PdfFileReader(io.BytesIO(signed)).embedded_signatures
                status = validate_pdf_signature(embedded, ValidationContext(allow_fetching=False))
                self.assertTrue(status.intact and status.valid)


if __name__ == "__main__":
    unittest.main()
