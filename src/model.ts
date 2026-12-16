export type Block = {
  id: string
  kind: 'text' | 'image' | 'mark'
  x: number
  y: number
  w: number
  h: number
  angle?: number
  font: string
  size: number
  lineHeight: number
  letterSpacing: number
  color: string
  bold: boolean
  italic: boolean
  underline: boolean
  strike: boolean
  align: 'left' | 'center' | 'right' | 'justify'
  text: string
  lines?: string[]
  data?: string
  embedded?: boolean
  originalFont?: string
  ocr?: boolean
  native?: boolean
  changed?: boolean
  fixed?: boolean
  frameHeight?: number
}
export type Area = { x: number; y: number; w: number; h: number }
export type Field = Area & {
  id: string
  name: string
  label: string
  kind: 'text' | 'checkbox' | 'combo' | 'list' | 'radio' | 'unsupported'
  value: string
  options: string[]
  readOnly: boolean
  required: boolean
  multiline: boolean
  editable?: boolean
  reason?: string
  maxLength: number
  boxes?: (Area & { option: string })[]
}
export type Sheet = {
  uid: string
  src: number | null
  w: number
  h: number
  blocks: Block[]
  hidden: string[]
  blank?: boolean
  ocr?: string
  ocrMode?: string
  hasImages?: boolean
  images?: (Area & { id: string; pixels: number[] })[]
  recognized?: Block[]
  fields?: Field[]
  fieldUpdates?: Record<string, string>
  newFields?: Field[]
  order?: string[]
}
export type Doc = {
  name: string
  key: string
  pages: Sheet[]
  fonts: string[]
  protected: boolean
  bytes: number
  demo?: boolean
  sourcePages?: Sheet[]
}
export type Snapshot = { pages: Sheet[]; i: number; selected?: string }
export type Mode = 'edit' | 'text' | 'mark' | 'preview'
export const uid = () => crypto.randomUUID()
export const clamp = (n: number, min: number, max: number) => Math.max(min, Math.min(max, n))
export const round = (n: number) => Math.round(n * 100) / 100
export function turn(x: number, y: number, angle = 0) {
  const r = (angle * Math.PI) / 180,
    c = Math.cos(r),
    s = Math.sin(r)
  return { x: x * c - y * s, y: x * s + y * c }
}
export function bounds(b: Block) {
  const u = turn(b.w, 0, b.angle),
    v = turn(0, b.h, b.angle)
  const x = b.x + Math.min(0, u.x) + Math.min(0, v.x),
    y = b.y + Math.min(0, u.y) + Math.min(0, v.y)
  return { x, y, w: Math.abs(u.x) + Math.abs(v.x), h: Math.abs(u.y) + Math.abs(v.y) }
}
export function keepOnPage(b: Block, p: Sheet) {
  const frame = bounds(b)
  return {
    ...b,
    x: b.x + clamp(frame.x, 0, p.w - frame.w) - frame.x,
    y: b.y + clamp(frame.y, 0, p.h - frame.h) - frame.y,
  }
}
export function rotateCenter(b: Block, p: Sheet, angle: number) {
  const first = turn(b.w / 2, b.h / 2, b.angle),
    second = turn(b.w / 2, b.h / 2, angle)
  return keepOnPage({ ...b, angle, x: b.x + first.x - second.x, y: b.y + first.y - second.y }, p)
}
export function fresh(x: number, y: number): Block {
  return {
    id: uid(),
    kind: 'text',
    text: 'Nuevo texto',
    x,
    y,
    w: 185,
    h: 24,
    font: 'Arial',
    size: 18,
    lineHeight: 1.25,
    letterSpacing: 0,
    color: '#1c242c',
    bold: false,
    italic: false,
    underline: false,
    strike: false,
    align: 'left',
    changed: true,
  }
}
export const native = (b: Block): Block => ({
  ...b,
  native: true,
  kind: 'text',
  letterSpacing: b.letterSpacing ?? 0,
})
export function imageEdits(p: Sheet) {
  const byId = new Map(p.blocks.filter((b) => b.embedded).map((b) => [b.id, b]))
  return (p.images || [])
    .filter((image) => !byId.has(image.id) || byId.get(image.id)?.changed)
    .map((image) => {
      const b = byId.get(image.id)
      return { id: image.id, box: b ? [b.x, b.y, b.w, b.h] : null }
    })
}
export function spec(p: Sheet, active?: string, draw = true) {
  return {
    src: p.src,
    imageEdits: imageEdits(p),
    w: p.w,
    h: p.h,
    ocr: p.ocr,
    ocrMode: p.ocrMode,
    fields: p.fieldUpdates,
    newFields: p.newFields,
    hidden:
      active && p.blocks.some((b) => b.id === active && b.native && !b.changed)
        ? [...p.hidden, active]
        : p.hidden,
    items: draw ? p.blocks.filter((b) => b.changed && !b.embedded) : [],
  }
}
const measure = document.createElement('canvas').getContext('2d')!
export function widthOf(s: string, b: Block) {
  measure.font = (b.italic ? 'italic ' : '') + (b.bold ? 'bold ' : '') + '100px "' + b.font + '"'
  measure.fontKerning = 'none'
  return (measure.measureText(s).width * b.size) / 100 + [...s].length * b.letterSpacing
}
export function layout(b: Block, p: Sheet, expand = false): Block {
  if (b.kind !== 'text') return b
  const text = b.text.replace(/\r\n?/g, '\n').replace(/\t/g, '    ')
  let w = b.w
  if (expand && !b.fixed && !b.angle && !text.includes('\n') && b.align === 'left') {
    const next = p.blocks.filter(
      (a) => a.id !== b.id && a.kind === 'text' && a.x >= b.x + b.w - 2 && a.y < b.y + b.h && a.y + a.h > b.y,
    )
    const limit = Math.min(p.w - 5, ...next.map((a) => a.x - 3)) - b.x
    w = Math.max(w, Math.min(widthOf(text, b) + 3, limit))
  }
  const lines: string[] = []
  for (const para of text.split('\n')) {
    let rest = para
    while (rest && widthOf(rest, b) > w + 0.05) {
      let lo = 1,
        hi = rest.length
      while (lo < hi) {
        const mid = Math.ceil((lo + hi) / 2)
        if (widthOf(rest.slice(0, mid), b) <= w + 0.05) lo = mid
        else hi = mid - 1
      }
      let end = rest.lastIndexOf(' ', lo)
      if (end <= 0) end = lo
      if (/[\uD800-\uDBFF]/.test(rest[end - 1])) end++
      lines.push(rest.slice(0, end).trimEnd())
      rest = rest.slice(end).trimStart()
    }
    if (rest || !para) lines.push(rest)
  }
  return { ...b, w, text, lines, h: Math.max(1, lines.length) * b.size * b.lineHeight }
}
// Check both the current frame and its neighbours. A frame may already
// overlap other lines if the user expanded it just before asking for help.
export function fitSuggestion(page: Sheet, box: Block, text: string) {
  if (text.length > 4500) return null
  const fits = (size: number) => {
    const test = layout({ ...box, text, size, changed: true }, page)
    return (
      test.h <= box.h + 0.1 &&
      !issue(page, test) &&
      test.lines?.every((line) => widthOf(line, test) <= box.w + 0.1)
    )
  }
  if (fits(box.size)) return box.size
  if (box.size <= 7 || !fits(7)) return null
  let lo = 70,
    hi = Math.floor(box.size * 10)
  while (lo < hi) {
    const mid = Math.ceil((lo + hi) / 2)
    if (fits(mid / 10)) lo = mid
    else hi = mid - 1
  }
  return lo / 10
}
export function update(p: Sheet, id: string, delta: Partial<Block> | null) {
  const old = p.blocks.find((b) => b.id === id)
  if (!old) return p
  const hidden = old.native && !old.changed ? [...p.hidden, id] : p.hidden
  const blocks = delta
    ? p.blocks.map((b) =>
        b.id !== id
          ? b
          : layout(
              { ...b, ...delta, changed: true },
              p,
              ['text', 'font', 'size', 'bold', 'italic', 'letterSpacing'].some((k) => k in delta),
            ),
      )
    : p.blocks.filter((b) => b.id !== id)
  return { ...p, blocks, hidden }
}
export function issue(p: Sheet, b: Block) {
  if (!b.changed || (b.kind === 'text' && !b.text.trim())) return ''
  const box = bounds(b)
  if (box.x < -0.1 || box.y < -0.1 || box.x + box.w > p.w + 0.1 || box.y + box.h > p.h + 0.1)
    return 'El contenido sale de la página.'
  if (
    b.kind === 'text' &&
    p.blocks.some(
      (o) =>
        b.id !== o.id && o.kind === 'text' && intersects(box, bounds(o), Math.min(b.size, o.size) * 0.26),
    )
  )
    return 'El cuadro se cruza con otro texto.'
  return ''
}
function intersects(a: ReturnType<typeof bounds>, b: ReturnType<typeof bounds>, tolerance: number) {
  return (
    Math.min(a.x + a.w, b.x + b.w) - Math.max(a.x, b.x) > 3 &&
    Math.min(a.y + a.h, b.y + b.h) - Math.max(a.y, b.y) > tolerance
  )
}
export class ApiError extends Error {
  constructor(
    message: string,
    public status: number,
  ) {
    super(message)
  }
}
export async function api(path: string, payload: object, signal?: AbortSignal) {
  const multi = payload instanceof FormData
  const res = await fetch('/api/' + path, {
    method: 'POST',
    headers: multi ? { 'X-Pliego': '1' } : { 'X-Pliego': '1', 'Content-Type': 'application/json' },
    body: multi ? payload : JSON.stringify(payload),
    signal,
  })
  if (!res.ok) {
    const detail = await res.json().catch(() => ({}))
    throw new ApiError(detail.error || 'El servicio local no pudo procesar el archivo.', res.status)
  }
  return res
}
export function save(blob: Blob, name: string) {
  const anchor = document.createElement('a')
  anchor.href = URL.createObjectURL(blob)
  anchor.download = name
  document.body.append(anchor)
  anchor.click()
  anchor.remove()
  setTimeout(() => URL.revokeObjectURL(anchor.href), 30000)
}

export type Source = 'blank' | 'demo' | 'structure' | File
// A project contains the unmodified PDF and a versioned description of its layers.
const magic = 'PLIEGO-1\n'
export async function project(doc: Doc) {
  if (doc.protected)
    throw Error(
      'El formato de proyecto guarda el texto sin cifrar. Para este documento protegido, usa Exportar PDF para conservar la contraseña.',
    )
  const pdf = await (await api('original', { key: doc.key })).blob()
  // Original widget metadata and OCR source lines are rebuilt from the embedded PDF.
  const meta = new Blob([
    JSON.stringify({ name: doc.name, pages: doc.pages.map(({ fields, recognized, ...sheet }) => sheet) }),
  ])
  return new Blob([magic, meta.size.toString().padStart(10, '0'), meta, pdf], {
    type: 'application/octet-stream',
  })
}
export function hasDigitalText(p: Sheet) {
  return p.blocks.some((b) => b.kind === 'text' && b.native && !b.ocr)
}
export function prepareDoc(doc: Doc) {
  doc.pages = doc.pages.map((p) => ({
    ...p,
    uid: uid(),
    hidden: [],
    blocks: [
      ...(p.images || []).map(
        (img): Block => ({
          ...fresh(img.x, img.y),
          ...img,
          kind: 'image',
          embedded: true,
          text: '',
          changed: false,
        }),
      ),
      ...p.blocks.map(native),
    ],
  }))
  doc.sourcePages = doc.pages
  return doc
}
export const hasNewImage = (page: Sheet) =>
  page.blocks.some((b) => b.kind === 'image' && !b.embedded) || imageEdits(page).length > 0
export const scanCandidate = (p: Sheet) =>
  !p.ocr &&
  !p.fields?.length &&
  !p.blocks.some((b) => b.native) &&
  !p.hidden.length &&
  (hasNewImage(p) || (p.src !== null && (!p.blank || !!p.hasImages)))

export async function openFile(source: Source, password = ''): Promise<Doc> {
  const data = new FormData()
  let restore: Doc | undefined
  if (typeof source === 'string') data.set('kind', source)
  else if (source.name.toLowerCase().endsWith('.pliego')) {
    const start = magic.length + 10,
      header = await source.slice(0, start).text()
    const len = Number(header.slice(magic.length))
    if (!header.startsWith(magic) || !Number.isInteger(len) || len < 1 || len > source.size - start)
      throw Error('El archivo de proyecto no es válido.')
    restore = JSON.parse(await source.slice(start, start + len).text())
    if (!restore?.pages?.length || typeof restore.name !== 'string') throw Error('Proyecto incompleto.')
    data.set('file', source.slice(start + len), restore.name)
  } else data.set('file', source)
  if (password) data.set('password', password)
  const doc: Doc = await (await api('open', data)).json()
  doc.demo = source === 'demo'
  prepareDoc(doc)
  if (restore) {
    const scanned = new Map<string, Block[]>()
    for (const p of restore.pages) {
      if (
        (p.src !== null && (!Number.isInteger(p.src) || !doc.pages[p.src])) ||
        !Array.isArray(p.blocks) ||
        !Array.isArray(p.hidden) ||
        !(p.w > 0 && p.h > 0)
      )
        throw Error('No se pudo recuperar esta página del proyecto.')
      const ids = new Set<string>()
      for (const b of p.blocks) {
        if (
          typeof b.id !== 'string' ||
          !b.id ||
          ids.has(b.id) ||
          !['text', 'mark', 'image'].includes(b.kind) ||
          typeof b.text !== 'string' ||
          !/^#[a-f0-9]{6}$/i.test(b.color) ||
          typeof b.font !== 'string' ||
          ![b.x, b.y, b.w, b.h, b.size, b.lineHeight, b.letterSpacing, b.angle ?? 0].every(Number.isFinite) ||
          (b.kind === 'image' && !b.embedded && !b.data?.match(/^data:image\/(jpeg|png);base64,/))
        )
          throw Error('El proyecto contiene un objeto inválido.')
        ids.add(b.id)
        if (!doc.fonts.includes(b.font)) b.font = 'Arial'
      }
      if (p.src !== null) {
        const base = doc.pages[p.src]
        if (!p.images) p.blocks.unshift(...base.blocks.filter((b) => b.embedded))
        p.images = base.images
        p.fields = base.fields
        p.hasImages = doc.pages[p.src].hasImages
        p.blank = doc.pages[p.src].blank
      }
      const scanKey = [p.src, p.ocr, p.ocrMode || 'auto'].join('/')
      if (p.ocr && p.src !== null && !scanned.has(scanKey)) {
        const recognition = await (
          await api('ocr', {
            key: doc.key,
            src: p.src,
            imageEdits: imageEdits(p),
            lang: p.ocr,
            mode: p.ocrMode,
            mixed: hasDigitalText(doc.pages[p.src]),
          })
        ).json()
        scanned.set(scanKey, recognition.blocks.map(native))
      }
      p.recognized = scanned.get(scanKey)
    }
    doc.pages = restore.pages
  }
  return doc
}
