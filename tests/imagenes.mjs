import assert from 'node:assert/strict'
import { execFileSync } from 'node:child_process'
import { chromium } from 'playwright'
import { mkdir } from 'node:fs/promises'
await mkdir('tmp/qa-images', { recursive: true })
const browser = await chromium.launch({ channel: 'chrome', headless: true })
const page = await browser.newPage({ viewport: { width: 1500, height: 970 } })
await page.addInitScript(() => {
  // Sin File System Access, Pliego descarga los archivos como antes; estas pruebas esperan descargas.
  for (const k of ['showOpenFilePicker', 'showSaveFilePicker']) Object.defineProperty(window, k, { value: undefined, configurable: true })
  // Sin copias automáticas entre pruebas.
  Object.defineProperty(window, 'indexedDB', { value: undefined, configurable: true })
})
page.setDefaultTimeout(35000)
const t = (s) => page.getByTitle(s, { exact: true })
const b = (s) => page.getByRole('button', { name: s, exact: true })
const errors = []
page.on('pageerror', (e) => errors.push(e.message))
page.on('response', async (r) => {
  if (r.status() >= 500) console.log(r.status(), r.url(), (await r.text()).slice(0, 200))
})
async function save(name, button) {
  const [d] = await Promise.all([
    page.waitForEvent('download'),
    (async () => {
      await button.click()
      if (await b('Exportar de todos modos').isVisible()) await b('Exportar de todos modos').click()
    })(),
  ])
  assert(d.suggestedFilename().endsWith('.' + name.split('.').pop()))
  await d.saveAs('tmp/qa-images/' + name)
  console.log(name)
}
try {
  await page.goto(process.env.PLIEGO_URL || 'http://127.0.0.1:5193/')
  await page.locator('.paper .raster img').waitFor()
  await page.locator('input[type=file]').first().setInputFiles('assets/estructura.pdf')
  const image = page.locator('.paper .embedded').first()
  await image.waitFor()
  await page.waitForTimeout(800)
  const drag = async (locator, dx, dy) => {
    const { x, y, width, height } = await locator.boundingBox()
    let px = x + width * 0.5,
      py = y + height * 0.5
    await page.mouse.move(px, py)
    await page.mouse.down()
    await page.mouse.move(px + dx, py + dy, { steps: 12 })
    await page.mouse.up()
    await page.waitForTimeout(550)
  }
  await image.click()
  await page.screenshot({ path: 'tmp/qa-images/Imagenes.png' })
  const before = await image.boundingBox()
  console.log(before)
  await drag(image, 21, 46)
  const moved = await image.boundingBox()
  console.log(moved)
  assert(moved.y > before.y + 30)
  await drag(image.locator('.handle.se'), -80, -15)
  console.log(await image.boundingBox())
  assert((await image.boundingBox()).width < before.width - 40)
  await page.screenshot({ path: 'tmp/qa-images/edit.png' })
  await save('moved32.pdf', t('Exportar PDF (Ctrl+S)'))
  for (const [fmt, name] of Object.entries({
    png: 'qa32.zip',
    jpg: 'jpg32.zip',
    layout: 'layout32.docx',
    docx: 'qa32.docx',
    xlsx: 'qa32.xlsx',
    txt: 'qa32.txt',
  })) {
    await t('Otras opciones de guardado').click()
    await page.getByText('Imágenes PNG o JPG', { exact: true }).click()
    await page.getByLabel('Formato de exportación').selectOption(fmt === 'layout' ? 'docx' : fmt)
    if (fmt === 'layout' || fmt === 'docx')
      await page.getByLabel('Contenido de Word').selectOption(fmt === 'layout' ? 'layout' : 'editable')
    assert.equal(await page.getByLabel('Páginas para exportar').inputValue(), 'all')
    if (fmt === 'docx') await page.locator('.toast').waitFor({ state: 'hidden' })
    if (fmt === 'docx') await page.screenshot({ path: 'tmp/qa-images/Exportar.png' })
    await save(name, b('Exportar'))
  }
  for (const [fmt, scope, name] of [
    ['jpg', 'current', 'current32.jpg'],
    ['xlsx', 'custom', 'select32.xlsx'],
    ['docx', 'custom', 'select32.docx'],
    ['txt', 'custom', 'select32.txt'],
  ]) {
    await t('Otras opciones de guardado').click()
    await page.getByText('Imágenes PNG o JPG', { exact: true }).click()
    await page.getByLabel('Formato de exportación').selectOption(fmt)
    const scopeSelect = page.getByLabel('Páginas para exportar')
    assert.equal(await scopeSelect.inputValue(), 'all')
    await scopeSelect.selectOption(scope)
    if (scope === 'custom') {
      const range = page.getByPlaceholder('Ej. 1-3, 5')
      if (fmt === 'txt') {
        await range.fill('5')
        await b('Exportar').click()
        await page.getByRole('alert').waitFor()
      }
      await range.fill(fmt === 'xlsx' ? '2-3,1' : '2')
    }
    await save(name, b('Exportar'))
  }
  await t('Otras opciones de guardado').click()
  await save('edit32.pliego', b('Guardar proyecto editable'))
  await page.locator('input[type=file]').first().setInputFiles('tmp/qa-images/edit32.pliego')
  await page.waitForTimeout(950)
  await image.click()
  assert((await image.boundingBox()).width < before.width - 40)
  await t('Restaurar imagen original').click()
  await page.waitForTimeout(500)
  assert(Math.abs((await image.boundingBox()).width - before.width) < 2)
  await image.click()
  await t('Eliminar objeto (Supr)').click()
  await image.waitFor({ state: 'detached' })
  await save('removed32.pdf', t('Exportar PDF (Ctrl+S)'))
  await page.keyboard.press('Control+z')
  await image.waitFor()
  assert.deepEqual(errors, [])
  execFileSync('.venv/Scripts/python.exe', [
    '-X',
    'utf8',
    '-c',
    `
from pathlib import Path
import zipfile, docx, openpyxl, pymupdf as f
import embedded
folder = Path('tmp/qa-images')
for filename in ['qa32.zip','jpg32.zip']:
    with zipfile.ZipFile(folder / filename) as archive:
        assert len(archive.namelist()) == 4
assert len(docx.Document(folder / 'layout32.docx').inline_shapes) == 4
assert len(openpyxl.load_workbook(folder / 'qa32.xlsx').worksheets) == 4
assert openpyxl.load_workbook(folder / 'select32.xlsx').sheetnames == ['Página 2','Página 3','Página 1']
assert 'Casa del Valle' in (folder / 'qa32.txt').read_text(encoding='utf-8-sig').split('Página 4')[-1]
assert (folder / 'select32.txt').read_text(encoding='utf-8-sig').startswith('Página 2')
with f.open(folder / 'moved32.pdf') as doc:
    frame = embedded.placements(doc[0])[0]
    assert 440 < frame['w'] < 460 and 165 < frame['h'] < 180
with f.open(folder / 'removed32.pdf') as doc:
    assert not doc[0].get_image_info() and doc[3].get_image_info()
`,
  ])
  console.log('Imágenes, exportaciones completas, página actual e intervalos verificados.')
} catch (e) {
  console.log(errors)
  await page.screenshot({ path: 'tmp/qa-images/fail.png' })
  throw e
} finally {
  await browser.close()
}
