import { chromium } from 'playwright'
import { execFileSync } from 'node:child_process'
import { mkdir, readFile } from 'node:fs/promises'
import assert from 'node:assert/strict'
import { join } from 'node:path'
const url = process.env.PLIEGO_URL || 'http://127.0.0.1:5190/'
const out = 'tmp/qa-estructura'
await mkdir(out, { recursive: true })
const py = (code) =>
  execFileSync(
    '.venv/Scripts/python.exe',
    [
      '-X',
      'utf8',
      '-c',
      "import sys;sys.path.insert(0,'tests');import test_forms,test_tables,forms_pdf,pymupdf as f;from pathlib import Path;base=Path('tmp/qa-estructura')\n" +
        code,
    ],
    { encoding: 'utf8' },
  )
py(
  "for name,src in [('tabla',test_tables),('formulario',test_forms)]: (base/(name+'.pdf')).write_bytes(src.sample())\n" +
    'doc=f.open()\n' +
    'for n in range(2):\n' +
    ' p=doc.new_page(width=595,height=660)\n' +
    " p.insert_text((44,56),'PROYECTOS     /     EDICIÓN DE PRUEBA         0'+str(n+1),fontname='hebo',fontsize=11,color=(.12,.35,.8))\n" +
    " p.insert_text((44,108),'Arquitectura para el territorio',fontsize=32,fontname='hebo',color=(.13,.19,.28))\n" +
    ' p.draw_line((44,132),(551,132),color=(.63,.78,.85))\n' +
    ' for i,x in enumerate([44,310]):\n' +
    '  for j,y in enumerate([173,293]):\n' +
    "   title=['Río','Bosque','Ciudad','Montaña'][2*i+j]\n" +
    "   text=title+' '+str(n+1)+'. La intervención recupera los senderos y las conexiones entre la plaza y el área natural. Se utilizan materiales locales para reducir los desplazamientos.'\n" +
    '   assert p.insert_textbox((x,y,x+233,y+112),text,fontsize=12,lineheight=1.32,color=(.11,.17,.28))>=0\n' +
    "doc.save(base/'columnas.pdf');doc.close()",
)
const browser = await chromium.launch({ channel: 'chrome', headless: true })
const page = await browser.newPage({ viewport: { width: 1440, height: 948 } })
await page.addInitScript(() => {
  // Sin File System Access, Pliego descarga los archivos como antes; estas pruebas esperan descargas.
  for (const k of ['showOpenFilePicker', 'showSaveFilePicker']) Object.defineProperty(window, k, { value: undefined, configurable: true })
  // Sin copias automáticas entre pruebas.
  Object.defineProperty(window, 'indexedDB', { value: undefined, configurable: true })
})
page.setDefaultTimeout(8000)
const t = (title) => page.getByTitle(title, { exact: true })
const btn = (name) => page.getByRole('button', { name, exact: true })
const f = (name) => tool.getByLabel(name, { exact: true })
const tool = page.locator('.structure')
const open = async (name) => {
  await page.locator('input[type=file]').first().setInputFiles(join(out, name))
  await page.locator('.busy').waitFor({ state: 'hidden' })
  await page.waitForTimeout(460)
}
const enter = async () => {
  await t('Estructura, tablas y formularios').click()
  await tool.waitFor()
}
const apply = async () => {
  await btn('Aplicar cambios').click()
  await tool.waitFor({ state: 'hidden' })
}
const shot = async (name) => {
  await page.waitForTimeout(650)
  await page.screenshot({ path: join(out, name + '.png') })
}
const download = async (path, button = t('Exportar PDF (Ctrl+S)')) => {
  const promise = page.waitForEvent('download')
  await button.click()
  await (await promise).saveAs(join(out, path))
}
const drag = async (x, y, w, h) => {
  const r = await tool.locator('.structSheet').boundingBox()
  await page.mouse.move(r.x + x * r.width, r.y + y * r.height)
  await page.mouse.down()
  await page.mouse.move(r.x + (x + w) * r.width, r.y + (y + h) * r.height, { steps: 8 })
  await page.mouse.up()
}
const errors = []
page.on('pageerror', (e) => errors.push(e.message))
page.on('response', (r) => {
  if (r.status() >= 400) errors.push(r.url() + ' ' + r.status())
})
try {
  await page.goto(url)
  await page.locator('.object[aria-label="Casa del Valle"]').waitFor()
  await open('tabla.pdf')
  await enter()
  await btn('Tablas').click()
  const price = f('Fila 2, columna 3'),
    empty = f('Fila 3, columna 3')
  assert.equal(await price.inputValue(), '800')
  assert.equal(await empty.inputValue(), '')
  await price.fill('1.250')
  await empty.fill('375')
  await shot('tabla')
  await download('datos.csv', btn('Descargar CSV'))
  assert.match(await readFile(join(out, 'datos.csv'), 'utf8'), /"Planos";"3";"375"/)
  await apply()
  await t('Deshacer (Ctrl+Z)').click()
  await page.locator('.object[aria-label="800"]').waitFor()
  await t('Rehacer (Ctrl+Y)').click()
  await download('tabla-editada.pdf')
  py(
    "with f.open(base/'tabla-editada.pdf') as d:\n p=d[0]; a=p.get_text(); assert '375' in a and '1.250' in a and '800' not in a and 'Valores de ejemplo' in a,a\n assert len(p.get_drawings())>=9",
  )
  console.log('✓ Tabla editable, celda vacía, CSV, deshacer y reapertura del PDF con bordes.')
  await open('formulario.pdf')
  await enter()
  await f('Nombre completo').fill('María Jiménez')
  await f('Correo electrónico').fill('ejemplo@example.com')
  await f('Ciudad').selectOption('Mocoa')
  await f('Área de interés').selectOption('Diseño')
  await f('Virtual').check()
  await f('Recibir información').check()
  assert.ok(await f('Código').isDisabled())
  await tool.locator('.structBody').evaluate((el) => el.scrollTo(0, 0))
  await shot('formulario')
  await apply()
  await t('Otras opciones de guardado').click()
  await download('registro.pliego', btn('Guardar proyecto editable'))
  await open('registro.pliego')
  await enter()
  assert.equal(await f('Nombre completo').inputValue(), 'María Jiménez')
  await t('Cerrar estructura').click()
  await download('relleno.pdf')
  py(
    "with f.open(base/'relleno.pdf') as d:\n fs=test_forms.by_name(d[0]); vals={k:v['value'] for k,v in fs.items()}; assert vals['nombre']=='María Jiménez' and vals['ciudad']=='Mocoa' and vals['area']=='Diseño' and vals['modalidad']=='Virtual' and vals['acepta']=='Yes' and vals['codigo']=='EV-2026',vals",
  )
  console.log('✓ Formulario con ocho campos preservado en proyecto y PDF.')
  await open('tabla.pdf')
  await enter()
  await btn('Formularios').click()
  await btn('Crear texto').click()
  await drag(0.1, 0.425, 0.31, 0.045)
  await f('Nombre de campo').fill('Contacto')
  await f('Contacto').fill('Ana')
  await btn('Crear casilla').click()
  await drag(0.53, 0.431, 0.035, 0.025)
  await tool.locator('input[aria-label^="Casilla"]').check()
  await apply()
  await download('nuevo-formulario.pdf')
  py(
    "with f.open(base/'nuevo-formulario.pdf') as d:\n fs=forms_pdf.extract(d[0]);assert len(fs)==2 and fs[0]['value']=='Ana' and fs[1]['value']=='Yes',fs",
  )
  console.log('✓ Creación de dos controles interactivos en un PDF plano.')
  await open('columnas.pdf')
  await enter()
  const labels = async () => await tool.locator('.pickRow span').allTextContents()
  const before = await labels()
  console.log(
    'Orden',
    before.map((v) => v.slice(0, 13)),
  )
  assert.deepEqual(
    before.slice(2).map((v) => v.split(' ')[0]),
    ['Río', 'Bosque', 'Ciudad', 'Montaña'],
  )
  await btn('Por filas').click()
  assert.deepEqual(
    (await labels()).slice(2).map((v) => v.split(' ')[0]),
    ['Río', 'Ciudad', 'Bosque', 'Montaña'],
  )
  await btn('Guardar orden').click()
  await enter()
  assert.match((await labels())[3], /^Ciudad/)
  await t('Seleccionar cuadro 3').click()
  await t('Hoja siguiente').click()
  await t('Seleccionar cuadro 4').click()
  await shot('columnas')
  await btn('Editar en conjunto (2)').click()
  const linked = f('Texto enlazado')
  const txt = await linked.inputValue()
  await linked.fill('Demasiado '.repeat(150))
  assert.ok(await btn('Aplicar cambios').isDisabled())
  await linked.fill(txt.replace('Río 1', 'Mar 1').replace('Bosque 2', 'Cauce 2'))
  await f('Tamaño relativo').fill('95')
  await shot('flujo')
  await apply()
  await download('columnas-editadas.pdf')
  py(
    "with f.open(base/'columnas-editadas.pdf') as d:\n a,b=d[0].get_text(),d[1].get_text();assert 'Mar 1' in a and 'Cauce' in (a+b) and 'Ciudad 1' in a and 'Río 1' not in a and 'Bosque 2' not in b,(a,b)",
  )
  console.log('✓ Orden por columnas y filas, texto entre páginas y control de desbordamiento.')
  await page.setViewportSize({ width: 390, height: 844 })
  await enter()
  await shot('movil')
  assert.ok(await tool.evaluate((el) => el.scrollWidth <= el.clientWidth + 1))
  assert.deepEqual(errors, [])
} catch (e) {
  await shot('fallo')
  console.log('Avisos', await page.locator('[role=alert],.dialog').allTextContents(), errors)
  throw e
} finally {
  await browser.close()
}
