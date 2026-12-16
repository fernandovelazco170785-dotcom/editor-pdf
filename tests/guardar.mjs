// Guardar y Guardar como con un disco simulado dentro del navegador.
// Inicia el servidor con python app.py --server y luego ejecuta node tests/guardar.mjs
import assert from 'node:assert/strict'
import { chromium } from 'playwright'

const url = process.env.PLIEGO_URL || 'http://127.0.0.1:5186/'
const browser = await chromium.launch({ channel: 'chrome', headless: true })
const page = await browser.newPage({ viewport: { width: 1440, height: 940 } })
page.setDefaultTimeout(12_000)
await page.addInitScript(() => {
  // Disco en memoria: cada archivo guardado queda en window.__disco por su nombre.
  const disco = (window.__disco = {})
  window.__pedidos = 0
  window.__nombre = ''
  const archivo = (name) => ({
    kind: 'file',
    name,
    getFile: async () => new File([disco[name] || ''], name),
    queryPermission: async () => 'granted',
    requestPermission: async () => 'granted',
    createWritable: async () => {
      let data
      return {
        write: async (b) => {
          data = b
        },
        close: async () => {
          disco[name] = data
        },
        abort: async () => {},
      }
    },
  })
  Object.defineProperty(window, 'showSaveFilePicker', {
    configurable: true,
    value: async ({ suggestedName }) => {
      window.__pedidos++
      return archivo(window.__nombre || suggestedName)
    },
  })
  Object.defineProperty(window, 'showOpenFilePicker', { configurable: true, value: async () => [] })
})
const errors = []
page.on('pageerror', (e) => errors.push(e.message))

const inicio = (name) =>
  page.waitForFunction(
    async (n) => {
      const b = window.__disco[n]
      if (!b) return ''
      return String.fromCharCode(...new Uint8Array(await b.arrayBuffer()).slice(0, 9))
    },
    name,
  )
const leer = async (name) => (await inicio(name)).jsonValue()
const pedidos = () => page.evaluate(() => window.__pedidos)
const nombre = (n) => page.locator('.filename > button > span').filter({ hasText: n }).first().waitFor()

try {
  await page.goto(url)
  await page.locator('.paper .raster img').waitFor()
  await page.locator('.busy').waitFor({ state: 'hidden' })
  await page.getByTitle('Guardar (Ctrl+S)', { exact: true }).waitFor()

  // El ejemplo no viene de un archivo: Guardar pregunta dónde, como Guardar como.
  await page.keyboard.press('Control+s')
  assert.match(await leer('demo.pdf'), /^%PDF-/)
  assert.equal(await pedidos(), 1)
  await nombre('demo.pdf')

  // Después, Guardar escribe sobre el mismo archivo sin preguntar.
  await page.evaluate(() => delete window.__disco['demo.pdf'])
  await page.keyboard.press('Control+s')
  assert.match(await leer('demo.pdf'), /^%PDF-/)
  assert.equal(await pedidos(), 1)

  // Guardar como un proyecto .pliego, y Guardar sigue en ese archivo.
  await page.evaluate(() => (window.__nombre = 'demo.pliego'))
  await page.keyboard.press('Control+Shift+s')
  assert.equal(await leer('demo.pliego'), 'PLIEGO-1\n')
  assert.equal(await pedidos(), 2)
  // Como al abrir un proyecto, la barra muestra el nombre del PDF que contiene.
  await nombre('demo.pdf')
  await page.evaluate(() => delete window.__disco['demo.pliego'])
  await page.keyboard.press('Control+s')
  assert.equal(await leer('demo.pliego'), 'PLIEGO-1\n')
  assert.equal(await pedidos(), 2)

  assert.deepEqual(errors, [])
  console.log('✓ Guardar y Guardar como escriben en el archivo elegido')
} finally {
  await browser.close()
}
