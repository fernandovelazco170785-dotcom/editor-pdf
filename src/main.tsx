import { useState, useEffect, useLayoutEffect, useMemo, useRef, type ReactNode } from 'react'
import { createRoot } from 'react-dom/client'
import {
  ChevronDown,
  ChevronLeft,
  ChevronRight,
  Download,
  Undo2,
  Redo2,
  FolderOpen,
  FilePlus2,
  Type,
  Image as ImageIcon,
  Highlighter,
  Signature as SignatureIcon,
  ScanText,
  Search,
  Minus,
  Plus,
  Maximize,
  PanelLeftClose,
  PanelLeftOpen,
  PanelRightOpen,
  Eye,
  ChevronUp,
  Ellipsis,
  Trash2,
  Copy,
  ArrowUp,
  ArrowDown,
  Check,
  ShieldCheck,
  X,
  BookOpen,
  Save,
  LoaderCircle,
  TextCursorInput,
  ArrowLeft,
  Replace,
  HelpCircle,
  FileDown,
  PenLine,
  Sparkles,
  LayoutGrid,
  PanelsTopLeft,
  FileText,
  Sheet as SheetIcon,
  FileType,
  Moon,
  Sun,
  AppWindow,
} from 'lucide-react'
import '@fontsource-variable/inter'
import './style.css'
import './studio.css'
import { Assistant } from './Assistant'
import { Toolbox, ToolBar, type Action } from './Toolbox'
import { readingOrder } from './structureModel'
import { Structure } from './Structure'
import './structure.css'
import './dark.css'
import { applyTheme, saveTheme, savedTheme, systemPrefersDark, type Theme } from './theme'
import { responsePages, replacedText, type Target } from './assistantText'
import logo from './mark.svg'
import { Canvas, Thumb } from './Canvas'
import { Inspector } from './Inspector'
import { version } from '../package.json'
import {
  AUTOSAVE_MS,
  claimSlot,
  createAutosaver,
  idbStore,
  recoveryAge,
  shouldAutosave,
  type Locks,
  type Recovery,
} from './recovery'
import { addSignature, clearBackground, fitSize, listSignatures, removeSignature, type Signature } from './signatures'
import { allowWrite, canSaveToDisk, droppedHandle, kindFor, pickToOpen, pickToSave, suggestedName, writeFile, type DiskFile } from './files'
import {
  api,
  ApiError,
  clamp,
  fresh,
  issue,
  layout,
  native,
  openFile,
  prepareDoc,
  scanCandidate,
  hasNewImage,
  imageEdits,
  hasDigitalText,
  project,
  widthOf,
  turn,
  keepOnPage,
  save,
  spec,
  uid,
  update,
  type Doc,
  type Block,
  type Sheet,
  type Snapshot,
  type Source,
  type Mode,
} from './model'

const exportFormats = {
  png: 'Imagen PNG',
  jpg: 'Imagen JPG',
  docx: 'Word (.docx)',
  xlsx: 'Excel (.xlsx)',
  txt: 'Texto (.txt)',
}
type ExportKind = keyof typeof exportFormats
type SaveMode = 'download' | 'save' | 'saveAs'
type Modal = 'convert' | 'password' | 'rename' | 'ocr' | 'help' | 'discard' | 'recover' | 'warning' | 'error'
const labels = {
  convert: 'Exportar el documento',
  password: 'PDF protegido',
  rename: 'Nombre del documento',
  ocr: 'Reconocer texto',
  help: 'Cómo editar en Pliego',
  discard: 'Cambiar de documento',
  recover: 'Recuperar trabajo sin guardar',
  warning: 'Revisar antes de exportar',
  error: 'No se pudo completar la operación',
}
const message = (err: unknown) =>
  err instanceof TypeError && err.message === 'Failed to fetch'
    ? 'No se pudo conectar con Pliego. Abre de nuevo el programa.'
    : (err as Error).message
const basename = (name: string) => name.replace(/\.pdf$/i, '')
function App() {
  const [format, setFormat] = useState<ExportKind>('png')
  const [wordView, setWordView] = useState('editable')
  const [exportScope, setExportScope] = useState('all')
  const [exportRange, setExportRange] = useState('')
  // Convertir varios PDF de la carpeta del usuario, sin abrirlos uno por uno.
  const [convertMany, setConvertMany] = useState(false)
  const [convertFiles, setConvertFiles] = useState<File[]>([])
  const [dpi, setDpi] = useState(150)
  const toImage = format === 'png' || format === 'jpg'
  const [doc, setDoc] = useState<Doc>()
  const [studio, setStudio] = useState(false),
    [tools, setTools] = useState<Action>(),
    [showTools, setShowTools] = useState(true)
  const [comparison, setComparison] = useState<{ text: string }>()
  const [wholeScan, setWholeScan] = useState(false)
  const [scanMode, setScanMode] = useState('auto')
  const [structure, setStructure] = useState(false)
  const [state, setState] = useState<Snapshot>({ pages: [], i: 0 })
  const { pages, i, selected } = state
  const p = pages[i],
    b = p?.blocks.find((o) => o.id === selected)
  const [editing, setEditing] = useState(false),
    [mode, setMode] = useState<Mode>('edit')
  const [range, setRange] = useState({ id: '', start: 0, end: 0 })
  const fragment = !!(
    editing &&
    b &&
    range.id === b.id &&
    range.end > range.start &&
    range.end - range.start < b.text.length &&
    b.text.slice(range.start, range.end).trim()
  )
  const [left, setLeft] = useState(innerWidth > 860),
    [right, setRight] = useState(innerWidth > 860)
  const [theme, setTheme] = useState<Theme>(() =>
    document.documentElement.classList.contains('dark') ? 'dark' : 'light',
  )
  const [menu, setMenu] = useState(''),
    [modal, setModal] = useState<Modal>()
  const [busy, setBusy] = useState('Abriendo documento…'),
    [toast, setToast] = useState('')
  const [dirty, setDirty] = useState(false),
    [dragging, setDragging] = useState(false)
  const [zoom, setZoom] = useState<number | 'auto' | 'page' | 'width'>('auto')
  const [size, setSize] = useState({
    w: innerWidth - 485,
    h: innerHeight - 150,
  })
  const [find, setFind] = useState(false),
    [query, setQuery] = useState(''),
    [replace, setReplace] = useState('')
  const [matchCase, setMatchCase] = useState(false),
    [current, setCurrent] = useState(0)
  const [input, setInput] = useState(''),
    [error, setError] = useState(''),
    [lang, setLang] = useState('spa+eng')
  type Revision = Snapshot & { doc: Doc }
  const sessions = useRef(new Set<string>())
  const workspace = useRef('')
  const source = useRef<Source>('demo'),
    undo = useRef<Revision[]>([]),
    redo = useRef<Revision[]>([])
  const group = useRef({ name: '', time: 0 })
  const file = useRef<HTMLInputElement>(null),
    picture = useRef<HTMLInputElement>(null)
  // Archivo del disco donde Guardar escribe; solo existe en navegadores con File System Access.
  const disk = useRef<DiskFile | null>(null),
    pendingDisk = useRef<DiskFile | null>(null),
    pendingSave = useRef<SaveMode>('download')
  const diskSave = canSaveToDisk()
  const signatureFile = useRef<HTMLInputElement>(null)
  const [signatures, setSignatures] = useState<Signature[]>(() => {
    try {
      return listSignatures(localStorage)
    } catch {
      return []
    }
  })
  // Copia automática del proyecto en este navegador; se borra al guardar o al descartar.
  // Cada pestaña del navegador tiene su propia copia.
  const autosaver = useMemo(() => {
    try {
      let tabs: Storage | undefined
      try {
        tabs = sessionStorage
      } catch {
        tabs = undefined
      }
      const claim = claimSlot(tabs, (navigator as Navigator & { locks?: Locks }).locks).catch(() => ({
        slot: 'actual',
        live: new Set<string>(),
      }))
      return createAutosaver(
        idbStore(
          indexedDB,
          claim.then((c) => c.slot),
        ),
        claim.then((c) => c.live),
      )
    } catch {
      return null
    }
  }, [])
  const [recovered, setRecovered] = useState<Recovery | null>(null)
  const surface = useRef<HTMLDivElement>(null),
    notice = useRef(0),
    dragPage = useRef(-1)
  const preview = mode === 'preview',
    mobile = innerWidth <= 860
  const pad = size.w < 580 ? 30 : 84
  const widthZoom = p ? Math.max(0.5, ((size.w - pad) * 75) / p.w) : 100
  const percent =
    typeof zoom === 'number'
      ? zoom
      : zoom === 'page' && p
        ? Math.min(widthZoom, ((size.h - 52) * 75) / p.h)
        : zoom === 'width'
          ? widthZoom
          : Math.min(100, widthZoom)
  const scale = Math.max(0.004, percent / 75)
  const normalized = (s: string) => (matchCase ? s : s.toLocaleLowerCase('es'))
  const results: { idx: number; block: Block; at: number }[] = []
  if (find && query)
    pages.forEach((page, idx) =>
      page.blocks.forEach((block) => {
        if (block.kind !== 'text') return
        const t = normalized(block.text),
          needle = normalized(query)
        for (let at = t.indexOf(needle); at >= 0; at = t.indexOf(needle, at + needle.length))
          results.push({ idx, block, at })
      }),
    )
  const notify = (msg: string) => {
    setToast(msg)
    clearTimeout(notice.current)
    notice.current = window.setTimeout(() => setToast(''), 3400)
  }
  function fail(err: unknown) {
    setError(message(err))
    setModal('error')
  }
  function select(id?: string, edit = false) {
    group.current.name = ''
    setState((prev) => ({ ...prev, selected: id }))
    setEditing(edit)
    if (id && !mobile) setRight(true)
    setMenu('')
  }
  function apply(next: Snapshot, key = '') {
    const now = Date.now()
    if (!key || group.current.name !== key || now - group.current.time > 850) {
      undo.current.push({ ...state, doc: doc! })
      if (undo.current.length > 120) undo.current.shift()
    }
    redo.current = []
    group.current = { name: key, time: now }
    setState(next)
    setDirty(true)
    setMenu('')
  }
  function modify(page: Sheet, id = selected, key = '') {
    const list = [...pages]
    list[i] = page
    apply({ pages: list, i, selected: id }, key)
  }
  function change(delta: Partial<Block>, key = '') {
    if (!b) return
    modify(update(p, b.id, delta), b.id, key)
  }
  function openStudio(show: boolean) {
    setStudio(show)
    setMenu('')
    setFind(false)
    setMode('edit')
    if (mobile) {
      setLeft(false)
      setRight(false)
    } else if (!show) setRight(true)
  }
  function acceptSuggestion(target: Target, text: string, size?: number) {
    const n = pages.findIndex((o) => o.uid === target.pageId)
    const original = pages[n]?.blocks.find((o) => o.id === target.id)
    if (!original || original.text !== target.before) {
      notify('El texto cambió. Genera otra propuesta.')
      return
    }
    const list = [...pages]
    list[n] = update(pages[n], original.id, {
      text: replacedText(target, text),
      ...(size ? { size, fixed: true } : {}),
    })
    apply({ pages: list, i: n, selected: original.id })
    setEditing(false)
    openStudio(false)
    requestAnimationFrame(() =>
      surface.current
        ?.querySelector('.object.selected')
        ?.scrollIntoView({ block: 'center', inline: 'nearest' }),
    )
    notify('Cambio aplicado. Puedes deshacerlo con Ctrl+Z.')
  }
  function insertResponse(text: string, title: string) {
    const extra = responsePages(text, title)
    if (!extra.length) return
    const list = [...pages]
    list.splice(i + 1, 0, ...extra)
    apply({ pages: list, i: i + 1, selected: extra[0].blocks[1].id })
    setEditing(false)
    openStudio(false)
    notify('Respuesta insertada en ' + extra.length + ' pág.')
  }
  function reset() {
    if (!b || p.src === null) return
    const old = (b.ocr ? p.recognized : doc?.sourcePages?.[p.src]?.blocks)?.find((v) => v.id === b.id)
    if (old)
      modify({
        ...p,
        blocks: p.blocks.map((o) => (o.id === b.id ? old : o)),
        hidden: p.hidden.filter((id) => id !== b.id),
      })
    setEditing(false)
  }
  function split() {
    if (!b || b.kind !== 'text') return
    const lines = b.lines || b.text.split('\n'),
      parts: Block[] = []
    let selectedPart = '',
      pos = 0
    for (const [lineNo, line] of lines.entries()) {
      const offset = b.text.indexOf(line, pos)
      if (offset < 0) continue
      pos = offset + line.length
      const start = clamp(range.start - offset, 0, line.length),
        end = clamp(range.end - offset, 0, line.length)
      const cut = fragment && end > start
      const pieces = cut ? [line.slice(0, start), line.slice(start, end), line.slice(end)] : [line]
      const factor = b.align === 'center' ? 0.5 : b.align === 'right' ? 1 : 0
      const left = b.x + (b.w - widthOf(line, b)) * factor
      let prefix = ''
      for (const [index, raw] of pieces.entries()) {
        const text = raw.trim(),
          id = uid()
        if (text) {
          const { x, y } = turn(
            left - b.x + widthOf(prefix + raw.slice(0, raw.indexOf(text)), b),
            lineNo * b.lineHeight * b.size,
            b.angle,
          )
          const item: Block = {
            ...b,
            id,
            x: b.x + x,
            y: b.y + y,
            text,
            w: Math.max(2, widthOf(text, b) + 0.75),
            align: 'left',
            native: false,
            fixed: false,
            changed: true,
            originalFont: undefined,
            ocr: false,
          }
          parts.push(layout(item, p))
          if (cut && index === 1 && !selectedPart) selectedPart = id
        }
        prefix += raw
      }
    }
    if (parts.length < 2) {
      notify('Selecciona una parte del texto dentro de una línea.')
      return
    }
    const next = update(p, b.id, null)
    modify({ ...next, blocks: [...next.blocks, ...parts] }, selectedPart || parts[0].id)
    setEditing(false)
    notify('Texto separado en cuadros independientes.')
  }
  function back(forward = false) {
    const from = forward ? redo : undo,
      to = forward ? undo : redo
    if (!from.current.length) return
    to.current.push({ ...state, doc: doc! })
    const { doc: version, ...snapshot } = from.current.pop()!
    if (version.key !== doc?.key) {
      setDoc({ ...version, name: doc!.name })
      setStudio(false)
      setComparison(undefined)
      setFind(false)
    }
    setState(snapshot)
    setEditing(false)
    setDirty(true)
    group.current.name = ''
    setMenu('')
  }
  function tool(next: Mode) {
    setStudio(false)
    select()
    setMode(next)
    if (next !== 'edit') setFind(false)
    if (mobile) {
      setLeft(false)
      setRight(false)
    }
  }
  function addBlock(o: Block, edit = false) {
    const item = keepOnPage(layout(o, p), p)
    setStudio(false)
    modify({ ...p, blocks: [...p.blocks, item] }, item.id)
    setMode('edit')
    setEditing(edit)
    if (!mobile) setRight(true)
  }
  function add(x: number, y: number, w?: number, h?: number) {
    const item = fresh(x, y)
    if (mode === 'mark')
      addBlock({
        ...item,
        kind: 'mark',
        color: '#ffe234',
        text: '',
        w: w || 120,
        h: h && h > 3 ? h : 18,
      })
    else
      addBlock(
        {
          ...item,
          w: w || Math.min(p.w, Math.max(95, Math.min(p.w - x, 180))),
          fixed: !!w,
        },
        true,
      )
  }
  function duplicate() {
    if (!b || b.embedded) return
    addBlock({
      ...b,
      id: uid(),
      native: false,
      originalFont: undefined,
      ocr: false,
      changed: true,
      x: b.x + 12,
      y: b.y + b.h + 6,
    })
  }
  function remove() {
    if (!b) return
    const list = [...pages]
    list[i] = update(p, b.id, null)
    apply({ pages: list, i })
    setEditing(false)
  }
  const readImage = (f: File) =>
    new Promise<string>((resolve, reject) => {
      if (!['image/png', 'image/jpeg'].includes(f.type)) throw Error('Elige una imagen JPG o PNG.')
      if (f.size > 20 * 1024 ** 2) throw Error('Elige una imagen de hasta 20 MB.')
      const reader = new FileReader()
      reader.onload = () => resolve(String(reader.result))
      reader.onerror = reject
      reader.readAsDataURL(f)
    })
  // Coloca una imagen en el centro de la vista, sin pasar de `fraction` del ancho y alto de la hoja.
  async function placeImage(data: string, fraction = 0.45) {
    const img = new Image()
    img.src = data
    await img.decode()
    if (img.width * img.height > 36e6) throw Error('Elige una imagen de hasta 36 megapíxeles.')
    const factor = Math.min((p.w * fraction) / img.width, (p.h * fraction) / img.height, 1)
    const w = img.width * factor,
      h = img.height * factor
    const y = (surface.current!.scrollTop + surface.current!.clientHeight / 2 - 30) / scale - h / 2
    addBlock({
      ...fresh((p.w - w) / 2, y),
      kind: 'image',
      w,
      h,
      data,
      text: '',
    })
  }
  async function image(f: File) {
    try {
      await placeImage(await readImage(f))
    } catch (e) {
      fail(e)
    }
  }
  // Guarda una firma o sello escaneado en este navegador, con el fondo claro transparente, y lo coloca.
  async function newSignature(f: File) {
    try {
      const img = new Image()
      img.src = await readImage(f)
      await img.decode()
      const size = fitSize(img.width, img.height)
      const canvas = document.createElement('canvas')
      canvas.width = size.width
      canvas.height = size.height
      const ctx = canvas.getContext('2d')!
      ctx.drawImage(img, 0, 0, size.width, size.height)
      const pixels = ctx.getImageData(0, 0, size.width, size.height)
      clearBackground(pixels.data)
      ctx.putImageData(pixels, 0, 0)
      const data = canvas.toDataURL('image/png')
      const name = f.name.replace(/\.(png|jpe?g)$/i, '').slice(0, 40) || 'Firma'
      setSignatures(addSignature(localStorage, { id: uid(), name, data }))
      setMenu('')
      await placeImage(data, 0.3)
    } catch (e) {
      fail(e)
    }
  }
  async function placeSignature(signature: Signature) {
    setMenu('')
    try {
      await placeImage(signature.data, 0.3)
    } catch (e) {
      fail(e)
    }
  }

  function go(n: number, id?: string) {
    if (n < 0 || n >= pages.length) return
    setState({ ...state, i: n, selected: id })
    setEditing(false)
    setMenu('')
    if (mobile) setLeft(false)
  }
  function arrange(action: 'add' | 'remove' | 'copy' | 'move', index = i, to = i + 1) {
    const list = [...pages],
      at = list[index]
    let n = index + 1
    if (
      (action === 'copy' || action === 'remove') &&
      (at.fields?.length || (action === 'copy' && at.newFields?.length))
    ) {
      notify('Esta página contiene campos de formulario. Puedes moverla sin perder sus datos.')
      return
    }
    if (action === 'add')
      list.splice(n, 0, {
        uid: uid(),
        src: null,
        w: at.w,
        h: at.h,
        blocks: [],
        hidden: [],
        blank: true,
      })
    if (action === 'copy') list.splice(n, 0, { ...at, uid: uid() })
    if (action === 'remove') {
      if (list.length === 1) return
      list.splice(index, 1)
      n = Math.min(index, list.length - 1)
    }
    if (action === 'move') {
      if (to < 0 || to >= list.length || index === to) return
      list.splice(index, 1)
      list.splice(to, 0, at)
      n = to
    }
    apply({ pages: list, i: n })
    setEditing(false)
    setMode('edit')
    if (mobile) setLeft(false)
  }
  async function load(src: Source, password = '') {
    setBusy('Abriendo documento…')
    setModal(undefined)
    setMenu('')
    setError('')
    source.current = src
    try {
      const next = await openFile(src, password)
      workspace.current = next.key
      setDoc(next)
      setStudio(false)
      setComparison(undefined)
      setTools(undefined)
      setStructure(false)
      setState({
        pages: next.pages,
        i: 0,
        selected: next.demo ? next.pages[0].blocks.find((o) => o.text === 'Casa del Valle')?.id : undefined,
      })
      setInput('')
      setDirty(false)
      setZoom('auto')
      setFind(false)
      setMode('edit')
      setEditing(false)
      undo.current = []
      redo.current = []
      document.title = next.name + ' · Pliego'
      disk.current = pendingDisk.current
      if (!mobile) setRight(true)
      return true
    } catch (e) {
      if (e instanceof ApiError && e.status === 401) {
        setInput('')
        setModal('password')
        setError(password ? 'Contraseña incorrecta. ' + e.message : e.message)
      } else fail(e)
      return false
    } finally {
      setBusy('')
    }
  }
  function requestOpen(src: Source, handle: DiskFile | null = null) {
    setMenu('')
    pendingDisk.current = handle
    if (dirty) {
      source.current = src
      setModal('discard')
    } else load(src)
  }
  async function openDialog() {
    if (!diskSave) return file.current?.click()
    setMenu('')
    try {
      const picked = await pickToOpen()
      if (picked) requestOpen(picked.file, picked.handle)
    } catch (e) {
      fail(e)
    }
  }
  function chooseFormat(kind: ExportKind) {
    setMenu('')
    setEditing(false)
    setError('')
    setFormat(kind)
    setExportScope('all')
    setExportRange('')
    setConvertMany(false)
    setModal('convert')
  }
  async function convertBatch() {
    if (!convertFiles.length) {
      setError('Elige los PDF que quieres convertir.')
      return
    }
    if (convertFiles.length > 20) {
      setError('Puedes convertir hasta 20 PDF a la vez.')
      return
    }
    setBusy('Convirtiendo ' + convertFiles.length + ' PDF a ' + exportFormats[format] + '…')
    setModal(undefined)
    try {
      const data = new FormData()
      for (const f of convertFiles) data.append('file', f)
      data.set('options', JSON.stringify({ format, wordView }))
      const res = await api('convert-batch', data)
      const done = Number(res.headers.get('X-Converted')),
        failed = Number(res.headers.get('X-Failed'))
      save(await res.blob(), 'PDF convertidos.zip')
      notify(
        (done === 1 ? '1 PDF convertido' : done + ' PDF convertidos') +
          ' en «PDF convertidos.zip»' +
          (failed ? '. ' + failed + ' no se pudo convertir; el motivo está en «No convertidos.txt».' : ''),
      )
    } catch (err) {
      setError(message(err))
      setModal('convert')
    } finally {
      setBusy('')
    }
  }
  async function convert() {
    if (!doc || busy) return
    if (convertMany && !toImage) return convertBatch()
    if (exportScope === 'custom' && !exportRange.trim()) {
      setError('Escribe las páginas que quieres exportar.')
      return
    }
    setBusy('Exportando ' + exportFormats[format] + '…')
    setModal(undefined)
    try {
      const result = await api('convert', {
        key: doc.key,
        format,
        wordView,
        range: exportScope === 'all' ? '' : exportScope === 'current' ? String(i + 1) : exportRange,
        dpi,
        pages: pages.map((p) => spec(p)),
        content: toImage
          ? []
          : pages.map((page) =>
              readingOrder(page).map(({ id, text, angle, size, x, y, w, h, color, bold, italic, ocr }) => ({
                id,
                text,
                angle,
                size,
                x,
                y,
                w,
                h,
                color,
                bold,
                italic,
                ocr,
              })),
            ),
      })
      const blob = await result.blob()
      const ext = blob.type.includes('zip') ? 'zip' : format
      const name = basename(doc.name) + '.' + ext
      save(blob, name)
      notify('Exportado · ' + name)
    } catch (err) {
      setError(message(err))
      setModal('convert')
    } finally {
      setBusy('')
    }
  }
  async function download(asProject = false, confirmed = false, mode: SaveMode = 'download'): Promise<boolean> {
    if (!doc) return false
    setMenu('')
    setEditing(false)
    if (!diskSave) mode = 'download'
    // Guardar escribe sobre el archivo abierto; sin archivo, pregunta dónde como Guardar como.
    let target = mode === 'save' ? disk.current : null
    let kind = target ? kindFor(target.name) : asProject ? 'pliego' : 'pdf'
    if (!confirmed && kind === 'pdf') {
      const warnings = pages
        .map((page, idx) => (page.blocks.some((o) => issue(page, o)) ? idx + 1 : null))
        .filter(Boolean)
      if (warnings.length) {
        setError(
          'Hay cuadros que se superponen o salen del papel en las páginas ' +
            warnings.join(', ') +
            '. Puedes revisarlos en Vista previa antes de exportar.',
        )
        pendingSave.current = mode
        setModal('warning')
        return false
      }
    }
    setModal(undefined)
    try {
      if (target) {
        if (!(await allowWrite(target))) {
          notify('No se guardó: el navegador no dio permiso para escribir en ' + target.name + '.')
          return false
        }
      } else if (mode !== 'download') {
        target = await pickToSave(doc.name, kind)
        if (!target) return false
        kind = kindFor(target.name)
      }
      const project_ = kind === 'pliego'
      setBusy(project_ ? 'Guardando proyecto…' : target ? 'Guardando PDF…' : 'Preparando PDF…')
      const blob = project_
        ? await project({ ...doc, pages })
        : await (
            await api('export', {
              key: doc.key,
              pages: pages.map((page) => spec(page)),
            })
          ).blob()
      if (target) {
        await writeFile(target, blob)
        const saved = target,
          // Como al abrir un proyecto, el documento conserva un nombre de PDF para exportar y convertir.
          shown = suggestedName(saved.name, 'pdf')
        disk.current = saved
        setDoc((d) => (d ? { ...d, name: shown } : d))
        document.title = shown + ' · Pliego'
        setDirty(false)
        autosaver?.clear().catch(() => {})
        notify('Guardado · ' + saved.name)
        return true
      }
      const name = basename(doc.name) + (project_ ? '.pliego' : ' - editado.pdf')
      save(blob, name)
      setDirty(false)
      autosaver?.clear().catch(() => {})
      notify('Descarga preparada · ' + name)
      return true
    } catch (e) {
      fail(e)
      return false
    } finally {
      setBusy('')
    }
  }
  async function recover() {
    const copy = recovered
    if (!copy) return
    setRecovered(null)
    pendingDisk.current = null
    const file = new File([copy.data], copy.name.replace(/\.pdf$/i, '') + ' (recuperado).pliego')
    // El trabajo recuperado sigue sin guardar hasta que el usuario lo guarde.
    if (await load(file)) {
      autosaver?.adopt(copy).catch(() => {})
      setDirty(true)
      notify('Trabajo recuperado. Guárdalo para conservarlo.')
    }
  }
  function forgetRecovery() {
    const slot = recovered?.slot
    setRecovered(null)
    setModal(undefined)
    autosaver?.forget(slot).catch(() => {})
  }
  async function saveThenOpen() {
    // Guarda el proyecto actual y, si salió bien, abre el documento pendiente.
    const pending = source.current
    if (await download(true, false, 'saveAs')) await load(pending)
  }
  function commitRevision(next: Doc, snapshot: Snapshot, info: string) {
    apply(snapshot)
    // Bound the memory retained by complete PDF revisions, keeping at least
    // the last step reversible even for a very large file.
    const seen = new Set<string>()
    let bytes = 0
    for (let n = undo.current.length - 1; n >= 0; n--) {
      const prior = undo.current[n].doc
      if (seen.has(prior.key)) continue
      if (seen.size && (seen.size >= 10 || bytes + prior.bytes > 200 * 1024 ** 2)) {
        undo.current.splice(0, n + 1)
        break
      }
      seen.add(prior.key)
      bytes += prior.bytes
    }
    setDoc({ ...next, name: doc!.name })
    setTools(undefined)
    setStudio(false)
    setComparison(undefined)
    setEditing(false)
    setMode('edit')
    setFind(false)
    notify(info + ' · Ctrl+Z para deshacer')
  }
  const scans = pages.filter(scanCandidate).length
  const mixedScan = !!(
    p &&
    !p.ocr &&
    p.src !== null &&
    (p.hasImages || hasNewImage(p)) &&
    ((doc?.sourcePages && hasDigitalText(doc.sourcePages[p.src])) || p.fields?.length)
  )
  function askOcr() {
    setToast('')
    setMenu('')
    setEditing(false)
    setStudio(false)
    if (scans || mixedScan) {
      setWholeScan(!scanCandidate(p) && !mixedScan)
      setModal('ocr')
    } else if (p.ocr) {
      notify('Esta página ya tiene OCR. Deshaz el reconocimiento para repetirlo.')
    } else if (p.blocks.some((o) => o.kind === 'text') || p.hidden.length) {
      notify('El texto ya es editable. Haz clic en él para cambiarlo.')
    } else if (p.fields?.length || p.newFields?.length) {
      notify('Usa Estructura → Formularios para editar los campos.')
    } else {
      notify('Añade una imagen o abre un PDF escaneado para reconocer texto.')
    }
  }
  async function recognize() {
    setModal(undefined)
    setBusy('Reconociendo texto en este equipo…')
    let staged: Doc | undefined
    try {
      const list = [...pages]
      const targets = pages.map((_, n) => n).filter((n) => (wholeScan ? scanCandidate(pages[n]) : n === i))
      const pending = targets.filter((n) => hasNewImage(pages[n]))
      if (pending.length) {
        const data = await (
          await api('ocr-images', {
            key: doc!.key,
            pages: pending.map((n) => {
              const sheet = pages[n]
              return {
                src: sheet.src,
                w: sheet.w,
                h: sheet.h,
                // In a batch, a page with no OCR hits must keep its independent,
                // movable image even when another page's recognition succeeds.
                duplicate:
                  sheet.src !== null &&
                  (targets.length > 1 || pages.some((other, j) => j !== n && other.src === sheet.src)),
                imageEdits: imageEdits(sheet),
                items: sheet.blocks.filter((b) => b.kind === 'image' && !b.embedded),
              }
            }),
          })
        ).json()
        const prepared = prepareDoc(data.document)
        staged = prepared
        pending.forEach((n, index) => {
          const base = prepared.pages[data.sources[index]]
          list[n] = {
            ...pages[n],
            src: base.src,
            blank: false,
            hasImages: true,
            images: base.images,
            blocks: [
              ...base.blocks.filter((b) => b.embedded),
              ...pages[n].blocks.filter((b) => b.kind !== 'image'),
            ],
          }
        })
      }
      const activeDoc = staged ?? doc!
      let count = 0,
        first = -1,
        processed = 0,
        empty = 0
      for (const n of targets) {
        const page = list[n]
        setBusy('Reconociendo página ' + ++processed + ' de ' + targets.length + '…')
        const data = await (
          await api('ocr', {
            key: activeDoc.key,
            src: page.src,
            lang,
            mode: scanMode,
            mixed: hasDigitalText(activeDoc.sourcePages![page.src!]),
          })
        ).json()
        const blocks: Block[] = data.blocks.map(native)
        if (!blocks.length) {
          list[n] = pages[n]
          empty++
          continue
        }
        list[n] = {
          ...page,
          recognized: blocks,
          blocks: [...blocks, ...page.blocks],
          ocr: lang,
          ocrMode: scanMode,
        }
        count += blocks.length
        if (first < 0) first = n
      }
      if (first < 0)
        throw Error(
          'No se detectó texto nuevo en las imágenes. Comprueba el idioma, el fondo y la nitidez del escaneo.',
        )
      const snapshot = {
        pages: list,
        i: first,
        selected: list[first].blocks[0].id,
      }
      const info =
        count +
        (count === 1 ? ' línea reconocida' : ' líneas reconocidas') +
        (empty ? ' · ' + empty + ' pág. sin resultados' : '')
      if (staged) {
        commitRevision(staged, snapshot, info)
        staged = undefined
      } else {
        apply(snapshot)
        setMode('edit')
        notify(info + '. Revisa el texto antes de guardarlo.')
      }
    } catch (e) {
      fail(e)
    } finally {
      if (staged) api('close', { key: staged.key }).catch(() => {})
      setBusy('')
    }
  }
  function jump(n: number) {
    if (!results.length) return
    n = (n + results.length) % results.length
    const hit = results[n]
    setCurrent(n)
    go(hit.idx, hit.block.id)
    requestAnimationFrame(() =>
      surface.current
        ?.querySelector('.object.selected')
        ?.scrollIntoView({ block: 'center', inline: 'nearest' }),
    )
  }
  useEffect(() => {
    if (find && results.length) jump(0)
    else setCurrent(0)
  }, [query, matchCase, find])
  function substitute(all = false) {
    if (!results.length) return
    const list = [...pages],
      hits = all ? [...results].reverse() : [results[current] || results[0]]
    for (const { idx, block, at } of hits) {
      const text = list[idx].blocks.find((o) => o.id === block.id)!.text
      list[idx] = update(list[idx], block.id, {
        text: text.slice(0, at) + replace + text.slice(at + query.length),
      })
    }
    const hit = hits[hits.length - 1]
    apply({ pages: list, i: hit.idx, selected: hit.block.id })
    setEditing(false)
    setCurrent(0)
    notify(all ? 'Se reemplazaron ' + hits.length + ' coincidencias.' : 'Texto reemplazado.')
  }
  const toggle = (id: string) => setMenu(menu === id ? '' : id)
  function search() {
    tool('edit')
    setFind(!find)
    setQuery('')
    setReplace('')
  }
  function setPercent(n: number) {
    setZoom(clamp(n, 10, 400))
    setMenu('')
  }
  useEffect(() => {
    const query = new URLSearchParams(location.search)
    load(query.has('nuevo') ? 'blank' : query.get('ejemplo') === 'estructura' ? 'structure' : 'demo')
    autosaver
      ?.read()
      .then((copy) => {
        if (!copy) return
        setRecovered(copy)
        setModal('recover')
      })
      .catch(() => {})
  }, [])
  const latest = useRef({ doc, pages })
  latest.current = { doc, pages }
  useEffect(() => {
    if (!dirty || !autosaver || !shouldAutosave(doc)) return
    const id = setInterval(() => {
      const { doc: d, pages: list } = latest.current
      if (!d || !dirty) return
      autosaver.save(d, () => project({ ...d, pages: list })).catch(() => {})
    }, AUTOSAVE_MS)
    return () => clearInterval(id)
  }, [dirty, !!doc && shouldAutosave(doc)])
  useEffect(() => {
    const narrow = matchMedia('(max-width:860px)')
    const updatePanels = () => {
      setLeft(!narrow.matches)
      setRight(!narrow.matches)
    }
    narrow.addEventListener('change', updatePanels)
    return () => narrow.removeEventListener('change', updatePanels)
  }, [])
  useEffect(() => {
    if (!doc) return
    const live = new Set([
      doc.key,
      ...undo.current.map((v) => v.doc.key),
      ...redo.current.map((v) => v.doc.key),
    ])
    const unused = [...sessions.current].filter((key) => !live.has(key))
    sessions.current = live
    if (unused.length) api('close', { keys: unused }).catch(() => {})
  }, [state, doc])
  useEffect(() => {
    const id = setInterval(() => api('ping', { keys: [...sessions.current] }).catch(() => {}), 30000)
    const end = (e: PageTransitionEvent) => {
      if (!e.persisted)
        fetch('/api/close', {
          method: 'POST',
          headers: { 'X-Pliego': '1', 'Content-Type': 'application/json' },
          body: JSON.stringify({ keys: [...sessions.current] }),
          keepalive: true,
        }).catch(() => {})
    }
    window.addEventListener('pagehide', end)
    return () => {
      clearInterval(id)
      window.removeEventListener('pagehide', end)
    }
  }, [])
  useLayoutEffect(() => {
    const el = surface.current
    if (!el) return
    const ob = new ResizeObserver(() => setSize({ w: el.clientWidth, h: el.clientHeight }))
    ob.observe(el)
    return () => ob.disconnect()
  }, [!!doc])
  useEffect(() => {
    surface.current?.scrollTo(0, 0)
    document.querySelector('.pageItem.current')?.scrollIntoView({ block: 'nearest' })
  }, [p?.uid])
  useEffect(() => {
    const exit = (e: BeforeUnloadEvent) => {
      if (dirty) {
        e.preventDefault()
        e.returnValue = true
      }
    }
    window.addEventListener('beforeunload', exit)
    return () => window.removeEventListener('beforeunload', exit)
  }, [dirty])
  useEffect(() => {
    const key = (e: KeyboardEvent) => {
      if (tools || structure) return
      if (modal) {
        if (e.key === 'Escape') setModal(undefined)
        return
      }
      if (!doc || busy) return
      const k = e.key.toLowerCase(),
        ctrl = e.ctrlKey || e.metaKey
      const target = e.target as HTMLElement,
        typing = ['INPUT', 'TEXTAREA', 'SELECT'].includes(target.tagName)
      if (target.closest('.assistant')) return
      if (ctrl && e.shiftKey && k === 'a') {
        e.preventDefault()
        openStudio(!studio)
        return
      }
      if (ctrl && k === 's') {
        e.preventDefault()
        if (diskSave) download(false, false, e.shiftKey ? 'saveAs' : 'save')
        else download(e.shiftKey)
        return
      }
      if (ctrl && k === 'o') {
        e.preventDefault()
        openDialog()
        return
      }
      if (ctrl && k === 'f') {
        e.preventDefault()
        search()
        return
      }
      if (k === 'escape') {
        if (menu) setMenu('')
        else if (studio) openStudio(false)
        else if (find) setFind(false)
        else tool('edit')
        return
      }
      if (typing && target.tagName !== 'TEXTAREA') return
      if (ctrl && ['+', '=', '-', '0'].includes(k)) {
        e.preventDefault()
        if (k === '0') setZoom('auto')
        else setPercent(Math.round(percent) + (k === '-' ? -10 : 10))
        return
      }
      if (preview) return
      if (ctrl && (k === 'z' || k === 'y')) {
        e.preventDefault()
        back(k === 'y' || e.shiftKey)
        return
      }
      if (ctrl && b && ['b', 'i', 'u'].includes(k)) {
        e.preventDefault()
        const prop = k === 'b' ? 'bold' : k === 'i' ? 'italic' : 'underline'
        change({ [prop]: !b[prop] })
        return
      }
      if (typing) return
      if (!ctrl && k === 't') {
        tool('text')
        return
      }
      if (k === 'pageup' || k === 'pagedown') {
        e.preventDefault()
        go(i + (k === 'pageup' ? -1 : 1))
        return
      }
      if (!b) return
      if (ctrl && k === 'd') {
        e.preventDefault()
        duplicate()
      }
      if (k === 'delete' || k === 'backspace') {
        e.preventDefault()
        remove()
      }
      if (k === 'enter' && b.kind === 'text') {
        e.preventDefault()
        select(b.id, true)
      }
      if (k.startsWith('arrow')) {
        e.preventDefault()
        const n = e.shiftKey ? 10 : 1
        const pos = keepOnPage(
          {
            ...b,
            x: b.x + (k === 'arrowleft' ? -n : k === 'arrowright' ? n : 0),
            y: b.y + (k === 'arrowup' ? -n : k === 'arrowdown' ? n : 0),
          },
          p,
        )
        change({ x: pos.x, y: pos.y }, 'move')
      }
    }
    window.addEventListener('keydown', key)
    return () => window.removeEventListener('keydown', key)
  })
  const dialog = (children: ReactNode) => (
    <div
      className="shade"
      onMouseDown={(e) => {
        if (e.target === e.currentTarget) setModal(undefined)
      }}
    >
      <div className="dialog" role="dialog" aria-modal="true">
        <div className="dialogTitle">
          {modal && labels[modal]}
          <button title="Cerrar" onClick={() => setModal(undefined)}>
            <X />
          </button>
        </div>
        {children}
      </div>
    </div>
  )
  const cancel = (
    <button type="button" className="outline" onClick={() => setModal(undefined)}>
      Cancelar
    </button>
  )
  return (
    <div
      className="app"
      onPointerDown={(e) => {
        if (!(e.target as HTMLElement).closest('.popover')) setMenu('')
      }}
      onSelect={(e) => {
        const el = e.target
        if (el instanceof HTMLTextAreaElement && selected && el.closest('.paper'))
          setRange({
            id: selected,
            start: el.selectionStart,
            end: el.selectionEnd,
          })
      }}
      onDragOver={(e) => {
        if (e.dataTransfer.types.includes('Files')) {
          e.preventDefault()
          setDragging(true)
        }
      }}
      onDragLeave={(e) => {
        if (!e.relatedTarget) setDragging(false)
      }}
      onDrop={(e) => {
        e.preventDefault()
        setDragging(false)
        const f = e.dataTransfer.files[0]
        if (f && !busy && !tools && !modal && !structure) {
          // La ubicación del archivo se pide durante el evento; después ya no está disponible.
          const handle = diskSave ? droppedHandle(e.dataTransfer.items[0]) : Promise.resolve(null)
          handle.then((h) => requestOpen(f, h))
        }
      }}
    >
      <input
        hidden
        ref={file}
        type="file"
        accept=".pdf,.pliego"
        onChange={(e) => {
          const f = e.target.files?.[0]
          if (f) requestOpen(f)
          e.target.value = ''
        }}
      />
      <input
        hidden
        ref={signatureFile}
        type="file"
        aria-label="Imagen de firma o sello"
        accept="image/png,image/jpeg"
        onChange={(e) => {
          const f = e.target.files?.[0]
          if (f) newSignature(f)
          e.target.value = ''
        }}
      />
      <input
        hidden
        ref={picture}
        type="file"
        accept="image/png,image/jpeg"
        onChange={(e) => {
          const f = e.target.files?.[0]
          if (f) image(f)
          e.target.value = ''
        }}
      />
      {doc && p && (
        <>
          <header>
            <div className="brand">
              <img src={logo} alt="" />
              <span>Pliego {version}</span>
            </div>
            <i className="separator" />
            <div className="popover filename">
              <button onClick={() => toggle('file')} title="Archivo y proyecto">
                {doc.protected && <ShieldCheck aria-label="PDF protegido" />}
                <span>{doc.name}</span>
                {dirty && <i className="dirty" />}
                <ChevronDown />
              </button>
              {menu === 'file' && (
                <div className="menu">
                  <button
                    onClick={() => {
                      setInput(basename(doc.name))
                      setModal('rename')
                      setMenu('')
                    }}
                  >
                    <PenLine />
                    Cambiar nombre
                  </button>
                  <button onClick={() => requestOpen('blank')}>
                    <FilePlus2 />
                    Nuevo PDF en blanco
                  </button>
                  <button
                    onClick={() => {
                      setMenu('')
                      window.open(location.pathname + '?nuevo', '_blank')
                    }}
                  >
                    <AppWindow />
                    Abrir otra pestaña de Pliego
                  </button>
                  <button onClick={() => requestOpen('demo')}>
                    <BookOpen />
                    Abrir ejemplo
                  </button>
                  <button onClick={() => requestOpen('structure')}>
                    <PanelsTopLeft />
                    Ejemplo de estructura
                  </button>
                  <hr />
                  <button onClick={() => download(true, false, 'saveAs')}>
                    <Save />
                    Guardar proyecto
                  </button>
                  <button
                    onClick={() => {
                      setModal('help')
                      setMenu('')
                    }}
                  >
                    <HelpCircle />
                    Ayuda y atajos
                  </button>
                </div>
              )}
            </div>
            <div className="grow" />
            <button
              className="themeToggle"
              title={theme === 'dark' ? 'Cambiar a tema claro' : 'Cambiar a tema oscuro'}
              aria-label={theme === 'dark' ? 'Cambiar a tema claro' : 'Cambiar a tema oscuro'}
              onClick={() => {
                const next: Theme = theme === 'dark' ? 'light' : 'dark'
                applyTheme(document.documentElement, next)
                saveTheme(storage(), next)
                setTheme(next)
              }}
            >
              {theme === 'dark' ? <Sun /> : <Moon />}
            </button>
            <button
              className="aiLaunch"
              aria-pressed={studio}
              title="Asistente IA"
              onClick={() => openStudio(!studio)}
            >
              <Sparkles />
              <span>Asistente IA</span>
            </button>
            <button
              className={'preview ' + (preview ? 'selectedTool' : '')}
              title="Vista previa"
              onClick={() => tool(preview ? 'edit' : 'preview')}
            >
              {preview ? (
                <>
                  <ArrowLeft />
                  <span>Volver a editar</span>
                </>
              ) : (
                <>
                  <Eye />
                  <span>Vista previa</span>
                </>
              )}
            </button>
            <button
              className="outline open"
              title="Abrir PDF o proyecto (Ctrl+O)"
              onClick={openDialog}
            >
              <FolderOpen />
              <span>Abrir PDF</span>
            </button>
            <div className="popover export">
              {diskSave ? (
                <button className="primary" title="Guardar (Ctrl+S)" onClick={() => download(false, false, 'save')}>
                  <Save />
                  <span>Guardar</span>
                </button>
              ) : (
                <button className="primary" title="Exportar PDF (Ctrl+S)" onClick={() => download()}>
                  <Download />
                  <span>Exportar PDF</span>
                </button>
              )}
              <button className="primary" title="Otras opciones de guardado" onClick={() => toggle('save')}>
                <ChevronDown />
              </button>
              {menu === 'save' && (
                <div className="menu end">
                  {diskSave && (
                    <button title="Guardar como (Ctrl+Mayús+S)" onClick={() => download(false, false, 'saveAs')}>
                      <Save />
                      Guardar como…
                    </button>
                  )}
                  <button onClick={() => download()}>
                    <FileDown />
                    Descargar PDF
                  </button>
                  <hr />
                  <button onClick={() => chooseFormat('png')}>
                    <ImageIcon />
                    Imágenes PNG o JPG
                  </button>
                  <button onClick={() => chooseFormat('docx')}>
                    <FileType />
                    Word (.docx)
                  </button>
                  <button onClick={() => chooseFormat('xlsx')}>
                    <SheetIcon />
                    Excel (.xlsx)
                  </button>
                  <button onClick={() => chooseFormat('txt')}>
                    <FileText />
                    Texto (.txt)
                  </button>
                  <hr />
                  <button onClick={() => download(true, false, 'saveAs')}>
                    <Save />
                    Guardar proyecto editable
                  </button>
                </div>
              )}
            </div>
          </header>
          <nav>
            <div className="history">
              {(!left || mobile) && (
                <button
                  title="Mostrar páginas"
                  onClick={() => {
                    setLeft(!left)
                    if (mobile) setStudio(false)
                    if (mobile) setRight(false)
                  }}
                >
                  <PanelLeftOpen />
                </button>
              )}
              <button
                title="Deshacer (Ctrl+Z)"
                disabled={preview || !undo.current.length}
                onClick={() => back()}
              >
                <Undo2 />
              </button>
              <button
                title="Rehacer (Ctrl+Y)"
                disabled={preview || !redo.current.length}
                onClick={() => back(true)}
              >
                <Redo2 />
              </button>
            </div>
            {!preview ? (
              <div className="tools">
                <button
                  title="Editar texto"
                  className={mode === 'edit' && !find ? 'selectedTool' : ''}
                  onClick={() => tool('edit')}
                >
                  <TextCursorInput />
                  <span>Editar texto</span>
                </button>
                <button
                  title="Añadir texto (T)"
                  className={mode === 'text' ? 'selectedTool' : ''}
                  onClick={() => tool('text')}
                >
                  <Type />
                  <span>Añadir texto</span>
                </button>
                <button title="Insertar imagen" onClick={() => picture.current?.click()}>
                  <ImageIcon />
                  <span>Imagen</span>
                </button>
                <div className="popover signatures">
                  <button title="Firma o sello" onClick={() => toggle('sign')}>
                    <SignatureIcon />
                    <span>Firma</span>
                  </button>
                  {menu === 'sign' && (
                    <div className="menu">
                      {signatures.map((s) => (
                        <div className="signatureItem" key={s.id}>
                          <button title={'Colocar ' + s.name} onClick={() => placeSignature(s)}>
                            <img src={s.data} alt="" />
                            <span>{s.name}</span>
                          </button>
                          <button
                            className="signatureRemove"
                            title={'Borrar ' + s.name + ' de este navegador'}
                            onClick={() => setSignatures(removeSignature(localStorage, s.id))}
                          >
                            <X />
                          </button>
                        </div>
                      ))}
                      {!!signatures.length && <hr />}
                      <button onClick={() => signatureFile.current?.click()}>
                        <ImageIcon />
                        Agregar firma o sello…
                      </button>
                      <p className="signatureNote">Se guardan solo en este navegador. El fondo blanco se quita.</p>
                    </div>
                  )}
                </div>
                <button
                  title="Resaltar"
                  className={mode === 'mark' ? 'selectedTool' : ''}
                  onClick={() => tool('mark')}
                >
                  <Highlighter />
                  <span>Resaltar</span>
                </button>
                <i className="separator" />
                <button title="Reconocimiento de texto en escaneos" onClick={askOcr}>
                  <ScanText />
                  <span>OCR</span>
                </button>
                <button
                  title="Buscar y reemplazar (Ctrl+F)"
                  className={find ? 'selectedTool' : ''}
                  onClick={search}
                >
                  <Search />
                  <span>Buscar</span>
                </button>
                <button
                  title="Estructura, tablas y formularios"
                  className="structureLaunch"
                  onClick={() => {
                    setEditing(false)
                    setStructure(true)
                    setToast('')
                    setMenu('')
                  }}
                >
                  <PanelsTopLeft />
                  <span>Estructura</span>
                </button>
                <button
                  title="Herramientas PDF"
                  className="toolsLaunch"
                  aria-expanded={showTools}
                  aria-controls="documentToolbar"
                  onClick={() => {
                    setMenu('')
                    setEditing(false)
                    setShowTools(!showTools)
                  }}
                >
                  <LayoutGrid />
                  <span>Herramientas</span>
                  {showTools ? <ChevronUp className="toolsCaret" /> : <ChevronDown className="toolsCaret" />}
                </button>
              </div>
            ) : (
              <div className="tools previewMode">
                <Eye />
                Vista previa del PDF
              </div>
            )}
            <div className="zoom">
              <button title="Alejar" onClick={() => setPercent(Math.round(percent) - 10)}>
                <Minus />
              </button>
              <div className="popover">
                <button title="Nivel de zoom" onClick={() => toggle('zoom')}>
                  {Math.round(percent)}% <ChevronDown />
                </button>
                {menu === 'zoom' && (
                  <div className="menu end">
                    <button
                      onClick={() => {
                        setZoom('width')
                        setMenu('')
                      }}
                    >
                      Ajustar al ancho
                    </button>
                    <button
                      onClick={() => {
                        setZoom('page')
                        setMenu('')
                      }}
                    >
                      Página completa
                    </button>
                    {[50, 75, 100, 125, 150, 200, 300].map((v) => (
                      <button key={v} onClick={() => setPercent(v)}>
                        {v}%
                      </button>
                    ))}
                  </div>
                )}
              </div>
              <button title="Acercar" onClick={() => setPercent(Math.round(percent) + 10)}>
                <Plus />
              </button>
              <i className="separator" />
              <button title="Ajustar página" onClick={() => setZoom(zoom === 'page' ? 'auto' : 'page')}>
                <Maximize />
              </button>
              {!preview && (!right || mobile) && (
                <button
                  title="Mostrar propiedades"
                  onClick={() => {
                    setStudio(false)
                    setRight(!right)
                    if (mobile) setLeft(false)
                  }}
                >
                  <PanelRightOpen />
                </button>
              )}
            </div>
          </nav>
          {showTools && !preview && (
            <ToolBar
              pick={(action) => {
                setMenu('')
                setEditing(false)
                setToast('')
                setTools(action)
              }}
            />
          )}
          <main>
            {left && (
              <aside className="pages">
                <div className="sideTitle">
                  Páginas<span className="badge">{pages.length}</span>
                  <button title="Ocultar páginas" onClick={() => setLeft(false)}>
                    <PanelLeftClose />
                  </button>
                </div>
                <div className="pageList">
                  {pages.map((page, j) => (
                    <div
                      key={page.uid}
                      className={'pageItem' + (j === i ? ' current' : '')}
                      draggable={!preview}
                      onDragStart={() => (dragPage.current = j)}
                      onDragEnd={() => (dragPage.current = -1)}
                      onDragOver={(e) => {
                        if (dragPage.current >= 0) e.preventDefault()
                      }}
                      onDrop={(e) => {
                        if (dragPage.current >= 0) {
                          e.preventDefault()
                          arrange('move', dragPage.current, j)
                          dragPage.current = -1
                        }
                      }}
                    >
                      <button className="pageLink" title={'Página ' + (j + 1)} onClick={() => go(j)}>
                        <Thumb p={page} session={doc.key} />
                        <span>{j + 1}</span>
                      </button>
                      {!preview && (
                        <div className="popover pageMore">
                          <button title={'Opciones página ' + (j + 1)} onClick={() => toggle('page' + j)}>
                            <Ellipsis />
                          </button>
                          {menu === 'page' + j && (
                            <div className={'menu ' + (j === pages.length - 1 && j > 1 ? 'above' : '')}>
                              <button disabled={!j} onClick={() => arrange('move', j, j - 1)}>
                                <ArrowUp />
                                Subir
                              </button>
                              <button
                                disabled={j === pages.length - 1}
                                onClick={() => arrange('move', j, j + 1)}
                              >
                                <ArrowDown />
                                Bajar
                              </button>
                              <button onClick={() => arrange('copy', j)}>
                                <Copy />
                                Duplicar
                              </button>
                              <button
                                className="danger"
                                disabled={pages.length < 2}
                                onClick={() => arrange('remove', j)}
                              >
                                <Trash2 />
                                Eliminar
                              </button>
                            </div>
                          )}
                        </div>
                      )}
                    </div>
                  ))}
                </div>
                {!preview && (
                  <div className="addPage">
                    <button className="outline" onClick={() => arrange('add')}>
                      <Plus />
                      Añadir página
                    </button>
                  </div>
                )}
              </aside>
            )}
            <div className="center">
              {find && (
                <div className="findBar">
                  <div>
                    <Search />
                    <input
                      autoFocus
                      aria-label="Buscar texto"
                      placeholder="Buscar texto"
                      value={query}
                      onChange={(e) => setQuery(e.target.value)}
                      onKeyDown={(e) => {
                        if (e.key === 'Enter') jump(current + (e.shiftKey ? -1 : 1))
                      }}
                    />
                    <button
                      title="Distinguir mayúsculas"
                      aria-pressed={matchCase}
                      onClick={() => setMatchCase(!matchCase)}
                    >
                      Aa
                    </button>
                    <small>
                      {results.length ? Math.min(current + 1, results.length) : 0} de {results.length}
                    </small>
                    <button title="Anterior" onClick={() => jump(current - 1)}>
                      <ChevronUp />
                    </button>
                    <button title="Siguiente" onClick={() => jump(current + 1)}>
                      <ChevronDown />
                    </button>
                    <button title="Cerrar búsqueda" onClick={() => setFind(false)}>
                      <X />
                    </button>
                  </div>
                  <div>
                    <Replace />
                    <input
                      placeholder="Reemplazar por"
                      value={replace}
                      onChange={(e) => setReplace(e.target.value)}
                    />
                    <button disabled={!results.length} onClick={() => substitute()}>
                      Reemplazar
                    </button>
                    <button disabled={!results.length} onClick={() => substitute(true)}>
                      Todos
                    </button>
                  </div>
                </div>
              )}
              <div
                className="surface"
                ref={surface}
                onMouseDown={(e) => {
                  if (e.target === e.currentTarget) select()
                }}
              >
                <Canvas
                  key={p.uid}
                  p={p}
                  session={doc.key}
                  scale={scale}
                  selected={selected}
                  editing={editing}
                  select={select}
                  mode={mode}
                  change={change}
                  add={add}
                  matches={results.filter((hit) => hit.idx === i).map((hit) => hit.block.id)}
                />
              </div>
            </div>
            <Assistant
              key={workspace.current}
              visible={studio && !preview}
              session={doc.key}
              pages={pages}
              i={i}
              b={b}
              fragment={fragment ? [range.start, range.end] : undefined}
              close={() => openStudio(false)}
              go={(n) => {
                go(n)
                if (mobile) setStudio(false)
              }}
              insert={insertResponse}
              replace={acceptSuggestion}
              notify={notify}
              diff={comparison}
            />
            {right && !preview && !studio && (
              <Inspector
                p={p}
                b={b}
                fonts={doc.fonts}
                selectImage={(id) => {
                  if (!p.ocr) return select(id)
                  modify(
                    {
                      ...p,
                      recognized: undefined,
                      ocr: undefined,
                      ocrMode: undefined,
                      blocks: p.blocks.filter((item) => !item.ocr),
                    },
                    id,
                  )
                  notify('OCR desactivado en esta página. Puedes repetirlo después de mover la imagen.')
                }}
                close={() => setRight(false)}
                change={change}
                split={split}
                fragment={fragment}
                duplicate={duplicate}
                remove={remove}
                add={() => tool('text')}
                ocr={askOcr}
                edit={() => select(b?.id, true)}
                reset={reset}
              />
            )}
          </main>
          <footer>
            <div className="pager">
              <button title="Página anterior" disabled={!i} onClick={() => go(i - 1)}>
                <ChevronLeft />
              </button>
              <span>Página</span>
              <input
                aria-label="Número de página"
                key={i}
                defaultValue={i + 1}
                onFocus={(e) => e.target.select()}
                onBlur={(e) => {
                  go(clamp(Math.round(+e.target.value || i + 1), 1, pages.length) - 1)
                  e.target.value = String(i + 1)
                }}
                onKeyDown={(e) => {
                  if (e.key === 'Enter') e.currentTarget.blur()
                }}
              />
              de {pages.length}
              <button title="Página siguiente" disabled={i === pages.length - 1} onClick={() => go(i + 1)}>
                <ChevronRight />
              </button>
            </div>
            <span className="hint">
              {preview
                ? 'Vista previa de la copia final'
                : mode === 'text'
                  ? 'Haz clic o arrastra para crear un cuadro de texto'
                  : mode === 'mark'
                    ? 'Arrastra sobre la zona que quieres resaltar'
                    : editing
                      ? 'Esc para terminar de editar'
                      : b
                        ? 'Arrastra para mover · Usa los controles para cambiar el tamaño'
                        : 'Haz clic en el texto que quieres editar'}
            </span>
            <div className="local">
              <ShieldCheck />
              Editor local
              <i className="separator" />
              <button title="Ayuda y atajos" onClick={() => setModal('help')}>
                <HelpCircle />
              </button>
            </div>
          </footer>
        </>
      )}
      {tools && doc && (
        <Toolbox
          action={tools}
          commit={(next, index, info) => commitRevision(next, { pages: next.pages, i: index }, info)}
          doc={doc}
          pages={pages}
          current={i}
          close={() => setTools(undefined)}
          go={go}
          discuss={(text) => {
            setTools(undefined)
            setComparison({ text })
            openStudio(true)
          }}
        />
      )}
      {structure && doc && (
        <Structure
          pages={pages}
          index={i}
          doc={doc}
          close={() => setStructure(false)}
          onApply={(next, n, info) => {
            apply({ pages: next, i: n })
            setStructure(false)
            setStudio(false)
            setEditing(false)
            setMode('edit')
            setFind(false)
            notify(info + ' · Ctrl+Z para deshacer')
          }}
          scan={(n) => {
            setStructure(false)
            go(n)
            setWholeScan(false)
            setModal('ocr')
          }}
        />
      )}
      {busy && (
        <div className="shade busy">
          <div>
            <LoaderCircle className="spin" />
            {busy}
          </div>
        </div>
      )}
      {dragging && (
        <div className="shade drop">
          <div>
            <FolderOpen />
            Suelta tu PDF o proyecto aquí
          </div>
        </div>
      )}
      {toast && (
        <div role="status" className="toast">
          <Check />
          {toast}
        </div>
      )}
      {modal &&
        dialog(
          <>
            {modal === 'help' && (
              <>
                <p>
                  Haz clic sobre el texto para escribir. Pulsa Esc para salir del cuadro y arrástralo para
                  moverlo. Los controles laterales cambian el ancho y las esquinas ajustan el tamaño de letra.
                </p>
                <p>
                  El formato se aplica al cuadro completo. Para dar otro estilo a una palabra, selecciónala y
                  pulsa <b>Separar selección en otro cuadro</b>. Usa <b>Unir líneas</b> para redistribuir el
                  párrafo al cambiar su ancho.
                </p>
                <p>
                  En <b>Estructura</b> puedes ordenar columnas, editar tablas y rellenar o crear campos. Abre{' '}
                  <b>Ejemplo de estructura</b> desde el menú del archivo. En la cuarta página, prueba{' '}
                  <b>OCR</b> para cambiar el título de la foto.
                </p>
                <p>
                  Exporta una copia PDF o guarda un proyecto con el original y tus cambios para retomarlo con{' '}
                  <b>Abrir PDF</b>. El proyecto incluye contenido previo a la edición. No lo uses para ocultar
                  datos sensibles.
                </p>
                <div className="shortcuts">
                  {[
                    'Abrir · Ctrl+O',
                    ...(diskSave
                      ? ['Guardar · Ctrl+S', 'Guardar como · Ctrl+Mayús+S']
                      : ['Exportar · Ctrl+S', 'Guardar proyecto · Ctrl+Mayús+S']),
                    'Buscar · Ctrl+F',
                    'Deshacer · Ctrl+Z',
                    'Rehacer · Ctrl+Y',
                    'Duplicar · Ctrl+D',
                    'Añadir texto · T',
                  ].map((s) => (
                    <span key={s}>{s}</span>
                  ))}
                </div>
                <div className="buttons">
                  <button className="primary" onClick={() => setModal(undefined)}>
                    Entendido
                  </button>
                </div>
              </>
            )}
            {(modal === 'rename' || modal === 'password') && (
              <form
                onSubmit={(e) => {
                  e.preventDefault()
                  if (modal === 'rename' && doc) {
                    const name = basename(input.trim().replace(/[\\/:*?"<>|]/g, '-')) + '.pdf'
                    setDoc({ ...doc, name })
                    document.title = name + ' · Pliego'
                    // Con otro nombre, Guardar vuelve a preguntar dónde guardar.
                    disk.current = null
                    setModal(undefined)
                  } else load(source.current, input)
                }}
              >
                {modal === 'password' && <p>{error}</p>}
                <input
                  autoFocus
                  className="field"
                  aria-label={labels[modal]}
                  type={modal === 'password' ? 'password' : 'text'}
                  value={input}
                  onFocus={(e) => e.target.select()}
                  onChange={(e) => setInput(e.target.value)}
                />
                <div className="buttons">
                  {cancel}
                  <button disabled={!input.trim()} className="primary">
                    {modal === 'password' ? 'Abrir PDF' : 'Aplicar'}
                  </button>
                </div>
              </form>
            )}
            {modal === 'convert' && (
              <form
                className="formatDialog"
                onSubmit={(e) => {
                  e.preventDefault()
                  convert()
                }}
              >
                <label>
                  Formato
                  <select
                    className="field"
                    aria-label="Formato de exportación"
                    value={format}
                    onChange={(e) => setFormat(e.target.value as ExportKind)}
                  >
                    {Object.entries(exportFormats).map(([id, label]) => (
                      <option key={id} value={id}>
                        {label}
                      </option>
                    ))}
                  </select>
                </label>
                {!toImage && (
                  <label>
                    Documentos
                    <select
                      className="field"
                      aria-label="Documentos para convertir"
                      value={convertMany ? 'many' : 'this'}
                      onChange={(e) => {
                        setError('')
                        setConvertMany(e.target.value === 'many')
                      }}
                    >
                      <option value="this">Este documento</option>
                      <option value="many">Varios PDF de mi equipo</option>
                    </select>
                  </label>
                )}
                {convertMany && !toImage && (
                  <label className="pickPdf">
                    <FileText />
                    {convertFiles.length
                      ? convertFiles.length === 1
                        ? convertFiles[0].name
                        : convertFiles.length + ' PDF elegidos'
                      : 'Elegir los PDF a convertir'}
                    <input
                      aria-label="PDF a convertir"
                      type="file"
                      accept="application/pdf,.pdf"
                      multiple
                      onChange={(e) => {
                        setError('')
                        setConvertFiles([...(e.target.files || [])])
                      }}
                    />
                  </label>
                )}
                {!(convertMany && !toImage) && (
                  <label>
                    Páginas
                    <select
                      className="field"
                      aria-label="Páginas para exportar"
                      value={exportScope}
                      onChange={(e) => {
                        setError('')
                        setExportScope(e.target.value)
                      }}
                    >
                      <option value="all">Todo el documento ({pages.length})</option>
                      <option value="current">Página actual ({i + 1})</option>
                      <option value="custom">Páginas específicas</option>
                    </select>
                  </label>
                )}
                {!(convertMany && !toImage) && exportScope === 'custom' && (
                  <label>
                    Números o intervalos
                    <input
                      autoFocus
                      className="field"
                      placeholder="Ej. 1-3, 5"
                      value={exportRange}
                      onChange={(e) => {
                        setError('')
                        setExportRange(e.target.value)
                      }}
                    />
                  </label>
                )}
                {format === 'docx' && (
                  <label>
                    Contenido de Word
                    <select
                      className="field"
                      aria-label="Contenido de Word"
                      value={wordView}
                      onChange={(e) => setWordView(e.target.value)}
                    >
                      <option value="editable">Texto y tablas editables</option>
                      <option value="layout">Conservar diseño de cada página</option>
                    </select>
                  </label>
                )}
                {toImage && (
                  <label>
                    Resolución
                    <select
                      className="field"
                      aria-label="Resolución"
                      value={dpi}
                      onChange={(e) => setDpi(Number(e.target.value))}
                    >
                      {[96, 150, 300].map((n) => (
                        <option value={n} key={n}>
                          {n} ppp
                        </option>
                      ))}
                    </select>
                  </label>
                )}
                {convertMany && !toImage && (
                  <p>
                    Cada PDF se convierte entero, tal como está guardado, y todos van en un ZIP. Con escaneos puede
                    tardar unos minutos por documento.
                  </p>
                )}
                <p>
                  {toImage
                    ? 'Cada página se guarda como imagen. Cuando hay varias, se agrupan en un ZIP.'
                    : format === 'docx'
                      ? wordView === 'layout'
                        ? 'Cada página se inserta como imagen completa. El texto queda dentro de la imagen.'
                        : 'Word reorganiza el texto, las tablas y las imágenes. La distribución puede variar.'
                      : format === 'xlsx'
                        ? 'Cada hoja incluye el texto, las tablas detectadas en celdas y una vista de la página completa.'
                        : 'Texto en UTF-8 con las columnas de las tablas separadas por tabulaciones.'}
                </p>
                {!toImage &&
                  !convertMany &&
                  !(format === 'docx' && wordView === 'layout') &&
                  pages.some(
                    (page) => !page.ocr && (page.hasImages || hasNewImage(page) || scanCandidate(page)),
                  ) && (
                    <p>Se usará OCR local en los escaneos. Puede tardar. Revisa las palabras reconocidas.</p>
                  )}
                {doc?.protected && !(convertMany && !toImage) && <p>Este formato se guarda sin la contraseña del PDF.</p>}
                {error && (
                  <div className="error2" role="alert">
                    {error}
                  </div>
                )}
                <div className="buttons">
                  {cancel}
                  <button className="primary" type="submit">
                    <Download />
                    Exportar
                  </button>
                </div>
              </form>
            )}
            {modal === 'ocr' && (
              <>
                <p>
                  El reconocimiento se realiza en este equipo. Revisa las palabras detectadas antes de editar.
                  {wholeScan && !scanCandidate(p) && ' Se omitirá la página actual.'}
                  {' Ajusta las imágenes antes de corregir el texto reconocido.'}
                </p>
                <select
                  className="field scanScope"
                  aria-label="Páginas para OCR"
                  value={wholeScan ? 'all' : 'page'}
                  onChange={(e) => setWholeScan(e.target.value === 'all')}
                >
                  {scanCandidate(p) && !mixedScan && <option value="page">Página actual · {i + 1}</option>}
                  {mixedScan && <option value="page">Imágenes de la página {i + 1}</option>}
                  {!!scans && <option value="all">Todas las páginas escaneadas ({scans})</option>}
                </select>
                <select
                  className="field"
                  aria-label="Idioma del reconocimiento"
                  value={lang}
                  onChange={(e) => setLang(e.target.value)}
                >
                  <option value="spa+eng">Español e inglés</option>
                  <option value="spa">Español</option>
                  <option value="eng">Inglés</option>
                </select>
                <p>Fondo del escaneo</p>
                <select
                  className="field"
                  aria-label="Fondo del escaneo"
                  value={scanMode}
                  onChange={(e) => setScanMode(e.target.value)}
                >
                  <option value="auto">Detección automática</option>
                  <option value="foto">Fotografía o textura</option>
                  <option value="papel">Papel o degradado</option>
                </select>
                <p>
                  Al editar una línea se reconstruye el fondo de forma aproximada. La imagen original sigue
                  siendo recuperable.
                </p>
                <div className="buttons">
                  {cancel}
                  <button className="primary" onClick={recognize}>
                    Reconocer texto
                  </button>
                </div>
              </>
            )}
            {modal === 'recover' && recovered && (
              <>
                <p>
                  Hay una copia automática de <b>{recovered.name}</b> de {recoveryAge(recovered.time)} con
                  cambios que no se guardaron. ¿Quieres recuperarla?
                </p>
                <div className="buttons">
                  <button onClick={forgetRecovery}>Descartar copia</button>
                  <button className="primary" onClick={recover}>
                    Recuperar
                  </button>
                </div>
              </>
            )}
            {modal === 'discard' && (
              <>
                <p>
                  Hay cambios sin guardar. Al abrir otro documento se descartarán. Guarda un proyecto si
                  quieres continuar después.
                </p>
                <div className="buttons">
                  {cancel}
                  <button
                    onClick={() => {
                      autosaver?.clear().catch(() => {})
                      load(source.current)
                    }}
                  >
                    Descartar y abrir
                  </button>
                  <button className="primary" onClick={saveThenOpen}>
                    Guardar proyecto y abrir
                  </button>
                </div>
              </>
            )}
            {(modal === 'warning' || modal === 'error') && (
              <>
                <p>{error}</p>
                <div className="buttons">
                  {modal === 'warning' ? (
                    <>
                      {cancel}
                      <button className="primary" onClick={() => download(false, true, pendingSave.current)}>
                        {pendingSave.current === 'download' ? 'Exportar de todos modos' : 'Guardar de todos modos'}
                      </button>
                    </>
                  ) : (
                    <button className="primary" onClick={() => setModal(undefined)}>
                      Entendido
                    </button>
                  )}
                </div>
              </>
            )}
          </>,
        )}
    </div>
  )
}
function storage() {
  try {
    return localStorage
  } catch {
    return undefined
  }
}
applyTheme(document.documentElement, savedTheme(storage(), systemPrefersDark()))
createRoot(document.getElementById('root')!).render(<App />)
