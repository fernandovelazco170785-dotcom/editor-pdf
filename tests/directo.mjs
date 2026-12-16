// Regresiones de edición sobre el PDF activo y OCR de imágenes recién insertadas.
import assert from 'node:assert/strict'
import { execFileSync } from 'node:child_process'
import { mkdir } from 'node:fs/promises'
import { chromium } from 'playwright'
const url = process.env.PLIEGO_URL || 'http://127.0.0.1:5191/'
const out = 'tmp/qa-directo/'
await mkdir(out, { recursive: true })
const py = (code) =>
  execFileSync('.venv/Scripts/python.exe', ['-X', 'utf8', '-c', code], { encoding: 'utf8' })
py(
  'import pymupdf as f; d=f.open(); p=d.new_page(width=360,height=92); p.insert_text((14,42),"Informe de enero",fontsize=32);p.insert_text((14,75),"Prueba local",fontsize=21);p.get_pixmap(matrix=f.Matrix(2,2)).save("tmp/qa-directo/letras.png")',
)
const browser = await chromium.launch({ channel: 'chrome', headless: true })
const page = await browser.newPage({ viewport: { width: 1440, height: 930 } })
await page.addInitScript(() => {
  // Sin File System Access, Pliego descarga los archivos como antes; estas pruebas esperan descargas.
  for (const k of ['showOpenFilePicker', 'showSaveFilePicker']) Object.defineProperty(window, k, { value: undefined, configurable: true })
  // Sin copias automáticas entre pruebas.
  Object.defineProperty(window, 'indexedDB', { value: undefined, configurable: true })
})
page.setDefaultTimeout(15000)
const t = (s) => page.getByTitle(s, { exact: true })
const b = (s) => page.getByRole('button', { name: s, exact: true })
const tools = page.getByRole('toolbar')
const dialog = page.getByRole('dialog')
const obj = (s) => page.locator('.paper .object[aria-label="' + s + '"]')
const n = () => page.locator('.pageItem').count()
const apply = async () => {
  const [res] = await Promise.all([
    page.waitForResponse((r) => r.url().endsWith('/api/tools')),
    b('Aplicar al PDF').click(),
  ])
  const data = await res.json()
  assert.equal(res.status(), 200, JSON.stringify(data.error))
  if (data.unchanged) await t('Cerrar herramientas').click()
  await dialog.waitFor({ state: 'hidden' })
}
const errors = [],
  downloads = []
page.on('pageerror', (e) => errors.push(e.message))
page.on('download', (d) => downloads.push(d.suggestedFilename()))
const shot = (name) => page.screenshot({ path: out + name + '.png' })
async function saveAs(name) {
  const file = page.waitForEvent('download')
  await t('Exportar PDF (Ctrl+S)').click()
  if (await b('Exportar de todos modos').isVisible()) await b('Exportar de todos modos').click()
  await (await file).saveAs(out + name)
}
async function openTool(s) {
  await tools.getByRole('button', { name: s, exact: true }).click()
  await dialog.waitFor()
}
const field = page.getByPlaceholder('Todas las páginas')
try {
  await page.goto(url)
  await obj('Casa del Valle').waitFor()
  assert.equal(await tools.getByRole('button').count(), 9)
  for (const width of [390, 640, 900, 1024, 1366, 1440]) {
    await page.setViewportSize({ width, height: width === 390 ? 844 : 930 })
    await page.waitForTimeout(350)
    assert.ok(
      await tools.evaluate((el) => el.scrollWidth === el.clientWidth),
      'Barra fuera del ancho de ' + width,
    )
    await shot('ancho-' + width)
  }
  await obj('Casa del Valle').click()
  await page.locator('.paper textarea').fill('Casa del Bosque')
  await page.keyboard.press('Escape')
  await openTool('Extraer páginas')
  await field.fill('1, 3')
  await apply()
  assert.equal(await n(), 2)
  await obj('Casa del Bosque').waitFor()
  await t('Deshacer (Ctrl+Z)').click()
  assert.equal(await n(), 3)
  await obj('Casa del Bosque').waitFor()
  await t('Rehacer (Ctrl+Y)').click()
  assert.equal(await n(), 2)
  await openTool('Unir PDF')
  await page.getByLabel('Segundo PDF').setInputFiles('assets/demo.pdf')
  await apply()
  assert.equal(await n(), 5)
  await openTool('Girar páginas')
  await field.fill('2')
  await apply()
  await openTool('Numerar páginas')
  await dialog.getByRole('spinbutton').fill('101')
  await apply()
  await openTool('Marca de agua')
  await field.fill('1')
  await dialog.getByLabel('Texto', { exact: true }).fill('MUESTRA')
  await apply()
  await openTool('Comprimir PDF')
  await apply()
  await openTool('Proteger PDF')
  await page.getByLabel('Contraseña de apertura').fill('prueba31')
  await page.getByLabel('Confirmar contraseña').fill('prueba31')
  await apply()
  await page.locator('.filename [aria-label="PDF protegido"]').waitFor()
  await t('Deshacer (Ctrl+Z)').click()
  assert.equal(await page.locator('.filename [aria-label="PDF protegido"]').count(), 0)
  await t('Rehacer (Ctrl+Y)').click()
  await openTool('Extraer texto')
  assert.match(await page.getByLabel('Texto extraído').inputValue(), /Casa del Bosque/)
  await t('Cerrar herramientas').click()
  await openTool('Numerar páginas')
  await field.fill('5')
  await dialog.getByRole('spinbutton').fill('201')
  await apply()
  assert.deepEqual(downloads, [])
  await saveAs('cadena.pdf')
  console.log(
    py(
      'import pymupdf as f; d=f.open("tmp/qa-directo/cadena.pdf");assert d.needs_pass and d.authenticate("prueba31");assert len(d)==5 and d[1].rotation==90; txt=d[0].get_text(); assert all(v in txt for v in ["Casa del Bosque","101","MUESTRA"]),txt; assert "201" in d[4].get_text();print("Cadena de operaciones sin descargas, historial y exportación cifrada OK")',
    ),
  )
  await t('Archivo y proyecto').click()
  await b('Nuevo PDF en blanco').click()
  await page.getByText('Sin título.pdf', { exact: true }).waitFor()
  await t('Reconocimiento de texto en escaneos').click()
  await page.getByText(/Añade una imagen o abre/).waitFor()
  await page
    .locator('input[type=file]')
    .last()
    .setInputFiles(out + 'letras.png')
  await page.locator('.object.image').waitFor()
  await t('Reconocimiento de texto en escaneos').click()
  await page.getByLabel('Páginas para OCR').waitFor()
  await shot('png')
  await dialog.getByRole('button', { name: 'Reconocer texto' }).click()
  await obj('Informe de enero').waitFor()
  await t('Deshacer (Ctrl+Z)').click()
  await page.locator('.object.image').waitFor()
  await t('Rehacer (Ctrl+Y)').click()
  await obj('Informe de enero').click()
  await page.locator('.paper textarea').fill('Informe de abril')
  await page.keyboard.press('Escape')
  await page.waitForTimeout(600)
  await shot('editada')
  await saveAs('ocr.pdf')
  console.log(
    py(
      'import pymupdf as f; d=f.open("tmp/qa-directo/ocr.pdf"); t=d[0].get_text();assert t.count("Informe de abril")==1 and "enero" not in t and "Prueba local" in t,t;print("OCR de PNG insertado en PDF nuevo y reemplazo OK")',
    ),
  )
  await t('Otras opciones de guardado').click()
  const pr = page.waitForEvent('download')
  await b('Guardar proyecto editable').click()
  await (await pr).saveAs(out + 'ocr.pliego')
  await page
    .locator('input[type=file]')
    .first()
    .setInputFiles(out + 'ocr.pliego')
  await page.locator('.busy').waitFor({ state: 'hidden' })
  await obj('Informe de abril').waitFor()
  py(
    'from PIL import Image;Image.open("tmp/qa-directo/letras.png").save("tmp/qa-directo/letras.jpg",quality=95);Image.new("RGB",(320,120),"white").save("tmp/qa-directo/vacia.png")',
  )
  await b('Añadir página').click()
  await page
    .locator('input[type=file]')
    .last()
    .setInputFiles(out + 'letras.jpg')
  await page.locator('.object.image').waitFor()
  await t('Reconocimiento de texto en escaneos').click()
  await dialog.getByRole('button', { name: 'Reconocer texto' }).click()
  await obj('Informe de enero').waitFor()
  await saveAs('hoja.pdf')
  console.log(
    py(
      'import pymupdf as f; d=f.open("tmp/qa-directo/hoja.pdf");assert "Informe de abril" in d[0].get_text() and "Informe de enero" in d[1].get_text();print("Proyecto recuperado y OCR en página añadida OK")',
    ),
  )
  await b('Añadir página').click()
  await page
    .locator('input[type=file]')
    .last()
    .setInputFiles(out + 'vacia.png')
  await page.locator('.object.image').waitFor()
  await t('Reconocimiento de texto en escaneos').click()
  await dialog.getByRole('button', { name: 'Reconocer texto' }).click()
  await page.getByText(/No se detectó texto nuevo/).waitFor()
  await b('Entendido').click()
  await page.locator('.object.image').waitFor()
  await t('Deshacer (Ctrl+Z)').click()
  assert.equal(await page.locator('.object.image').count(), 0)
  console.log('Imagen sin texto preservada e historial intacto')
  assert.deepEqual(errors, [])
} catch (e) {
  await shot('fallo')
  console.log(errors, await page.locator('[role=alert],.dialog').allTextContents())
  throw e
} finally {
  await browser.close()
}
