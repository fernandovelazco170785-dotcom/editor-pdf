"""Arreglos de lo que el OCR suele leer mal en un texto en español.

Solo cambia una palabra cuando el arreglo es claro: la palabra leída no existe (no está
en el diccionario ni se repite en el documento) y la corregida sí. Los arreglos son los
errores típicos del escáner:

- dos palabras pegadas: "Esperanzay" -> "Esperanza y", "Ladisponibilidad" -> "La disponibilidad";
- una "l" leída como "!" al final ("Genera!") o una "I" leída como "l" al comienzo ("llícito");
- la tilde que se pierde en "-ión" ("extension") o en una mayúscula ("Unica");
- "ta" por "la" y el signo de número leído como "N”" o "N?2".

El diccionario (pyspellchecker) es opcional: sin él, el documento mismo dice qué
palabras existen, porque una palabra mal leída casi siempre aparece bien en otro lado.
"""

from collections import Counter
import re

# Artículos que el OCR pega a la palabra siguiente ("Ladisponibilidad"). Otras palabras
# cortas no: "consiguientes" o "entender" son palabras de verdad.
_SHORT_START = ("del", "los", "las", "el", "la", "al")
# Pares de palabras cortas que el OCR junta.
_JOINED = {"enel", "enla", "enlos", "enlas", "dela", "delas", "delos", "conel", "conla", "porel", "porla"}
_SHORT_END = ("y",)
_ACCENT = str.maketrans("AEIOU", "ÁÉÍÓÚ")
_NUMBER_SIGN = {"N”", 'N"', "N?", "N?2", "N’", "N'", "Nº", "N*"}
_TOKEN = re.compile(r"([\"“”‘’'«(¿¡\[]*)(.*?)([\"“”‘’'».,;:)?!\]]*)")
_WORDS = re.compile(r"[a-záéíóúüñ]+")
_dictionary = None


def _words():
    """El diccionario de español, si está instalado; si no, uno vacío."""
    global _dictionary
    if _dictionary is None:
        try:
            from spellchecker import SpellChecker
            _dictionary = SpellChecker(language="es", distance=1).word_frequency.dictionary
        except Exception:  # noqa: BLE001 - sin diccionario se corrige solo con el documento
            _dictionary = {}
    return _dictionary


def vocabulary(texts):
    """Cuántas veces aparece cada palabra en el documento."""
    counts = Counter()
    for text in texts:
        counts.update(_WORDS.findall((text or "").lower()))
    return counts


def _score(word, counts):
    return counts[word] + (1000 if word in _words() else 0)


def _cased(model, text):
    if len(model) > 1 and model.isupper():
        return text.upper()
    if model[:1].isupper():
        return text[:1].upper() + text[1:]
    return text


def fix(token, counts, after="", line=""):
    """La palabra corregida, o la misma si no hay un arreglo claro."""
    if token in _NUMBER_SIGN and after[:1].isdigit():
        return "N°"
    lead, core, tail = _TOKEN.fullmatch(token).groups()
    if not core or not core.isalpha():
        return token
    lower = core.lower()
    # "!" pegado a una palabra, sin "¡" en el renglón: era una "l" ("Genera!" -> "General").
    if tail.startswith("!") and "¡" not in line and _score(lower + "l", counts) > _score(lower, counts):
        return lead + core + ("L" if core.isupper() else "l") + tail[1:]
    if lower == "ta":
        return lead + _cased(core, "la") + tail
    original = _score(lower, counts)
    if lower in _words() or len(core) < 3:
        return token
    options, splits = [], []
    if lower.startswith("ll") and len(core) >= 5:
        options.append(core[:1].translate(str.maketrans("lL", "II")) + core[1:])
    if lower.endswith("ion") and len(core) >= 5:
        options.append(core[:-3] + _cased(core[-3:], "ión"))
    if core[0] in "AEIOU" and core[1:].islower():
        options.append(core[0].translate(_ACCENT) + core[1:])
    # Dos palabras pegadas: se separan solo si la de verdad aparece suelta en el documento
    # (por lo menos tantas veces como pegada), así un apellido como "Alarcón" no se parte.
    for short in _SHORT_START:
        rest = lower[len(short):]
        if lower.startswith(short) and len(rest) >= 4:
            splits.append((core[:len(short)] + " " + core[len(short):], rest))
    if lower in _JOINED:
        cut = 3 if lower[:3] in ("con", "por") else 2
        splits.append((core[:cut] + " " + core[cut:], lower[cut:]))
    for short in _SHORT_END:
        rest = lower[:-len(short)]
        if lower.endswith(short) and len(rest) >= 4:
            splits.append((core[:-len(short)] + " " + core[-len(short):].lower(), rest))
    best, top = None, original
    for option in options:
        score = _score(option.lower(), counts)
        if score > top:
            best, top = option, score
    if best is None:
        found = max(splits, key=lambda s: counts[s[1]], default=None)
        if found and counts[found[1]] >= max(1, counts[lower]):
            best = found[0]
    return lead + best + tail if best else token


def fix_words(words, counts):
    """Corrige las palabras de un renglón (objetos con .text) en su lugar."""
    line = " ".join(w.text for w in words)
    for i, word in enumerate(words):
        after = words[i + 1].text if i + 1 < len(words) else ""
        word.text = fix(word.text, counts, after, line)
