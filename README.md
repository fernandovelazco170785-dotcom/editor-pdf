# Pliego 3.2.1 · Editor de PDF para Windows

Edita texto e imágenes, organiza páginas, rellena formularios y exporta a PDF, Word, Excel, PNG, JPG o texto. Pliego abre en el navegador y procesa el PDF en tu equipo. Incluye dos documentos de ejemplo y OCR en español e inglés.

![Pliego 3.2.1 con una imagen seleccionada y la barra de herramientas visible](capturas/Imagenes.png)

## Cómo abrir Pliego en Windows

Instala **Python 3.12**, **Node.js 22.12 o posterior** y **Git**. Abre PowerShell y ejecuta:

```powershell
git clone https://github.com/fernandovelazco170785-dotcom/editor-pdf.git
Set-Location editor-pdf
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
npm.cmd ci
npm.cmd run build
.\.venv\Scripts\python.exe app.py --server --port 5193
```

Abre el [ejemplo Taller de arquitectura](http://127.0.0.1:5193/?ejemplo=estructura) en el navegador. Mantén PowerShell abierto mientras editas. Pulsa **Ctrl+C** en PowerShell para cerrar el servidor.

### Abrir Pliego con doble clic

Después de instalarlo con los pasos de arriba, ya no necesitas PowerShell para abrirlo:

1. En la carpeta `editor-pdf`, haz doble clic en **Crear acceso directo.cmd** una sola vez. Aparece **Pliego** en tu escritorio.
2. Desde entonces, abre Pliego con doble clic en ese acceso directo, o en **Abrir Pliego.cmd** dentro de la carpeta.

Pliego se abre en el navegador, en la misma dirección de siempre (`http://127.0.0.1:5193`), así que conserva tus firmas y sellos guardados. No queda ninguna ventana negra abierta: Pliego se cierra solo poco después de cerrar su pestaña. Si ya lo tienes abierto desde PowerShell, ciérralo antes con **Ctrl+C**. Cuando bajes una versión nueva con `git pull`, ejecuta otra vez `npm.cmd run build` antes de abrirlo.

## Edita y guarda tu primer PDF

1. Pulsa **Abrir PDF** o arrastra el archivo a la ventana.
2. Haz clic en el texto que quieres cambiar. Usa **Propiedades** para ajustar la fuente, el tamaño o el color. Pulsa **Añadir texto** para insertar un cuadro nuevo.
3. Pulsa **Vista previa** para revisar la página y **Exportar PDF** para guardar una copia con los cambios. Si vas a seguir editando después, guarda un **proyecto editable** desde el menú de exportación.

### Mover, redimensionar o eliminar imágenes

Haz clic en una imagen incrustada y arrástrala para moverla. Usa las esquinas para cambiar su tamaño o abre **Posición y tamaño** para introducir medidas. Pulsa **Supr** o **Eliminar imagen** para quitarla. Si la imagen queda detrás del texto, pulsa **Esc** y elígela en **Propiedades**. En un escaneo de página completa, puedes editar la imagen de toda la página.

### Exportar a Word, Excel, PNG, JPG o TXT

Abre la flecha junto a **Exportar PDF** y elige el formato. **Todo el documento** está seleccionado de forma predeterminada. También puedes elegir **Página actual** o **Páginas específicas** y escribir un intervalo como `1-3, 5`.

| Formato | Resultado |
| --- | --- |
| Word | Texto y tablas editables, o una imagen por página para conservar el diseño. Un escaneo sale como documento editable con su formato (negritas, justificado, sangrías, numeración y viñetas como listas de Word, tablas); el texto que se repite arriba de cada hoja va en el encabezado, se corrigen errores claros del OCR ("Esperanzay", "llícito", tildes que el propio documento usa), los espacios anchos de un renglón justificado quedan como espacios, los renglones de firma (grado, cargo, institución) no se juntan en un párrafo y membrete, firmas y sellos van como imagen. |
| Excel | Una hoja por página, con tablas detectadas, texto y una imagen de referencia. |
| PNG o JPG | Una imagen por página. Si seleccionas varias, se agrupan en un ZIP. |
| TXT | Texto UTF-8 organizado por páginas. |

Para pasar **varios PDF a Word** (o a Excel o texto) de una vez, elige **Varios PDF de mi equipo** en **Documentos** y selecciona hasta 20 archivos. Pliego los convierte enteros y los entrega en un ZIP; los que no pudo convertir (con contraseña, protegidos o dañados) aparecen en «No convertidos.txt».

Pliego intenta reconocer el texto de los escaneos durante la exportación en los formatos editables. Puedes revisar el resultado y elegir el modo de fondo en la herramienta **OCR**.

![Exportación a Word con el selector de páginas](capturas/Exportar.png)

### Usar herramientas en el mismo documento

Desde la barra puedes unir archivos, extraer o girar páginas, numerarlas, insertar una marca de agua, proteger y comprimir. Por ejemplo, para numerar las primeras tres páginas, pulsa **Numerar páginas**, escribe `1-3` en **Páginas** y pulsa **Aplicar al PDF**. Sigue trabajando en la misma pestaña y exporta al terminar. **Ctrl+Z** deshace la última operación.

### Firmar con certificado o con DNIe

En **Firma digital** elige con qué firmar. Con **Archivo .p12 o .pfx**, eliges tu certificado y escribes su contraseña. Con **DNIe o token** (solo en Windows), coloca tu DNIe en el lector y pulsa **Buscar mi DNIe**: Pliego lista los certificados que Windows ve en «Personal» (los mismos de `certmgr.msc`). Usa el que dice «para firmar». Al firmar, Windows pide el PIN en su propia ventana; Pliego no ve ni guarda el PIN y la firma se calcula dentro del DNIe. Necesitas el controlador del DNIe de RENIEC, el mismo que usa ReFirma.

Si tu DNIe no aparece en «Personal», Pliego también lo busca con la librería de la tarjeta (por ejemplo `asepkcs.dll` en `C:\Windows\System32`). En ese caso, el certificado aparece con un campo **PIN de tu DNIe**: Pliego pasa el PIN a la tarjeta solo para esa firma y no lo guarda. Para usar otra librería, indica su ruta en la variable `PLIEGO_PKCS11`. Para revisar qué ve Pliego, sin PIN y sin firmar nada:

```
.\.venv\Scripts\python.exe firma_pkcs11.py
```

Algunos DNIe muestran sus certificados solo después del PIN. Entonces Pliego ofrece **Certificado de firma de tu DNIe**, y al firmar entra con tu PIN y usa el certificado de firma, no el de identidad. Para probarlo sin firmar, agrega `--pin` al comando de arriba: pide el PIN sin mostrarlo ni guardarlo.

### Editar un escaneo o una foto

1. Abre el PDF escaneado. Para trabajar con un JPG o PNG, crea primero una página e insértalo con **Imagen**.
2. Pulsa **OCR**, elige la página y el idioma, y selecciona **Reconocer texto**.
3. Corrige el texto detectado y comprueba el resultado en **Vista previa**. Para rótulos sobre una foto, prueba el fondo **Fotografía o textura**.

### Probar tablas y formularios

En el ejemplo **Taller de arquitectura**, ve a la página 2 y abre **Estructura → Tablas**. Completa la celda vacía de «Vistas interiores» con `400.000` y pulsa **Aplicar cambios**. En la página 3, **Estructura → Formularios** permite cambiar el responsable y la modalidad de la reunión. Los controles compatibles siguen siendo interactivos en el PDF exportado.

### Usar el asistente de IA

Abre **Asistente IA → Configurar IA**. Con Ollama abierto, selecciona uno de los modelos instalados **En este equipo**. También puedes elegir OpenAI, Claude, Gemini, DeepSeek u OpenRouter e introducir tu propia clave. Pliego muestra el texto seleccionado y pide confirmación antes de enviarlo a un proveedor en la nube.

## Pantallazos

| Tablas editables | Formularios interactivos |
| --- | --- |
| ![Edición de un importe en una tabla](capturas/Tabla.png) | ![Formulario con campos y opciones](capturas/Formulario.png) |

| OCR sobre una imagen insertada | Herramientas aplicadas al PDF |
| --- | --- |
| ![Texto reconocido y corregido](capturas/OCR-imagen.png) | ![Opciones para añadir una marca de agua](capturas/Aplicar.png) |

## Compilar el ejecutable

Después de preparar el proyecto, ejecuta estos comandos en PowerShell. El archivo generado queda en `dist/Pliego 3.2.1.exe`.

```powershell
.\.venv\Scripts\python.exe -m pip install pyinstaller==6.22.3
.\.venv\Scripts\python.exe build.py
```

El [manual completo](docs/MANUAL.md) cubre atajos, columnas, pruebas y configuración. También puedes consultar la [investigación técnica](INVESTIGACION.md) y los [créditos de las imágenes](assets/fotos/CREDITOS.md).

## Licencias

Este proyecto parte del trabajo original de jceronch1 (github.com/jceronch1/editor-pdf). El repositorio conserva su [licencia MIT](LICENSE) con el aviso de copyright original. PyMuPDF, el motor PDF, se ofrece bajo AGPL o licencia comercial. Si distribuyes un ejecutable que lo incorpora, revisa las condiciones aplicables. Los datos de OCR conservan su [licencia Apache 2.0](assets/ocr/LICENSE). [Licencia de PyMuPDF](https://pymupdf.readthedocs.io/en/latest/about.html)
