"""Conversión de varios PDF a la vez: un ZIP con un archivo por PDF."""

import io
import json
import unittest
import zipfile

import pymupdf as fitz
from docx import Document

from app import app
import conversions


def _pdf(text, *, password=""):
    with fitz.open() as doc:
        page = doc.new_page(width=420, height=300)
        page.insert_text((40, 60), text, fontsize=14)
        if password:
            return doc.tobytes(encryption=fitz.PDF_ENCRYPT_AES_256, owner_pw=password, user_pw=password)
        return doc.tobytes()


def _text(data):
    return "\n".join(p.text for p in Document(io.BytesIO(data)).paragraphs)


class ConvertBatchTest(unittest.TestCase):
    def setUp(self):
        self.client = app.test_client()
        self.headers = {"X-Pliego": "1"}

    def post(self, files, options, status=200):
        form = {"file": [(io.BytesIO(data), name) for name, data in files],
                "options": json.dumps(options)}
        response = self.client.post("/api/convert-batch", headers=self.headers, data=form,
                                    content_type="multipart/form-data")
        self.assertEqual(response.status_code, status, response.get_json(silent=True))
        return response

    def test_zip_holds_one_word_per_pdf(self):
        files = [("Oficio.pdf", _pdf("Primer oficio de prueba")),
                 ("oficio.PDF", _pdf("Segundo oficio de prueba")),
                 ("notas.txt", b"esto no es un PDF"),
                 ("Cerrado.pdf", _pdf("Texto protegido", password="clave"))]
        response = self.post(files, {"format": "docx"})
        self.assertEqual(response.headers["X-Converted"], "2")
        self.assertEqual(response.headers["X-Failed"], "2")
        with zipfile.ZipFile(io.BytesIO(response.data)) as archive:
            names = archive.namelist()
            self.assertEqual(names, ["Oficio.docx", "oficio (2).docx", "No convertidos.txt"])
            self.assertIn("Primer oficio", _text(archive.read("Oficio.docx")))
            self.assertIn("Segundo oficio", _text(archive.read("oficio (2).docx")))
            report = archive.read("No convertidos.txt").decode("utf-8-sig")
        self.assertIn("notas.txt: No es un archivo PDF.", report)
        self.assertIn("Cerrado.pdf: Tiene contraseña", report)

    def test_text_format(self):
        response = self.post([("Acta.pdf", _pdf("Acta de prueba"))], {"format": "txt"})
        with zipfile.ZipFile(io.BytesIO(response.data)) as archive:
            self.assertEqual(archive.namelist(), ["Acta.txt"])
            self.assertIn("Acta de prueba", archive.read("Acta.txt").decode("utf-8-sig"))

    def test_nothing_converted_is_an_error(self):
        response = self.post([("foto.jpg", b"\xff\xd8\xff")], {"format": "docx"}, status=422)
        self.assertIn("No se convirtió ningún PDF", response.get_json()["error"])

    def test_limits(self):
        self.post([("A.pdf", _pdf("A"))], {"format": "png"}, status=422)
        many = [(f"{n}.pdf", b"%PDF-") for n in range(conversions.MAX_BATCH + 1)]
        response = self.post(many, {"format": "docx"}, status=422)
        self.assertIn(str(conversions.MAX_BATCH), response.get_json()["error"])

    def test_names_are_safe(self):
        taken = set()
        self.assertEqual(conversions._batch_name("C:\\a\\b/Informe:final?.pdf", "docx", taken), "Informefinal.docx")
        self.assertEqual(conversions._batch_name("...pdf", "docx", taken), "documento.docx")


if __name__ == "__main__":
    unittest.main()
