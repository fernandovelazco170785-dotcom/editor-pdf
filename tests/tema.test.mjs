// Pruebas del tema oscuro sin navegador: node --test tests/tema.test.mjs
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { applyTheme, saveTheme, savedTheme, THEME_KEY } from '../src/theme.ts'
import { darkSelector, darken, generate, OUTPUT, parseColor, toHsl } from '../scripts/dark-theme.mjs'

const memory = () => {
  const data = new Map()
  return { getItem: (k) => data.get(k) ?? null, setItem: (k, v) => data.set(k, String(v)) }
}

test('el tema guardado manda; sin guardar, se sigue al sistema', () => {
  const store = memory()
  assert.equal(savedTheme(store, false), 'light')
  assert.equal(savedTheme(store, true), 'dark')
  saveTheme(store, 'dark')
  assert.equal(store.getItem(THEME_KEY), 'dark')
  assert.equal(savedTheme(store, false), 'dark')
  saveTheme(store, 'light')
  assert.equal(savedTheme(store, true), 'light')
  store.setItem(THEME_KEY, 'morado')
  assert.equal(savedTheme(store, true), 'dark')
})

test('un almacenamiento bloqueado no rompe el tema', () => {
  const broken = {
    getItem() {
      throw new Error('bloqueado')
    },
    setItem() {
      throw new Error('bloqueado')
    },
  }
  assert.equal(savedTheme(broken, true), 'dark')
  assert.doesNotThrow(() => saveTheme(broken, 'dark'))
  assert.equal(savedTheme(undefined, false), 'light')
})

test('applyTheme pone y quita la clase dark', () => {
  const classes = new Set()
  const classList = { toggle: (c, on) => (on ? classes.add(c) : classes.delete(c)) }
  applyTheme({ classList }, 'dark')
  assert.ok(classes.has('dark'))
  applyTheme({ classList }, 'light')
  assert.ok(!classes.has('dark'))
})

test('los colores se oscurecen sin cambiar de tono', () => {
  const lightness = (c) => toHsl(c)[2]
  const white = darken(parseColor('white'))
  assert.ok(lightness(white) < 0.15, 'el blanco pasa a fondo oscuro')
  const text = darken(parseColor('#1c2639'), 'color')
  assert.ok(lightness(text) > 0.7, 'el texto oscuro pasa a claro')
  const tint = darken(parseColor('#edf3ff'))
  assert.ok(lightness(tint) < 0.2)
  assert.ok(Math.abs(toHsl(tint)[0] - toHsl(parseColor('#edf3ff'))[0]) < 8, 'el azul claro sigue azul')
  assert.deepEqual(darken(parseColor('#235fee')), parseColor('#235fee'), 'el azul de acento se mantiene')
  assert.deepEqual(darken(parseColor('#0d20331a'), 'box-shadow'), parseColor('#0d20331a'), 'las sombras siguen oscuras')
  assert.deepEqual(darken(parseColor('white'), 'color', true), parseColor('white'), 'texto blanco sobre botón azul')
})

test('las páginas del PDF y las miniaturas quedan fuera del tema oscuro', () => {
  assert.equal(darkSelector('.sheetFrame'), null)
  assert.equal(darkSelector('.current .thumb'), null)
  assert.equal(darkSelector('.structSheet .hotspot'), null)
  const button = darkSelector('button:hover')
  assert.ok(button.startsWith('html.dark button:hover:not(.sheetFrame):not(.sheetFrame *)'))
  assert.ok(darkSelector('.object textarea::selection').endsWith('::selection'))
  assert.equal(darkSelector(':root'), 'html.dark')
})

test('src/dark.css está al día con las hojas de estilo', () => {
  assert.equal(
    readFileSync(OUTPUT, 'utf8').replace(/\r\n/g, '\n'),
    generate(),
    'Vuelve a generarlo con: node scripts/dark-theme.mjs',
  )
})
