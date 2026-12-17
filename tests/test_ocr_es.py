"""Arreglos del OCR en español: solo los claros, con las palabras del mismo documento."""

import unittest

import ocr_es

TEXT = (
    "El ministerio y la esperanza de los alumnos. La disponibilidad de recursos en el "
    "comando general. Tráfico ilícito y minería ilegal. La extensión territorial es única. "
    "Las tareas siguientes y las consiguientes. Los alumnos limitar el apellido Alarcón."
)


class FixTest(unittest.TestCase):
    def setUp(self):
        # Sin diccionario: el documento mismo dice qué palabras existen.
        self.saved, ocr_es._dictionary = ocr_es._dictionary, {}
        self.counts = ocr_es.vocabulary([TEXT])

    def tearDown(self):
        ocr_es._dictionary = self.saved

    def fix(self, token, after=""):
        return ocr_es.fix(token, self.counts, after, token)

    def test_joined_words(self):
        self.assertEqual(self.fix("Esperanzay"), "Esperanza y")
        self.assertEqual(self.fix("alumnosy,"), "alumnos y,")
        self.assertEqual(self.fix("Ladisponibilidad"), "La disponibilidad")
        self.assertEqual(self.fix("Enel"), "En el")

    def test_misread_letters(self):
        self.assertEqual(self.fix("Genera!"), "General")
        self.assertEqual(self.fix("llícito"), "Ilícito")
        self.assertEqual(self.fix("llegal."), "Ilegal.")
        self.assertEqual(self.fix("ta"), "la")

    def test_lost_accents(self):
        self.assertEqual(self.fix("extension"), "extensión")
        self.assertEqual(self.fix("Unica"), "Única")

    def test_number_sign(self):
        self.assertEqual(self.fix("N”", "010-2026"), "N°")
        self.assertEqual(self.fix("N?2", "028"), "N°")
        self.assertEqual(self.fix("N”", "de"), "N”")

    def test_leaves_real_words(self):
        for word in ("consiguientes", "Alarcón", "delimitar", "Lamas", "ll.", "I.", "COU.", "(COU)",
                     "Yuyapichis", "ministerio", "¡Bien!"):
            self.assertEqual(self.fix(word), word)

    def test_exclamation_is_kept_when_opened(self):
        self.assertEqual(ocr_es.fix("Genera!", self.counts, "", "¡Genera!"), "Genera!")


if __name__ == "__main__":
    unittest.main()
