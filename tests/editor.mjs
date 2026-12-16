// Start the local server first with python app.py --server, then run npm test.
import assert from 'node:assert/strict'
import { mkdir, readFile } from 'node:fs/promises'
import { fileURLToPath } from 'node:url'
import { join } from 'node:path'
import { chromium } from 'playwright'

const root = fileURLToPath(new URL('../', import.meta.url))
const out = join(root, 'tmp', 'qa-auto')
const url = process.env.PLIEGO_URL || 'http://127.0.0.1:5186/'
await mkdir(out, { recursive: true })
const browser = await chromium.launch({ channel: 'chrome', headless: true })
const page = await browser.newPage({ viewport: { width: 1440, height: 940 }, acceptDownloads: true })
await page.addInitScript(() => {
  // Sin File System Access, Pliego descarga los archivos como antes; estas pruebas esperan descargas.
  for (const k of ['showOpenFilePicker', 'showSaveFilePicker']) Object.defineProperty(window, k, { value: undefined, configurable: true })
  // Sin copias automáticas entre pruebas.
  Object.defineProperty(window, 'indexedDB', { value: undefined, configurable: true })
})
page.setDefaultTimeout(12_000)
const errors = []
page.on('pageerror', (e) => errors.push(e.message))
page.on('response', (res) => {
  if (res.url().includes('/api/') && !res.ok()) errors.push(res.status() + ' ' + res.url())
})

const title = (text) => page.getByTitle(text, { exact: true })
const button = (text) => page.getByRole('button', { name: text, exact: true })
const field = (text) => page.getByLabel(text, { exact: true })
const block = (text) => page.locator('.paper .object[aria-label=' + JSON.stringify(text) + ']')
const objects = page.locator('.paper .object.text')
const edit = page.locator('.paper textarea')
const press = (key) => page.keyboard.press(key)
const snap = async (name) => {
  await page.waitForTimeout(900)
  return page.screenshot({ path: join(out, name + '.png') })
}
const countPages = async (n) => assert.equal(await page.locator('.pageItem').count(), n)
const current = async (n) => assert.equal(await field('Número de página').inputValue(), String(n))
const filename = (name) =>
  page
    .locator('.filename > button > span')
    .getByText(name, { exact: true })
    .or(page.locator('.filename > button > span').filter({ hasText: name }))
    .first()
    .waitFor()

async function rasterReady() {
  await page.locator('.paper .raster img').waitFor()
  await page.waitForFunction(() => {
    const img = document.querySelector('.paper .raster img')
    return img && img.complete && img.naturalWidth > 0
  })
  assert.deepEqual(await page.locator('[role=alert]').allTextContents(), [])
}

async function openDocument(path, name) {
  const [chooser] = await Promise.all([
    page.waitForEvent('filechooser'),
    title('Abrir PDF o proyecto (Ctrl+O)').click(),
  ])
  await chooser.setFiles(path)
  await filename(name)
  await page.locator('.busy').waitFor({ state: 'hidden' })
  await rasterReady()
}

async function download(action, name, signature) {
  const [file] = await Promise.all([page.waitForEvent('download'), action()])
  assert.equal(file.suggestedFilename(), name)
  const path = join(out, name)
  await file.saveAs(path)
  assert.equal((await readFile(path)).subarray(0, signature.length).toString(), signature)
  await page.locator('.busy').waitFor({ state: 'hidden' })
  return path
}

async function writeText(text) {
  await edit.waitFor()
  await press('Control+a')
  await page.keyboard.insertText(text)
  assert.equal(await edit.inputValue(), text)
  await press('Escape')
  await block(text).waitFor()
}

async function setNumber(label, value) {
  await field(label).fill(String(value))
  await field(label).press('Enter')
  assert.equal(await field(label).inputValue(), String(value))
}

async function pageAction(n, action) {
  await title('Página ' + n).hover()
  await title('Opciones página ' + n).click()
  await page.locator('.pageMore .menu').getByRole('button', { name: action, exact: true }).click()
}

try {
  await page.goto(url)
  await rasterReady()
  await countPages(3)
  await snap('01-inicio')
  await openDocument(join(root, 'assets', 'demo.pdf'), 'demo.pdf')
  await current(1)
  const zoom = async () => Number.parseInt(await title('Nivel de zoom').innerText(), 10)
  const startZoom = await zoom()
  await title('Acercar').click()
  assert.equal(await zoom(), startZoom + 10)
  await title('Alejar').click()
  assert.equal(await zoom(), startZoom)
  await title('Ajustar página').click()
  assert.ok((await zoom()) < startZoom)
  await title('Ajustar página').click()
  assert.equal(await zoom(), startZoom)
  console.log('✓ Apertura del PDF de ejemplo y zoom')

  await block('Casa del Valle').click()
  await writeText('Casa del Lago')
  await title('Deshacer (Ctrl+Z)').click()
  await block('Casa del Valle').waitFor()
  await title('Rehacer (Ctrl+Y)').click()
  await block('Casa del Lago').waitFor()
  await field('Fuente').selectOption('Times New Roman')
  await setNumber('Tamaño', 36)
  await title('Cursiva (Ctrl+I)').click()
  await title('Subrayado (Ctrl+U)').click()
  await title('Subrayado (Ctrl+U)').click()
  await title('#2964f5').click()
  assert.equal(await field('Color hexadecimal').inputValue(), '#2964F5')
  await title('Centrar').click()
  assert.equal(await title('Centrar').getAttribute('aria-pressed'), 'true')
  await title('Izquierda').click()
  await setNumber('Interlineado', 1.15)
  await setNumber('Espaciado entre letras', 0.2)
  await title('Restaurar texto original').click()
  await block('Casa del Valle').waitFor()
  await press('Control+z')
  await block('Casa del Lago').waitFor()
  assert.equal(await field('Fuente').inputValue(), 'Times New Roman')
  assert.equal(await field('Estilo').inputValue(), '3')
  console.log('✓ Edición, historial y propiedades del texto')

  await press('Control+f')
  await field('Buscar texto').fill('Lago')
  await page.getByText('1 de 1', { exact: true }).waitFor()
  await page.getByPlaceholder('Reemplazar por').fill('Río')
  await button('Reemplazar').click()
  await block('Casa del Río').waitFor()
  await field('Buscar texto').fill('2026')
  const results = page.locator('.findBar small')
  assert.match(await results.innerText(), /^1 de [2-9]\d*$/)
  await title('Siguiente').click()
  assert.match(await results.innerText(), /^2 de /)
  await title('Anterior').click()
  await page.getByPlaceholder('Reemplazar por').fill('2031')
  await button('Todos').click()
  assert.equal(await results.innerText(), '0 de 0')
  await title('Cerrar búsqueda').click()
  await title('Página 1').click()
  await block('2031').waitFor()
  await block('Casa del Río').click()
  await press('Escape')
  await snap('02-editado')
  console.log('✓ Buscar y reemplazar una coincidencia o todas')

  await pageAction(1, 'Duplicar')
  await countPages(4)
  await current(2)
  await pageAction(2, 'Bajar')
  await current(3)
  await pageAction(3, 'Subir')
  await current(2)
  await pageAction(2, 'Eliminar')
  await countPages(3)
  await title('Página 1').click()
  await button('Añadir página').click()
  await current(2)
  await countPages(4)
  assert.equal(await objects.count(), 0)
  await title('Añadir texto (T)').click()
  await page.locator('.paper').click({ position: { x: 105, y: 155 } })
  await writeText('Nota añadida')
  await press('Control+b')
  assert.equal(await title('Negrita (Ctrl+B)').getAttribute('aria-pressed'), 'true')
  await press('Control+d')
  assert.equal(await objects.count(), 2)
  await press('Delete')
  assert.equal(await objects.count(), 1)
  await press('Control+z')
  assert.equal(await objects.count(), 2)
  await press('Control+y')
  assert.equal(await objects.count(), 1)
  await block('Nota añadida').click()
  await press('Escape')
  await button('Posición y tamaño').click()
  await setNumber('Posición X', 85)
  await setNumber('Posición Y', 120)
  await setNumber('Ancho', 190)
  await press('Shift+ArrowRight')
  assert.equal(await field('Posición X').inputValue(), '95')
  await snap('03-nueva-pagina')
  console.log('✓ Páginas, altas, bajas, duplicación y posición')

  await title('Página 1').click()
  await title('Vista previa').click()
  await page.locator('.paper.mode-preview').waitFor()
  await rasterReady()
  assert.equal(await objects.count(), 0)
  await snap('04-previa')
  await title('Vista previa').click()
  await block('Casa del Río').waitFor()
  await title('Otras opciones de guardado').click()
  const project = await download(
    () => button('Guardar proyecto editable').click(),
    'demo.pliego',
    'PLIEGO-1\n',
  )
  const pdf = await download(() => title('Exportar PDF (Ctrl+S)').click(), 'demo - editado.pdf', '%PDF-')
  await openDocument(pdf, 'demo - editado.pdf')
  await countPages(4)
  await block('Casa del Río').waitFor()
  assert.equal(await block('Casa del Valle').count(), 0)
  await block('2031').waitFor()
  await title('Página siguiente').click()
  await block('Nota añadida').waitFor()
  await current(2)
  await title('Página anterior').click()
  await press('Control+f')
  await field('Buscar texto').fill('2026')
  assert.equal(await results.innerText(), '0 de 0')
  await title('Cerrar búsqueda').click()
  console.log('✓ Vista previa, exportación y reapertura con los textos guardados')

  await openDocument(project, 'demo.pdf')
  await countPages(4)
  await block('Casa del Río').click()
  await press('Escape')
  assert.equal(await field('Fuente').inputValue(), 'Times New Roman')
  assert.equal(await field('Tamaño').inputValue(), '36')
  assert.equal(await field('Color hexadecimal').inputValue(), '#2964F5')
  await title('Página 2').click()
  await block('Nota añadida').waitFor()
  await title('Página 1').click()
  await block('Casa del Río').click()
  await press('Escape')
  await title('Restaurar texto original').click()
  await block('Casa del Valle').waitFor()
  assert.equal(await block('Casa del Río').count(), 0)
  await press('Control+z')
  await block('Casa del Río').waitFor()
  await title('Archivo y proyecto').click()
  await button('Nuevo PDF en blanco').click()
  await page.getByRole('dialog').getByText('Cancelar').click()
  await block('Casa del Río').waitFor()
  assert.deepEqual(errors, [])
  console.log('✓ Proyecto editable, restauración y cancelación del cambio de archivo')
} catch (error) {
  await snap('error').catch(() => {})
  console.error('Diálogos abiertos', await page.locator('[role=dialog]').allTextContents())
  console.error('Errores detectados', errors)
  throw error
} finally {
  await browser.close()
}
