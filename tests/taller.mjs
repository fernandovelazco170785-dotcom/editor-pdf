import { chromium } from 'playwright'
import assert from 'node:assert/strict'
import { mkdir } from 'node:fs/promises'
import { execFileSync } from 'node:child_process'
const url = process.env.PLIEGO_URL || 'http://127.0.0.1:5190/'
const out = 'tmp/qa-taller/'
await mkdir(out, { recursive: true })
const browser = await chromium.launch({ channel: 'chrome', headless: true })
const page = await browser.newPage({ viewport: { width: 1440, height: 944 } })
await page.addInitScript(() => {
  // Sin File System Access, Pliego descarga los archivos como antes; estas pruebas esperan descargas.
  for (const k of ['showOpenFilePicker', 'showSaveFilePicker']) Object.defineProperty(window, k, { value: undefined, configurable: true })
  // Sin copias automáticas entre pruebas.
  Object.defineProperty(window, 'indexedDB', { value: undefined, configurable: true })
})
const errors = []
page.setDefaultTimeout(10000)
page.on('pageerror', (e) => errors.push(e.message))
page.on('response', (r) => {
  if (r.status() >= 400) errors.push(r.url() + ' ' + r.status())
})
const t = (s) => page.getByTitle(s, { exact: true })
const b = (s) => page.getByRole('button', { name: s, exact: true })
const pane = page.locator('.structure')
const f = (s) => pane.getByLabel(s, { exact: true })
const enter = async () => {
  await t('Estructura, tablas y formularios').click()
  await pane.waitFor()
}
const accept = async () => {
  await b('Aplicar cambios').click()
  await pane.waitFor({ state: 'hidden' })
}
const shot = async (s) => {
  await page.waitForTimeout(800)
  await page.screenshot({ path: out + s + '.png' })
}
const file = async (s, btn) => {
  const res = page.waitForEvent('download', { timeout: 30000 })
  await btn.click()
  await (await res).saveAs(out + s)
}
try {
  await page.goto(url)
  await page.locator('.object[aria-label="Casa del Valle"]').waitFor()
  await t('Archivo y proyecto').click()
  await b('Ejemplo de estructura').click()
  await t('Página 4').waitFor()
  await enter()
  await shot('columnas')
  const ordered = await pane.locator('.pickRow span').allTextContents()
  assert.match(ordered.at(-2), /PROYECTO DE MUESTRA/)
  assert.ok(ordered.findIndex((s) => s.startsWith('El comedor')) < ordered.indexOf('La terraza'))
  console.log(
    'Orden',
    (await pane.locator('.pickRow span').allTextContents()).map((x) => x.slice(0, 22)),
  )
  await t('Hoja siguiente').click()
  await b('Tablas').click()
  const input = f('Fila 6, columna 3')
  assert.equal(await input.inputValue(), '')
  await input.fill('400.000')
  await shot('tabla')
  await accept()
  await t('Página 3').click()
  await enter()
  await f('Responsable').fill('Natalia Pérez')
  await f('Etapa del proyecto').selectOption('Planos')
  await f('Virtual').check()
  await shot('formulario')
  await accept()
  await t('Página 4').click()
  await t('Reconocimiento de texto en escaneos').click()
  await page.getByLabel('Fondo del escaneo').selectOption('foto')
  const req = page.waitForResponse((r) => r.url().endsWith('/api/ocr'), { timeout: 90000 })
  await page.getByRole('dialog').getByRole('button', { name: 'Reconocer texto' }).click()
  const result = await (await req).json()
  console.log(
    'OCR',
    result.blocks?.map((v) => [v.text, v.backgroundMode]),
  )
  assert.ok(result.blocks?.some((v) => v.backgroundMode === 'foto' && v.text === 'Casa del Valle'))
  assert.equal(result.blocks.length, 1)
  await page.locator('.object[aria-label="Casa del Valle"]').click()
  await page.getByLabel('Editar contenido del texto').fill('Casa del Lago')
  await page.keyboard.press('Escape')
  await t('Vista previa').click()
  await page.waitForTimeout(1200)
  await shot('foto')
  await t('Vista previa').click()
  await t('Otras opciones de guardado').click()
  await file('resultado.pliego', b('Guardar proyecto editable'))
  await page
    .locator('input[type=file]')
    .first()
    .setInputFiles(out + 'resultado.pliego')
  await page.locator('.busy').waitFor({ state: 'hidden', timeout: 90000 })
  await t('Página 1').click()
  await file('resultado.pdf', t('Exportar PDF (Ctrl+S)'))
  execFileSync('.venv/Scripts/python.exe', [
    '-X',
    'utf8',
    '-c',
    "import pymupdf as f,forms_pdf\nwith f.open('tmp/qa-taller/resultado.pdf') as d:\n assert len(d)==4 and '400.000' in d[1].get_text()\n v={a['name']:a['value'] for a in forms_pdf.extract(d[2])};assert v['responsable']=='Natalia Pérez' and v['modalidad']=='Virtual' and v['etapa']=='Planos',v\n assert 'Casa del Lago' in d[3].get_text() and 'Casa del Valle' not in d[3].get_text(); d[3].get_pixmap(matrix=f.Matrix(1,1)).save('tmp/qa-taller/foto-pdf.png')",
  ])
  assert.deepEqual(errors, [])
  console.log(
    '✓ Ejemplo integrado, presupuesto, formulario, OCR fotográfico y edición tras recuperar el proyecto.',
  )
} catch (e) {
  await shot('fallo')
  console.log(await page.locator('[role=alert],.dialog').allTextContents(), errors)
  throw e
} finally {
  await browser.close()
}
