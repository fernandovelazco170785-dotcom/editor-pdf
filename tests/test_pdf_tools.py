"""Pruebas en memoria de herramientas y del PDF resultante al abrirlo de nuevo."""

import io
import unittest

import pymupdf as fitz
from PIL import Image

from pdf_tools import process


def pdf(*texts, rotate=False):
    with fitz.open() as doc:
        for n, text in enumerate(texts):
            page = doc.new_page(width=510, height=400)
            page.set_cropbox(fitz.Rect(15, 25, 475, 360))
            page.insert_text((20, 38), text, fontsize=13)
            if rotate:
                page.set_rotation(n % 4 * 90)
        return doc.tobytes()


def contents(data):
    with fitz.open("pdf", data) as doc:
        return [p.get_text().strip() for p in doc]


def illustrated():
    photo = Image.new("RGB", (1200, 900), "lightgray")
    photo.paste("red", (0, 0, 500, 300))
    photo.paste("blue", (600, 200, 1100, 700))
    stream = io.BytesIO()
    photo.save(stream, "PNG")
    with fitz.open() as doc:
        p = doc.new_page(width=420, height=300)
        p.insert_image(fitz.Rect(30, 30, 250, 195), stream=stream.getvalue())
        p.insert_text((30, 250), "Texto digital")
        p.draw_line((20, 270), (395, 270))
        return doc.tobytes()


class TestPDFTools(unittest.TestCase):
    def test_merge_and_extract_in_requested_order(self):
        a, b = pdf("Uno", "Dos", "Tres"), pdf("Cuatro", "Cinco")
        combined = process(a, "merge", {}, b)
        self.assertEqual(contents(combined), ["Uno", "Dos", "Tres", "Cuatro", "Cinco"])
        extracted = process(combined, "extract", {"range": " 5, 1 - 3, 2 "})
        self.assertEqual(contents(extracted), ["Cinco", "Uno", "Dos", "Tres"])
        self.assertEqual(process(combined, "extract", {"range": " "}), combined)
        self.assertEqual(contents(a), ["Uno", "Dos", "Tres"])

    def test_split_every_and_by_ranges(self):
        import zipfile
        data = pdf("Uno", "Dos", "Tres", "Cuatro", "Cinco")
        def parts(options, password=""):
            with zipfile.ZipFile(io.BytesIO(process(data if not password else protected, "split", options,
                                                       password=password))) as z:
                return {name: z.read(name) for name in z.namelist()}
        every = parts({"mode": "every", "every": 2})
        self.assertEqual(list(every), ["Parte 01 - paginas 1-2.pdf", "Parte 02 - paginas 3-4.pdf",
                                       "Parte 03 - pagina 5.pdf"])
        self.assertEqual([contents(p) for p in every.values()], [["Uno", "Dos"], ["Tres", "Cuatro"], ["Cinco"]])
        ranges = parts({"mode": "ranges", "ranges": "1-2; 5, 3"})
        self.assertEqual(list(ranges), ["Parte 01 - paginas 1-2.pdf", "Parte 02 - 2 paginas.pdf"])
        self.assertEqual(contents(ranges["Parte 02 - 2 paginas.pdf"]), ["Cinco", "Tres"])
        protected = process(data, "protect", {"password": "clave"})
        for piece in parts({"mode": "every", "every": 3}, "clave").values():
            with fitz.open("pdf", piece) as doc:
                self.assertTrue(doc.needs_pass)
                self.assertTrue(doc.authenticate("clave"))
        for bad in ({"mode": "every", "every": 5}, {"mode": "every", "every": 0}, {"mode": "every"},
                    {"mode": "ranges", "ranges": ""}, {"mode": "ranges", "ranges": "1-5"},
                    {"mode": "ranges", "ranges": "1-2; 7"}, {"mode": "otro"}):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                process(data, "split", bad)

    def test_merge_at_requested_position(self):
        a, b = pdf("Uno", "Dos", "Tres"), pdf("Nuevo A", "Nuevo B")
        self.assertEqual(contents(process(a, "merge", {"after": 0}, b)),
                         ["Nuevo A", "Nuevo B", "Uno", "Dos", "Tres"])
        self.assertEqual(contents(process(a, "merge", {"after": 1}, b)),
                         ["Uno", "Nuevo A", "Nuevo B", "Dos", "Tres"])
        self.assertEqual(contents(process(a, "merge", {"after": 3}, b)),
                         ["Uno", "Dos", "Tres", "Nuevo A", "Nuevo B"])
        for after in (-1, 4, "1", 1.5, True):
            with self.subTest(after=after), self.assertRaises(ValueError):
                process(a, "merge", {"after": after}, b)

    def test_rotate_relative_and_negative(self):
        data = pdf("Uno", "Dos", "Tres", "Cuatro", rotate=True)
        out = process(data, "rotate", {"range": "1-2,2,4", "degrees": -90})
        with fitz.open("pdf", out) as doc:
            self.assertEqual([p.rotation for p in doc], [270, 0, 180, 180])
        self.assertEqual(contents(data), contents(out))
        with fitz.open("pdf", process(out, "rotate", {"degrees": 450})) as doc:
            self.assertEqual([p.rotation for p in doc], [0, 90, 270, 270])

    def test_extract_preserves_editable_fields_and_empty_signature(self):
        with fitz.open("pdf", pdf("Uno", "Dos", "Tres")) as doc:
            for i, p in enumerate(doc):
                field = fitz.Widget()
                field.field_name = f"Campo{i}"
                field.rect = fitz.Rect(20, 70, 180, 100)
                field.field_type = fitz.PDF_WIDGET_TYPE_TEXT if i < 2 else fitz.PDF_WIDGET_TYPE_SIGNATURE
                if i < 2:
                    field.field_value = f"Valor{i}"
                p.add_widget(field)
            original = doc.tobytes()
        extracted = process(original, "extract", {"range": "2-3"})
        with fitz.open("pdf", extracted) as out:
            self.assertEqual(out.is_form_pdf, 2)
            self.assertEqual(next(out[0].widgets()).field_value, "Valor1")
            self.assertFalse(next(out[1].widgets()).is_signed)
        encrypted = process(original, "protect", {"password": "clave"})
        with self.assertRaisesRegex(ValueError, "cifrado"):
            process(encrypted, "extract", {"range": "1"}, password="clave")

    def test_footer_on_rotated_and_cropped_pages(self):
        data = pdf("Uno", "Dos", "Tres", "Cuatro", rotate=True)
        for position in ("left", "center", "right"):
            options = {"range": "", "start": 17, "position": position}
            with self.subTest(position=position), fitz.open("pdf", process(data, "number", options)) as doc:
                for n, p in enumerate(doc, 17):
                    box = p.search_for(str(n))[0] * p.rotation_matrix
                    self.assertTrue(p.rect.contains(box))
                    self.assertLess(p.rect.height - box.y1, 24)
                    if position == "left":
                        self.assertLess(box.x0, 35)
                    elif position == "center":
                        self.assertAlmostEqual(box.x0 + box.x1, p.rect.width, delta=.5)
                    else:
                        self.assertLess(p.rect.width - box.x1, 35)
        only = process(data, "number", {"range": "1,3", "start": 41})
        self.assertEqual(contents(only), ["Uno\n41", "Dos", "Tres\n42", "Cuatro"])

    def test_header_and_footer_on_rotated_and_cropped_pages(self):
        data = pdf("Uno", "Dos", "Tres", "Cuatro", rotate=True)
        opts = {"range": "1-3", "header": "Sección de Evaluación – ESCOFFAA",
                "footer": "Página {pagina} de {total} · {fecha}", "align": "center", "date": "16/12/2026"}
        with fitz.open("pdf", process(data, "headerfooter", opts)) as doc:
            for i, p in enumerate(doc):
                if i == 3:
                    self.assertEqual(p.get_text().strip(), "Cuatro")
                    continue
                self.assertEqual(p.rotation, 90 * i)
                head = p.search_for(opts["header"])
                foot = p.search_for(f"Página {i + 1} de 4 · 16/12/2026")
                self.assertEqual(len(head), 1)
                self.assertEqual(len(foot), 1)
                top, bottom = head[0] * p.rotation_matrix, foot[0] * p.rotation_matrix
                for box in (top, bottom):
                    self.assertTrue(p.rect.contains(box))
                    self.assertAlmostEqual(box.x0 + box.x1, p.rect.width, delta=1)
                self.assertLess(top.y1, 40)
                self.assertLess(p.rect.height - bottom.y1, 24)
        for align in ("left", "right"):
            with self.subTest(align=align), fitz.open(
                    "pdf", process(data, "headerfooter", {"footer": "{pagina}", "align": align})) as doc:
                for n, p in enumerate(doc, 1):
                    box = p.search_for(str(n))[-1] * p.rotation_matrix
                    if align == "left":
                        self.assertLess(box.x0, 35)
                    else:
                        self.assertLess(p.rect.width - box.x1, 35)
        for bad in ({}, {"header": "  "}, {"header": "x", "align": "top"}, {"footer": 3},
                    {"header": "x" * 201}):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                process(data, "headerfooter", bad)

    def test_redact_removes_text_image_pixels_and_metadata(self):
        stream = io.BytesIO()
        Image.new("RGB", (400, 100), (200, 30, 30)).save(stream, "PNG")
        with fitz.open() as doc:
            p = doc.new_page(width=500, height=400)
            p.insert_image(fitz.Rect(40, 60, 440, 160), stream=stream.getvalue())
            p.insert_text((50, 100), "Titular: Juan Pérez, DNI 45678912", fontsize=12)
            p.insert_text((50, 200), "Correo juan.perez@ejemplo.pe y texto que queda", fontsize=12)
            p.insert_text((50, 230), "JUAN PÉREZ firma conforme", fontsize=12)
            doc.new_page(width=500, height=400).insert_text((50, 100), "Juan Pérez en la página 2", fontsize=12)
            doc.set_metadata({"title": "Informe de Juan Pérez", "author": "Mesa de partes"})
            doc.set_toc([[1, "Datos de Juan Pérez", 1], [1, "Anexo", 2]])
            data = doc.tobytes()
        out = process(data, "redact", {"range": "1", "terms": ["  juan   pérez "], "patterns": ["dni", "email"]})
        with fitz.open("pdf", out) as doc:
            first = doc[0]
            text = first.get_text()
            for gone in ("Juan", "JUAN", "45678912", "@ejemplo"):
                self.assertNotIn(gone, text)
                self.assertNotIn(gone.encode(), first.read_contents())
            for kept in ("Titular:", "texto que queda", "firma conforme"):
                self.assertIn(kept, text)
            self.assertIn("Juan Pérez", doc[1].get_text())
            self.assertEqual(doc.metadata["title"], "Informe de █████")
            self.assertEqual(doc.metadata["author"], "Mesa de partes")
            self.assertEqual([e[1] for e in doc.get_toc()], ["Datos de █████", "Anexo"])
            # Los píxeles de la imagen bajo el tachado se borran, no solo se tapan.
            xref = first.get_images()[0][0]
            pix = fitz.Pixmap(doc, xref)
            box = first.search_for("Titular:")[0]
            sample = pix.pixel(int((box.x1 + 30 - 40) / 400 * pix.width), int((box.y0 + box.y1) / 2 - 60) * pix.height // 100)
            self.assertEqual(sample[:3], (255, 255, 255))
            self.assertEqual(pix.pixel(5, 5)[:3], (200, 30, 30))

    def test_highlight_with_note_survives_reopening(self):
        data = pdf("Plazo de entrega: 15 días", "Sin coincidencias", "PLAZO vencido")
        opts = {"range": "1-3", "terms": ["plazo"], "color": "green",
                "note": "Revisar con logística", "author": "Fernando"}
        with fitz.open("pdf", process(data, "highlight", opts)) as doc:
            counts = [len(list(p.annots(types=[fitz.PDF_ANNOT_HIGHLIGHT]))) for p in doc]
            self.assertEqual(counts, [1, 0, 1])
            first = doc[0]
            annot = next(first.annots())
            self.assertEqual(annot.info["content"], "Revisar con logística")
            self.assertEqual(annot.info["title"], "Fernando")
            self.assertEqual(tuple(round(c, 2) for c in annot.colors["stroke"]), (.55, .9, .45))
            self.assertTrue(annot.rect.intersects(first.search_for("Plazo")[0]))
            # El texto sigue siendo texto: resaltar no lo altera.
            self.assertEqual(doc[0].get_text().strip(), "Plazo de entrega: 15 días")
        for bad in ({}, {"terms": ["x"]}, {"terms": ["plazo"], "color": "red"},
                    {"terms": ["plazo"], "note": "n" * 501}, {"terms": "plazo"}):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                process(data, "highlight", bad)
        with self.assertRaisesRegex(ValueError, "No se encontró"):
            process(data, "highlight", {"terms": ["plazo"], "range": "2"})

    def test_redact_refuses_what_it_cannot_remove(self):
        data = pdf("Uno", "Dos")
        for bad in ({}, {"terms": []}, {"terms": "Uno"}, {"terms": ["x"]}, {"terms": ["a" * 101]},
                    {"patterns": ["telefono"]}, {"terms": [3]}):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                process(data, "redact", bad)
        with self.assertRaisesRegex(ValueError, "No se encontró"):
            process(data, "redact", {"terms": ["Siete"]})
        with fitz.open() as doc:
            page = doc.new_page()
            field = fitz.Widget()
            field.field_name, field.field_type = "nombre", fitz.PDF_WIDGET_TYPE_TEXT
            field.rect, field.field_value = fitz.Rect(50, 50, 250, 80), "Juan Pérez"
            page.add_widget(field)
            page.insert_text((50, 120), "Juan Pérez", fontsize=12)
            form = doc.tobytes()
        with self.assertRaisesRegex(ValueError, "campo de formulario"):
            process(form, "redact", {"terms": ["Juan Pérez"]})

    def test_watermark_visible_center_and_opacity(self):
        data = pdf("Uno", "Dos", "Tres", "Cuatro", "Cinco", rotate=True)
        opts = {"range": "1-4", "text": "COPIA DE REVISIÓN", "opacity": .25}
        with fitz.open("pdf", process(data, "watermark", opts)) as doc:
            for i, p in enumerate(doc):
                if i == 4:
                    self.assertEqual(p.get_text().strip(), "Cinco")
                    continue
                self.assertEqual(p.rotation, 90 * i)
                spans = [s for b in p.get_text("dict")["blocks"]
                         for line in b["lines"] for s in line["spans"]]
                mark = next(s for s in spans if s["text"] == opts["text"])
                self.assertAlmostEqual(mark["alpha"], 64, delta=1)
                box = fitz.Rect(mark["bbox"]) * p.rotation_matrix
                self.assertTrue(p.rect.contains(box))
                self.assertAlmostEqual(box.x0 + box.x1, p.rect.width, delta=1)
                self.assertAlmostEqual(box.y0 + box.y1, p.rect.height, delta=1)
                self.assertGreater(p.get_pixmap().color_count(), 2)

    def test_compression_preserves_text_vectors_and_color(self):
        data = illustrated()
        compact = process(data, "compress", {})
        self.assertLess(len(compact), len(data))
        with fitz.open("pdf", compact) as doc:
            p = doc[0]
            self.assertEqual(p.get_text().strip(), "Texto digital")
            self.assertEqual(len(p.get_drawings()), 1)
            self.assertLess(p.get_images()[0][2], 1200)
            red, green, blue = p.get_pixmap().pixel(42, 49)
            self.assertGreater(red, 240)
            self.assertLess(max(green, blue), 15)
        small = pdf("Texto")
        self.assertLessEqual(len(process(small, "compress", {})), len(small))

    def test_compression_to_a_target_size(self):
        import random
        rnd = random.Random(7)
        with fitz.open() as doc:
            for n in range(3):
                # Un escaneo de 300 ppp con textura, que JPEG no puede comprimir mucho.
                scan = Image.effect_noise((620, 877), 40).convert("RGB").resize((2480, 3508))
                scan.paste((rnd.randrange(256), 40, 40), (200, 200, 900, 500))
                stream = io.BytesIO()
                scan.save(stream, "JPEG", quality=95)
                page = doc.new_page(width=595, height=842)
                page.insert_image(page.rect, stream=stream.getvalue())
                page.insert_text((60, 100), f"Hoja {n + 1}", fontsize=20)
            data = doc.tobytes()
        self.assertGreater(len(data), 3 * 1024 * 1024)
        small = process(data, "compress", {"target_kb": 1024})
        self.assertLessEqual(len(small), 1024 * 1024)
        with fitz.open("pdf", small) as doc:
            self.assertEqual(doc[2].get_text().strip(), "Hoja 3")
            # Nunca baja de 96 ppp: 595 pt de ancho son 8,26 pulgadas.
            self.assertGreaterEqual(doc[0].get_images()[0][2], 790)
        # Si no entra ni a 96 ppp, entrega lo más pequeño que logró.
        tiny = process(data, "compress", {"target_kb": 60})
        self.assertLess(len(tiny), len(small))
        self.assertGreater(len(tiny), 60 * 1024)
        # Un PDF solo de texto no cambia por pedir un tamaño.
        text = pdf("Texto")
        self.assertLessEqual(len(process(text, "compress", {"target_kb": 1})), len(text))
        for bad in (-1, "2", 2.5):
            with self.assertRaises(ValueError):
                process(data, "compress", {"target_kb": bad})

    def test_compare_text_lines_extra_pages_and_truncation(self):
        before = pdf("Línea A\nAnterior", "Sin cambio")
        after = pdf("Línea A\nVersión nueva", "Sin   cambio", "Más páginas")
        result = process(before, "compare", {}, after)
        self.assertEqual((result["total"], result["truncated"]), (3, False))
        first, spacing, extra = result["pages"]
        self.assertEqual((first["number"], first["removed"], first["added"]), (1, ["Anterior"], ["Versión nueva"]))
        # Los espacios no cuentan como cambio de texto, pero la línea se ve distinta.
        self.assertEqual((spacing["number"], spacing["removed"], spacing["added"]), (2, [], []))
        self.assertTrue(spacing["zones"])
        self.assertEqual((extra["number"], extra["added"], extra["zones"]), (3, ["Más páginas"], []))
        self.assertNotIn("before", extra)
        self.assertEqual(process(after, "compare", {}, after)["total"], 0)
        self.assertEqual(process(after, "compare", {}, before)["pages"][-1]["removed"], ["Más páginas"])
        with fitz.open() as many:
            page = many.new_page(width=450, height=2100)
            page.insert_text((20, 30), "\n".join(f"Fila {n}" for n in range(130)))
            changes = process(pdf(""), "compare", {}, many.tobytes())
        self.assertTrue(changes["truncated"])
        self.assertEqual(changes["total"], 1)
        self.assertEqual(len(changes["pages"][0]["added"]), 100)

    def test_compare_marks_what_changed_without_text(self):
        def contract(stamp):
            with fitz.open() as doc:
                page = doc.new_page(width=595, height=842)
                page.insert_text((60, 100), "Contrato de servicios")
                if stamp:
                    # Un sello o una firma escaneada: cambia el aspecto, no el texto.
                    page.draw_circle((450, 700), 40, color=(0, 0, 1), fill=(0, 0, 1))
                return doc.tobytes()
        result = process(contract(False), "compare", {}, contract(True))
        [page] = result["pages"]
        self.assertEqual((page["added"], page["removed"]), ([], []))
        [(x0, y0, x1, y1)] = page["zones"]
        # El sello está alrededor de (450, 700) en una hoja de 595 × 842.
        self.assertTrue(x0 < 450 / 595 < x1 and y0 < 700 / 842 < y1)
        self.assertLess((x1 - x0) * (y1 - y0), 0.05)
        for view in (page["before"], page["after"]):
            self.assertTrue(view.startswith("data:image/jpeg;base64,"))
        self.assertEqual(process(contract(True), "compare", {}, contract(True))["total"], 0)
        # Páginas de distinto tamaño: toda la hoja cuenta como cambio.
        with fitz.open() as wide:
            wide.new_page(width=842, height=595).insert_text((60, 100), "Contrato de servicios")
            other = process(contract(False), "compare", {}, wide.tobytes())
        self.assertEqual(other["pages"][0]["zones"], [[0, 0, 1, 1]])

    def test_outline_read_and_write(self):
        data = pdf("Portada", "Capítulo 1", "Sección 1.1", "Capítulo 2")
        self.assertEqual(process(data, "outline-read", {}), {"entries": []})
        entries = [{"level": 1, "title": "  Capítulo   1 ", "page": 2}, {"level": 2, "title": "Sección 1.1", "page": 3},
                   {"level": 1, "title": "Capítulo 2", "page": 4}]
        out = process(data, "outline", {"entries": entries})
        with fitz.open("pdf", out) as doc:
            self.assertEqual(doc.get_toc(), [[1, "Capítulo 1", 2], [2, "Sección 1.1", 3], [1, "Capítulo 2", 4]])
            self.assertEqual(doc[1].get_text().strip(), "Capítulo 1")
        self.assertEqual(process(out, "outline-read", {})["entries"][1], {"level": 2, "title": "Sección 1.1", "page": 3})
        # Un índice vacío quita los marcadores.
        with fitz.open("pdf", process(out, "outline", {"entries": []})) as doc:
            self.assertEqual(doc.get_toc(), [])
        for bad in ([{"level": 2, "title": "Sin padre", "page": 1}], [{"level": 1, "title": " ", "page": 1}],
                    [{"level": 1, "title": "Fuera", "page": 9}], [{"level": 1, "title": "x" * 201, "page": 1}],
                    "nada", [{"level": 1, "title": "x", "page": 1}] * 501):
            with self.assertRaises(ValueError):
                process(data, "outline", {"entries": bad})
        # Un PDF protegido conserva su contraseña.
        protected = process(data, "protect", {"password": "clave"})
        with fitz.open("pdf", process(protected, "outline", {"entries": entries[:1]}, None, "clave")) as doc:
            self.assertTrue(doc.needs_pass)
            doc.authenticate("clave")
            self.assertEqual(doc.get_toc(), [[1, "Capítulo 1", 2]])

    def test_protect_preserve_encryption_and_reject_wrong_password(self):
        original = pdf("Pública", "Segunda")
        password = "Segura-Árbol-2026"
        protected = process(original, "protect", {"password": password})
        for action, options, other in [
            ("rotate", {"degrees": 180}, None), ("extract", {"range": "1"}, None),
            ("watermark", {"text": "COPIA"}, None), ("number", {}, None),
            ("merge", {}, pdf("Anexo")), ("compress", {}, None),
        ]:
            with self.subTest(action=action):
                out = process(protected, action, options, other, password)
                with fitz.open("pdf", out) as doc:
                    self.assertTrue(doc.needs_pass)
                    self.assertFalse(doc.authenticate("incorrecta"))
                    self.assertTrue(doc.authenticate(password))
                    self.assertIn("256-bit AES", doc.metadata["encryption"])
                    self.assertIn("Pública", doc[0].get_text())
        self.assertEqual(process(protected, "compare", {}, original, password)["total"], 0)
        with self.assertRaisesRegex(ValueError, "contraseña"):
            process(protected, "rotate", {"degrees": 90}, password="incorrecta")
        with self.assertRaisesRegex(ValueError, "cifrado"):
            process(original, "merge", {}, protected)
        with self.assertRaisesRegex(ValueError, "cifrado"):
            process(protected, "protect", {"password": "otra"}, password=password)

    def test_owner_permissions_and_signature(self):
        with fitz.open("pdf", pdf("Original")) as doc:
            protected = doc.tobytes(encryption=fitz.PDF_ENCRYPT_AES_256, owner_pw="autor",
                                    user_pw="lector", permissions=fitz.PDF_PERM_PRINT)
            doc.xref_set_key(doc.pdf_catalog(), "Perms", "<</DocMDP <</Type /Sig>>>>")
            signed = doc.tobytes()
        with self.assertRaisesRegex(ValueError, "propietario"):
            process(protected, "number", {}, password="lector")
        numbered = process(protected, "number", {}, password="autor")
        with fitz.open("pdf", numbered) as doc:
            self.assertTrue(doc.authenticate("lector"))
            self.assertFalse(doc.permissions & fitz.PDF_PERM_MODIFY)
            self.assertIn("Original", doc[0].get_text())
        with self.assertRaisesRegex(ValueError, "firma"):
            process(signed, "number", {})
        with self.assertRaisesRegex(ValueError, "firma"):
            process(pdf("Primero"), "merge", {}, signed)

    def test_invalid_options(self):
        data = pdf("Uno", "Dos")
        for action, options in [
            ("extract", {"range": "0"}), ("extract", {"range": "1-3"}),
            ("extract", {"range": "2-1"}), ("extract", {"range": "1,"}),
            ("rotate", {"degrees": 45}), ("rotate", {"degrees": "90"}),
            ("number", {"position": "invalid"}), ("number", {"start": True}),
            ("watermark", {"text": "   "}), ("watermark", {"text": "x", "opacity": .9}),
            ("protect", {"password": "  "}), ("protect", {"password": "a" * 41}),
            ("merge", {}), ("compare", {}), ("not_supported", {}),
        ]:
            with self.subTest(action=action, options=options), self.assertRaises(ValueError):
                process(data, action, options)
        with self.assertRaises(ValueError):
            process(data, "merge", {}, b"not a PDF")
        with self.assertRaises(ValueError):
            process(b"%PDF-1.7\ninvalid", "number", {})


if __name__ == "__main__":
    unittest.main()
