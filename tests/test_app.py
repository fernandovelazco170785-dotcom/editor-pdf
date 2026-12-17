"""Full HTTP request/response tests using real PDF bytes and real rendering."""

import base64
import io
import json
import unittest

import pymupdf as fitz
from PIL import Image, ImageChops

from app import app
import motor


def _source(count=1, *, encrypted=False, scan=False):
    with fitz.open() as source:
        for number in range(1, count + 1):
            page = source.new_page(width=440, height=300)
            page.draw_rect(page.rect, color=None, fill=(.95, .97, 1))
            page.insert_text((30, 62), f"Informe anterior {number}", fontsize=22)
            page.insert_text((30, 130), f"Texto que queda {number}", fontsize=14)
        if encrypted:
            return source.tobytes(encryption=fitz.PDF_ENCRYPT_AES_256, owner_pw="autor",
                                  user_pw="lector", permissions=fitz.PDF_PERM_PRINT)
        if scan:
            with fitz.open() as scanned:
                p = scanned.new_page(width=440, height=300)
                p.insert_image(p.rect, pixmap=source[0].get_pixmap(dpi=216))
                return scanned.tobytes(deflate=True)
        return source.tobytes()


def _text(text, **overrides):
    block = dict(kind="text", id="added", x=30, y=170, w=375, h=50, font="Arial",
                 size=16, bold=False, italic=False, underline=False, strike=False,
                 lineHeight=1.2, letterSpacing=0, color="#1d405a", align="left")
    block.update(overrides)
    block.update(text=text, lines=text.split("\n"))
    return block


def _page(src=0, hidden=(), items=()):
    return dict(src=src, hidden=list(hidden), items=list(items), w=440, h=300)


class TestEditorAPI(unittest.TestCase):
    def setUp(self):
        self.client = app.test_client()
        self.headers = {"X-Pliego": "1"}

    def request_api(self, route, status=200, **kwargs):
        response = self.client.post("/api/" + route, headers=self.headers, **kwargs)
        self.assertEqual(response.status_code, status, response.get_json(silent=True))
        self.assertEqual(response.headers.get("Cache-Control"), "no-store")
        return response

    def load(self, data=None, password="", status=200):
        form = (dict(kind="blank") if data is None else
                dict(file=(io.BytesIO(data), "Prueba.pdf"), password=password))
        result = self.request_api("open", status, data=form).get_json()
        if status == 200:
            self.addCleanup(self.request_api, "close", 204, json={"key": result["key"]})
        return result

    def export(self, key, pages, status=200):
        res = self.request_api("export", status, json=dict(key=key, pages=pages))
        if status == 200:
            self.assertEqual(res.mimetype, "application/pdf")
        return res.data

    def render(self, key, page, preview=True):
        res = self.request_api("render", json=dict(key=key, page=page, scale=2, preview=preview))
        self.assertEqual(res.mimetype, "image/png")
        return Image.open(io.BytesIO(res.data)).convert("RGB")

    def test_tools_apply_revisions_and_recovery(self):
        original = self.load(_source(2))
        def rotate(pages, status):
            data = dict(key=original["key"], action="rotate", current="0", apply="1",
                        options=json.dumps(dict(degrees=90, range=pages)),
                        pages=(io.BytesIO(json.dumps([_page(), _page(1)]).encode()), "pages"))
            return self.request_api("tools", status, data=data).get_json()

        rotate("3", 422)
        result = rotate("2", 200)
        self.assertEqual(result["focus"], 1)
        revision = result["document"]
        self.assertNotEqual(revision["key"], original["key"])
        self.assertEqual(revision["pages"][1]["w"], 300)
        with fitz.open("pdf", self.export(original["key"], [_page(), _page(1)])) as d:
            self.assertEqual(d[1].rotation, 0)
        with fitz.open("pdf", self.export(revision["key"], [_page(), _page(1)])) as d:
            self.assertEqual(d[1].rotation, 90)
        keys = [original["key"], revision["key"]]
        self.request_api("ping", 204, json={"keys": keys})
        self.request_api("close", 204, json={"keys": keys})
        for key in keys:
            self.request_api("original", 410, json={"key": key})

    def test_highlight_kept_after_editing_and_exporting(self):
        original = self.load(_source(1))
        data = dict(key=original["key"], action="highlight", current="0", apply="1",
                    options=json.dumps(dict(terms=["Texto que queda"], note="Ver anexo")),
                    pages=(io.BytesIO(json.dumps([_page()]).encode()), "pages"))
        revision = self.request_api("tools", data=data).get_json()["document"]
        self.addCleanup(self.request_api, "close", 204, json={"key": revision["key"]})
        edited = _page(items=[_text("Nota añadida")])
        with fitz.open("pdf", self.export(revision["key"], [edited])) as d:
            marks = list(d[0].annots(types=[fitz.PDF_ANNOT_HIGHLIGHT]))
            self.assertEqual(len(marks), 1)
            self.assertEqual(marks[0].info["content"], "Ver anexo")
            self.assertIn("Nota añadida", d[0].get_text())

    def test_split_downloads_zip_without_new_revision(self):
        import zipfile
        original = self.load(_source(3))
        data = dict(key=original["key"], action="split", current="0", apply="1",
                    options=json.dumps(dict(mode="every", every=1)),
                    pages=(io.BytesIO(json.dumps([_page(), _page(1), _page(2)]).encode()), "pages"))
        res = self.request_api("tools", data=data)
        self.assertEqual(res.mimetype, "application/zip")
        with zipfile.ZipFile(io.BytesIO(res.data)) as z:
            self.assertEqual(len(z.namelist()), 3)
            with fitz.open("pdf", z.read(z.namelist()[1])) as part:
                self.assertIn("Informe anterior 2", part[0].get_text())

    def test_photos_replace_a_blank_pdf_or_are_inserted(self):
        from tests.test_scan_photos import photo
        shots = lambda: [(io.BytesIO(photo()), "uno.jpg"), (io.BytesIO(photo(background=90)), "dos.jpg")]
        blank = self.load()
        page = dict(src=0, hidden=[], items=[], w=blank["pages"][0]["w"], h=blank["pages"][0]["h"])
        data = dict(key=blank["key"], action="photos", current="0", apply="1", photo=shots(),
                    options=json.dumps(dict(mode="bw", size="a4", after=1)),
                    pages=(io.BytesIO(json.dumps([page]).encode()), "pages"))
        revision = self.request_api("tools", data=data).get_json()["document"]
        self.addCleanup(self.request_api, "close", 204, json={"key": revision["key"]})
        self.assertEqual(len(revision["pages"]), 2)
        original = self.load(_source(3))
        data = dict(key=original["key"], action="photos", current="0", apply="1", photo=shots(),
                    options=json.dumps(dict(mode="color", after=1)),
                    pages=(io.BytesIO(json.dumps([_page(), _page(1), _page(2)]).encode()), "pages"))
        revision = self.request_api("tools", data=data).get_json()["document"]
        self.addCleanup(self.request_api, "close", 204, json={"key": revision["key"]})
        self.assertEqual(len(revision["pages"]), 5)
        self.assertTrue(revision["pages"][1]["hasImages"])
        self.assertTrue(revision["pages"][3]["blocks"])
        data.update(photo=[(io.BytesIO(b"no es una foto"), "x.jpg")],
                    pages=(io.BytesIO(json.dumps([_page(), _page(1), _page(2)]).encode()), "pages"))
        self.request_api("tools", 422, data=data)

    def test_new_scan_on_copy_of_empty_page(self):
        original = self.load()
        with fitz.open() as doc:
            p = doc.new_page(width=360, height=90)
            p.insert_text((20, 51), "Informe de enero", fontsize=32)
            image = base64.b64encode(p.get_pixmap(dpi=180).tobytes("png")).decode()
        added = dict(kind="image", x=25, y=50, w=360, h=90, data="data:image/png;base64," + image)
        request = dict(key=original["key"], pages=[dict(src=0, duplicate=True, items=[added])])
        result = self.request_api("ocr-images", json=request).get_json()
        revision = result["document"]
        self.addCleanup(self.request_api, "close", 204, json={"key": revision["key"]})
        src, = result["sources"]
        self.assertNotEqual(src, 0)
        self.assertTrue(revision["pages"][0]["blank"])
        self.assertFalse(revision["pages"][src]["blank"])
        recognized = self.request_api("ocr", json=dict(key=revision["key"], src=src)).get_json()
        self.assertEqual([b["text"] for b in recognized["blocks"]], ["Informe de enero"])
        with fitz.open("pdf", self.export(revision["key"], [_page(), dict(_page(src), ocr="spa+eng")])) as d:
            self.assertFalse(d[0].get_image_info())
            self.assertEqual(d[1].get_text().strip(), "Informe de enero")

    def test_round_trip_replace_add_and_delete(self):
        data = _source()
        doc = self.load(data)
        key = doc["key"]
        self.assertFalse(doc["protected"])
        self.assertIn("Arial", doc["fonts"])
        self.assertEqual(self.export(key, [_page()]), data)
        title, body = doc["pages"][0]["blocks"]
        self.assertNotIn("_rects", title)
        change = _text("Edición actualizada", id=title["id"], x=title["x"], y=title["y"],
                       size=title["size"], bold=True)
        added = _text("Línea añadida\nSegunda línea", italic=True, underline=True)
        page = _page(hidden=[title["id"]], items=[change, added])
        base = self.render(key, page, preview=False)
        preview = self.render(key, page)
        self.assertIsNotNone(ImageChops.difference(base, preview).getbbox())
        saved = self.export(key, [page])
        with fitz.open("pdf", saved) as result:
            text = result[0].get_text()
            self.assertNotIn(title["text"], text)
            self.assertIn(body["text"], text)
            self.assertIn(change["text"], text)
            self.assertIn(added["text"], text)
            pix = result[0].get_pixmap(matrix=fitz.Matrix(2, 2))
            actual = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
            self.assertIsNone(ImageChops.difference(preview, actual).getbbox())
        reopened = self.load(saved)
        blocks = reopened["pages"][0]["blocks"]
        edited = next(b for b in blocks if b["text"] == change["text"])
        deleted = self.export(reopened["key"], [_page(hidden=[edited["id"]])])
        with fitz.open("pdf", deleted) as result:
            self.assertNotIn(change["text"], result[0].get_text())
            self.assertIn(added["text"], result[0].get_text())
        self.assertEqual(self.request_api("original", json=dict(key=key)).data, data)

    def test_reorder_duplicate_insert_and_remove_pages(self):
        doc = self.load(_source(3))
        old = doc["pages"][2]["blocks"][0]
        pages = [_page(2), _page(None, items=[_text("Página insertada")]), _page(0),
                 _page(2, hidden=[old["id"]], items=[_text("Duplicado editado")])]
        with fitz.open("pdf", self.export(doc["key"], pages)) as result:
            self.assertEqual(len(result), 4)
            texts = [p.get_text() for p in result]
            self.assertIn(old["text"], texts[0])
            self.assertEqual(texts[1].strip(), "Página insertada")
            self.assertIn("Informe anterior 1", texts[2])
            self.assertNotIn(old["text"], texts[3])
            self.assertIn("Duplicado editado", texts[3])
            self.assertIn("Texto que queda 3", texts[3])
            self.assertNotIn("Informe anterior 2", "".join(texts))

    def test_move_form_fields_and_preserve_their_values(self):
        with fitz.open("pdf", _source(4)) as src:
            for i in (0, 2):
                w = fitz.Widget()
                w.field_name = f"Campo{i}"
                w.field_type = fitz.PDF_WIDGET_TYPE_TEXT
                w.field_value = f"Valor{i}"
                w.rect = fitz.Rect(25, 220, 200, 250)
                src[i].add_widget(w)
            key = self.load(src.tobytes())["key"]
        pages = [_page(2), _page(None), _page(0), _page(3)]
        with fitz.open("pdf", self.export(key, pages)) as result:
            self.assertEqual(result.is_form_pdf, 2)
            self.assertEqual(len(result), 4)
            self.assertEqual(next(result[0].widgets()).field_value, "Valor2")
            self.assertEqual(next(result[2].widgets()).field_value, "Valor0")
            self.assertIn("Informe anterior 4", result[3].get_text())
        self.export(key, pages + [_page(0)], status=422)
        self.export(key, pages[1:], status=422)

    def test_reject_signature_without_a_visible_widget(self):
        self.load(_source() + b"\n% /ByteRange [0 844 932 52]\n", status=422)

    def test_preserve_password_and_permissions(self):
        data = _source(encrypted=True)
        for pw in ("", "incorrecta", "lector"):
            self.assertIn("error", self.load(data, pw, status=401))
        doc = self.load(data, "autor")
        self.assertTrue(doc["protected"])
        title = doc["pages"][0]["blocks"][0]
        page = _page(hidden=[title["id"]], items=[_text("Edición protegida")])
        saved = self.export(doc["key"], [page])
        with fitz.open("pdf", saved) as result:
            self.assertTrue(result.needs_pass)
            self.assertFalse(result.authenticate("otra"))
            self.assertTrue(result.authenticate("lector"))
            self.assertFalse(result.permissions & fitz.PDF_PERM_MODIFY)
            self.assertIn("Edición protegida", result[0].get_text())
            self.assertNotIn(title["text"], result[0].get_text())
        self.load(saved, "lector", status=401)
        self.load(saved, "autor")

    def test_scan_edit_keeps_image_and_covers_only_selected_line(self):
        doc = self.load(_source(scan=True))
        key = doc["key"]
        self.assertEqual(doc["pages"][0]["blocks"], [])
        lines = self.request_api("ocr", json=dict(key=key, src=0)).get_json()["blocks"]
        title = lines[0]
        self.assertTrue(title["ocr"])
        self.assertNotIn("_masks", title)
        self.assertIn("Informe", title["text"])
        before = self.render(key, _page())
        page = _page(hidden=[title["id"]], items=[_text("Título del escaneo")])
        after = self.render(key, page)
        self.assertIsNone(ImageChops.difference(before, after).crop((0, 200, 880, 320)).getbbox())
        self.assertIsNotNone(ImageChops.difference(before, after).crop((0, 0, 880, 160)).getbbox())
        with fitz.open("pdf", self.export(key, [page])) as result:
            self.assertTrue(result[0].get_images())
            self.assertEqual(result[0].get_text().strip(), "Título del escaneo")
        with fitz.open("pdf", self.export(key, [dict(page, ocr="spa+eng")])) as result:
            text = result[0].get_text()
            self.assertIn("Título del escaneo", text)
            self.assertNotIn(title["text"], text)
            self.assertIn(lines[1]["text"], text)
            self.assertEqual([b["text"] for b in motor.extract(result[0])], ["Título del escaneo"])

    def test_new_document_image_and_highlight(self):
        doc = self.load()
        self.assertTrue(doc["pages"][0]["blank"])
        data = io.BytesIO()
        Image.new("RGB", (30, 30), "red").save(data, format="PNG")
        uri = "data:image/png;base64," + base64.b64encode(data.getvalue()).decode()
        image = dict(kind="image", x=30, y=10, w=50, h=50, data=uri)
        mark = dict(kind="mark", x=30, y=100, w=80, h=30, color="#ffff00")
        page = _page(items=[image, mark, _text("Documento nuevo")])
        result = self.render(doc["key"], page)
        self.assertEqual(result.getpixel((100, 60)), (255, 0, 0))
        self.assertLess(result.getpixel((100, 220))[2], 200)
        with fitz.open("pdf", self.export(doc["key"], [page])) as saved:
            self.assertEqual(len(saved[0].get_images()), 1)
            self.assertIn("Documento nuevo", saved[0].get_text())

    def test_invalid_requests_and_closed_session(self):
        self.assertEqual(self.client.post("/api/open").status_code, 403)
        self.assertEqual(self.client.post("/api/open", headers={
            **self.headers, "Origin": "https://example.org"}).status_code, 403)
        self.load(b"Esto no es un PDF", status=422)
        key = self.load(_source())["key"]
        for pages in ([], [_page(-1)], [_page(hidden=["missing"])],
                      [_page(items=[_text("x", color="bad")])]):
            self.export(key, pages, status=422)
        self.request_api("ocr", 422, json=dict(key=key, src=0))
        self.request_api("ping", 204, json=dict(key=key))
        self.request_api("close", 204, json=dict(key=key))
        self.request_api("original", 410, json=dict(key=key))
