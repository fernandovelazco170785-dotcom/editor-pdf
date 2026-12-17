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

    def test_capital_accent_in_the_middle(self):
        self.assertEqual(ocr_es.fix("Unica.", self.counts, "Son", "", "estructura"), "única.")
        self.assertEqual(ocr_es.fix("Unica", self.counts, "", "", "Comando"), "Única")
        self.assertEqual(ocr_es.fix("Unica", self.counts, "", "", "zona."), "Única")

    def test_accent_the_document_uses(self):
        counts = ocr_es.vocabulary(["Ejercicio de Práctica Profesional. La Práctica Profesional del alumno. "
                                    "Su Práctica Profesional. Esta semana practica natación."])
        self.assertEqual(ocr_es.fix("Practica", counts, "Profesional"), "Práctica")
        self.assertEqual(ocr_es.fix("practica", counts, "natación"), "practica")
        self.assertEqual(ocr_es.fix("Practica", counts, ""), "Practica")

    def test_last_word_looks_at_next_line(self):
        counts = ocr_es.vocabulary(["Práctica Profesional, Práctica Profesional y Práctica Profesional."])

        class Word:
            def __init__(self, text):
                self.text = text

        words = [Word("de"), Word("Practica")]
        ocr_es.fix_words(words, counts, "Profesional")
        self.assertEqual(words[1].text, "Práctica")

    def test_loose_tilde_is_a_dash(self):
        self.assertEqual(ocr_es.fix("~", self.counts, "EPG", "", "Armadas"), "—")
        self.assertEqual(ocr_es.fix("~", self.counts), "~")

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
