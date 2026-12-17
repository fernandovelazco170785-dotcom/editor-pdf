# Pliego 3.2.1 · Editor de PDF para Windows

Para preparar Pliego en Windows, sigue los [pasos de inicio](../README.md#cómo-abrir-pliego-en-windows). Si compilaste el ejecutable, abre `dist/Pliego 3.2.1.exe` con doble clic. El programa abre una pestaña del navegador predeterminado. La edición, el reconocimiento y las herramientas de PDF funcionan en tu equipo sin conexión. El ejecutable incluye el motor PDF y los datos de reconocimiento en español e inglés. Para la IA local necesitas Ollama y modelos ya descargados. Las conexiones a la nube son opcionales.

## Trabajar en el mismo PDF

La barra de herramientas aparece bajo las opciones de edición. Pulsa **Herramientas** para ocultarla o mostrarla. Selecciona una acción y pulsa **Aplicar al PDF**. Por ejemplo, gira la página 2, añade una marca de agua y numera las páginas. Podrás seguir editando sin descargar ni volver a abrir el documento entre pasos. **Ctrl+Z** deshace una operación y **Ctrl+Y** la recupera. Al terminar pulsa **Exportar PDF** para guardar el resultado en el disco. El archivo original permanece intacto.

![Barra con las nueve herramientas](../capturas/Herramientas.png)

## Firmas y sellos guardados

Escanea o fotografía tu firma o el sello sobre papel blanco y guárdalo como PNG o JPG. Pulsa **Firma → Agregar firma o sello…** y elige el archivo. Pliego quita el fondo claro, guarda la imagen en este navegador y la coloca en la página. La próxima vez solo tendrás que pulsar **Firma** y elegirla de la lista. Puedes moverla y cambiar su tamaño como cualquier imagen. La **×** junto a cada firma la borra del navegador. Se guardan hasta 8 y nunca salen de tu equipo. Es una firma visible, no una firma digital con certificado.

## Varios PDF a la vez

Pulsa el nombre del documento y elige **Abrir otra pestaña de Pliego**. Se abre una pestaña nueva del navegador con un PDF en blanco, donde puedes abrir otro documento. Cada pestaña trabaja por su cuenta, con su propio historial de deshacer y su propia copia automática, y el nombre del documento aparece en la pestaña.

## Tema oscuro

El botón de la luna, arriba a la derecha, cambia la interfaz a colores oscuros; el sol la devuelve al tema claro. Las páginas del PDF y las miniaturas se siguen viendo blancas, tal como se imprimen. Pliego recuerda tu elección en este navegador. Si nunca la cambiaste, sigue el tema de Windows.

## Mover, redimensionar o borrar una imagen del PDF

1. Abre un PDF y haz clic en una foto o un logotipo. Si queda detrás del texto, pulsa **Esc** y elige la imagen en **Propiedades**.
2. Arrastra la imagen para moverla. Tira de una esquina para cambiar su tamaño proporcionalmente. Mantén pulsada **Mayús** para modificar el ancho y el alto por separado. En **Posición y tamaño** puedes introducir medidas en puntos.
3. Para quitar la imagen, pulsa **Supr** o **Eliminar imagen**. **Ctrl+Z** deshace el cambio. **Restaurar imagen original** recupera la posición y el tamaño de una imagen seleccionada.
4. Pulsa **Exportar PDF** para guardar una copia o guarda un proyecto editable para seguir después.

El editor distingue las apariciones de una imagen repetida. En una página escaneada como una sola foto se puede mover la foto entera. Las líneas vectoriales y las figuras que ya forman parte de una foto no son imágenes independientes. Si un PDF tiene capas o recortes complejos, revisa el resultado en la vista previa. Ajusta las imágenes antes de corregir texto por OCR. Cuando hay correcciones de OCR, deshazlas antes de desplazar la imagen que les sirve de fondo.

![Selección de una fotografía recortada del PDF](../capturas/Imagenes.png)

## Exportar el documento completo o páginas seleccionadas

Abre la **flecha junto a Exportar PDF** y elige el formato. En **Páginas** verás **Todo el documento** seleccionado por defecto. Puedes elegir **Página actual** o **Páginas específicas** y escribir, por ejemplo, `1-3, 5`. Pulsa **Exportar** para guardar la selección con los cambios aplicados. El PDF original permanece intacto.

| Formato | Resultado |
|---|---|
| Word (.docx) | **Texto y tablas editables** recupera el contenido y puede redistribuirlo. **Conservar diseño de cada página** inserta cada página completa como una imagen y conserva el aspecto visual. En un **escaneo** (por ejemplo un oficio o informe pasado por escáner), **Texto y tablas editables** lee el texto y lo arma como un documento de Word: misma hoja y márgenes, títulos centrados, negritas, subrayados, párrafos justificados, sangrías como en «Asunto :», viñetas y tablas con líneas. El membrete, el pie de página, los logos, las firmas y los sellos van como imágenes en su sitio. Revisa siempre el resultado: el reconocimiento puede confundir alguna letra o número. |
| Excel (.xlsx) | Una hoja por página con texto, tablas detectadas y una imagen de la página a la derecha. Las celdas contienen texto literal. Revisa la detección y los importes antes de hacer cálculos. |
| Texto (.txt) | Texto UTF-8 por páginas. Las columnas de tablas se separan con tabulaciones. Se indica si alguna página no tiene texto reconocido. Las imágenes no se incluyen en texto plano. |
| PNG o JPG | Una imagen por página a 96, 150 o 300 ppp. Si hay varias páginas recibirás un ZIP con archivos numerados. Los planos de gran tamaño se ajustan al límite de 32 megapíxeles por imagen y 10.000 píxeles por lado. |

Para las exportaciones de texto editable, Pliego intenta reconocer localmente los escaneos en español e inglés. Comprueba las palabras, sobre todo en fotos y tablas. En páginas mixtas con imágenes pequeñas usa **OCR** antes de exportar si quieres recuperar su texto. Si el PDF está protegido y tienes permiso de copia, recuerda que las exportaciones a otros formatos quedan sin contraseña.

![Formato de Word y selector de páginas](../capturas/Exportar.png)

## Prueba el ejemplo de cuatro páginas

Al iniciar el ejecutable se abre **Taller de arquitectura**, un ejemplo ficticio con cuatro páginas. Para abrirlo de nuevo, pulsa el nombre del archivo y elige **Ejemplo de estructura**. La muestra anterior sigue disponible en **Abrir ejemplo**.

| Página | Prueba | Qué revisar |
|---|---|---|
| 1 | Abre **Estructura → Columnas**. Elige dos párrafos y pulsa **Editar en conjunto**. | La vista previa muestra cómo se distribuye un solo párrafo entre los dos espacios. |
| 2 | En **Estructura → Tablas**, escribe **400.000** en la celda vacía de «Vistas interiores», fila 6, columna 3. | Verifica el margen derecho de la cifra, descarga un CSV si lo necesitas y aplica el cambio. |
| 3 | En **Estructura → Formularios**, cambia el responsable y la modalidad de la reunión. | Tras exportar el PDF y abrirlo otra vez, los campos siguen siendo interactivos. |
| 4 | Pulsa **OCR**, elige el fondo automático o fotográfico y cambia «Casa del Valle» por «Casa del Lago». | Amplía la vista previa para comprobar los bordes de las letras sobre el cielo. |

**Aplicar cambios** actualiza las páginas en memoria. Ctrl+Z deshace esa operación. Para conservar los cambios en el disco usa **Exportar PDF** o guarda un proyecto editable.

![Edición de la tabla en el ejemplo integrado](../capturas/Tabla.png)

### Columnas y diagramación compleja

**Estructura → Columnas** propone un recorrido a partir de los espacios entre cuadros. Las guías numeradas muestran cómo se leerá la página. Elige **Por columnas** o **Por filas**, ajusta las posiciones con las flechas y pulsa **Guardar orden**. El asistente y la extracción TXT emplean ese orden. Guárdalo como proyecto si deseas retomarlo. El PDF exportado conserva la maquetación visual y su estructura de etiquetas de accesibilidad no se reorganiza.

Para editar un párrafo repartido entre columnas, selecciona los cuadros desde la página o desde la lista, en el orden deseado. Usa el selector de página de la vista de estructura para incluir cuadros de hojas distintas. Con **Editar en conjunto** puedes cambiar el texto y el tamaño relativo. Se respeta el ancho, la posición y el estilo de cada cuadro de destino. Al añadir otro cuadro también se incorpora su texto al final. Si queda contenido sin espacio, se indica cuántos caracteres faltan y se impide aplicar un cambio incompleto.

Los cuadros seleccionados se tratan como un único párrafo y se normalizan los espacios y saltos. Haz operaciones separadas para títulos, listas y cuerpos de texto. Tras aplicar, cada cuadro se puede editar individualmente. Para volver a distribuir el contenido, selecciona de nuevo los cuadros.

### Tablas y formularios

El editor de [tablas](TABLAS.md) reconoce bordes, columnas de texto alineadas y cuadrículas en escaneos tras el OCR. Permite modificar valores, completar celdas y descargar un CSV con separador de punto y coma. Puedes dibujar una cuadrícula manual de filas y columnas uniformes. Las celdas con texto compartido se bloquean para proteger las vecinas. Los importes son texto y los totales no se recalculan.

El editor de [formularios](FORMULARIOS.md) permite rellenar controles AcroForm. Para añadir campos a un PDF plano, pulsa **Crear texto** o **Crear casilla** y arrastra sobre la página. Asigna nombres únicos. Para cada campo nuevo puedes indicar si es obligatorio y, en los de texto, habilitar varias líneas. Comprueba los valores obligatorios antes de distribuir el documento.

![Formulario interactivo](../capturas/Formulario.png)

## Primera edición

1. Prueba con el portafolio de ejemplo o elige **Abrir PDF**. También puedes arrastrar un PDF a la ventana. El menú junto al nombre del archivo permite crear un documento en blanco.
2. Haz clic en un texto y escribe. Pulsa **Esc** para terminar la edición. Si quieres reemplazar toda la caja, pulsa **Ctrl+A** mientras escribes.
3. Selecciona la fuente, tamaño, estilo, color, alineación, interlineado y espacio entre letras en **Propiedades**. El tamaño de letra y las posiciones están en puntos PDF.
4. Arrastra el cuadro o su borde para moverlo. Los controles laterales cambian el ancho y las esquinas ajustan también el tamaño de letra. En **Posición y tamaño** puedes introducir medidas y el ángulo de rotación del texto.
5. Comprueba el resultado en **Vista previa**. **Exportar PDF** descarga una copia cuyo nombre termina en « - editado.pdf». El original se conserva.

![Panel de edición y orden de lectura](../capturas/Columnas.png)

## Asistente IA

1. Abre el documento y pulsa **Asistente IA**. Si quieres corregir un pasaje, selecciona primero el cuadro o unas palabras dentro de él. En un escaneo, empieza por **OCR**.
2. Pulsa el nombre del modelo o el botón **Configurar IA**. Con Ollama en ejecución, **Volver a detectar** consulta los modelos instalados en este equipo. Elige uno del grupo **En este equipo** para trabajar localmente. Los modelos de **Ollama Cloud** también aparecen en Ollama, pero usan la nube. La etiqueta del panel muestra el destino antes de consultar.
3. Escoge la tarea y el contenido. Puedes preguntar por el documento completo, la página actual, un intervalo como `2-5, 8` o el texto seleccionado. Pulsa el recuento de caracteres para revisar el texto disponible. Enter envía la consulta local o abre la confirmación remota. Mayús+Enter inserta un salto de línea.
4. Revisa la propuesta. Puedes editarla, copiarla o insertarla en hojas nuevas. Al consultar sobre un cuadro o una selección completa, puedes aplicar la propuesta al original. Si cambia alguna cifra, aparece un aviso. Si necesita una letra menor para caber, puedes aceptar el tamaño propuesto. Revisa la vista previa y usa Ctrl+Z para deshacer.

**Para probarlo con la muestra**, pregunta «¿Dónde se ubica la casa y qué materiales se usaron?». Prueba **Buscar por significado** con «acabados de cocina». La búsqueda usa un modelo local de representaciones de texto, como `embeddinggemma:latest`. Permite abrir las páginas encontradas o preguntar al modelo de conversación usando solo esos fragmentos. Para comparar dos versiones, ve a **Herramientas → Comparar versiones** y pasa el informe al asistente.

Cada consulta es independiente. El historial conserva hasta 20 respuestas durante la sesión del documento. Los números entre corchetes, si el modelo los aporta y corresponden a páginas consultadas, abren la página de origen. La lista de páginas indica qué texto recibió la IA. Comprueba siempre las fuentes y los datos, ya que puede inventar detalles u omitir referencias. En documentos largos se avisa si solo se ha seleccionado parte del texto. El límite de contexto de la interfaz es de 8.000 caracteres locales o 70.000 remotos por consulta. La búsqueda por significado admite 160 fragmentos a la vez. Puedes reducir el intervalo de páginas.

### Conexiones a la nube

Elige el proveedor, comprueba el identificador del modelo disponible en tu cuenta y escribe tu clave en **Configurar IA**. Puedes cambiar el identificador sugerido. Para una sesión con Claude, utiliza una clave con acceso al espacio de trabajo correspondiente. Como alternativa, define la variable de entorno del proveedor antes de iniciar el programa.

| Proveedor | Variable opcional |
|---|---|
| OpenAI | `OPENAI_API_KEY` |
| Claude de Anthropic | `ANTHROPIC_API_KEY` |
| Google Gemini | `GEMINI_API_KEY` |
| DeepSeek | `DEEPSEEK_API_KEY` |
| OpenRouter | `OPENROUTER_API_KEY` |

Pliego mantiene las claves introducidas en memoria mientras está abierto ese documento. Usa **Borrar clave de sesión** para retirarlas antes. Ni las claves ni el historial se incluyen en los proyectos. Antes de cada consulta remota se muestran el destino y el texto. Al confirmar se envían las instrucciones y el texto seleccionado para la tarea. El archivo PDF y las imágenes se quedan en el equipo. El uso puede generar costes. **Dejar de esperar** interrumpe la espera en la interfaz, sin garantía de cancelación en el proveedor.

## Herramientas de documento

Las operaciones se aplican a la edición actual. Para trabajar con un intervalo indica las páginas con comas o guiones, por ejemplo `1-3, 5`. Si prefieres obtener el resultado sin modificar lo que ves en el editor, usa **Descargar copia**.

**Aplicar al PDF** integra la edición en una nueva versión en memoria. El editor vuelve a detectar textos y formularios. Las imágenes y los resaltados se incorporan a la página, y puede ser necesario repetir el OCR para volver a seleccionar líneas escaneadas. Para conservar las capas independientes y el orden de lectura manual, guarda antes un proyecto. La sesión conserva hasta 120 pasos y hasta 10 versiones anteriores completas, con un límite de 200 MB para los archivos anteriores. Siempre se conserva al menos la última versión para deshacer.

| Herramienta | Qué hace |
|---|---|
| Unir PDF | Añade otro PDF al final o después de la página que indiques (0 lo pone al principio). |
| Fotos a PDF | Convierte fotos JPG o PNG del celular en páginas, en el orden en que las eliges. Busca la hoja en cada foto, la recorta y la endereza, y quita las sombras del papel en color, grises o blanco y negro. Si no distingue bien la hoja, usa la foto entera. Las páginas pueden ser A4, Carta o del tamaño de la foto. Sobre un PDF nuevo en blanco, las fotos lo reemplazan; en otro documento se insertan después de la página que indiques. |
| Extraer páginas | Genera un PDF con las páginas elegidas, en el orden indicado. |
| Dividir PDF | Corta el documento en varios PDF, cada cierta cantidad de páginas o por partes separadas con punto y coma (`1-3; 4-6`), y los descarga juntos en un ZIP. El documento abierto no cambia. Los PDF protegidos conservan su contraseña en cada parte. |
| Girar páginas | Cambia la orientación de las hojas en pasos de 90°. |
| Índice del PDF | Crea, corrige y ordena los marcadores que Acrobat, Edge y Chrome muestran en su panel lateral. Cada entrada lleva un título y la página a la que lleva; con las flechas de nivel pones secciones dentro de un capítulo y con las de orden las subes o bajas. Al abrir la herramienta ves el índice que ya tiene el documento. Si después reordenas o borras páginas, los marcadores siguen a su página. Un índice vacío quita los marcadores. |
| Numerar páginas | Añade números al pie con posición y número inicial configurables. |
| Encabezado y pie | Escribe una línea arriba, abajo o en ambos lados de las páginas elegidas. Acepta {pagina}, {total} y {fecha}. |
| Resaltar y anotar | Resalta cada aparición de un texto con un color y, si quieres, una nota con tu nombre. Son anotaciones estándar: se ven en Acrobat, Edge o Chrome y en su panel de comentarios. El botón **Resaltar** de la barra de edición sigue sirviendo para marcar una zona a mano. |
| Marca de agua | Añade texto diagonal con opacidad regulable. |
| Tachar datos | Borra de verdad el texto que escribas, los DNI de 8 dígitos o los correos: quita las letras, los píxeles de las imágenes debajo y el dato en las propiedades y marcadores del archivo. Si el texto está partido en dos líneas o dentro de un campo de formulario, avisa y no aplica nada. En escaneos, usa OCR antes. Revisa el resultado antes de enviarlo. |
| Proteger PDF | Crea una copia con contraseña de apertura y cifrado AES-256. |
| Firma digital | Firma el PDF con tu certificado .p12 o .pfx y lo guarda como un archivo aparte (« - firmado.pdf»). Puede llevar un recuadro visible en la esquina inferior derecha de la página que elijas, con tu nombre y la fecha, más un motivo y un lugar opcionales. El certificado y su contraseña solo los usa Pliego en tu PC para esa firma: no se guardan ni se envían a internet, y la contraseña se pide cada vez. Firma al final, porque cualquier cambio posterior invalida la firma. No funciona con PDF protegidos con contraseña ni en páginas giradas con recuadro visible. La firma no lleva sello de tiempo de un servidor externo; Adobe la mostrará como válida si confía en la entidad que emitió tu certificado. Con **Varios PDF** eliges hasta 40 archivos de tu carpeta y los firmas con una sola contraseña; el recuadro va en la primera o en la última página de cada uno. Los PDF firmados se descargan juntos en un ZIP y tus archivos no cambian. Si alguno no se puede firmar, por ejemplo porque tiene contraseña, los demás se firman igual y el ZIP trae «No firmados.txt» con el motivo. Un PDF que ya tiene firmas recibe la tuya como una firma más. |
| Comprimir PDF | Optimiza los datos y puede reducir la resolución de imágenes grandes. En archivos cifrados se conserva la resolución. Si no se reduce el tamaño, mantiene los bytes de entrada. Con **Que no pase de un tamaño** indicas un máximo en MB, por ejemplo 2 para una mesa de partes: Pliego baja la resolución de las fotos y escaneos poco a poco (150, 130, 110 y 96 ppp) y se detiene en el primer paso que entra. No baja de 96 ppp para que el texto escaneado se siga leyendo; si aun así no entra, entrega lo más pequeño que logró y te lo dice. Las imágenes con transparencia y las de blanco y negro puro no se tocan. Revisa el resultado antes de enviarlo. |
| Guardar en PDF/A | Guarda una copia en PDF/A-2b, el formato de archivo a largo plazo que piden muchos trámites. Pliego valida la copia antes de entregarla: si el documento usa fuentes que no van dentro del archivo, tiene formularios u otros elementos que no puede comprobar, te dice el motivo y no entrega una copia dudosa. **Como imagen** guarda cada página como imagen a 200 ppp: siempre cumple PDF/A, pero el texto ya no se puede buscar ni copiar. Un PDF/A no puede llevar contraseña. |
| Verificar firmas | Elige un PDF firmado que recibiste, sin abrirlo en el editor. Muestra por cada firma quién firmó, la entidad que emitió el certificado, la fecha, el motivo y si el documento cambió después. **Firma válida** significa que el documento está intacto y que Windows reconoce a la entidad emisora; si no la reconoce, avisa en ámbar. Si el archivo cambió después de una firma, Pliego compara cada página con la versión firmada, que queda guardada dentro del mismo PDF, y dice qué páginas cambiaron o si cambió la cantidad de páginas. Si las páginas se ven igual y solo cambiaron datos internos, avisa en ámbar. Pliego no consulta internet, así que no revisa revocaciones: para un trámite oficial confirma también en Adobe Acrobat Reader. Si el PDF no tiene firmas digitales, lo dice y explica por qué: las firmas escaneadas o los sellos son imágenes y no se pueden verificar, y un espacio de firma vacío todavía no está firmado. |
| Comparar versiones | Compara cada página por su texto y por cómo se ve, con informe descargable y análisis opcional por IA. Lo que se ve distinto aunque no sea texto, como una firma, un sello, una celda de tabla o una imagen, sale marcado en rojo en una vista de antes y después (en las primeras 24 páginas con cambios). Se compara la misma página de cada archivo: si se añadió o quitó una hoja, las siguientes también salen con cambios. El análisis visual cubre hasta 300 páginas. |
| Extraer texto | Muestra el texto y permite copiarlo o descargarlo en TXT. |

![Opciones para aplicar una marca al PDF abierto](../capturas/Aplicar.png)

## Cómo trabajar con texto

- **Cambiar una palabra de estilo.** Selecciona la palabra mientras escribes y pulsa **Separar selección en otro cuadro**. El texto se divide en cuadros independientes. Cambia el color o la fuente del fragmento. Si se alarga, desplaza el cuadro siguiente. Puedes deshacer la división con Ctrl+Z.
- **Ajustar párrafos.** Un PDF puede almacenar cada renglón de forma independiente. **Unir líneas del párrafo** convierte los saltos explícitos del cuadro en espacios y permite redistribuir el texto. **Separar por líneas** crea cuadros independientes. El resto de la página permanece fijo.
- **Agregar.** Pulsa **Añadir texto** y haz clic o dibuja el ancho de la caja. Escribe sobre la selección inicial. Puedes duplicar, mover y eliminar estos cuadros igual que los originales.
- **Evitar solapamientos.** Si un texto nuevo se cruza con otro, consulta el aviso de Propiedades. Cuando se encuentra un tamaño que cabe en el espacio disponible, pulsa **Ajustar texto** para aplicarlo. Si la reducción necesaria dejaría la letra por debajo de 7 pt, mueve el cuadro o acorta el contenido.
- **Buscar.** Pulsa **Ctrl+F**. La búsqueda recorre el contenido editable de todas las páginas dentro de cada cuadro. Usa **Aa** para distinguir mayúsculas. Reemplaza una coincidencia o todas. Ctrl+Z revierte un reemplazo masivo en una sola acción.
- **Organizar.** Arrastra miniaturas para cambiar el orden. El menú de tres puntos en la miniatura permite duplicar, mover y borrar páginas. Añadir página inserta una hoja vacía del mismo tamaño a continuación de la actual.
- **Imágenes y resaltado.** Inserta PNG o JPEG de hasta 20 MB y 36 megapíxeles. Redimensiona las imágenes añadidas desde las esquinas. Pulsa **Resaltar** y arrastra sobre una zona para marcarla con color.

## Escaneos

**Para reconocer un PNG o JPG**, crea una hoja, elige **Imagen**, coloca el archivo y ajusta su tamaño. Pulsa **OCR → Página actual → Reconocer texto**. La imagen se integra en el fondo y las líneas reconocidas se vuelven editables. Si quieres volver a mover la imagen, deshaz el OCR con Ctrl+Z. Si no se detecta texto, la imagen queda en su posición y sigue siendo independiente.

![Texto reconocido y corregido sobre una imagen insertada en una hoja nueva](../capturas/OCR-imagen.png)

Pulsa **OCR** y elige español, inglés o ambos. Puedes reconocer la página actual o todas las páginas escaneadas sin texto digital editable. Un único Ctrl+Z deshace el lote. Revisa nombres, importes, fechas, tildes y signos. Las líneas reconocidas aparecen como cuadros editables. En un escaneo sin una capa de texto previa, al exportar se añade una capa de búsqueda a las líneas sin modificar.

En páginas mixtas usa **Imágenes de la página** para buscar palabras dentro de las imágenes sin repetir el texto digital. El reconocimiento descarta renglones que se cruzan con texto digital. En una página con tabla escaneada, ejecuta primero OCR y después abre **Estructura → Tablas**.

El ajuste automático distingue entre papel y fotografía. Si hay dificultades prueba con **Papel o degradado** o **Fotografía o textura**. Deshaz el reconocimiento para repetirlo con otra opción. Al editar rótulos de fotos se estiman los píxeles alrededor de los trazos. En papel se interpolan los bordes del fondo. Una capa anterior de OCR se corrige en las zonas correspondientes. La reconstrucción es aproximada y puede dejar restos en sellos o texturas de bajo contraste. Consulta las [pruebas con fotografías](FOTOS.md). **La imagen original sigue incrustada y se puede recuperar. Esta función no permite censurar datos confidenciales.**

## Cómo guardar

En Chrome y Edge, Pliego guarda como un editor de escritorio: **Guardar** escribe sobre el archivo que abriste y **Guardar como…** te deja elegir carpeta, nombre y tipo (PDF o proyecto .pliego). La primera vez que guardas sobre un archivo, el navegador pide permiso para modificarlo. En otros navegadores los archivos se descargan como antes.

| Acción | Resultado |
|---|---|
| Ctrl+S | **Guardar**: escribe sobre el archivo abierto. Si el documento no viene de un archivo, pregunta dónde guardarlo. Sin Chrome ni Edge, exporta una copia PDF a Descargas. |
| Ctrl+Mayús+S | **Guardar como…**: elige carpeta, nombre y tipo. Sin Chrome ni Edge, descarga un proyecto .pliego. |
| Ctrl+O | Abre un PDF o proyecto. El programa avisa si hay cambios sin guardar. |

Mientras haya cambios sin guardar, Pliego hace cada minuto y medio una copia automática del proyecto en este navegador. Si la pestaña o el programa se cierran sin guardar, al volver a abrir Pliego te ofrece **Recuperar** o **Descartar copia**. Cada pestaña de Pliego tiene su propia copia, y al abrir solo se ofrece la de una pestaña que ya se cerró. La copia se borra al guardar o al descartar los cambios, y nunca sale de tu equipo. No se hace copia de los PDF protegidos con contraseña ni de documentos de más de 150 MB, así que guárdalos antes de cerrar. Los proyectos pueden contener el texto y las imágenes previas a la edición, aunque los hayas borrado. El historial de deshacer solo está disponible en la sesión abierta. No compartas un proyecto si solo quieres entregar el resultado final. Para los PDF cifrados, usa **Exportar PDF**. Se mantiene la protección y se desactiva el formato de proyecto sin cifrar. Los documentos con firmas digitales detectadas requieren una copia sin firmar. Por eso un PDF firmado con **Firma digital** no se vuelve a abrir en Pliego para editarlo: conserva el original sin firmar.

## Atajos

| Teclas | Acción |
|---|---|
| Ctrl+Z, Ctrl+Y | Deshacer y rehacer |
| Ctrl+Mayús+A | Abrir el asistente desde el editor |
| Ctrl+B, Ctrl+I, Ctrl+U | Negrita, cursiva, subrayado |
| Ctrl+D, Supr | Duplicar o borrar un cuadro fuera de la edición |
| T | Añadir texto |
| Flechas, Mayús+flechas | Mover un cuadro 1 o 10 puntos |
| Re Pág, Av Pág | Cambiar de página |
| Ctrl +, Ctrl −, Ctrl 0 | Acercar, alejar, restablecer vista |
| Esc | Salir del cuadro o de la herramienta actual |

## Límites y revisión

La edición admite texto horizontal, inclinado y girado, principalmente en alfabeto latino. El motor busca familias TrueType compatibles de Windows y propone una sustitución si falta la fuente. Un PDF puede contener letras dibujadas como curvas, tablas, columnas, espaciado manual o capas superpuestas. Revisa la vista previa, sobre todo cuando cambies una fuente. Los enlaces y los adornos vectoriales del documento conservan sus coordenadas originales al mover el texto. Los avisos de solapamiento son aproximados.

Un texto digital modificado se retira de la página y se vuelve a escribir como texto PDF. El programa rechaza algunos cambios si no puede separar los caracteres del texto contiguo. Los formularios XFA, los cálculos por JavaScript, los grupos compartidos entre páginas y las listas multiselección requieren un lector compatible. Las solicitudes individuales al motor admiten hasta 180 MB, incluidos los datos auxiliares.

Puedes reordenar hojas de un formulario. Se bloquea la exportación si se duplican o borran páginas con campos para evitar que estos se pierdan. La extracción parcial de formularios cifrados está deshabilitada. El segundo documento de una unión o comparación debe estar sin cifrar.

## Desarrollo

La interfaz usa React, TypeScript, Vite, Lucide e Inter. El servidor local utiliza Flask, Waitress, PyMuPDF, Pillow, NumPy y OpenCV. Está limitado a la interfaz de bucle local 127.0.0.1. El modo normal abre el navegador y finaliza tras cerrar la sesión. En desarrollo, el servidor sigue activo hasta pulsar Ctrl+C.

Comandos de PowerShell desde la carpeta del proyecto, con Python 3.12 y Node 22.12 o posterior.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt pyinstaller==6.22.3
npm.cmd ci
npm.cmd run build
npm.cmd run test:archivos
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
.\.venv\Scripts\python.exe app.py --server --port 5210
```

Con el servidor activo y Chrome instalado, usa una segunda terminal para las pruebas de interfaz.

```powershell
$env:PLIEGO_URL='http://127.0.0.1:5210/'
npm.cmd test
node tests/explorar.mjs
node tests/herramientas.mjs
node tests/directo.mjs
node tests/imagenes.mjs
node tests/lotes.mjs
node tests/estructura.mjs
node tests/taller.mjs
node tests/asistente.mjs
node tests/guardar.mjs
```

La prueba del asistente usa Ollama con `qwen3.5:2b`, un modelo local de búsqueda y una entrada de Ollama Cloud. Las solicitudes externas se bloquean durante esta prueba. Para una verificación independiente de cuatro copias exportadas y del taller de arquitectura, ejecuta `python tests/verificar.py --taller` con pypdf y Poppler disponibles. Los archivos de prueba y las capturas se generan en `tmp/qa-*`.

Los colores del tema oscuro están en `src/dark.css`, que se genera desde las otras hojas de estilo. Si cambias un color, vuelve a generarlo con `node scripts/dark-theme.mjs`; `npm.cmd run test:archivos` avisa si quedó desactualizado.

Para reconstruir el ejecutable, cierra las instancias de Pliego 3.2.1, actualiza la interfaz con `npm.cmd run build` y ejecuta `.\.venv\Scripts\python.exe build.py`. Las dos muestras ya están incluidas. Puedes regenerarlas con `demo.py` y `demo_estructura.py` con ReportLab, PyMuPDF, Pillow y las fuentes de Windows.

## Referencias

- [Edición de instrucciones del PDF con pikepdf](https://pikepdf.readthedocs.io/en/latest/topics/content_streams.html).
- [Imágenes en PyMuPDF](https://pymupdf.readthedocs.io/en/latest/recipes-images.html).
- [Generación de documentos Word con python-docx](https://python-docx.readthedocs.io/en/latest/user/quickstart.html).
- [Libros y hojas de Excel con openpyxl](https://openpyxl.readthedocs.io/en/stable/tutorial.html).
- [Investigación internacional y fuentes](../INVESTIGACION.md).
- [Créditos de las imágenes del portafolio ficticio](../assets/fotos/CREDITOS.md).
- [Modelos OCR y licencia](../assets/ocr/README.md).
- [Licencia de PyMuPDF](https://pymupdf.readthedocs.io/en/latest/about.html). Artifex ofrece PyMuPDF bajo AGPL y licencia comercial. Revisa las condiciones de los componentes antes de distribuir el programa.
