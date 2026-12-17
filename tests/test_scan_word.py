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
from docx.oxml.ns import qn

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


def _listed(shift=(0, 6), first="I."):
    """Informe con capítulos "I.", apartados "1.1" y letras "a.", en dos hojas.

    La segunda hoja sale corrida unos puntos, como cuando el escáner la toma torcida.
    """
    doc = fitz.open()
    pages = [
        [(first, "Antecedentes:"), ("1.1", BODY), ("1.2", BODY), ("a.", "Primera conclusión del apartado."),
         ("b.", "Segunda conclusión del apartado.")],
        [("II.", "Actividades realizadas:"), ("2.1", BODY), ("2.2", BODY)],
    ]
    for items, dx in zip(pages, shift):
        page, y = doc.new_page(width=595, height=842), 80
        for mark, text in items:
            level = 0 if mark in (first, "II.") else (2 if mark[0].isalpha() else 1)
            x = 60 + dx + 28 * level
            page.insert_text((x, y + 11), mark, fontsize=11, fontname="hebo" if level == 0 else "helv")
            box = fitz.Rect(x + 28, y, 535 + dx, y + 120)
            spare = page.insert_textbox(box, text, fontsize=11, align=fitz.TEXT_ALIGN_JUSTIFY,
                                        fontname="hebo" if level == 0 else "helv")
            y = box.y1 - spare + 14
    return doc


def _number(paragraph):
    """(numId, formato, texto del número) de un párrafo de lista de Word, o None."""
    num = paragraph._p.pPr.numPr if paragraph._p.pPr is not None else None
    if num is None:
        return None
    numbering = paragraph.part.numbering_part.element
    concrete = next(n for n in numbering.findall(qn("w:num")) if n.get(qn("w:numId")) == str(num.numId.val))
    abstract_id = concrete.find(qn("w:abstractNumId")).get(qn("w:val"))
    abstract = next(a for a in numbering.findall(qn("w:abstractNum")) if a.get(qn("w:abstractNumId")) == abstract_id)
    level = abstract.find(qn("w:lvl"))
    return (num.numId.val, level.find(qn("w:numFmt")).get(qn("w:val")),
            level.find(qn("w:lvlText")).get(qn("w:val")))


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
        # La viñeta es de Word: la pone la lista, no un carácter escrito.
        self.assertIsNotNone(_number(item))
        self.assertTrue(item.text.startswith("Revisión"), item.text)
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


def _scan_of(digital):
    scan = fitz.open()
    for page in digital:
        pix = page.get_pixmap(dpi=200)
        scan.new_page(width=page.rect.width, height=page.rect.height).insert_image(
            page.rect, stream=pix.tobytes("png"))
    return fitz.open("pdf", scan.tobytes())


class ScanListsTest(unittest.TestCase):
    """La numeración sale como lista de Word: Enter pone el número siguiente."""

    @classmethod
    def setUpClass(cls):
        cls.word, _ = _convert(_scan_of(_listed()))

    def paragraph(self, words):
        for p in self.word.paragraphs:
            if words in p.text:
                return p
        self.fail(f"no está {words!r} en {[p.text for p in self.word.paragraphs]}")

    def test_chapters_continue_across_pages(self):
        first, second = self.paragraph("Antecedentes"), self.paragraph("Actividades realizadas")
        self.assertEqual(_number(first)[1:], ("upperRoman", "%1."))
        # La hoja corrida sigue la misma lista: Word escribe "II." solo.
        self.assertEqual(_number(first)[0], _number(second)[0])
        self.assertEqual(first.text.strip(), "Antecedentes:")
        self.assertEqual(second.text.strip(), "Actividades realizadas:")

    def test_sections_and_letters(self):
        sections = [p for p in self.word.paragraphs if "cumplimiento" in p.text]
        self.assertEqual(len(sections), 4)
        numbers = [_number(p) for p in sections]
        self.assertTrue(all(numbers), [p.text[:20] for p in sections])
        self.assertEqual(numbers[0][1:], ("decimal", "1.%1"))
        self.assertEqual(numbers[0][0], numbers[1][0])
        self.assertEqual(numbers[2][1:], ("decimal", "2.%1"))
        self.assertTrue(all(p.text.startswith("En cumplimiento") for p in sections))
        letters = [self.paragraph("Primera conclusión"), self.paragraph("Segunda conclusión")]
        self.assertEqual(_number(letters[0])[1:], ("lowerLetter", "%1."))
        self.assertEqual(_number(letters[0])[0], _number(letters[1])[0])
        self.assertTrue(letters[1].text.startswith("Segunda"), letters[1].text)

    def test_same_indent_on_both_pages(self):
        first, second = self.paragraph("Antecedentes"), self.paragraph("Actividades realizadas")
        sections = [p for p in self.word.paragraphs if "cumplimiento" in p.text]
        self.assertAlmostEqual(self.word.sections[0].left_margin.pt, self.word.sections[1].left_margin.pt, delta=.5)
        indents = {round(p.paragraph_format.left_indent.pt) for p in sections}
        self.assertLessEqual(max(indents) - min(indents), 3, indents)
        self.assertAlmostEqual(first.paragraph_format.left_indent.pt,
                               second.paragraph_format.left_indent.pt, delta=3)

    def test_chapter_misread_as_digit(self):
        # El OCR lee "1." donde dice "I."; con "II." en la hoja siguiente queda claro.
        word, _ = _convert(_scan_of(_listed(shift=(4, -5), first="1.")))
        marks = [_number(p) for p in word.paragraphs if p.text.strip() in ("Antecedentes:", "Actividades realizadas:")]
        self.assertEqual(len(marks), 2)
        self.assertTrue(all(marks), marks)
        self.assertEqual(marks[0], marks[1])
        self.assertEqual(marks[0][1:], ("upperRoman", "%1."))


MOTTO = ("“Decenio de la Igualdad de Oportunidades para mujeres y hombres”",
         "“Año de la Esperanza y el Fortalecimiento de la Democracia”")


_FONTS = {"helv": fitz.Font("helv"), "hebo": fitz.Font("hebo")}


def _line(page, x, y, runs, width=None, size=11):
    """Escribe un renglón de palabras (texto, fuente); con width lo justifica a ese ancho."""
    words = [(w, _FONTS[font]) for text, font in runs for w in text.split()]
    lengths = [font.text_length(w, size) for w, font in words]
    space = _FONTS["helv"].text_length(" ", size)
    if width:
        space = (width - sum(lengths)) / max(1, len(words) - 1)
    writer = fitz.TextWriter(page.rect)
    for (word, font), length in zip(words, lengths):
        writer.append((x, y), word, font=font, fontsize=size)
        x += length + space
    writer.write_text(page)


def _office():
    """Dos hojas de oficio con el lema arriba, "Anexos :  1) ...", negrita a media frase
    y un punto "a." justo encima del pie de página."""
    doc = fitz.open()
    for n in range(2):
        page = doc.new_page(width=595, height=842)
        page.draw_rect(fitz.Rect(60, 30, 330, 62), color=None, fill=(.25, .35, .6))
        for k, text in enumerate(MOTTO):
            width = fitz.get_text_length(text, "helv", 10)
            page.insert_text(((595 - width) / 2, 84 + 12 * k), text, fontsize=10)
        if n == 0:
            _line(page, 60, 140, [("Referencia:", "helv")])
            _line(page, 130, 140, [("a. Directiva General de la oficina del año 2026.", "helv")])
            _line(page, 130, 155, [("b. Directiva de evaluación de la oficina del año 2026.", "helv")])
            _line(page, 60, 180, [("Anexos", "helv")])
            _line(page, 112, 180, [(":", "helv")])
            _line(page, 130, 180, [("1)", "helv")])
            _line(page, 148, 180, [("Informe de la visita de los alumnos.", "helv")])
            for k, text in enumerate(["Organización del personal de la oficina.", "Programa de actividades del ejercicio."]):
                _line(page, 130, 195 + 15 * k, [(f"{k + 2})", "helv")])
                _line(page, 148, 195 + 15 * k, [(text, "helv")])
            _line(page, 60, 250, [("Del análisis de los programas presupuestales se evidencia que", "helv"),
                                  ("existe una brecha entre la", "hebo")], 475)
            _line(page, 60, 265, [("responsabilidad operacional asignada a las fuerzas armadas en la zona y los recursos", "hebo")], 475)
            _line(page, 60, 280, [("identificados,", "hebo"), ("lo que podría comprometer la continuidad.", "helv")])
            _line(page, 60, 310, [("Los alumnosy los docentes viajaron juntos ayer a la ciudad. Los alumnos expusieron y los", "helv")], 475)
            _line(page, 60, 325, [("alumnos presentaron su informe.", "helv")])
            # Un renglón justificado con pocas palabras deja espacios grandes entre ellas.
            _line(page, 60, 355, [("Por lo expuesto se recomienda que el resultado tanto físico como digital que se", "helv")], 475)
            _line(page, 60, 370, [("adjunta, del ejercicio aplicativo realizado", "helv")], 475)
            _line(page, 60, 385, [("sea remitido para su explotación.", "helv")])
            # Una sola mayúscula con tilde no cambia el alto del renglón.
            _line(page, 60, 415, [("Los grupos del ejercicio forman una red con el ÓRGANO de control de la zona y los", "helv")], 475)
            _line(page, 60, 430, [("Hijos de la zona, que articulan la producción y el acopio en la región del oriente.", "helv")], 475)
            _line(page, 60, 445, [("Las redes siguen activas.", "helv")])
            # Cargo y dependencia debajo del nombre: cada dato en su renglón.
            _line(page, 140, 480, [("Coronel EP (R)", "helv")])
            _line(page, 140, 495, [("Coordinador Académico de los Programas Académicos de Inteligencia Militar", "helv")])
            _line(page, 140, 510, [("Escuela Superior de las Fuerzas Armadas", "helv")])
        else:
            _line(page, 60, 140, [("Las tareas encomendadas a los grupos de trabajo fueron las siguientes:", "helv")])
            for k, text in enumerate([BODY, BODY]):
                page.insert_textbox(fitz.Rect(60, 160 + 120 * k, 535, 280 + 120 * k), text, fontsize=11,
                                    align=fitz.TEXT_ALIGN_JUSTIFY)
            _line(page, 60, 700, [("Las conclusiones de todos los grupos de trabajo del ejercicio aplicativo fueron las siguientes", "helv")], 475)
            _line(page, 60, 714, [("y se resumen en dos temas:", "helv")])
            _line(page, 90, 738, [("a.", "helv")])
            _line(page, 112, 738, [("Grupo 1: Afectación al ambiente y el desarrollo sostenido de la zona de estudio del", "helv")], 423)
            _line(page, 112, 752, [("comando operacional.", "helv")])
        page.insert_text((60, 772), "Calle Falsa 123 - Lima", fontsize=7)
        page.insert_text((60, 781), "Central telefónica 251-8294", fontsize=7)
    return doc


def _start(paragraph):
    """Desde qué número empieza la lista de Word de un párrafo."""
    num = paragraph._p.pPr.numPr
    numbering = paragraph.part.numbering_part.element
    concrete = next(n for n in numbering.findall(qn("w:num")) if n.get(qn("w:numId")) == str(num.numId.val))
    abstract_id = concrete.find(qn("w:abstractNumId")).get(qn("w:val"))
    abstract = next(a for a in numbering.findall(qn("w:abstractNum")) if a.get(qn("w:abstractNumId")) == abstract_id)
    return int(abstract.find(qn("w:lvl")).find(qn("w:start")).get(qn("w:val")))


class ScanOfficeTest(unittest.TestCase):
    """Encabezado de Word, párrafos con negrita, listas que empiezan en "Anexos :" y pie."""

    @classmethod
    def setUpClass(cls):
        cls.word, _ = _convert(_scan_of(_office()))
        cls.texts = [p.text for p in cls.word.paragraphs]

    def paragraph(self, words):
        for p in self.word.paragraphs:
            if words in p.text:
                return p
        self.fail(f"no está {words!r} en {self.texts}")

    def test_repeated_motto_goes_to_header(self):
        self.assertFalse([t for t in self.texts if "Decenio" in t or "Esperanza" in t], self.texts)
        for section in self.word.sections:
            header = "\n".join(p.text for p in section.header.paragraphs)
            self.assertIn("Decenio", header)
            self.assertIn("Esperanza", header)
            self.assertGreater(section.top_margin.pt, section.header_distance.pt + 15)

    def test_bold_words_stay_in_paragraph(self):
        paragraph = self.paragraph("Del análisis")
        self.assertIn("responsabilidad operacional", paragraph.text)
        self.assertIn("comprometer", paragraph.text)
        bold = " ".join(r.text for r in paragraph.runs if r.bold)
        self.assertIn("brecha", bold)
        self.assertNotIn("Del análisis", bold)

    def test_list_that_starts_after_a_tab(self):
        annex = self.paragraph("Anexos")
        self.assertIsNone(_number(annex))
        self.assertIn("1)", annex.text)
        second, third = self.paragraph("Organización del personal"), self.paragraph("Programa de actividades")
        self.assertEqual(_number(second)[1:], ("decimal", "%1)"))
        self.assertEqual(_number(second)[0], _number(third)[0])
        self.assertEqual(_start(second), 2)
        self.assertTrue(second.text.startswith("Organización"), second.text)
        letter = self.paragraph("Directiva de evaluación")
        self.assertEqual(_number(letter)[1:], ("lowerLetter", "%1."))
        self.assertEqual(_start(letter), 2)

    def test_item_above_footer_stays_text(self):
        item = self.paragraph("Afectación al ambiente")
        self.assertEqual(_number(item)[1:], ("lowerLetter", "%1."))
        self.assertIn("comando operacional", item.text)
        self.assertFalse([t for t in self.texts if "Calle Falsa" in t])

    def test_joined_words_are_split(self):
        self.assertIn("alumnos y los docentes", self.paragraph("docentes").text)

    def test_wide_spaces_are_spaces(self):
        paragraph = self.paragraph("Por lo expuesto")
        self.assertIn("adjunta, del ejercicio aplicativo realizado sea remitido", paragraph.text)
        self.assertNotIn("\t", paragraph.text)

    def test_capital_accent_keeps_paragraph(self):
        paragraph = self.paragraph("Los grupos del ejercicio")
        self.assertIn("Hijos de la zona", paragraph.text)
        self.assertIn("siguen activas", paragraph.text)

    def test_stacked_lines_stay_apart(self):
        office = self.paragraph("Coordinador Académico")
        self.assertNotIn("Escuela", office.text)
        self.assertNotIn("Coronel", office.text)
        self.assertTrue(self.paragraph("Escuela Superior de las Fuerzas Armadas").text.startswith("Escuela"))


if __name__ == "__main__":
    unittest.main()
