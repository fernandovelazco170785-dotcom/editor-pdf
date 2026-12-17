"""Guardar en PDF/A-2b, el formato de archivo a largo plazo que piden muchos trámites.

pikepdf escribe el archivo y lo vuelve a validar con una lista de lo que sabe que cumple:
si aprueba, el archivo es PDF/A; si algo no se puede comprobar, no se entrega un archivo
que diga ser PDF/A sin serlo. Como alternativa, cada página se puede guardar como imagen.
"""

import io

import pymupdf as fitz

FLAVOUR = "2b"
IMAGE_DPI = 200

# Motivos de rechazo en palabras simples, por la regla que encontró el validador.
REASONS = (
    (("6.2.11", "font", "Font"), "usa letras (fuentes) que no van incluidas dentro del archivo"),
    (("AcroForm", "Widget", "6.4"), "tiene campos de formulario rellenables"),
    (("EmbeddedFile", "6.8"), "lleva archivos adjuntos"),
    (("JavaScript", "6.6"), "tiene acciones o código que se ejecuta al abrirlo"),
    (("Encrypt", "6.1.3"), "está protegido con contraseña"),
)


def _deps():
    try:
        import pikepdf
        import pikepdf.pdfa as pdfa
    except ImportError as exc:
        raise RuntimeError("Falta el componente de PDF/A. Instala las dependencias con "
                           "pip install -r requirements.txt.") from exc
    return pikepdf, pdfa


def _repair(pikepdf, pdf):
    """Arreglos que no cambian lo que se ve en la página."""
    Name = pikepdf.Name
    for page in pdf.pages:
        # Efectos de transición de presentación: PDF/A no los necesita.
        if Name.Trans in page.obj:
            del page.obj[Name.Trans]
    for obj in pdf.objects:
        if not isinstance(obj, pikepdf.Dictionary) or obj.get(Name.Type) != Name.Font:
            continue
        # Fuentes TrueType incrustadas por MuPDF sin /CIDToGIDMap: la norma pide escribir
        # el valor que ya se usa por omisión (Identity).
        if obj.get(Name.Subtype) == Name.CIDFontType2 and Name.CIDToGIDMap not in obj:
            descriptor = obj.get(Name.FontDescriptor)
            if isinstance(descriptor, pikepdf.Dictionary) and Name.FontFile2 in descriptor:
                obj[Name.CIDToGIDMap] = Name.Identity


def reasons(findings) -> list[str]:
    out = []
    for finding in findings:
        text = f"{finding.rule} {finding.where} {finding.message}"
        for keys, reason in REASONS:
            if any(k in text for k in keys):
                break
        else:
            reason = "tiene elementos que Pliego no puede comprobar"
        if reason not in out:
            out.append(reason)
    return out


def as_images(data: bytes, password: str = "", dpi: int = IMAGE_DPI) -> bytes:
    """Copia en la que cada página es una imagen: se ve igual, pero sin texto seleccionable."""
    with fitz.open("pdf", data) as source:
        if source.needs_pass and not source.authenticate(password):
            raise ValueError("El PDF está cifrado. Comprueba la contraseña de apertura.")
        with fitz.open() as out:
            for page in source:
                pix = page.get_pixmap(dpi=dpi, alpha=False, annots=True)
                target = out.new_page(width=page.rect.width, height=page.rect.height)
                target.insert_image(target.rect, stream=pix.tobytes("jpeg", jpg_quality=85))
            return out.tobytes(garbage=3, deflate=True)


def convert(data: bytes, encrypted: bool, mode: str = "text", password: str = "") -> bytes:
    """Devuelve el PDF/A-2b validado o un ValueError con los motivos en palabras simples."""
    if mode not in ("text", "image"):
        raise ValueError("Elige conservar el texto o guardar como imagen.")
    if encrypted:
        raise ValueError("Un PDF/A no puede llevar contraseña. Quita la protección y vuelve a intentarlo.")
    pikepdf, pdfa = _deps()
    source = as_images(data, password) if mode == "image" else data
    with pikepdf.open(io.BytesIO(source)) as pdf:
        _repair(pikepdf, pdf)
        out = io.BytesIO()
        try:
            pdfa.save(pdf, out, FLAVOUR)
        except pdfa.PdfaError as exc:
            listed = "; ".join(reasons(exc.report.findings)) or "no pasó la validación"
            raise ValueError(f"No se puede garantizar PDF/A con este documento: {listed}. "
                             "Puedes guardarlo como imagen: siempre cumple PDF/A, pero el texto "
                             "ya no se podrá buscar ni copiar.") from exc
    return out.getvalue()


def check(data: bytes) -> list[str]:
    """Valida un archivo ya guardado. Lista vacía: es PDF/A-2b."""
    pikepdf, pdfa = _deps()
    report = pdfa.validate_written(io.BytesIO(data), FLAVOUR)
    return [] if report.passed else reasons(report.findings) or ["no pasó la validación"]
