"""Firma digital con un certificado de prueba creado al vuelo."""

from datetime import datetime, timedelta, timezone
import io
import json
import unittest
import zipfile

import pymupdf as fitz

try:
    from asn1crypto import x509 as asn1_x509
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import rsa
    from cryptography.hazmat.primitives.serialization import pkcs12
    from cryptography.x509.oid import NameOID
    from pyhanko.pdf_utils.incremental_writer import IncrementalPdfFileWriter
    from pyhanko.pdf_utils.reader import PdfFileReader
    from pyhanko.sign import fields
    from pyhanko.sign.validation import validate_pdf_signature
    from pyhanko_certvalidator import ValidationContext
    import signing
except ImportError:  # pragma: no cover
    signing = None

from app import app


def certificate(name="Fernando Velazco Ñañez", days=30, start=-1, password=b"clave-2026"):
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    subject = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, name)])
    now = datetime.now(timezone.utc)
    cert = (x509.CertificateBuilder().subject_name(subject).issuer_name(subject)
            .public_key(key.public_key()).serial_number(x509.random_serial_number())
            .not_valid_before(now + timedelta(days=start)).not_valid_after(now + timedelta(days=days))
            .sign(key, hashes.SHA256()))
    pfx = pkcs12.serialize_key_and_certificates(b"firma", key, cert, None,
                                                serialization.BestAvailableEncryption(password))
    return pfx, cert


def document(pages=2, encrypted=False):
    with fitz.open() as doc:
        for n in range(pages):
            page = doc.new_page(width=595, height=842)
            page.set_cropbox(fitz.Rect(20, 30, 575, 812))
            page.insert_text((60, 100), f"Contrato, página {n + 1}", fontsize=14)
        if encrypted:
            return doc.tobytes(encryption=fitz.PDF_ENCRYPT_AES_256, user_pw="lector", owner_pw="autor")
        return doc.tobytes()


def validate(data, cert):
    reader = PdfFileReader(io.BytesIO(data))
    [embedded] = reader.embedded_signatures
    root = asn1_x509.Certificate.load(cert.public_bytes(serialization.Encoding.DER))
    return embedded, validate_pdf_signature(embedded, ValidationContext(trust_roots=[root]))


def crest(size=(120, 140), fmt="PNG"):
    """Escudo sintético: un rombo de color sobre fondo transparente."""
    from PIL import Image, ImageDraw
    img = Image.new("RGBA" if fmt == "PNG" else "RGB", size, (0, 0, 0, 0) if fmt == "PNG" else "white")
    w, h = size
    ImageDraw.Draw(img).polygon([(w / 2, 4), (w - 4, h / 2), (w / 2, h - 4), (4, h / 2)], fill=(20, 60, 140, 255))
    out = io.BytesIO()
    img.save(out, fmt)
    return out.getvalue()


@unittest.skipUnless(signing, "Instala pyHanko con pip install -r requirements.txt")
class TestSigning(unittest.TestCase):
    def test_signature_is_valid_and_covers_the_whole_file(self):
        pfx, cert = certificate()
        signed = signing.sign_pdf(document(), pfx, "clave-2026", reason="Conformidad", location="Lima",
                                  page=1, box=(300, 60, 520, 130))
        embedded, status = validate(signed, cert)
        self.assertTrue(status.intact and status.valid and status.trusted)
        self.assertEqual(status.coverage.name, "ENTIRE_FILE")
        self.assertEqual(embedded.sig_object["/Reason"], "Conformidad")
        self.assertEqual(embedded.sig_object["/Location"], "Lima")
        # PAdES, como ReFirma: los validadores lo muestran como PAdES_BASELINE_B.
        self.assertEqual(embedded.sig_object["/SubFilter"], "/ETSI.CAdES.detached")
        with fitz.open("pdf", signed) as doc:
            self.assertIn("Fernando Velazco Ñañez", doc[1].get_text())
            # Como ReFirma: el motivo y la fecha con segundos y zona horaria.
            self.assertIn("Motivo: Conformidad", doc[1].get_text())
            self.assertRegex(doc[1].get_text(), r"Fecha: \d\d/\d\d/\d{4} \d\d:\d\d:\d\d[+-]\d{4}")
            self.assertEqual(doc[0].get_text().strip(), "Contrato, página 1")
        invisible = signing.sign_pdf(document(), pfx, "clave-2026")
        self.assertTrue(validate(invisible, cert)[1].valid)

    def test_refuses_wrong_password_expired_and_protected(self):
        pfx, _ = certificate()
        cases = [
            (dict(pfx=pfx, password="otra"), "contraseña"),
            (dict(pfx=certificate(days=-1, start=-30)[0], password="clave-2026"), "venció"),
            (dict(pfx=certificate(days=30, start=2)[0], password="clave-2026"), "válido desde"),
            (dict(pfx=b"no es un certificado", password="x"), "certificado"),
            (dict(pfx=b"", password="x"), "1 MB"),
            (dict(pfx=pfx, password="clave-2026", data=document(encrypted=True)), "contraseña del PDF"),
            (dict(pfx=pfx, password="clave-2026", page=5, box=(300, 60, 520, 130)), "página"),
            (dict(pfx=pfx, password="clave-2026", page=0, box=(300, 60, 310, 65)), "pequeño"),
        ]
        for case, message in cases:
            with self.subTest(message=message), self.assertRaisesRegex(ValueError, message):
                signing.sign_pdf(case.get("data") or document(), case["pfx"], case["password"],
                                 page=case.get("page"), box=case.get("box"))


@unittest.skipUnless(signing, "Instala pyHanko con pip install -r requirements.txt")
class TestVerify(unittest.TestCase):
    def setUp(self):
        self.pfx, self.cert = certificate()
        self.root = asn1_x509.Certificate.load(self.cert.public_bytes(serialization.Encoding.DER))
        self.signed = signing.sign_pdf(document(), self.pfx, "clave-2026", reason="Visto bueno", location="Lima")

    def test_intact_signature_trusted_only_with_its_root(self):
        [trusted] = signing.verify_pdf(self.signed, [self.root])
        self.assertTrue(trusted["valid"] and trusted["intact"] and trusted["trusted"])
        self.assertEqual(trusted["covers"], "all")
        self.assertEqual(trusted["signer"], "Fernando Velazco Ñañez")
        self.assertEqual((trusted["reason"], trusted["location"]), ("Visto bueno", "Lima"))
        self.assertFalse(trusted["expired"])
        [unknown] = signing.verify_pdf(self.signed, [])
        self.assertTrue(unknown["valid"])
        self.assertFalse(unknown["trusted"])

    def test_detects_changes_after_signing(self):
        corrupt = bytearray(self.signed)
        corrupt[corrupt.find(b"Contrato")] = ord("X")
        [broken] = signing.verify_pdf(bytes(corrupt), [self.root])
        self.assertFalse(broken["intact"])
        self.assertFalse(broken["valid"])
        from pyhanko.pdf_utils import generic
        from pyhanko.pdf_utils.incremental_writer import IncrementalPdfFileWriter
        writer = IncrementalPdfFileWriter(io.BytesIO(self.signed))
        page = writer.root["/Pages"]["/Kids"][0].get_object()
        page["/Rotate"] = generic.NumberObject(90)
        writer.update_container(page)
        out = io.BytesIO()
        writer.write(out)
        [changed] = signing.verify_pdf(out.getvalue(), [self.root])
        self.assertTrue(changed["intact"])
        self.assertEqual(changed["covers"], "changed")
        self.assertEqual(changed["changes"], "other")
        # Dice qué página se ve distinta que cuando se firmó.
        self.assertEqual(changed["changed_pages"], [1])
        self.assertEqual((changed["pages_before"], changed["pages_after"]), (2, 2))
        # Una segunda firma es un cambio permitido para la primera.
        twice = signing.sign_pdf(self.signed, self.pfx, "clave-2026")
        first, second = signing.verify_pdf(twice, [self.root])
        self.assertEqual(first["covers"], "revision")
        self.assertEqual(first["changed_pages"], [])
        self.assertEqual(second["covers"], "all")
        self.assertIsNone(second["changed_pages"])

    def test_names_the_page_edited_after_signing(self):
        """Un texto cambiado en la página 2 después de firmar, guardado al final del archivo."""
        import tempfile
        from pathlib import Path
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "firmado.pdf"
            path.write_bytes(self.signed)
            with fitz.open(path) as doc:
                doc[1].insert_text((60, 200), "Nota: 3", fontsize=12)
                doc.saveIncr()
            data = path.read_bytes()
        self.assertTrue(data.startswith(self.signed))
        [changed] = signing.verify_pdf(data, [self.root])
        self.assertTrue(changed["intact"])
        self.assertIn(changed["covers"], ("changed", "partial"))
        self.assertEqual(changed["changed_pages"], [2])

    def test_refuses_unsigned_and_damaged_files(self):
        with self.assertRaisesRegex(ValueError, "no tiene firmas") as caught:
            signing.verify_pdf(document(), [])
        self.assertIsInstance(caught.exception, signing.NoSignatures)
        self.assertIn("solo un dibujo", " ".join(caught.exception.details))
        with self.assertRaisesRegex(ValueError, "No se pudo leer"):
            signing.verify_pdf(b"no es un pdf", [])

    def test_explains_image_signatures_and_empty_signature_fields(self):
        """Una firma escaneada es una imagen: Pliego lo dice en vez de darla por buena o mala."""
        with fitz.open("pdf", document()) as doc:
            stamp = fitz.Pixmap(fitz.csRGB, fitz.IRect(0, 0, 40, 20), False)
            stamp.clear_with(90)
            doc[1].insert_image(fitz.Rect(400, 700, 520, 760), pixmap=stamp)
            scanned = doc.tobytes()
        with self.assertRaises(signing.NoSignatures) as caught:
            signing.verify_pdf(scanned, [])
        self.assertIn("son imágenes", " ".join(caught.exception.details))
        # Un espacio de firma sin firmar no es una firma.
        out = io.BytesIO()
        writer = IncrementalPdfFileWriter(io.BytesIO(document()))
        fields.append_signature_field(writer, fields.SigFieldSpec("Firma1", on_page=0, box=(60, 60, 260, 120)))
        writer.write(out)
        with self.assertRaises(signing.NoSignatures) as caught:
            signing.verify_pdf(out.getvalue(), [])
        self.assertIn("espacio para firma digital", caught.exception.details[0])


@unittest.skipUnless(signing, "Instala pyHanko con pip install -r requirements.txt")
class TestSigningAPI(unittest.TestCase):
    def setUp(self):
        self.client = app.test_client()
        self.headers = {"X-Pliego": "1"}

    def call(self, route, status, **kwargs):
        response = self.client.post("/api/" + route, headers=self.headers, **kwargs)
        self.assertEqual(response.status_code, status, response.get_json(silent=True))
        return response

    def open(self, data, password=""):
        doc = self.call("open", 200, data=dict(file=(io.BytesIO(data), "Contrato.pdf"), password=password)).get_json()
        self.addCleanup(self.call, "close", 204, json={"keys": [doc["key"]]})
        return doc

    def sign(self, doc, pfx, password, options, status=200, stamp=None):
        pages = [dict(src=i, hidden=[], items=[], w=p["w"], h=p["h"]) for i, p in enumerate(doc["pages"])]
        form = dict(key=doc["key"], password=password, options=json.dumps(options),
                    pages=(io.BytesIO(json.dumps(pages).encode()), "pages"))
        if pfx is not None:
            form["certificate"] = (io.BytesIO(pfx), "firma.pfx")
        if stamp is not None:
            form["stamp"] = (io.BytesIO(stamp), "escudo.png")
        return self.call("sign", status, data=form)

    def test_visible_signature_in_bottom_right_corner(self):
        pfx, cert = certificate()
        doc = self.open(document())
        res = self.sign(doc, pfx, "clave-2026", dict(visible=True, page=2, reason="Visto bueno"))
        self.assertEqual(res.mimetype, "application/pdf")
        self.assertTrue(validate(res.data, cert)[1].valid)
        with fitz.open("pdf", res.data) as signed:
            page = signed[1]
            [widget] = list(page.widgets())
            w, h = page.rect.width, page.rect.height
            self.assertAlmostEqual(widget.rect.x1, w - 36, delta=1)
            self.assertAlmostEqual(widget.rect.y1, h - 36, delta=1)
            self.assertAlmostEqual(widget.rect.width, 210, delta=1)
            self.assertFalse(list(signed[0].widgets()))
        # El editor no acepta el PDF firmado como documento de trabajo.
        self.call("open", 422, data=dict(file=(io.BytesIO(res.data), "firmado.pdf")))

    def test_verify_endpoint(self):
        pfx, _ = certificate()
        signed = signing.sign_pdf(document(), pfx, "clave-2026")
        res = self.call("verify", 200, data=dict(file=(io.BytesIO(signed), "firmado.pdf"))).get_json()
        [sig] = res["signatures"]
        self.assertTrue(sig["valid"])
        self.assertEqual(sig["signer"], "Fernando Velazco Ñañez")
        unsigned = self.call("verify", 200, data=dict(file=(io.BytesIO(document()), "a.pdf"))).get_json()
        self.assertEqual(unsigned["signatures"], [])
        self.assertIn("no tiene firmas", unsigned["notice"]["title"])
        self.assertTrue(unsigned["notice"]["details"])
        self.call("verify", 422, data={})

    def batch(self, files, pfx, password, options, status=200, stamp=None):
        form = dict(password=password, options=json.dumps(options),
                    file=[(io.BytesIO(data), name) for name, data in files])
        if stamp is not None:
            form["stamp"] = (io.BytesIO(stamp), "escudo.png")
        if pfx is not None:
            form["certificate"] = (io.BytesIO(pfx), "firma.pfx")
        return self.call("sign-batch", status, data=form)

    def test_signs_several_pdfs_and_explains_the_ones_left_out(self):
        pfx, cert = certificate()
        files = [("Acta 1.pdf", document(1)), ("Acta 2.pdf", document(3)), ("Acta 1.pdf", document(2)),
                 ("Protegido.pdf", document(encrypted=True)), ("roto.pdf", b"no es un pdf")]
        res = self.batch(files, pfx, "clave-2026", dict(visible=True, page="last", reason="Conformidad"))
        self.assertEqual(res.mimetype, "application/zip")
        self.assertEqual((res.headers["X-Signed"], res.headers["X-Failed"]), ("3", "2"))
        with zipfile.ZipFile(io.BytesIO(res.data)) as archive:
            names = archive.namelist()
            self.assertEqual(names, ["Acta 1 - firmado.pdf", "Acta 2 - firmado.pdf", "Acta 1 (2) - firmado.pdf",
                                     "No firmados.txt"])
            report = archive.read("No firmados.txt").decode("utf-8-sig")
            self.assertIn("Protegido.pdf: Quita la contraseña", report)
            self.assertIn("roto.pdf", report)
            signed = archive.read("Acta 2 - firmado.pdf")
        embedded, status = validate(signed, cert)
        self.assertTrue(status.valid and status.intact)
        with fitz.open("pdf", signed) as doc:
            # El recuadro va en la última página.
            self.assertTrue(list(doc[2].widgets()))
            self.assertFalse(list(doc[0].widgets()) + list(doc[1].widgets()))

    def test_batch_without_box_and_first_page(self):
        pfx, cert = certificate()
        res = self.batch([("a.pdf", document(2))], pfx, "clave-2026", dict(visible=True, page="first"))
        with zipfile.ZipFile(io.BytesIO(res.data)) as archive:
            self.assertEqual(archive.namelist(), ["a - firmado.pdf"])
            with fitz.open("pdf", archive.read("a - firmado.pdf")) as doc:
                self.assertTrue(list(doc[0].widgets()))
        res = self.batch([("b.pdf", document(2))], pfx, "clave-2026", {})
        with zipfile.ZipFile(io.BytesIO(res.data)) as archive:
            self.assertTrue(validate(archive.read("b - firmado.pdf"), cert)[1].valid)

    def test_batch_refusals(self):
        pfx, _ = certificate()
        one = [("a.pdf", document())]
        self.batch(one, None, "clave-2026", {}, 422)
        self.assertIn("Revisa la contraseña", self.batch(one, pfx, "mala", {}, 422).get_json()["error"])
        self.batch([], pfx, "clave-2026", {}, 422)
        self.batch([("a.pdf", document())] * 41, pfx, "clave-2026", {}, 422)
        self.assertIn("No se firmó ningún PDF",
                      self.batch([("x.pdf", b"nada")], pfx, "clave-2026", {}, 422).get_json()["error"])
        self.batch(one, pfx, "clave-2026", dict(visible=True, page="middle"), 422)

    def test_box_goes_where_he_places_it_and_carries_the_crest(self):
        pfx, cert = certificate()
        doc = self.open(document())
        place = dict(x=0.1, y=0.2, w=0.4, h=0.1)
        res = self.sign(doc, pfx, "clave-2026", dict(visible=True, page=1, place=place), stamp=crest())
        self.assertTrue(validate(res.data, cert)[1].valid)
        with fitz.open("pdf", res.data) as signed:
            page = signed[0]
            [widget] = list(page.widgets())
            w, h = page.rect.width, page.rect.height
            for got, want in zip(widget.rect, (0.1 * w, 0.2 * h, 0.5 * w, 0.3 * h)):
                self.assertAlmostEqual(got, want, delta=1)
            self.assertIn("Fernando Velazco", page.get_text(clip=widget.rect))
            # El escudo va dentro del aspecto del recuadro, como imagen.
            xobjects = signed.xref_get_key(widget.xref, "AP/N")
            self.assertTrue(xobjects[1])
            self.assertIn("/Image", signed.tobytes().decode("latin-1"))
        # También con JPEG y en un recuadro angosto (la imagen va arriba).
        tall = dict(x=0.6, y=0.6, w=0.12, h=0.2)
        res = self.sign(self.open(document()), pfx, "clave-2026", dict(visible=True, page=2, place=tall),
                        stamp=crest(fmt="JPEG"))
        self.assertTrue(validate(res.data, cert)[1].valid)

    def test_crest_loses_empty_borders_so_the_text_sits_next_to_it(self):
        from PIL import Image
        img = Image.new("RGBA", (300, 200), (255, 255, 255, 0))
        img.paste((10, 40, 120, 255), (100, 50, 180, 150))
        out = io.BytesIO()
        img.save(out, "PNG")
        self.assertEqual(signing.load_image(out.getvalue()).size, (80, 100))
        white = Image.new("RGB", (300, 200), "white")
        white.paste((10, 40, 120), (20, 30, 60, 90))
        out = io.BytesIO()
        white.save(out, "PNG")
        self.assertEqual(signing.load_image(out.getvalue()).size, (40, 60))

    def test_place_and_image_refusals(self):
        pfx, _ = certificate()
        doc = self.open(document())
        outside = self.sign(doc, pfx, "clave-2026", dict(visible=True, page=1, place=dict(x=0.8, y=0.5, w=0.4, h=0.1)),
                            status=422)
        self.assertIn("dentro de la hoja", outside.get_json()["error"])
        self.sign(doc, pfx, "clave-2026", dict(visible=True, page=1, place=dict(x="a", y=0, w=1, h=1)), status=422)
        self.sign(doc, pfx, "clave-2026", dict(visible=True, page=1, place=dict(x=0, y=0, w=0.01, h=0.01)),
                  status=422)
        bad = self.sign(doc, pfx, "clave-2026", dict(visible=True, page=1), status=422, stamp=b"GIF89a no es imagen")
        self.assertIn("PNG o un JPG", bad.get_json()["error"])
        with self.assertRaises(ValueError):
            signing.load_image(b"x" * (signing.MAX_IMAGE + 1))
        # Sin recuadro visible la imagen no se usa y la firma sale igual.
        pfx2, cert2 = certificate()
        res = self.sign(self.open(document()), pfx2, "clave-2026", {}, stamp=b"cualquier cosa")
        self.assertTrue(validate(res.data, cert2)[1].valid)

    def test_batch_with_crest_and_chosen_place(self):
        pfx, cert = certificate()
        place = dict(x=0.05, y=0.05, w=0.35, h=0.08)
        res = self.batch([("a.pdf", document(2)), ("b.pdf", document(1))], pfx, "clave-2026",
                         dict(visible=True, page="last", place=place), stamp=crest())
        with zipfile.ZipFile(io.BytesIO(res.data)) as archive:
            for name, last in (("a - firmado.pdf", 1), ("b - firmado.pdf", 0)):
                data = archive.read(name)
                self.assertTrue(validate(data, cert)[1].valid)
                with fitz.open("pdf", data) as doc:
                    [widget] = list(doc[last].widgets())
                    self.assertAlmostEqual(widget.rect.x0, 0.05 * doc[last].rect.width, delta=1)

    def test_refusals(self):
        pfx, _ = certificate()
        doc = self.open(document())
        self.sign(doc, None, "clave-2026", {}, 422)
        self.sign(doc, pfx, "mala", {}, 422)
        self.sign(doc, pfx, "clave-2026", dict(visible=True, page=3), 422)
        protected = self.open(document(encrypted=True), "lector")
        self.assertIn("contraseña del PDF",
                      self.sign(protected, pfx, "clave-2026", {}, 422).get_json()["error"])


if __name__ == "__main__":
    unittest.main()
