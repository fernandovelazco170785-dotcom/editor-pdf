"""Word de un PDF escaneado: formato del original, con un documento sintético.

Se arma una hoja digital (membrete, título, "Asunto :" con sangría francesa, párrafo
justificado, viñeta, tabla con líneas y pie), se convierte en imagen y se pasa a Word.
"""

import io
import unittest

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
import pymupdf as fitz

import conversions

BODY = (
    "En cumplimiento del plan de trabajo aprobado, la oficina de evaluación revisó los "
    "resultados del periodo y presenta las conclusiones principales, que servirán para "
    "mejorar la organización de las actividades académicas del siguiente año."
)


def _digital(pages=1):
    doc = fitz.open()
    for n in range(pages):
        page = doc.new_page(width=595, height=842)
        page.draw_rect(fitz.Rect(60, 30, 330, 62), color=None, fill=(.25, .35, .6))
        page.draw_rect(fitz.Rect(335, 30, 535, 62), color=None, fill=(.8, .8, .8))
        page.insert_text((70, 51), "MINISTERIO", fontsize=10, color=(1, 1, 1))
        title = "INFORME N° 004 - 2026 - OFICINA"
        width = fitz.get_text_length(title, "hebo", 12)
        page.insert_text(((595 - width) / 2, 110), title, fontname="hebo", fontsize=12)
        page.insert_text((60, 150), "Asunto", fontsize=11)
        page.insert_text((118, 150), ":", fontsize=11)
        rest = fitz.Rect(140, 140, 535, 200)
        page.insert_textbox(rest, "Informe sobre las actividades realizadas por la oficina "
                            "de evaluación durante el segundo semestre del año.", fontsize=11)
        page.insert_textbox(fitz.Rect(60, 215, 535, 330), BODY + " " + BODY, fontsize=11,
                            align=fitz.TEXT_ALIGN_JUSTIFY)
        page.draw_circle((80, 356), 2.5, color=None, fill=(0, 0, 0))
        page.insert_text((95, 360), "Revisión de los registros de asistencia.", fontsize=11)
        top, cells = 400, [["Curso", "Alumnos", "Nota"], ["Historia", "25", "15"], ["Lógica", "30", "16"]]
        for r, row in enumerate(cells):
            for c, text in enumerate(row):
                box = fitz.Rect(100 + c * 130, top + r * 24, 230 + c * 130, top + (r + 1) * 24)
                page.draw_rect(box, color=(0, 0, 0), width=.8)
                page.insert_text((box.x0 + 6, box.y1 - 7), text, fontsize=11,
                                 fontname="hebo" if r == 0 else "helv")
        page.insert_text((60, 520), f"Hoja {n + 1} del informe de prueba.", fontsize=11)
        page.draw_circle((500, 795), 14, color=None, fill=(.7, .1, .1))
        page.insert_text((60, 795), "Calle Falsa 123 - Lima", fontsize=7)
    return doc


def _scanned(pages=1):
    """La misma hoja, pero solo como imagen: lo que da un escáner."""
    digital, scan = _digital(pages), fitz.open()
    for page in digital:
        pix = page.get_pixmap(dpi=200)
        scan.new_page(width=page.rect.width, height=page.rect.height).insert_image(
            page.rect, stream=pix.tobytes("png"))
    return fitz.open("pdf", scan.tobytes())


def _convert(doc):
    data, _ = conversions.convert(doc, {"format": "docx", "range": "", "content": [[] for _ in doc]})
    return Document(io.BytesIO(data)), data


class ScanWordTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.word, cls.data = _convert(_scanned())

    def paragraph(self, words):
        for p in self.word.paragraphs:
            if words in p.text:
                return p
        self.fail(f"no está {words!r} en {[p.text for p in self.word.paragraphs]}")

    def test_page_keeps_size_of_scan(self):
        section = self.word.sections[0]
        self.assertAlmostEqual(section.page_width.pt, 595, delta=1)
        self.assertAlmostEqual(section.page_height.pt, 842, delta=1)

    def test_title_centered_and_bold(self):
        title = self.paragraph("INFORME")
        self.assertEqual(title.alignment, WD_ALIGN_PARAGRAPH.CENTER)
        self.assertTrue(all(r.bold for r in title.runs if r.text.strip()))

    def test_justified_paragraph_is_one_paragraph(self):
        body = self.paragraph("cumplimiento")
        self.assertEqual(body.alignment, WD_ALIGN_PARAGRAPH.JUSTIFY)
        self.assertIn("académicas", body.text)
        self.assertGreater(body.text.count("cumplimiento"), 1)
        self.assertFalse(any(r.bold for r in body.runs if r.text.strip()))

    def test_hanging_indent_for_subject(self):
        subject = self.paragraph("Asunto")
        self.assertIn("semestre", subject.text)
        self.assertLess(subject.paragraph_format.first_line_indent.pt, -20)

    def test_bullet_and_sizes(self):
        item = self.paragraph("registros de asistencia")
        self.assertTrue(item.runs[0].text.startswith(("•", "\uf0d8")) or "w:sym" in item._p.xml)
        sizes = {r.font.size.pt for p in self.word.paragraphs for r in p.runs if r.font.size}
        self.assertTrue(sizes and all(9 <= s <= 13 for s in sizes), sizes)

    def test_ruled_table_only(self):
        self.assertEqual(len(self.word.tables), 1)
        rows = [[c.text.strip() for c in row.cells] for row in self.word.tables[0].rows]
        self.assertEqual(len(rows), 3)
        self.assertEqual(rows[0], ["Curso", "Alumnos", "Nota"])
        self.assertIn("Lógica", rows[2][0])

    def test_letterhead_and_footer_float_as_pictures(self):
        xml = self.word.element.body.xml
        self.assertGreaterEqual(xml.count("<wp:anchor"), 2)
        self.assertNotIn("Calle Falsa", "\n".join(p.text for p in self.word.paragraphs))
        self.assertNotIn("MINISTERIO", "\n".join(p.text for p in self.word.paragraphs))

    def test_each_scanned_page_gets_its_own_section(self):
        word, _ = _convert(_scanned(2))
        self.assertEqual(len(word.sections), 2)
        texts = "\n".join(p.text for p in word.paragraphs)
        self.assertIn("Hoja 1", texts)
        self.assertIn("Hoja 2", texts)


if __name__ == "__main__":
    unittest.main()
