import { chromium } from 'playwright'
import { execFileSync } from 'node:child_process'
import { mkdir } from 'node:fs/promises'
import assert from 'node:assert/strict'
import { join } from 'node:path'
const url = process.env.PLIEGO_URL || 'http://127.0.0.1:5186/'
const out = 'tmp/qa-auto'
await mkdir(out, { recursive: true })
execFileSync('.venv/Scripts/python.exe', [
  '-c',
  [
    "import sys;sys.path.insert(0,'tests');import test_ocr,test_app",
    "open('tmp/qa-auto/escaneo.pdf','wb').write(test_ocr._scan().tobytes(deflate=True))",
    "open('tmp/qa-auto/clave.pdf','wb').write(test_app._source(encrypted=True))",
  ].join(';'),
])
const browser = await chromium.launch({ channel: 'chrome', headless: true })
const page = await browser.newPage()
await page.addInitScript(() => {
  // Sin File System Access, Pliego descarga los archivos como antes; estas pruebas esperan descargas.
  for (const k of ['showOpenFilePicker', 'showSaveFilePicker']) Object.defineProperty(window, k, { value: undefined, configurable: true })
  // Sin copias automáticas entre pruebas.
  Object.defineProperty(window, 'indexedDB', { value: undefined, configurable: true })
})
page.setDefaultTimeout(8000)
const t = (title) => page.getByTitle(title, { exact: true })
const btn = (name) => page.getByRole('button', { name, exact: true })
const obj = (name) => page.locator('.object[aria-label="' + name + '"]')
const settle = async () => {
  await page.locator('.busy').waitFor({ state: 'hidden' })
  await page.waitForTimeout(780)
}
const screenshot = async (name) => {
  await settle()
  await page.screenshot({ path: join(out, name + '.png') })
}
const open = async (name) => {
  await page.locator('input[type=file]').first().setInputFiles(join(out, name))
  await settle()
}
const viewport = async (width, height) => {
  await page.setViewportSize({ width, height })
  await screenshot('view-' + width)
  const fit = await page.evaluate(() =>
    [...document.querySelectorAll('header,nav,footer,.center,.sideTitle,.propScroll,.tools,.surface')].map(
      (o) => [
        o.className || o.tagName,
        o.clientWidth,
        o.scrollWidth,
        Math.round(o.getBoundingClientRect().right),
      ],
    ),
  )
  console.log(width, JSON.stringify(fit))
  for (const [key, w, sw, right] of fit) {
    assert.ok(right <= width + 1 && sw <= w + 2, key + ' desborde')
  }
}
const press = (key) => page.keyboard.press(key)
const edit = async (orig, next) => {
  await obj(orig).click()
  await page.getByLabel('Editar contenido del texto').fill(next)
  await press('Escape')
}
const exportFile = async (name) => {
  const [download] = await Promise.all([page.waitForEvent('download'), t('Exportar PDF (Ctrl+S)').click()])
  await download.saveAs(join(out, name))
}
const errors = []
page.on('pageerror', (err) => errors.push(err.message))
try {
  await page.goto(url)
  await obj('Casa del Valle').waitFor()
  for (const pair of [
    [1366, 768],
    [1024, 760],
    [390, 844],
    [1480, 965],
  ])
    await viewport(...pair)
  await t('Ocultar páginas').click()
  await t('Mostrar páginas').click()
  await t('Ocultar propiedades').click()
  await t('Mostrar propiedades').click()
  await t('Ayuda y atajos').click()
  await btn('Entendido').click()
  await obj('Casa del Valle').click()
  await press('End')
  for (let n = 0; n < 5; n++) await press('Shift+ArrowLeft')
  await btn('Separar selección en otro cuadro').click()
  await obj('Valle').waitFor()
  await t('#2964f5').click()
  await screenshot('fragmento')
  await press('Control+z')
  await press('Control+z')
  await obj('Casa del Valle').waitFor()
  await t('Archivo y proyecto').click()
  await btn('Abrir ejemplo').click()
  await btn('Descartar y abrir').click()
  await settle()
  await t('Archivo y proyecto').click()
  await btn('Cambiar nombre').click()
  await page.getByLabel('Nombre del documento').fill('Revisión')
  await btn('Aplicar').click()
  await t('Archivo y proyecto').click()
  await btn('Nuevo PDF en blanco').click()
  await settle()
  await t('Añadir texto (T)').click()
  await page.locator('.paper').click({ position: { x: 120, y: 120 } })
  await page
    .getByLabel('Editar contenido del texto')
    .fill('El año empezó en Bogotá.\nSegunda línea de prueba.')
  await press('Escape')
  await btn('Unir líneas del párrafo').click()
  const current = page.locator('.object.selected')
  const rect = await current.boundingBox()
  const drag = async (x, y, dx, dy) => {
    await page.mouse.move(x, y)
    await page.mouse.down()
    await page.mouse.move(x + dx, y + dy, { steps: 10 })
    await page.mouse.up()
  }
  await drag(rect.x + 10, rect.y + 12, 46, 46)
  let moved = await current.boundingBox()
  assert.ok(Math.abs(moved.x - rect.x - 46) < 2)
  const east = await current.locator('.handle.e').boundingBox()
  await drag(east.x + 4, east.y + 4, -160, 0)
  moved = await current.boundingBox()
  assert.ok(Math.abs(moved.width - rect.width + 160) < 3 && moved.height > rect.height)
  await btn('Justificar').click()
  await t('Tachado').click()
  await t('Tachado').click()
  await t('Resaltar').click()
  const paper = await page.locator('.paper').boundingBox()
  await drag(paper.x + 140, paper.y + 160, 280, 30)
  assert.equal(await page.locator('.object.mark').count(), 1)
  await page.locator('input[type=file]').last().setInputFiles('assets/fotos/cocina.jpg')
  await page.locator('.object.image').waitFor()
  await screenshot('vacio-con-objetos')
  await exportFile('anadidos.pdf')
  await open('escaneo.pdf')
  await t('Reconocimiento de texto en escaneos').click()
  await page.getByRole('dialog').getByRole('button', { name: 'Reconocer texto' }).click()
  await obj('Informe de clasificación').waitFor({ timeout: 15000 })
  await edit('Informe de clasificación', 'Informe de revisión')
  await screenshot('ocr')
  await exportFile('escaneo-editado.pdf')
  await open('clave.pdf')
  await page.getByLabel('PDF protegido').fill('autor')
  await page.getByRole('dialog').getByRole('button', { name: 'Abrir PDF' }).click()
  await obj('Informe anterior 1').waitFor()
  await edit('Informe anterior 1', 'Informe posterior')
  await press('Control+Shift+s')
  await page.getByText(/sin cifrar/).waitFor()
  await btn('Entendido').click()
  await exportFile('clave-editada.pdf')
  await page
    .locator('input[type=file]')
    .first()
    .setInputFiles({ name: 'roto.pdf', mimeType: 'application/pdf', buffer: Buffer.from('error') })
  await page.getByText(/Selecciona un archivo PDF válido/).waitFor()
  await btn('Entendido').click()
  await obj('Informe posterior').waitFor()
  assert.deepEqual(errors, [])
  console.log(
    '✓ Ajustes de ventana, arrastre, tamaño, imágenes, resaltado, OCR, contraseña y documento inválido',
  )
} catch (e) {
  await screenshot('fallo-exploracion')
  console.log(await page.locator('[role=dialog]').allTextContents(), errors)
  throw e
} finally {
  await browser.close()
}
