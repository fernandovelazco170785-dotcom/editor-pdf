// PLIEGO_URL=http://127.0.0.1:5210/ node tests/lotes.mjs
import assert from 'node:assert/strict'
import { execFileSync } from 'node:child_process'
import { existsSync } from 'node:fs'
import { mkdir } from 'node:fs/promises'
import { join } from 'node:path'
import { fileURLToPath } from 'node:url'
import { chromium } from 'playwright'

const root = fileURLToPath(new URL('../', import.meta.url))
const output = join(root, 'tmp', 'qa-lotes')
await mkdir(output, { recursive: true })
const localPython = join(root, '.venv', 'Scripts', 'python.exe')
const python = existsSync(localPython) ? localPython : 'python'
const run = (code) =>
  execFileSync(python, ['-B', '-X', 'utf8', '-c', code], { cwd: output, encoding: 'utf8' })
const url = process.env.PLIEGO_URL || 'http://127.0.0.1:5210/'
run(`
import pymupdf as fitz
with fitz.open() as doc:
    p = doc.new_page(width=440, height=300)
    p.insert_text((34, 87), "Texto digital", fontsize=24)
    for text in ["Informe de enero", "Informe de marzo"]:
        with fitz.open() as source:
            sheet = source.new_page(width=440, height=300)
            sheet.insert_text((34, 87), text, fontsize=24)
            sheet.insert_text((34, 130), "Datos de prueba", fontsize=17)
            raster = sheet.get_pixmap(dpi=216)
        doc.new_page(width=440, height=300).insert_image((0, 0, 440, 300), pixmap=raster)
    with open("Lotes.pdf","wb") as dest:
        dest.write(doc.tobytes(deflate=True))
`)

const browser = await chromium.launch({ channel: 'chrome', headless: true })
const page = await browser.newPage({ viewport: { width: 1460, height: 940 }, acceptDownloads: true })
await page.addInitScript(() => {
  // Sin File System Access, Pliego descarga los archivos como antes; estas pruebas esperan descargas.
  for (const k of ['showOpenFilePicker', 'showSaveFilePicker']) Object.defineProperty(window, k, { value: undefined, configurable: true })
  // Sin copias automáticas entre pruebas.
  Object.defineProperty(window, 'indexedDB', { value: undefined, configurable: true })
})
page.setDefaultTimeout(15_000)
const errors = []
const sources = []
page.on('pageerror', (e) => errors.push(e.message))
page.on('response', (r) => {
  if (!r.url().includes('/api/')) return
  if (!r.ok()) errors.push(r.status() + ' ' + r.url())
  if (r.url().endsWith('/api/ocr')) sources.push(r.request().postDataJSON().src)
})
const title = (name) => page.getByTitle(name, { exact: true })
const block = (name) => page.locator('.paper .object.text[aria-label=' + JSON.stringify(name) + ']')
const objects = page.locator('.paper .object.text')
const changePage = async (n) => {
  await title('Página ' + n).click()
  assert.equal(await page.getByLabel('Número de página', { exact: true }).inputValue(), String(n))
  await page.locator('.paper .raster img').waitFor()
}
const snap = (name) => page.screenshot({ path: join(output, name + '.png') })
try {
  await page.goto(url)
  const [chooser] = await Promise.all([
    page.waitForEvent('filechooser'),
    title('Abrir PDF o proyecto (Ctrl+O)').click(),
  ])
  await chooser.setFiles(join(output, 'Lotes.pdf'))
  await block('Texto digital').waitFor()
  await changePage(2)
  assert.equal(await objects.count(), 0)
  await title('Reconocimiento de texto en escaneos').click()
  const scope = page.getByLabel('Páginas para OCR')
  assert.equal(await scope.inputValue(), 'page')
  assert.equal(await scope.locator('option[value="all"]').innerText(), 'Todas las páginas escaneadas (2)')
  await scope.selectOption('all')
  await page.locator('select').filter({ has: page.locator('option[value="spa"]') }).selectOption('spa')
  await snap('01-alcance')
  await page.getByRole('dialog').getByRole('button', { name: 'Reconocer texto', exact: true }).click()
  await block('Informe de enero').waitFor()
  assert.deepEqual(sources, [1, 2])
  await changePage(3)
  await block('Informe de marzo').waitFor()
  await snap('02-reconocido')
  await title('Deshacer (Ctrl+Z)').click()
  for (const n of [2, 3]) {
    await changePage(n)
    assert.equal(await objects.count(), 0)
  }
  await changePage(1)
  await block('Texto digital').waitFor()
  await title('Rehacer (Ctrl+Y)').click()
  await changePage(2)
  await block('Informe de enero').waitFor()
  await changePage(3)
  await block('Informe de marzo').waitFor()
  assert.deepEqual(sources, [1, 2])
  const [file] = await Promise.all([
    page.waitForEvent('download'),
    title('Exportar PDF (Ctrl+S)').click(),
  ])
  await file.saveAs(join(output, 'Resultado.pdf'))
  run(`
import pymupdf as fitz
with fitz.open("Lotes.pdf") as original, fitz.open("Resultado.pdf") as saved:
    assert len(saved) == 3
    for i, title in enumerate(["Texto digital", "Informe de enero", "Informe de marzo"]):
        text = saved[i].get_text()
        assert text.count(title) == 1, repr(text)
        if i:
            assert not original[i].get_text().strip()
            assert text.count("Datos de prueba") == 1, repr(text)
            assert all(s["type"] == 3 for s in saved[i].get_texttrace())
        assert saved[i].get_pixmap(dpi=144).samples == original[i].get_pixmap(dpi=144).samples
`)
  assert.deepEqual(errors, [])
  console.log('✓ Dos escaneos, página digital omitida, deshacer y rehacer por lote, PDF buscable sin cambios visuales.')
} catch (error) {
  await snap('error').catch(() => {})
  console.error(errors)
  throw error
} finally {
  await browser.close()
}
