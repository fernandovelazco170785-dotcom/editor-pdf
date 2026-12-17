"""Pruebas de scan_photos: python -m unittest tests.test_scan_photos -v"""

import io
import unittest

import cv2 as cv
import numpy as np
import pymupdf as fitz
from PIL import Image

import scan_photos

CORNERS = ((420, 130), (1230, 190), (1290, 1090), (360, 1040))


def photo(corners=CORNERS, background=60, size=(1600, 1200), fmt="JPEG", exif=None):
    """Foto simulada: una hoja con renglones, inclinada sobre una mesa con sombra."""
    w, h = size
    sheet = np.full((1123, 794, 3), 245, np.uint8)
    for y in range(120, 1000, 40):
        cv.line(sheet, (80, y), (700, y), (30, 30, 30), 6)
    matrix = cv.getPerspectiveTransform(np.float32([[0, 0], [793, 0], [793, 1122], [0, 1122]]), np.float32(corners))
    image = np.empty((h, w, 3), np.uint8)
    image[:] = np.linspace(background, background + 40, w)[None, :, None].astype(np.uint8)
    warped = cv.warpPerspective(sheet, matrix, (w, h))
    mask = cv.warpPerspective(np.full((1123, 794), 255, np.uint8), matrix, (w, h)) > 0
    image[mask] = warped[mask]
    image = (image * np.linspace(0.75, 1, w)[None, :, None]).astype(np.uint8)
    out = io.BytesIO()
    Image.fromarray(image).save(out, fmt, **({"exif": exif} if exif else {}))
    return out.getvalue()


class TestScanPhotos(unittest.TestCase):
    def test_finds_the_four_corners_of_the_sheet(self):
        corners = scan_photos.find_page(scan_photos.load(photo()))
        self.assertIsNotNone(corners)
        self.assertLess(np.abs(corners - np.float32(CORNERS)).max(), 12)

    def test_light_table_never_gives_a_wrong_crop(self):
        for background in (20, 120, 160, 190, 220):
            corners = scan_photos.find_page(scan_photos.load(photo(background=background)))
            # Recortar bien o no recortar; nunca recortar otra cosa.
            if corners is not None:
                self.assertLess(np.abs(corners - np.float32(CORNERS)).max(), 15, background)
        self.assertIsNotNone(scan_photos.find_page(scan_photos.load(photo(background=160))))

    def test_flattened_sheet_is_white_with_dark_lines(self):
        image, found = scan_photos.prepare(photo(), "bw")
        self.assertTrue(found)
        self.assertEqual(set(np.unique(image)) - {0, 255}, set())
        # Papel blanco a pesar de la sombra, con renglones negros y sin la mesa alrededor.
        self.assertGreater((image == 255).mean(), 0.75)
        self.assertGreater((image == 0).mean(), 0.03)
        border = np.concatenate([image[:8].ravel(), image[-8:].ravel(), image[:, :8].ravel(), image[:, -8:].ravel()])
        self.assertGreater((border == 255).mean(), 0.9)

    def test_modes(self):
        raw = photo()
        color, _ = scan_photos.prepare(raw, "color")
        gray, _ = scan_photos.prepare(raw, "gray")
        original, _ = scan_photos.prepare(raw, "original")
        self.assertEqual(color.ndim, 3)
        self.assertEqual(gray.ndim, 2)
        # Limpiar aclara el papel con sombra.
        self.assertGreater(gray.mean(), original.mean() + 15)
        with self.assertRaises(ValueError):
            scan_photos.prepare(raw, "sepia")

    def test_photo_without_a_sheet_is_kept_whole(self):
        rng = np.random.default_rng(1)
        noise = rng.integers(0, 255, (600, 800, 3), dtype=np.uint8)
        out = io.BytesIO()
        Image.fromarray(noise).save(out, "PNG")
        image, found = scan_photos.prepare(out.getvalue(), "original")
        self.assertFalse(found)
        self.assertEqual(image.shape[:2], (600, 800))

    def test_cropping_can_be_turned_off(self):
        image, found = scan_photos.prepare(photo(), "original", crop=False)
        self.assertFalse(found)
        self.assertEqual(image.shape[:2], (1200, 1600))

    def test_exif_orientation_is_applied(self):
        exif = Image.Exif()
        exif[0x0112] = 6  # Girada 90° como la guarda un celular en vertical.
        rgb = scan_photos.load(photo(exif=exif))
        self.assertEqual(rgb.shape[:2], (1600, 1200))

    def test_pdf_has_one_page_per_photo_in_order(self):
        pdf = scan_photos.photos_to_pdf([photo(), photo(background=90)], {"mode": "gray", "size": "a4"})
        with fitz.open("pdf", pdf) as doc:
            self.assertEqual(len(doc), 2)
            self.assertAlmostEqual(doc[0].rect.width, 595.276, 1)
            self.assertEqual(len(doc[0].get_images()), 1)
        with fitz.open("pdf", scan_photos.photos_to_pdf([photo()], {"size": "letter"})) as doc:
            self.assertEqual(round(doc[0].rect.height), 792)
        with fitz.open("pdf", scan_photos.photos_to_pdf([photo()], {"size": "fit", "crop": False})) as doc:
            self.assertEqual(round(doc[0].rect.width), round(1600 * 72 / 200))

    def test_rejects_other_files(self):
        with self.assertRaises(ValueError):
            scan_photos.photos_to_pdf([b"%PDF-1.7 no es una foto"], {})
        with self.assertRaises(ValueError):
            scan_photos.photos_to_pdf([], {})
        gif = io.BytesIO()
        Image.new("RGB", (10, 10)).save(gif, "GIF")
        with self.assertRaises(ValueError):
            scan_photos.photos_to_pdf([gif.getvalue()], {})
        with self.assertRaises(ValueError):
            scan_photos.photos_to_pdf([photo()], {"size": "A3"})


if __name__ == "__main__":
    unittest.main()
