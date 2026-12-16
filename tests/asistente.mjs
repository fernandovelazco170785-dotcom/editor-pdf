import { chromium } from 'playwright'
import { mkdir } from 'node:fs/promises'
import { execFileSync } from 'node:child_process'
import assert from 'node:assert/strict'
const url = process.env.PLIEGO_URL || 'http://127.0.0.1:5188/'
const out = 'tmp/qa-ai/'
await mkdir(out, { recursive: true })
const browser = await chromium.launch({ channel: 'chrome', headless: true })
const page = await browser.newPage({ viewport: { width: 1440, height: 928 } })
await page.addInitScript(() => {
  // Sin File System Access, Pliego descarga los archivos como antes; estas pruebas esperan descargas.
  for (const k of ['showOpenFilePicker', 'showSaveFilePicker']) Object.defineProperty(window, k, { value: undefined, configurable: true })
  // Sin copias automáticas entre pruebas.
  Object.defineProperty(window, 'indexedDB', { value: undefined, configurable: true })
})
const t = (s) => page.getByTitle(s, { exact: true })
const a = page.locator('aside.assistant')
const btn = (s) => a.getByRole('button', { name: s, exact: true })
const field = (s) => a.getByLabel(s, { exact: true })
const set = async () => {
  await page.waitForTimeout(820)
}
const shot = async (name) => {
  await set()
  await page.screenshot({ path: out + name + '.png' })
}
const generate = async () => {
  const res = page.waitForResponse((r) => r.url().endsWith('/api/ai/generate'), { timeout: 140000 })
  await t('Ejecutar consulta').click()
  const r = await res
  const result = await r.json()
  assert.equal(r.status(), 200, JSON.stringify(result))
  assert.equal(result.cloud, false)
  await a.locator('.answerText').waitFor()
  return result.text
}
const errors = []
page.on('pageerror', (e) => errors.push(e.message))
page.setDefaultTimeout(14000)
let sends = 0
await page.route('**/api/ai/generate', async (route) => {
  const data = route.request().postDataJSON()
  if (data.provider !== 'ollama' || data.allowCloud || /cloud/.test(data.model)) {
    errors.push('Unexpected remote request')
    await route.abort()
    return
  }
  sends++
  await route.continue()
})
try {
  await page.goto(url)
  await page.locator('.paper .raster img').waitFor()
  await shot('inicio')
  const fonts = await page.getByLabel('Fuente', { exact: true }).locator('option').count()
  console.log('Fuentes', fonts)
  assert.ok(fonts > 20)
  await t('Asistente IA').click()
  await a.getByText('qwen3.5:2b', { exact: true }).waitFor()
  await shot('asistente')
  await t('Configurar IA').click()
  assert.equal(await field('Modelo Ollama').inputValue(), 'qwen3.5:2b')
  const embed = await field('Modelo de búsqueda semántica').inputValue()
  console.log('Local + búsqueda', embed)
  await shot('modelos')
  await field('Modelo Ollama').selectOption('kimi-k3:cloud')
  await a.locator('button.aiRun').click()
  await field('Instrucciones para la IA').fill('¿Cuántas páginas hay?')
  await t('Revisar envío').click()
  await a.getByText('Confirmar envío a la nube').waitFor()
  assert.ok((await a.locator('pre').textContent()).includes('Casa del Valle'))
  await btn('Cancelar').click()
  await t('Configurar IA').click()
  await field('Modelo Ollama').selectOption('qwen3.5:2b')
  for (const provider of ['openai', 'anthropic', 'deepseek', 'gemini', 'openrouter']) {
    await field('Proveedor IA').selectOption(provider)
    assert.ok(await field('Modelo de API').inputValue())
    const secret = a.locator('input[type=password]')
    assert.equal(await secret.inputValue(), '')
    await secret.fill('prueba-local-no-enviar')
    if (provider === 'openai') await shot('openai')
    await a.locator('button.aiRun').click()
    await t('Revisar envío').click()
    await a.getByText('Confirmar envío a la nube').waitFor()
    await btn('Cancelar').click()
    await t('Configurar IA').click()
    await btn('Borrar clave de sesión').click()
  }
  assert.equal(sends, 0)
  console.log('✓ Los seis accesos remotos se detienen antes de enviar.')
  await field('Proveedor IA').selectOption('ollama')
  await a.locator('button.aiRun').click()
  await field('Instrucciones para la IA').fill(
    '¿Cuál es la ubicación de la casa del Valle? Responde en una frase breve con la página de referencia.',
  )
  const text = await generate()
  console.log('Respuesta local:', text.slice(0, 230))
  assert.match(text, /Medell/i)
  await shot('respuesta')
  await t('Ir a página 1').click()
  await btn('Insertar en página nueva').click()
  assert.equal(await page.locator('.pageItem').count(), 4)
  await t('Deshacer (Ctrl+Z)').click()
  assert.equal(await page.locator('.pageItem').count(), 3)
  await t('Asistente IA').click()
  await btn('Nueva consulta').click()
  await btn('Buscar por significado').click()
  await field('Instrucciones para la IA').fill('Acabados y tipos de materiales de construcción')
  const res = page.waitForResponse((r) => r.url().endsWith('/api/ai/search'), { timeout: 130000 })
  await t('Ejecutar consulta').click()
  const ranks = await (await res).json()
  assert.ok(ranks.hits?.length, JSON.stringify(ranks))
  await a.locator('.hit').first().waitFor()
  await shot('busqueda')
  await a.locator('.hit').first().click()
  await btn('Preguntar sobre estos resultados').click()
  assert.equal(await field('Contenido de la consulta').inputValue(), 'hits')
  console.log('✓ Búsqueda semántica, referencias y página nueva.')
  await t('Cerrar asistente').click()
  await t('Página 1').click()
  const title = page.locator('.object[aria-label="Casa del Valle"]')
  await title.click()
  await page.locator('.paper textarea').fill('El edifisio se inaguro el lunes.')
  await page.keyboard.press('Escape')
  const adjust = page.getByRole('button', { name: /Ajustar texto a / })
  await adjust.click()
  assert.equal(await page.locator('.inspector .warn').count(), 0)
  await t('Deshacer (Ctrl+Z)').click()
  await adjust.waitFor()
  await t('Asistente IA').click()
  await btn('Corregir').click()
  assert.equal(await field('Contenido de la consulta').inputValue(), 'block')
  const correction = await generate()
  console.log('Propuesta:', correction.slice(0, 130))
  assert.ok(correction.trim().length > 0)
  await btn('Editar propuesta').click()
  const expanded = 'Nuevo edificio con 24 apartamentos y dos zonas comunes junto al lago.'
  await field('Revisar propuesta').fill(expanded)
  await a.getByText(/La propuesta cambia cifras/).waitFor()
  const fit = a.getByRole('checkbox', { name: /Ajustar al cuadro original/ })
  await fit.check()
  await shot('ajuste')
  await btn('Aplicar al texto original').click()
  await page.locator('.object[aria-label="' + expanded + '"]').waitFor()
  assert.equal(await page.locator('.inspector .warn').count(), 0)
  await shot('ajustado')
  await t('Deshacer (Ctrl+Z)').click()
  await t('Asistente IA').click()
  await field('Revisar propuesta').fill('Edificio del Lago')
  assert.equal(await a.getByText(/La propuesta cambia cifras/).count(), 0)
  await btn('Aplicar al texto original').click()
  await page.locator('.object[aria-label="Edificio del Lago"]').waitFor()
  await page.getByRole('button', { name: 'Posición y tamaño' }).click()
  const rotation = page.getByLabel('Rotación del texto', { exact: true })
  await rotation.fill('90')
  await rotation.press('Enter')
  assert.equal(await rotation.inputValue(), '90')
  await shot('rotacion')
  const output = page.waitForEvent('download')
  await t('Exportar PDF (Ctrl+S)').click()
  if (await page.locator('[role=dialog]').count())
    await page.getByRole('button', { name: 'Exportar de todos modos' }).click()
  await (await output).saveAs(out + 'girado.pdf')
  execFileSync('.venv/Scripts/python.exe', [
    '-c',
    "import pymupdf as f, motor; d=f.open('tmp/qa-ai/girado.pdf'); a=next(a for a in motor.extract(d[0]) if a['text']=='Edificio del Lago'); assert abs(a['angle']-90)<0.2; assert 'Casa del Valle' not in d[0].get_text()",
  ])
  await t('Asistente IA').click()
  await t('Historial de esta sesión').click()
  await btn('Borrar historial').click()
  await page.setViewportSize({ width: 390, height: 844 })
  await t('Cerrar asistente').click()
  await t('Asistente IA').click()
  await btn('Volver al asistente').click()
  await btn('Nueva consulta')
    .click({ timeout: 400 })
    .catch(() => {})
  await shot('movil')
  assert.deepEqual(errors, [])
  console.log('✓ Aplicar corrección, girar 90°, exportar y volver a leer.')
} catch (e) {
  await shot('error')
  console.error(errors, await a.locator('[role=alert]').allTextContents())
  throw e
} finally {
  await browser.close()
}
