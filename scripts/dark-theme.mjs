// Genera src/dark.css, el tema oscuro de Pliego, a partir de las hojas de estilo.
// Cada regla con colores se repite bajo html.dark con los colores oscurecidos.
// Las páginas del PDF y sus miniaturas quedan fuera: se ven igual que en el tema claro.
// Uso: node scripts/dark-theme.mjs   (vuelve a escribir src/dark.css)
import { readFileSync, writeFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'

export const SOURCES = ['src/style.css', 'src/studio.css', 'src/structure.css']
export const OUTPUT = 'src/dark.css'
// Superficies que muestran el documento tal como se imprime.
export const SURFACES = ['.sheetFrame', '.thumb', '.structSheet']

const PROPS =
  /^(--.*|color|background|background-color|border|border-(top|right|bottom|left)|border(-(top|right|bottom|left))?-color|outline|outline-color|box-shadow|text-shadow|fill|stroke|caret-color|text-decoration|text-decoration-color|accent-color|column-rule)$/
const TEXT = new Set(['color', 'fill', 'stroke', 'caret-color', 'text-decoration', 'text-decoration-color'])
const NAMED = { white: [255, 255, 255, 1], black: [0, 0, 0, 1] }

export function parseColor(token) {
  const t = token.toLowerCase()
  if (NAMED[t]) return [...NAMED[t]]
  const m = /^#([0-9a-f]{3,4}|[0-9a-f]{6}|[0-9a-f]{8})$/.exec(t)
  if (!m) return null
  let h = m[1]
  if (h.length < 6) h = [...h].map((c) => c + c).join('')
  const n = (i) => parseInt(h.slice(i, i + 2), 16)
  return [n(0), n(2), n(4), h.length === 8 ? n(6) / 255 : 1]
}

export function toHsl([r, g, b]) {
  ;[r, g, b] = [r / 255, g / 255, b / 255]
  const max = Math.max(r, g, b),
    min = Math.min(r, g, b),
    l = (max + min) / 2
  if (max === min) return [0, 0, l]
  const d = max - min
  const s = l > 0.5 ? d / (2 - max - min) : d / (max + min)
  const h = max === r ? (g - b) / d + (g < b ? 6 : 0) : max === g ? (b - r) / d + 2 : (r - g) / d + 4
  return [h * 60, s, l]
}

function fromHsl(h, s, l) {
  const k = (n) => (n + h / 30) % 12
  const a = s * Math.min(l, 1 - l)
  const f = (n) => l - a * Math.max(-1, Math.min(k(n) - 3, Math.min(9 - k(n), 1)))
  return [f(0), f(8), f(4)].map((v) => Math.round(v * 255))
}

function hex([r, g, b, a]) {
  const p = (v) => v.toString(16).padStart(2, '0')
  return '#' + p(r) + p(g) + p(b) + (a < 1 ? p(Math.round(a * 255)) : '')
}

// Oscurece un color: invierte su luminosidad y conserva el tono.
export function darken(rgba, prop = 'background', keepLightText = false) {
  const [h, s, l] = toHsl(rgba)
  const a = rgba[3]
  const text = TEXT.has(prop)
  // Sombras y fondos oscuros semitransparentes siguen siendo oscuros.
  if (!text && a < 1 && l < 0.35) return rgba
  // Colores vivos (acentos, muestras de resaltado) se mantienen.
  if (s > 0.6 && l > 0.35 && l < 0.75 && !text) return rgba
  // Texto claro sobre un fondo de color, como un botón azul.
  if (text && keepLightText && l > 0.85) return rgba
  let next = 0.09 + (1 - l) * 0.85
  if (text && s > 0.3 && l > 0.25 && l < 0.65) next = Math.max(l, 0.66)
  // Bordes de color, como el del campo con foco, deben verse sobre fondo oscuro.
  if (/^(border|outline)/.test(prop) && s > 0.4) next = Math.max(next, 0.5)
  // Grises con un toque azul, como el resto de la interfaz; oscuros sin colores chillones.
  let [hue, sat] = s < 0.05 ? [220, 0.14] : [h, s]
  if (next < 0.35) sat = Math.min(sat, 0.5)
  return [...fromHsl(hue, sat, next), a]
}

function mapValue(value, prop, keepLightText) {
  return value.replace(/#[0-9a-fA-F]{3,8}\b|\b(white|black)\b/g, (token) => {
    const c = parseColor(token)
    return c ? hex(darken(c, prop, keepLightText)) : token
  })
}

function strip(css) {
  return css.replace(/\/\*[\s\S]*?\*\//g, '')
}

// Lee bloques de primer nivel: [prelude, body].
function blocks(css) {
  const out = []
  let depth = 0,
    start = 0,
    prelude = ''
  for (let i = 0; i < css.length; i++) {
    const c = css[i]
    if (c === '{') {
      if (depth === 0) {
        prelude = css.slice(start, i).trim()
        start = i + 1
      }
      depth++
    } else if (c === '}') {
      depth--
      if (depth === 0) {
        out.push([prelude, css.slice(start, i)])
        start = i + 1
      }
    }
  }
  return out
}

function declarations(body) {
  return body
    .split(';')
    .map((d) => d.trim())
    .filter(Boolean)
    .map((d) => {
      const i = d.indexOf(':')
      return [d.slice(0, i).trim(), d.slice(i + 1).trim()]
    })
}

function splitSelectors(prelude) {
  const out = []
  let depth = 0,
    cur = ''
  for (const c of prelude) {
    if (c === '(') depth++
    if (c === ')') depth--
    if (c === ',' && depth === 0) {
      out.push(cur.trim())
      cur = ''
    } else cur += c
  }
  out.push(cur.trim())
  return out
}

const OUTSIDE = SURFACES.map((s) => ':not(' + s + '):not(' + s + ' *)').join('')

export function darkSelector(selector) {
  if (selector === ':root' || selector === 'html') return 'html.dark'
  if (SURFACES.some((s) => new RegExp('\\' + s + '(?![\\w-])').test(selector))) return null
  const pseudo = selector.search(/::[\w-]+$/)
  const base = pseudo < 0 ? selector : selector.slice(0, pseudo)
  const tail = pseudo < 0 ? '' : selector.slice(pseudo)
  if (/^(body|#root)$/.test(base)) return 'html.dark ' + base + tail
  return 'html.dark ' + base + OUTSIDE + tail
}

function rootColor(css) {
  for (const [prelude, body] of blocks(css))
    if (prelude === ':root') for (const [k, v] of declarations(body)) if (k === 'color') return v
  return ''
}

// Variables de color de todas las reglas (no solo :root), para reconocer fondos de color.
function vars(css) {
  const out = {}
  for (const [prelude, body] of blocks(css)) {
    if (/^@(media|supports)/.test(prelude)) Object.assign(out, vars(body))
    else if (!prelude.startsWith('@'))
      for (const [k, v] of declarations(body)) if (k.startsWith('--') && !(k in out)) out[k] = v
  }
  return out
}

function colorful(value, root) {
  const v = value.replace(/var\((--[\w-]+)\)/g, (_, k) => root[k] || '')
  const c = v.match(/#[0-9a-fA-F]{3,8}\b/)
  if (!c) return false
  const [, s, l] = toHsl(parseColor(c[0]))
  return s > 0.35 && l > 0.25 && l < 0.75
}

function rule(prelude, body, root) {
  const decls = declarations(body).filter(([k]) => PROPS.test(k))
  if (!decls.length) return ''
  // Las reglas sin colores también se repiten, para que el orden y las anulaciones
  // entre reglas sean las mismas que en el tema claro.
  const selectors = splitSelectors(prelude).map(darkSelector).filter(Boolean)
  if (!selectors.length) return ''
  const keep = decls.some(([k, v]) => /^background(-color)?$/.test(k) && colorful(v, root))
  const lines = decls.map(([k, v]) => '  ' + k + ': ' + mapValue(v, k, keep) + ';')
  return selectors.join(',\n') + ' {\n' + lines.join('\n') + '\n}\n'
}

function convert(css, root) {
  let out = ''
  for (const [prelude, body] of blocks(css)) {
    if (/^@(media|supports)/.test(prelude)) {
      const inner = convert(body, root)
      if (inner) out += prelude + ' {\n' + inner.replace(/^(?=.)/gm, '  ') + '}\n'
    } else if (!prelude.startsWith('@')) out += rule(prelude, body, root)
  }
  return out
}

export function generate(read = (f) => readFileSync(f, 'utf8')) {
  const sheets = SOURCES.map((f) => [f, strip(read(f).replace(/\r\n/g, '\n'))])
  const root = Object.assign({}, ...sheets.map(([, css]) => vars(css)))
  let out =
    '/* Tema oscuro. Archivo generado por scripts/dark-theme.mjs: no editar a mano. */\n' +
    'html.dark {\n  color-scheme: dark;\n}\n' +
    SURFACES.map((s) => 'html.dark ' + s).join(',\n') +
    ' {\n  color-scheme: light;\n  color: ' +
    (sheets.map(([, css]) => rootColor(css)).find(Boolean) || 'black') +
    ';\n}\n'
  for (const [file, css] of sheets) out += '\n/* ' + file + ' */\n' + convert(css, root)
  return out
}

if (process.argv[1] === fileURLToPath(import.meta.url)) {
  writeFileSync(OUTPUT, generate())
  console.log('Escrito ' + OUTPUT)
}
