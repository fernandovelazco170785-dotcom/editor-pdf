"""Pruebas de pdfa_export: python -m unittest tests.test_pdfa -v"""

import io
from pathlib import Path
import unittest

import pymupdf as fitz

import pdf_tools
import pdfa_export

FONTS = [
    Path("C:/Windows/Fonts/arial.ttf"),
    Path("/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf"),
    Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"),
]
FONT = next((f for f in FONTS if f.exists()), None)
DEMO = Path(__file__).resolve().parent.parent / "assets" / "demo.pdf"


def _with_font(font):
    """PDF con texto en una fuente TrueType incrustada, como el que deja Pliego en Windows."""
    with fitz.open() as doc:
        page = doc.new_page()
        writer = fitz.TextWriter(page.rect)
        writer.append((72, 72), "Informe de evaluación ñ", font=fitz.Font(fontfile=str(font)), fontsize=14)
        writer.write_text(page)
        page.draw_rect(fitz.Rect(72, 100, 300, 140), color=(0, 0, 1))
        return doc.tobytes()


class TestPdfa(unittest.TestCase):
    @unittest.skipUnless(FONT, "sin una fuente TrueType en el sistema")
    def test_text_document_becomes_valid_pdfa_and_keeps_its_text(self):
        original = _with_font(FONT)
        result = pdfa_export.convert(original, encrypted=False)
        self.assertEqual(pdfa_export.check(result), [])
        with fitz.open("pdf", original) as before, fitz.open("pdf", result) as doc:
            text = doc[0].get_text()
            # Arial de Windows comparte el glifo del espacio con el espacio duro (U+00A0),
            # y MuPDF puede leerlo así. Lo que importa es que la copia conserve el texto tal cual.
            self.assertEqual(text, before[0].get_text())
            self.assertIn("Informe de evaluación", text.replace("\xa0", " "))
            self.assertIn("pdfaid", doc.get_xml_metadata())

    def test_non_embedded_fonts_are_refused_with_a_plain_reason(self):
        with self.assertRaises(ValueError) as caught:
            pdfa_export.convert(DEMO.read_bytes(), encrypted=False)
        self.assertIn("fuentes", str(caught.exception))
        self.assertIn("como imagen", str(caught.exception))

    def test_as_images_always_passes_and_keeps_page_sizes(self):
        data = DEMO.read_bytes()
        result = pdfa_export.convert(data, encrypted=False, mode="image")
        self.assertEqual(pdfa_export.check(result), [])
        with fitz.open("pdf", data) as before, fitz.open("pdf", result) as after:
            self.assertEqual(len(before), len(after))
            self.assertEqual(before[0].rect, after[0].rect)
            self.assertEqual(after[0].get_text().strip(), "")

    def test_ordinary_pdf_is_not_reported_as_pdfa(self):
        self.assertTrue(pdfa_export.check(DEMO.read_bytes()))

    def test_protected_pdf_is_refused(self):
        with fitz.open() as doc:
            doc.new_page()
            data = doc.tobytes(encryption=fitz.PDF_ENCRYPT_AES_256, user_pw="clave", owner_pw="clave")
        with self.assertRaises(ValueError) as caught:
            pdf_tools.process(data, "pdfa", {"mode": "image"}, password="clave")
        self.assertIn("contraseña", str(caught.exception))
        with self.assertRaises(ValueError):
            pdfa_export.convert(b"", encrypted=False, mode="otro")

    def test_tool_action_returns_pdfa(self):
        result = pdf_tools.process(DEMO.read_bytes(), "pdfa", {"mode": "image"})
        self.assertEqual(pdfa_export.check(result), [])


if __name__ == "__main__":
    unittest.main()
