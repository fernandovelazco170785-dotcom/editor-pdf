// Requiere el servidor de Pliego ya iniciado. No llama a ningún modelo de IA.
import assert from 'node:assert/strict'
import { execFileSync } from 'node:child_process'
import { mkdir, readFile, stat } from 'node:fs/promises'
import { join } from 'node:path'
import { fileURLToPath } from 'node:url'
import { chromium } from 'playwright'

const root = fileURLToPath(new URL('..', import.meta.url))
const out = join(root, 'tmp', 'qa-tools')
const url = process.env.PLIEGO_URL || 'http://127.0.0.1:5188/'
const demo = join(root, 'assets', 'demo.pdf')
const python = join(root, '.venv', 'Scripts', 'python.exe')
await mkdir(out, { recursive: true })

// Leer los bytes descargados con un proceso independiente del servidor.
function inspect(path, password = '') {
  const code = `
import json, sys, pymupdf as fitz
with fitz.open(sys.argv[1]) as pdf:
    locked = bool(pdf.needs_pass)
    if locked:
        assert not pdf.authenticate("prueba-incorrecta")
        assert pdf.authenticate(sys.argv[2])
    pages = [dict(text=p.get_text(), rotation=p.rotation) for p in pdf]
    print(json.dumps(dict(locked=locked, encryption=pdf.metadata["encryption"], pages=pages)))
`
  return JSON.parse(
    execFileSync(python, ['-B', '-X', 'utf8', '-c', code, path, password], {
      encoding: 'utf8',
      windowsHide: true,
    }),
  )
}

const browser = await chromium.launch({ channel: 'chrome', headless: true })
const page = await browser.newPage({ acceptDownloads: true, viewport: { width: 1440, height: 940 } })
await page.addInitScript(() => {
  // Sin File System Access, Pliego descarga los archivos como antes; estas pruebas esperan descargas.
  for (const k of ['showOpenFilePicker', 'showSaveFilePicker']) Object.defineProperty(window, k, { value: undefined, configurable: true })
  // Sin copias automáticas entre pruebas.
  Object.defineProperty(window, 'indexedDB', { value: undefined, configurable: true })
})
page.setDefaultTimeout(20_000)
const errors = []
page.on('pageerror', (e) => errors.push(e.message))
page.on('response', (res) => {
  if (res.url().includes('/api/') && !res.ok()) errors.push(res.status() + ' ' + res.url())
})
page.on('request', (request) => {
  if (request.url().includes('/api/ai/generate')) errors.push('Se inició una generación sin confirmación.')
})
const tools = page.getByRole('dialog', { name: 'Herramientas PDF' })
const title = (text) => page.getByTitle(text, { exact: true })
const button = (text) => tools.getByRole('button', { name: text, exact: true })
const range = tools.getByPlaceholder('Todas las páginas')
const second = tools.getByLabel('Segundo PDF')
const snap = (name) => page.screenshot({ path: join(out, name + '.png') })
const edited = 'Casa del Río'
const original = 'Casa del Valle'
const block = (text) => page.locator('.paper .object[aria-label=' + JSON.stringify(text) + ']')

async function choose(tool) {
  if (await tools.isVisible()) await tools.getByTitle('Cerrar herramientas').click()
  await page.getByRole('toolbar').getByRole('button', { name: tool, exact: true }).click()
  await tools.locator('.toolBody').waitFor()
}

async function download(name, action = 'Descargar copia') {
  const [file] = await Promise.all([page.waitForEvent('download'), button(action).click()])
  assert.ok(file.suggestedFilename().endsWith(' - ' + name), file.suggestedFilename())
  const path = join(out, name)
  await file.saveAs(path)
  if (action !== 'Guardar TXT') await tools.locator('.toolSuccess').waitFor()
  return path
}

try {
  await page.goto(url)
  await page.locator('.paper .raster img').waitFor()
  await block(original).click()
  const editor = page.locator('.paper textarea')
  await editor.press('Control+a')
  await page.keyboard.insertText(edited)
  await editor.press('Escape')
  await block(edited).waitFor()
  await title('Herramientas PDF').click()
  await page.getByRole('toolbar').waitFor({ state: 'hidden' })
  await title('Herramientas PDF').click()
  await page.getByRole('toolbar').waitFor()
  await page.waitForTimeout(750)
  await snap('01-herramientas')

  await choose('Extraer páginas')
  assert.equal(await range.inputValue(), '1')
  await range.fill('1, 3')
  const selection = await download('Selección.pdf')
  const extracted = inspect(selection).pages
  assert.equal(extracted.length, 2)
  assert.ok(extracted[0].text.includes(edited))
  assert.ok(!extracted[0].text.includes(original))
  assert.match(extracted[1].text, /Materiales y acabados/)
  await choose('Unir PDF')
  await button('Descargar copia').click()
  assert.match(await tools.getByRole('alert').innerText(), /segundo PDF/)
  await second.setInputFiles(selection)
  const merged = inspect(await download('Unido.pdf')).pages
  assert.equal(merged.length, 5)
  assert.ok(merged[3].text.includes(edited))
  assert.ok(merged[4].text.includes('Materiales y acabados'))
  console.log('✓ Extracción y unión de PDF con la edición actual')

  await choose('Girar páginas')
  await range.fill('2-3')
  await button('180°').click()
  const rotated = inspect(await download('Girado.pdf')).pages
  assert.deepEqual(
    rotated.map((p) => p.rotation),
    [0, 180, 180],
  )
  await choose('Numerar páginas')
  await range.fill('1,3')
  await tools.getByRole('spinbutton').fill('77')
  await tools.getByRole('combobox').selectOption('center')
  const numbered = inspect(await download('Numerado.pdf')).pages
  assert.match(numbered[0].text, /\n77\s*$/)
  assert.doesNotMatch(numbered[1].text, /\n78\s*$/)
  assert.match(numbered[2].text, /\n78\s*$/)
  await choose('Marca de agua')
  await range.fill('2')
  await tools.getByLabel('Texto', { exact: true }).fill('REVISIÓN FINAL')
  await tools.getByRole('slider').press('ArrowRight')
  await snap('02-marca')
  const marked = inspect(await download('Con marca.pdf')).pages
  assert.deepEqual(
    marked.map((p) => p.text.includes('REVISIÓN FINAL')),
    [false, true, false],
  )
  console.log('✓ Giro, numeración y marca de agua por intervalos')

  await choose('Proteger PDF')
  const password = 'Clave-prueba-2026'
  await tools.getByLabel('Contraseña de apertura').fill(password)
  await tools.getByLabel('Confirmar contraseña').fill('no-coincide')
  await button('Descargar copia').click()
  assert.match(await tools.getByRole('alert').innerText(), /misma contraseña/)
  await tools.getByLabel('Confirmar contraseña').fill(password)
  const locked = inspect(await download('Protegido.pdf'), password)
  assert.equal(locked.locked, true)
  assert.match(locked.encryption, /256-bit AES/)
  assert.ok(locked.pages[0].text.includes(edited))
  await choose('Comprimir PDF')
  const [res, compact] = await Promise.all([
    page.waitForResponse((r) => r.url().endsWith('/api/tools') && r.request().method() === 'POST'),
    download('Comprimido.pdf'),
  ])
  assert.ok((await stat(compact)).size <= Number(await res.headerValue('X-Original-Size')))
  assert.ok(inspect(compact).pages[0].text.includes(edited))
  await choose('Extraer texto')
  const text = await readFile(await download('Texto.txt', 'Descargar TXT'), 'utf8')
  assert.ok(text.includes(edited) && text.includes('Página 3') && !text.includes(original))
  console.log('✓ Contraseña, compresión y descarga de texto')

  await choose('Comparar versiones')
  await second.setInputFiles(demo)
  await button('Comparar ahora').click()
  const report = tools.locator('.comparePane')
  await report.waitFor()
  assert.equal(await report.locator('strong').first().innerText(), '1 página con cambios')
  assert.ok((await report.locator('.removed').allTextContents()).join('\n').includes(edited))
  assert.ok((await report.locator('.added').allTextContents()).join('\n').includes(original))
  await snap('03-diferencias')
  const diff = await readFile(await download('Comparación.txt', 'Guardar TXT'), 'utf8')
  assert.ok(diff.includes('[p. 1]') && diff.includes(edited) && diff.includes(original))
  await button('Analizar con IA').click()
  await tools.waitFor({ state: 'hidden' })
  const assistant = page.locator('aside.assistant')
  await assistant
    .locator('.actionTiles button[aria-pressed=true]')
    .filter({ hasText: 'Analizar cambios' })
    .waitFor()
  const scope = assistant.getByLabel('Contenido de la consulta')
  assert.equal(await scope.inputValue(), 'compare')
  assert.ok(await scope.isDisabled())
  await assistant.locator('.reviewSource').click()
  const context = await assistant.locator('.aiSource pre').textContent()
  assert.equal(context.trim(), diff.trim())
  await snap('04-analizar-cambios')
  await title('Cerrar asistente').click()
  await block(edited).waitFor()
  assert.equal(await page.locator('.pageItem').count(), 3)
  assert.deepEqual(errors, [])
  console.log('✓ Comparación, informe TXT y contexto de Analizar cambios sin ejecutar IA')
} catch (error) {
  await snap('error').catch(() => {})
  console.error('Avisos', await page.locator('[role=alert]').allTextContents(), errors)
  throw error
} finally {
  await browser.close()
}
