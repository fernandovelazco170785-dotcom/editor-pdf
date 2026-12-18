import { useState, useEffect } from 'react'
import { readingOrder } from './structureModel'
import {
  FileStack,
  Scissors,
  RotateCw,
  Hash,
  Stamp,
  LockKeyhole,
  FileDown,
  FileDiff,
  X,
  ArrowDownToLine,
  LoaderCircle,
  Sparkles,
  ArrowRight,
  Copy,
  FileText,
  FolderOpen,
  Check,
  ShieldCheck,
  PanelTop,
  EyeOff,
  Highlighter,
  BadgeCheck,
  KeyRound,
  ShieldQuestion,
  Split,
  Images,
  Archive,
  ListTree,
  IndentDecrease,
  IndentIncrease,
  ArrowUp,
  ArrowDown,
  Trash2,
  Plus,
} from 'lucide-react'
import { api, prepareDoc, save, spec, uid, type Doc, type Sheet } from './model'
import { SignPlacer, cornerPlace, type Place } from './SignPlacer'
import { addReason, DEFAULT_REASONS, lastReason, listReasons, rememberReason, removeReason } from './motivos'
import { addSignature, dataUrlBlob, fitSize, listSignatures, type Signature } from './signatures'
import { canSaveToDisk, kindFor, pickToSave, writeFile } from './files'

const tools = [
  ['merge', 'Unir PDF', 'Añade otro documento al final o en la posición que elijas.', FileStack, 'Unido'],
  [
    'photos',
    'Fotos a PDF',
    'Convierte fotos del celular en páginas: recorta la hoja, la endereza y quita las sombras. En un PDF en blanco, las fotos lo reemplazan.',
    Images,
    'Fotos agregadas',
  ],
  [
    'extract',
    'Extraer páginas',
    'Conserva solo las páginas elegidas, en el orden indicado. Puedes deshacer la selección.',
    Scissors,
    'Selección',
  ],
  [
    'split',
    'Dividir PDF',
    'Corta el documento en varios PDF y los descarga juntos en un ZIP. El documento abierto no cambia.',
    Split,
    'Partes',
  ],
  ['rotate', 'Girar páginas', 'Cambia la orientación del papel.', RotateCw, 'Girado'],
  [
    'outline',
    'Índice del PDF',
    'Crea y ordena los marcadores que se ven en el panel lateral de Acrobat, Edge o Chrome.',
    ListTree,
    'Con índice',
  ],
  ['number', 'Numerar páginas', 'Coloca un número consecutivo al pie.', Hash, 'Numerado'],
  [
    'headerfooter',
    'Encabezado y pie',
    'Escribe un texto arriba y abajo de cada página, con número de página y fecha si quieres.',
    PanelTop,
    'Con encabezado',
  ],
  [
    'highlight',
    'Resaltar y anotar',
    'Resalta cada aparición de un texto y, si quieres, le añade una nota que se ve en cualquier lector de PDF.',
    Highlighter,
    'Resaltado',
  ],
  ['watermark', 'Marca de agua', 'Añade texto diagonal semitransparente.', Stamp, 'Con marca'],
  [
    'redact',
    'Tachar datos',
    'Borra del PDF el texto que indiques, los DNI o los correos. No solo los tapa: el dato desaparece.',
    EyeOff,
    'Tachado',
  ],
  [
    'protect',
    'Proteger PDF',
    'Protege el documento con una contraseña de apertura.',
    LockKeyhole,
    'Protegido',
  ],
  [
    'sign',
    'Firma digital',
    'Firma este PDF, o varios a la vez, con tu certificado digital (.p12 o .pfx). Haz esto al final: cualquier cambio posterior invalida la firma.',
    BadgeCheck,
    'firmado',
  ],
  ['compress', 'Comprimir PDF', 'Optimiza el tamaño de las imágenes.', FileDown, 'Comprimido'],
  [
    'pdfa',
    'Guardar en PDF/A',
    'Guarda una copia en PDF/A-2b, el formato de archivo a largo plazo que piden muchos trámites. Pliego valida la copia antes de entregarla.',
    Archive,
    'PDF-A',
  ],
  [
    'compare',
    'Comparar versiones',
    'Revisa qué cambió en cada página: el texto y lo que se ve distinto, como firmas, sellos o imágenes.',
    FileDiff,
    'Comparación',
  ],
  [
    'verify',
    'Verificar firmas',
    'Revisa las firmas digitales de un PDF que recibiste: quién firmó, cuándo y si el documento cambió después.',
    ShieldQuestion,
    'Verificación',
  ],
  ['txt', 'Extraer texto', 'Revisa y copia el texto en orden de lectura.', FileText, 'Texto'],
] as const
export type Action = (typeof tools)[number][0]
// Grupo de color de cada herramienta en la barra; un grupo nuevo lleva un separador.
const groups: Record<Action, string> = {
  merge: 'pageAction',
  photos: 'pageAction',
  extract: 'pageAction',
  split: 'pageAction',
  rotate: 'pageAction',
  outline: 'pageAction',
  number: 'stampAction',
  headerfooter: 'stampAction',
  highlight: 'stampAction',
  watermark: 'stampAction',
  redact: 'fileAction',
  protect: 'fileAction',
  sign: 'fileAction',
  compress: 'fileAction',
  pdfa: 'fileAction',
  compare: 'readAction',
  verify: 'readAction',
  txt: 'readAction',
}
type CardCertificate = {
  id: string
  name: string
  issuer: string
  expires: string
  forDocuments: boolean
  dnie: boolean
  /** Se firma con la librería del DNIe: Pliego pide el PIN en vez de Windows. */
  pin?: boolean
  /** La tarjeta muestra sus certificados solo con el PIN: se elige el de firma al firmar. */
  hidden?: boolean
}
type SignatureCheck = {
  field: string
  signer: string
  issuer: string
  signed: string | null
  reason: string
  location: string
  intact: boolean
  valid: boolean
  trusted: boolean
  covers: 'all' | 'revision' | 'changed' | 'partial' | 'unreadable' | 'unknown'
  changes: '' | 'validation' | 'forms' | 'annotations' | 'other'
  expires: string | null
  expired: boolean
  timestamp: boolean
  changed_pages: number[] | null
  pages_before: number | null
  pages_after: number | null
}
const when = (iso: string | null) =>
  iso
    ? new Date(iso).toLocaleString('es-PE', { dateStyle: 'short', timeStyle: 'short' })
    : 'sin fecha'
function verdict(s: SignatureCheck): [string, 'good' | 'warn' | 'bad'] {
  if (s.covers === 'unreadable' || s.covers === 'unknown') return ['No se pudo revisar esta firma', 'bad']
  if (!s.intact) return ['No válida: se alteró el contenido que se firmó', 'bad']
  if (!s.valid) return ['No válida: la firma no corresponde a este documento', 'bad']
  if (s.covers === 'changed' || s.covers === 'partial') {
    if (s.changed_pages && !s.changed_pages.length && s.pages_before === s.pages_after)
      return ['Firma intacta, pero después cambiaron datos internos del archivo', 'warn']
    return ['No válida: el documento cambió después de firmarse', 'bad']
  }
  if (!s.trusted) return ['Documento intacto, pero Windows no reconoce a la entidad que emitió el certificado', 'warn']
  return ['Firma válida', 'good']
}
// Qué páginas se ven distintas que cuando se firmó.
function pagesNote(s: SignatureCheck) {
  const notes: string[] = []
  if (s.pages_before !== null && s.pages_after !== null && s.pages_before !== s.pages_after)
    notes.push(`Al firmarse tenía ${s.pages_before} páginas; ahora tiene ${s.pages_after}.`)
  const pages = s.changed_pages || []
  if (pages.length)
    notes.push(
      (pages.length === 1 ? 'Cambió después de esta firma: página ' : 'Cambiaron después de esta firma: páginas ') +
        pages.join(', ') +
        '.',
    )
  else if (s.changed_pages && s.covers !== 'revision' && !notes.length)
    notes.push('Las páginas se ven igual que cuando se firmó.')
  return notes
}
const later = {
  validation: 'datos para validar la firma a largo plazo',
  forms: 'datos de formulario u otras firmas',
  annotations: 'comentarios o anotaciones',
  other: '',
  '': '',
}
type OutlineEntry = { id: number; level: number; title: string; page: string }
let outlineIds = 0
// Cada entrada puede bajar como mucho un nivel respecto a la anterior.
const tidyOutline = (list: OutlineEntry[]) => {
  let previous = 0
  return list.map((e) => {
    const level = Math.max(1, Math.min(e.level, previous + 1, 6))
    previous = level
    return level === e.level ? e : { ...e, level }
  })
}
type Diff = {
  total: number
  truncated: boolean
  pages: {
    number: number
    added: string[]
    removed: string[]
    zones: number[][]
    before?: string
    after?: string
  }[]
}
export function ToolBar({ pick }: { pick: (action: Action) => void }) {
  return (
    <div className="documentBar" id="documentToolbar" role="toolbar" aria-label="Herramientas del documento">
      {tools.map(([action, label, , Icon], n) => (
        <button
          type="button"
          key={action}
          title={label}
          onClick={() => pick(action)}
          className={groups[action] + (n && groups[tools[n - 1][0]] !== groups[action] ? ' groupStart' : '')}
        >
          <Icon />
          <span>{label}</span>
        </button>
      ))}
    </div>
  )
}

type Props = {
  action: Action
  commit: (next: Doc, index: number, info: string) => void
  doc: Doc
  pages: Sheet[]
  current: number
  close: () => void
  discuss: (s: string) => void
  go: (n: number) => void
}
const kb = (bytes: number) =>
  bytes > 1048576 ? (bytes / 1048576).toFixed(2) + ' MB' : Math.ceil(bytes / 1024) + ' KB'
// Mensaje cuando el PDF no entra en el tamaño pedido sin que los escaneos dejen de leerse.
const missed = (limitKb: number) =>
  'no bajó de ' + kb(limitKb * 1024) + ' sin que las imágenes dejen de leerse. Prueba a dividir el PDF.'

export function Toolbox({ doc, pages, current, close, discuss, go, action, commit }: Props) {
  const [range, setRange] = useState(action === 'extract' ? String(current + 1) : ''),
    [degrees, setDegrees] = useState(90)
  const [file, setFile] = useState<File>(),
    [error, setError] = useState(''),
    [busy, setBusy] = useState(false)
  const [after, setAfter] = useState(String(pages.length))
  const [start, setStart] = useState('1'),
    [position, setPosition] = useState('right')
  const [header, setHeader] = useState(''),
    [footer, setFooter] = useState('Página {pagina} de {total}'),
    [align, setAlign] = useState('center')
  const [mark, setMark] = useState('BORRADOR'),
    [opacity, setOpacity] = useState(0.2)
  const [color, setColor] = useState('yellow'),
    [note, setNote] = useState(''),
    [author, setAuthor] = useState(() => {
      try {
        return localStorage.getItem('pliego-autor') || ''
      } catch {
        return ''
      }
    })
  // El certificado y su contraseña viven solo en este diálogo; nada se guarda en el navegador.
  const [certificate, setCertificate] = useState<File>(),
    [certificatePassword, setCertificatePassword] = useState(''),
    [place, setPlace] = useState('')
  // Motivo: lista como la de ReFirma, guardada en este navegador; se pueden agregar y quitar.
  const [reasons, setReasons] = useState<string[]>(() => {
      try {
        return listReasons(localStorage)
      } catch {
        return [...DEFAULT_REASONS]
      }
    }),
    [reason, setReason] = useState(() => {
      try {
        return lastReason(localStorage, listReasons(localStorage))
      } catch {
        return DEFAULT_REASONS[0]
      }
    }),
    [newReason, setNewReason] = useState<string | null>(null)
  const [visibleSign, setVisibleSign] = useState(true),
    [signPage, setSignPage] = useState(String(pages.length)),
    [signScope, setSignScope] = useState<'this' | 'many'>('this'),
    [signFiles, setSignFiles] = useState<File[]>([]),
    [signWhere, setSignWhere] = useState('last')
  // Dónde va el recuadro (sin elegir: esquina inferior derecha) y la imagen opcional que lleva dentro.
  const [signPlace, setSignPlace] = useState<Place>(),
    [signImage, setSignImage] = useState(''),
    [stampImages, setStampImages] = useState<Signature[]>(() => {
      try {
        return listSignatures(localStorage)
      } catch {
        return []
      }
    })
  // DNIe o token: el certificado lo lista Windows y el PIN lo pide Windows al firmar; Pliego no lo ve.
  const [signSource, setSignSource] = useState<'file' | 'card'>('file'),
    [cards, setCards] = useState<CardCertificate[]>(),
    [cardId, setCardId] = useState(''),
    [cardNotice, setCardNotice] = useState(''),
    [searching, setSearching] = useState(false)
  const [terms, setTerms] = useState(''),
    [patterns, setPatterns] = useState<string[]>([])
  const [password, setPassword] = useState(''),
    [repeat, setRepeat] = useState('')
  const [checks, setChecks] = useState<SignatureCheck[]>(),
    [notice, setNotice] = useState<{ title: string; details: string[] }>()
  const [archiveMode, setArchiveMode] = useState('text')
  const [useLimit, setUseLimit] = useState(false),
    [limitMb, setLimitMb] = useState('2')
  const [photos, setPhotos] = useState<File[]>([]),
    [photoMode, setPhotoMode] = useState('color'),
    [photoSize, setPhotoSize] = useState('a4'),
    [crop, setCrop] = useState(true)
  const [splitMode, setSplitMode] = useState('every'),
    [every, setEvery] = useState('1'),
    [parts, setParts] = useState('')
  // Índice (marcadores): cada entrada lleva un id para que React no mezcle los campos al moverlas.
  const [outline, setOutline] = useState<OutlineEntry[]>()
  const [diff, setDiff] = useState<Diff>(),
    [done, setDone] = useState('')
  const item = tools.find((t) => t[0] === action)!
  const Icon = item[3]
  const canApply = !['txt', 'compare', 'sign', 'verify', 'split', 'pdfa'].includes(action)
  const text =
    action === 'txt'
      ? pages
          .map(
            (page, n) =>
              'Página ' +
              (n + 1) +
              '\n\n' +
              readingOrder(page)
                .map((b) => b.text)
                .join('\n'),
          )
          .join('\n\n')
      : ''
  useEffect(() => {
    if (action !== 'outline') return
    let live = true
    const data = new FormData()
    data.set('key', doc.key)
    data.set('pages', new Blob([JSON.stringify(pages.map((p) => spec(p)))]))
    data.set('options', '{}')
    data.set('action', 'outline-read')
    api('tools', data)
      .then((res) => res.json())
      .then((result: { entries: { level: number; title: string; page: number }[] }) => {
        if (live)
          setOutline(result.entries.map((e) => ({ id: ++outlineIds, level: e.level, title: e.title, page: String(e.page) })))
      })
      .catch((e: Error) => {
        if (live) {
          setOutline([])
          setError(e.message)
        }
      })
    return () => {
      live = false
    }
    // Se lee una vez al abrir la herramienta.
  }, [action])
  useEffect(() => {
    const escape = (e: KeyboardEvent) => {
      if (e.key === 'Escape' && !busy) close()
    }
    window.addEventListener('keydown', escape)
    return () => window.removeEventListener('keydown', escape)
  }, [busy, close])
  const name = doc.name.replace(/\.pdf$/i, '') + ' - ' + item[4]
  const diffText =
    diff?.pages
      .map(
        (p) =>
          '[p. ' +
          p.number +
          ']\n' +
          (p.zones.length
            ? '(se ve distinta en ' + (p.zones.length === 1 ? '1 zona' : p.zones.length + ' zonas') + ')\n'
            : '') +
          p.removed.map((s) => '− ' + s).join('\n') +
          '\n' +
          p.added.map((s) => '+ ' + s).join('\n'),
      )
      .join('\n\n') || ''
  const textFile = (s: string) =>
    save(new Blob(['\ufeff', s], { type: 'text/plain;charset=UTF-8' }), name + '.txt')
  const askPin = signSource === 'card' && !!cards?.find((c) => c.id === cardId)?.pin
  async function findCards() {
    setSearching(true)
    setError('')
    try {
      const found = await (await api('card-certificates', new FormData())).json()
      setCards(found.certificates)
      setCardNotice(found.notice || '')
      setCardId(found.certificates[0]?.id || '')
    } catch (e) {
      setCards(undefined)
      setCardNotice(e instanceof Error ? e.message : String(e))
    } finally {
      setSearching(false)
    }
  }
  function chooseSource(source: 'file' | 'card') {
    setSignSource(source)
    setCertificatePassword('')
    if (source === 'card' && !cards && !searching) findCards()
  }
  // Lo que identifica al certificado en la petición: el archivo y su contraseña, o el certificado del DNIe.
  function addCertificate(data: FormData, options: object) {
    if (signSource === 'card') {
      data.set('options', JSON.stringify({ ...options, source: 'card', certificate: cardId }))
      return
    }
    data.set('certificate', certificate!)
    data.set('options', JSON.stringify(options))
  }
  const placePage =
    Number.isInteger(+signPage) && +signPage >= 1 && +signPage <= pages.length ? pages[+signPage - 1] : undefined
  const stampData = stampImages.find((s) => s.id === signImage)?.data
  // Una imagen elegida en la PC (escudo, logo o firma escaneada) se guarda en este navegador para reusarla.
  async function addStampImage(f: File) {
    setError('')
    try {
      if (!/^image\/(png|jpeg)$/.test(f.type)) throw Error('Elige una imagen PNG o JPG.')
      if (f.size > 3 * 1024 * 1024) throw Error('Elige una imagen de hasta 3 MB.')
      const img = new Image()
      const url = URL.createObjectURL(f)
      try {
        img.src = url
        await img.decode()
      } finally {
        URL.revokeObjectURL(url)
      }
      const size = fitSize(img.width, img.height, 600)
      const canvas = document.createElement('canvas')
      canvas.width = size.width
      canvas.height = size.height
      canvas.getContext('2d')!.drawImage(img, 0, 0, size.width, size.height)
      const name = f.name.replace(/\.(png|jpe?g)$/i, '').slice(0, 40) || 'Imagen'
      const item = { id: uid(), name, data: canvas.toDataURL('image/png') }
      setStampImages(addSignature(localStorage, item))
      setSignImage(item.id)
    } catch (e) {
      setError((e as Error).message)
    }
  }
  async function addStamp(data: FormData) {
    if (!visibleSign || !stampData) return
    data.set('stamp', dataUrlBlob(stampData), 'imagen.png')
  }
  async function signDocument() {
    const secret = certificatePassword
    setCertificatePassword('')
    if (signSource === 'card') {
      if (!cardId) throw Error('Coloca tu DNIe en el lector y pulsa Buscar mi DNIe.')
      if (askPin && !secret) throw Error('Escribe el PIN de tu DNIe.')
    } else {
      if (!certificate) throw Error('Elige tu certificado .p12 o .pfx.')
      if (!secret) throw Error('Escribe la contraseña del certificado.')
    }
    if (signScope === 'many') return signMany(secret)
    if (visibleSign && (!Number.isInteger(+signPage) || +signPage < 1 || +signPage > pages.length))
      throw Error('Indica una página del 1 al ' + pages.length + ' para el recuadro de la firma.')
    const fileName = doc.name.replace(/\.pdf$/i, '') + ' - firmado.pdf'
    // El destino se elige antes de firmar: el navegador solo abre el diálogo justo después del clic.
    const target = canSaveToDisk() ? await pickToSave(fileName, 'pdf') : null
    if (canSaveToDisk() && !target) return
    if (target && kindFor(target.name) !== 'pdf') throw Error('Guarda el PDF firmado con la extensión .pdf.')
    const data = new FormData()
    data.set('key', doc.key)
    data.set('pages', new Blob([JSON.stringify(pages.map((p) => spec(p)))]))
    const where = signPlace ?? (placePage && cornerPlace(placePage.w, placePage.h))
    addCertificate(data, { visible: visibleSign, page: +signPage, reason, location: place, place: where })
    await addStamp(data)
    if (signSource === 'file' || askPin) data.set('password', secret)
    const signed = await (await api('sign', data)).blob()
    if (target) {
      await writeFile(target, signed)
      setDone('PDF firmado guardado · ' + target.name)
    } else {
      save(signed, fileName)
      setDone('PDF firmado preparado para descargar · ' + fileName)
    }
  }
  async function signMany(secret: string) {
    if (!signFiles.length) throw Error('Elige los PDF que quieres firmar.')
    if (signFiles.length > 40) throw Error('Puedes firmar hasta 40 PDF a la vez.')
    const zipName = 'PDF firmados.zip'
    const data = new FormData()
    for (const f of signFiles) data.append('file', f)
    addCertificate(data, { visible: visibleSign, page: signWhere, reason, location: place })
    await addStamp(data)
    if (signSource === 'file' || askPin) data.set('password', secret)
    const res = await api('sign-batch', data)
    const signed = Number(res.headers.get('X-Signed')),
      failed = Number(res.headers.get('X-Failed'))
    save(await res.blob(), zipName)
    setDone(
      (signed === 1 ? '1 PDF firmado' : signed + ' PDF firmados') +
        ' en el ZIP para descargar' +
        (failed ? '. ' + failed + ' no se pudo firmar; el motivo está en «No firmados.txt» dentro del ZIP.' : ''),
    )
  }
  async function run(apply = true) {
    if (busy) return
    setError('')
    setDone('')
    setBusy(true)
    try {
      if (action === 'txt') {
        textFile(text)
        setDone('Texto preparado para descargar.')
        return
      }
      if (action === 'sign') {
        await signDocument()
        return
      }
      if (action === 'verify') {
        if (!file) throw Error('Elige el PDF firmado.')
        setChecks(undefined)
        setNotice(undefined)
        const form = new FormData()
        form.set('file', file)
        const result = await (await api('verify', form)).json()
        setNotice(result.notice)
        setChecks(result.signatures)
        return
      }
      const limit = action === 'compress' && useLimit ? Math.round(parseFloat(limitMb.replace(',', '.')) * 1024) : 0
      if (action === 'compress' && useLimit && !(limit >= 50 && limit <= 1048576))
        throw Error('Indica el tamaño máximo en MB, de 0,05 a 1024.')
      if (action === 'outline') {
        if (!outline) throw Error('Espera a que se lea el índice actual.')
        outline.forEach((e, n) => {
          if (!e.title.trim()) throw Error('La entrada ' + (n + 1) + ' del índice no tiene título.')
          if (!Number.isInteger(+e.page) || +e.page < 1 || +e.page > pages.length)
            throw Error('La entrada ' + (n + 1) + ' debe ir a una página del 1 al ' + pages.length + '.')
        })
      }
      if (action === 'protect' && (!password || password !== repeat))
        throw Error('Introduce dos veces la misma contraseña.')
      if ((action === 'merge' || action === 'compare') && !file) throw Error('Selecciona el segundo PDF.')
      if (action === 'photos' && !photos.length) throw Error('Elige una o más fotos JPG o PNG.')
      if (action === 'photos' && photos.length > 60) throw Error('Puedes convertir hasta 60 fotos a la vez.')
      if (action === 'watermark' && !mark.trim()) throw Error('Escribe una marca de agua.')
      if (action === 'headerfooter' && !header.trim() && !footer.trim())
        throw Error('Escribe el texto del encabezado, del pie o de ambos.')
      if ((action === 'merge' || action === 'photos') && (!after.trim() || !Number.isInteger(+after) || +after < 0 || +after > pages.length))
        throw Error('Indica después de qué página insertar, del 0 al ' + pages.length + '.')
      const termList = terms
        .split('\n')
        .map((t) => t.trim())
        .filter(Boolean)
      if (action === 'highlight' && !termList.length) throw Error('Escribe el texto que quieres resaltar.')
      if (action === 'highlight')
        try {
          localStorage.setItem('pliego-autor', author.trim())
        } catch {
          // Sin almacenamiento el nombre solo vale para esta vez.
        }
      if (action === 'redact' && !termList.length && !patterns.length)
        throw Error('Escribe el texto a tachar o elige DNI o correos.')
      if (action === 'split' && splitMode === 'every' && !(Number.isInteger(+every) && +every >= 1 && +every < pages.length))
        throw Error('Indica cada cuántas páginas cortar, del 1 al ' + (pages.length - 1) + '.')
      if (action === 'split' && splitMode === 'ranges' && !parts.trim())
        throw Error('Escribe las partes separadas por punto y coma, por ejemplo 1-3; 4-6.')
      if (action === 'number' && (!start || !Number.isInteger(+start)))
        throw Error('El número de inicio debe ser entero.')
      const data = new FormData()
      data.set('key', doc.key)
      data.set('pages', new Blob([JSON.stringify(pages.map((p) => spec(p)))]))
      data.set(
        'options',
        JSON.stringify({
          range,
          degrees,
          start: +start,
          position,
          text: mark,
          opacity,
          password: action === 'protect' ? password : undefined,
          after: action === 'merge' || action === 'photos' ? +after : undefined,
          mode:
            action === 'split'
              ? splitMode
              : action === 'photos'
                ? photoMode
                : action === 'pdfa'
                  ? archiveMode
                  : undefined,
          size: action === 'photos' ? photoSize : undefined,
          target_kb: limit || undefined,
          entries:
            action === 'outline'
              ? outline?.map((e) => ({ level: e.level, title: e.title.trim(), page: +e.page }))
              : undefined,
          crop: action === 'photos' ? crop : undefined,
          header,
          footer,
          align,
          terms: action === 'redact' || action === 'highlight' ? termList : undefined,
          color: action === 'highlight' ? color : undefined,
          every: action === 'split' ? +every : undefined,
          ranges: action === 'split' ? parts : undefined,
          note: action === 'highlight' ? note : undefined,
          author: action === 'highlight' ? author.trim() : undefined,
          patterns: action === 'redact' ? patterns : undefined,
          date: new Date().toLocaleDateString('es-PE', { day: '2-digit', month: '2-digit', year: 'numeric' }),
        }),
      )
      data.set('action', action)
      data.set('current', String(current))
      if (apply && canApply) data.set('apply', '1')
      if (file) data.set('extra', file)
      if (action === 'photos') for (const photo of photos) data.append('photo', photo)
      const res = await api('tools', data)
      if (action === 'compare') {
        setDiff(await res.json())
        return
      }
      if (apply) {
        const result = await res.json()
        if (result.unchanged) {
          setDone('Ya estaba optimizado. Se conservó el documento actual.')
          return
        }
        const next = prepareDoc(result.document)
        // Si las fotos reemplazaron un PDF en blanco, se va a la primera página.
        const inserted = action === 'merge' || (action === 'photos' && next.pages.length === pages.length + photos.length)
        const position = inserted ? +after : action === 'extract' || action === 'photos' ? 0 : (result.focus ?? current)
        const status =
          action === 'compress'
            ? kb(result.previous) + ' → ' + kb(next.bytes) + (limit && next.bytes > limit * 1024 ? ' · ' + missed(limit) : '')
            : action === 'protect'
              ? 'Protección activada al exportar'
              : item[1] + ' · Cambio aplicado'
        commit(next, Math.min(next.pages.length - 1, position), status)
        return
      }
      const blob = await res.blob()
      if (action === 'split') {
        save(blob, name + '.zip')
        setDone('ZIP con las partes preparado para descargar.')
        return
      }
      save(blob, name + '.pdf')
      if (action === 'pdfa') {
        setDone('Copia PDF/A validada · ' + kb(blob.size))
        return
      }
      const previous = Number(res.headers.get('X-Original-Size'))
      setDone(
        action === 'compress'
          ? limit && blob.size > limit * 1024
            ? kb(previous) + ' → ' + kb(blob.size) + ' · ' + missed(limit)
            : blob.size >= previous
            ? 'Ya estaba optimizado. Se conservó el tamaño original.'
            : kb(previous) +
              ' → ' +
              kb(blob.size) +
              ' · ' +
              Math.round((1 - blob.size / previous) * 100) +
              ' % menos'
          : 'Copia preparada · ' + kb(blob.size),
      )
      setPassword('')
      setRepeat('')
    } catch (e) {
      setError((e as Error).message)
    } finally {
      setBusy(false)
    }
  }
  return (
    <div
      className="shade toolboxShade"
      onMouseDown={(e) => {
        if (!busy && e.target === e.currentTarget) close()
      }}
    >
      <div
        className={'toolbox ' + (!diff && action !== 'txt' ? 'toolStep' : '')}
        role="dialog"
        aria-modal="true"
        aria-label="Herramientas PDF"
      >
        <div className="dialogTitle">
          <Icon />
          {item[1]}
          <button title="Cerrar herramientas" disabled={busy} onClick={close}>
            <X />
          </button>
        </div>
        {diff ? (
          <div className="comparePane">
            <p>
              <strong>
                {diff.total} {diff.total === 1 ? 'página con cambios' : 'páginas con cambios'}
              </strong>{' '}
              · Texto y aspecto de cada página
            </p>
            <div className="legend">
              <span>− {doc.name}</span>
              <span>+ {file?.name}</span>
            </div>
            {diff.truncated && <p>El informe es parcial por la extensión de las diferencias.</p>}
            {diff.pages.map((d) => (
              <div key={d.number} className="diffBlock">
                <button
                  disabled={d.number > pages.length}
                  onClick={() => {
                    go(d.number - 1)
                    close()
                  }}
                >
                  Página {d.number}
                  <ArrowRight />
                </button>
                {d.removed.map((s, i) => (
                  <div className="removed" key={i}>
                    − {s}
                  </div>
                ))}
                {d.added.map((s, i) => (
                  <div className="added" key={i}>
                    + {s}
                  </div>
                ))}
                {d.before && d.after && (
                  <div className="compareViews">
                    <figure>
                      <img src={d.before} alt={'Página ' + d.number + ' de ' + doc.name} />
                      <figcaption>Antes</figcaption>
                    </figure>
                    <figure>
                      <img src={d.after} alt={'Página ' + d.number + ' de ' + (file?.name || 'el segundo PDF')} />
                      <figcaption>Después</figcaption>
                    </figure>
                  </div>
                )}
                {!d.added.length && !d.removed.length && (
                  <p>
                    {d.zones.length
                      ? 'El texto es el mismo, pero la página se ve distinta en lo marcado en rojo.'
                      : 'La página está presente en un solo archivo.'}
                  </p>
                )}
                {d.zones.length > 0 && !d.before && (
                  <p>La página se ve distinta. La vista previa se muestra solo en las primeras páginas con cambios.</p>
                )}
              </div>
            ))}
            <p>
              Los recuadros rojos marcan lo que se ve distinto aunque no sea texto, como una firma, un sello o una
              tabla. Se compara la misma página de cada archivo: si se añadió o quitó una hoja, las siguientes
              también salen con cambios.
            </p>
            <div className="buttons">
              <button
                className="outline"
                onClick={() => {
                  setDiff(undefined)
                  setFile(undefined)
                }}
              >
                Otra comparación
              </button>
              {!!diffText && (
                <>
                  <button className="outline" onClick={() => textFile(diffText)}>
                    Guardar TXT
                  </button>
                  <button className="primary" onClick={() => discuss(diffText)}>
                    <Sparkles />
                    Analizar con IA
                  </button>
                </>
              )}
            </div>
          </div>
        ) : (
          <div className="toolBody">
            <p>{item[2]}</p>
            <div className="docStrip">
              <FileText />
              <strong>{doc.name}</strong>
              <span>{pages.length} pág.</span>
            </div>
            {(action === 'merge' || action === 'compare' || action === 'verify') && (
              <label className="pickPdf">
                <FolderOpen />
                {file?.name || (action === 'verify' ? 'Elegir PDF firmado' : 'Elegir segundo PDF')}
                <input
                  aria-label={action === 'verify' ? 'PDF firmado' : 'Segundo PDF'}
                  type="file"
                  accept=".pdf"
                  onChange={(e) => {
                    setFile(e.target.files?.[0])
                    setChecks(undefined)
                    setNotice(undefined)
                  }}
                />
              </label>
            )}
            {action === 'verify' && checks && (
              <div className="signatureChecks">
                {notice && (
                  <div className="signatureCheck warn">
                    <strong>{notice.title}</strong>
                    {notice.details.map((line) => (
                      <span key={line}>{line}</span>
                    ))}
                  </div>
                )}
                {checks.map((s, n) => {
                  const [title, tone] = verdict(s)
                  return (
                    <div className={'signatureCheck ' + tone} key={s.field + n}>
                      <strong>
                        {checks.length > 1 ? 'Firma ' + (n + 1) + ': ' : ''}
                        {title}
                      </strong>
                      {s.signer && (
                        <span>
                          {s.signer}
                          {s.issuer && ' · emitido por ' + s.issuer}
                        </span>
                      )}
                      <span>
                        Firmado el {when(s.signed)}
                        {s.timestamp ? ' (con sello de tiempo)' : ' (fecha que declara quien firma)'}
                      </span>
                      {(s.reason || s.location) && <span>{[s.reason, s.location].filter(Boolean).join(' · ')}</span>}
                      {s.covers === 'revision' && later[s.changes] && (
                        <span>Después se añadieron {later[s.changes]}, cambios que la firma permite.</span>
                      )}
                      {pagesNote(s).map((line) => (
                        <span key={line}>{line}</span>
                      ))}
                      {s.expired && (
                        <span>
                          El certificado venció el {when(s.expires)}. Si se firmó antes, la firma sigue siendo de esa
                          fecha.
                        </span>
                      )}
                    </div>
                  )
                })}
                {checks.length > 0 && (
                  <small>
                    Pliego no consulta internet: no revisa si el certificado fue revocado. Para un trámite oficial,
                    confirma también en Adobe Acrobat Reader.
                  </small>
                )}
              </div>
            )}
            {action === 'photos' && (
              <>
                <label className="pickPdf">
                  <FolderOpen />
                  {photos.length
                    ? photos.length === 1
                      ? photos[0].name
                      : photos.length + ' fotos, en el orden elegido'
                    : 'Elegir fotos JPG o PNG'}
                  <input
                    aria-label="Fotos"
                    type="file"
                    accept=".jpg,.jpeg,.png"
                    multiple
                    onChange={(e) => setPhotos(Array.from(e.target.files ?? []))}
                  />
                </label>
                <div className="segments" role="group" aria-label="Aspecto">
                  {[
                    ['color', 'Color'],
                    ['gray', 'Grises'],
                    ['bw', 'Blanco y negro'],
                    ['original', 'Original'],
                  ].map(([id, label]) => (
                    <button key={id} aria-pressed={photoMode === id} onClick={() => setPhotoMode(id)}>
                      {label}
                    </button>
                  ))}
                </div>
                <div className="segments" role="group" aria-label="Tamaño de página">
                  {[
                    ['a4', 'A4'],
                    ['letter', 'Carta'],
                    ['fit', 'Como la foto'],
                  ].map(([id, label]) => (
                    <button key={id} aria-pressed={photoSize === id} onClick={() => setPhotoSize(id)}>
                      {label}
                    </button>
                  ))}
                </div>
                <label className="checkRow">
                  <input type="checkbox" checked={crop} onChange={(e) => setCrop(e.target.checked)} />
                  Recortar y enderezar la hoja
                </label>
                <small>
                  Si no se distingue bien la hoja, la foto se usa entera. Original deja la foto sin limpiar, útil para
                  fotos que no son documentos.
                </small>
              </>
            )}
            {(action === 'merge' || action === 'photos') && (
              <label>
                Insertar después de la página
                <input
                  className="field"
                  type="number"
                  min={0}
                  max={pages.length}
                  value={after}
                  onChange={(e) => setAfter(e.target.value)}
                />
                <small>Escribe 0 para ponerlo al principio. Con {pages.length} queda al final.</small>
              </label>
            )}
            {action === 'headerfooter' && (
              <>
                <label>
                  Encabezado
                  <input
                    className="field"
                    value={header}
                    maxLength={200}
                    placeholder="Por ejemplo, el nombre de la oficina"
                    onChange={(e) => setHeader(e.target.value)}
                  />
                </label>
                <label>
                  Pie de página
                  <input
                    className="field"
                    value={footer}
                    maxLength={200}
                    onChange={(e) => setFooter(e.target.value)}
                  />
                </label>
                <small>
                  Usa {'{pagina}'}, {'{total}'} y {'{fecha}'} para el número de página, el total y la fecha de hoy.
                </small>
                <label>
                  Alineación
                  <select className="field" value={align} onChange={(e) => setAlign(e.target.value)}>
                    <option value="left">Izquierda</option>
                    <option value="center">Centro</option>
                    <option value="right">Derecha</option>
                  </select>
                </label>
              </>
            )}
            {action === 'sign' && (
              <>
                <div className="segments" role="group" aria-label="Qué firmar">
                  <button aria-pressed={signScope === 'this'} onClick={() => setSignScope('this')}>
                    Este documento
                  </button>
                  <button aria-pressed={signScope === 'many'} onClick={() => setSignScope('many')}>
                    Varios PDF
                  </button>
                </div>
                {signScope === 'many' && (
                  <label className="pickPdf">
                    <FileText />
                    {signFiles.length
                      ? signFiles.length === 1
                        ? signFiles[0].name
                        : signFiles.length + ' PDF elegidos'
                      : 'Elegir los PDF a firmar'}
                    <input
                      aria-label="PDF a firmar"
                      type="file"
                      accept="application/pdf,.pdf"
                      multiple
                      onChange={(e) => setSignFiles([...(e.target.files || [])])}
                    />
                  </label>
                )}
                <div className="segments" role="group" aria-label="Con qué firmar">
                  <button aria-pressed={signSource === 'file'} onClick={() => chooseSource('file')}>
                    Archivo .p12 o .pfx
                  </button>
                  <button aria-pressed={signSource === 'card'} onClick={() => chooseSource('card')}>
                    DNIe o token
                  </button>
                </div>
                {signSource === 'file' && (
                  <>
                    <label className="pickPdf">
                      <KeyRound />
                      {certificate?.name || 'Elegir certificado (.p12 o .pfx)'}
                      <input
                        aria-label="Certificado digital"
                        type="file"
                        accept=".p12,.pfx"
                        onChange={(e) => setCertificate(e.target.files?.[0])}
                      />
                    </label>
                    <label>
                      Contraseña del certificado
                      <input
                        className="field"
                        type="password"
                        autoComplete="off"
                        value={certificatePassword}
                        onChange={(e) => setCertificatePassword(e.target.value)}
                        onKeyDown={(e) => {
                          if (e.key === 'Enter') run()
                        }}
                      />
                    </label>
                  </>
                )}
                {signSource === 'card' && (
                  <>
                    {!!cards?.length && (
                      <label>
                        Certificado
                        <select className="field" value={cardId} onChange={(e) => setCardId(e.target.value)}>
                          {cards.map((c) => (
                            <option key={c.id} value={c.id}>
                              {c.hidden
                                ? c.name + ' · se lee con tu PIN'
                                : c.name + (c.forDocuments ? ' · para firmar' : ' · para identificarte') +
                                  ' · vence ' + c.expires}
                            </option>
                          ))}
                        </select>
                        <small>
                          {cards.find((c) => c.id === cardId)?.hidden
                            ? 'Tu DNIe muestra sus certificados solo con el PIN. Al firmar, Pliego usa el de firma, como ReFirma.'
                            : <>
                                Emitido por {cards.find((c) => c.id === cardId)?.issuer}.{' '}
                                {cards.some((c) => c.dnie && c.forDocuments)
                                  ? 'Usa el que dice «para firmar», como en ReFirma.'
                                  : ''}
                              </>}
                        </small>
                      </label>
                    )}
                    {askPin && (
                      <label>
                        PIN de tu DNIe
                        <input
                          className="field"
                          type="password"
                          inputMode="numeric"
                          autoComplete="off"
                          value={certificatePassword}
                          onChange={(e) => setCertificatePassword(e.target.value)}
                          onKeyDown={(e) => {
                            if (e.key === 'Enter') run()
                          }}
                        />
                      </label>
                    )}
                    {cardNotice && <p className="toolNote">{cardNotice}</p>}
                    <button className="outline" disabled={searching} onClick={findCards}>
                      <KeyRound /> {searching ? 'Buscando…' : cards ? 'Buscar otra vez' : 'Buscar mi DNIe'}
                    </button>
                  </>
                )}
                <div className="row">
                  <div className="stampPick">
                    <span>Motivo de firma</span>
                    {newReason === null ? (
                      <div className="stampRow">
                        <select
                          className="field"
                          aria-label="Motivo de firma"
                          value={reasons.includes(reason) ? reason : ''}
                          onChange={(e) => {
                            if (e.target.value === '\u0000nuevo') return setNewReason('')
                            setReason(e.target.value)
                            rememberReason(localStorage, e.target.value)
                          }}
                        >
                          <option value="">Sin motivo</option>
                          {reasons.map((r) => (
                            <option key={r} value={r}>
                              {r}
                            </option>
                          ))}
                          <option value={'\u0000nuevo'}>Agregar otro motivo…</option>
                        </select>
                        {reasons.includes(reason) && (
                          <button
                            className="outline"
                            title={'Quitar «' + reason + '» de la lista'}
                            aria-label={'Quitar «' + reason + '» de la lista'}
                            onClick={() => {
                              const list = removeReason(localStorage, reason)
                              setReasons(list)
                              setReason('')
                              rememberReason(localStorage, '')
                            }}
                          >
                            <Trash2 />
                          </button>
                        )}
                      </div>
                    ) : (
                      <form
                        className="stampRow"
                        onSubmit={(e) => {
                          e.preventDefault()
                          try {
                            const list = addReason(localStorage, newReason)
                            const added = list.find((r) => r.toLowerCase() === newReason.replace(/\s+/g, ' ').trim().toLowerCase())
                            setReasons(list)
                            if (added) {
                              setReason(added)
                              rememberReason(localStorage, added)
                            }
                            setNewReason(null)
                            setError('')
                          } catch (err) {
                            setError((err as Error).message)
                          }
                        }}
                      >
                        <input
                          className="field"
                          autoFocus
                          value={newReason}
                          maxLength={120}
                          placeholder="Por ejemplo: Para su trámite"
                          aria-label="Nuevo motivo"
                          onChange={(e) => setNewReason(e.target.value)}
                        />
                        <button className="outline" type="submit">
                          <Plus /> Guardar
                        </button>
                        <button className="outline" type="button" onClick={() => setNewReason(null)}>
                          Cancelar
                        </button>
                      </form>
                    )}
                  </div>
                  <label>
                    Lugar (opcional)
                    <input
                      className="field"
                      value={place}
                      maxLength={80}
                      placeholder="Lima"
                      onChange={(e) => setPlace(e.target.value)}
                    />
                  </label>
                </div>
                <label className="checkRow">
                  <input type="checkbox" checked={visibleSign} onChange={(e) => setVisibleSign(e.target.checked)} />
                  Mostrar un recuadro con la firma
                </label>
                {visibleSign && signScope === 'many' && (
                  <div className="segments" role="group" aria-label="Página del recuadro">
                    <button aria-pressed={signWhere === 'first'} onClick={() => setSignWhere('first')}>
                      Primera página
                    </button>
                    <button aria-pressed={signWhere === 'last'} onClick={() => setSignWhere('last')}>
                      Última página
                    </button>
                  </div>
                )}
                {visibleSign && signScope === 'this' && (
                  <>
                    <label>
                      En la página
                      <input
                        className="field"
                        type="number"
                        min={1}
                        max={pages.length}
                        value={signPage}
                        onChange={(e) => setSignPage(e.target.value)}
                      />
                    </label>
                    {placePage && (
                      <>
                        <SignPlacer
                          docKey={doc.key}
                          page={placePage}
                          place={signPlace ?? cornerPlace(placePage.w, placePage.h)}
                          onPlace={setSignPlace}
                          image={stampData}
                        />
                        <small>
                          Arrastra el recuadro hasta donde quieras la firma y agrándalo desde su esquina.{' '}
                          {signPlace && (
                            <button className="linkButton" onClick={() => setSignPlace(undefined)}>
                              Volver a la esquina
                            </button>
                          )}
                        </small>
                      </>
                    )}
                  </>
                )}
                {visibleSign && (
                  <div className="stampPick">
                    <span>Imagen en el recuadro (opcional)</span>
                    <div className="stampRow">
                      <select
                        className="field"
                        aria-label="Imagen en el recuadro"
                        value={signImage}
                        onChange={(e) => setSignImage(e.target.value)}
                      >
                        <option value="">Sin imagen</option>
                        {stampImages.map((s) => (
                          <option key={s.id} value={s.id}>
                            {s.name}
                          </option>
                        ))}
                      </select>
                      <label className="stampAdd">
                        Agregar imagen…
                        <input
                          type="file"
                          accept="image/png,image/jpeg"
                          hidden
                          onChange={(e) => {
                            const f = e.target.files?.[0]
                            e.target.value = ''
                            if (f) addStampImage(f)
                          }}
                        />
                      </label>
                    </div>
                    <small>
                      Por ejemplo, el escudo de la institución o tu firma escaneada. Queda guardada solo en este
                      navegador, junto a tus firmas, para usarla otra vez.
                    </small>
                  </div>
                )}
                <small>
                  {askPin
                    ? 'Pliego pasa el PIN al DNIe solo para esta firma, no lo guarda y lo borra del formulario al firmar. La firma se hace dentro del DNIe. Revisa bien el PIN: el DNIe se bloquea tras varios intentos fallidos.'
                    : signSource === 'card'
                    ? 'Coloca tu DNIe en el lector. Al firmar, Windows te pide el PIN en su propia ventana: Pliego no lo ve ni lo guarda, y la firma se hace dentro del DNIe.'
                    : 'El certificado y su contraseña solo los usa Pliego en tu PC para esta firma. No se guardan, no se envían a internet y la contraseña se borra del formulario al firmar.'}{' '}
                  {signScope === 'many'
                    ? (askPin
                        ? 'El PIN se escribe una sola vez para todos. '
                        : signSource === 'card'
                        ? 'Windows suele pedir el PIN una sola vez para todos. '
                        : 'La contraseña se pide una sola vez para todos. ') +
                      'Los PDF firmados se guardan juntos en un ZIP y tus archivos no cambian; si alguno no se puede firmar, el ZIP explica por qué.'
                    : 'El PDF firmado se guarda aparte; el documento que editas no cambia.'}
                </small>
              </>
            )}
            {action === 'highlight' && (
              <>
                <label>
                  Texto a resaltar, uno por línea
                  <textarea
                    className="field redactTerms"
                    value={terms}
                    rows={2}
                    onChange={(e) => setTerms(e.target.value)}
                  />
                </label>
                <div className="segments colors" role="group" aria-label="Color">
                  {[
                    ['yellow', 'Amarillo'],
                    ['green', 'Verde'],
                    ['pink', 'Rosa'],
                    ['blue', 'Azul'],
                  ].map(([id, label]) => (
                    <button key={id} aria-pressed={color === id} className={'swatch ' + id} onClick={() => setColor(id)}>
                      {label}
                    </button>
                  ))}
                </div>
                <label>
                  Nota (opcional)
                  <textarea
                    className="field redactTerms"
                    value={note}
                    rows={2}
                    maxLength={500}
                    placeholder="Se ve al pasar el ratón o en el panel de comentarios"
                    onChange={(e) => setNote(e.target.value)}
                  />
                </label>
                <label>
                  Autor de la nota
                  <input
                    className="field"
                    value={author}
                    maxLength={60}
                    placeholder="Tu nombre"
                    onChange={(e) => setAuthor(e.target.value)}
                  />
                </label>
              </>
            )}
            {action === 'redact' && (
              <>
                <label>
                  Texto a tachar, uno por línea
                  <textarea
                    className="field redactTerms"
                    value={terms}
                    rows={3}
                    placeholder={'Por ejemplo, un nombre\no un número de expediente'}
                    onChange={(e) => setTerms(e.target.value)}
                  />
                </label>
                {[
                  ['dni', 'Todos los DNI (8 dígitos)'],
                  ['email', 'Todos los correos electrónicos'],
                ].map(([id, label]) => (
                  <label className="checkRow" key={id}>
                    <input
                      type="checkbox"
                      checked={patterns.includes(id)}
                      onChange={(e) =>
                        setPatterns(e.target.checked ? [...patterns, id] : patterns.filter((p) => p !== id))
                      }
                    />
                    {label}
                  </label>
                ))}
                <small>
                  Solo encuentra texto digital. En un escaneo, reconoce el texto con OCR antes de tachar. Revisa el
                  resultado antes de enviar el PDF.
                </small>
              </>
            )}
            {action && ['number', 'headerfooter', 'highlight', 'watermark', 'extract', 'rotate', 'redact'].includes(action) && (
              <label>
                Páginas
                <input
                  className="field"
                  placeholder="Todas las páginas"
                  value={range}
                  onChange={(e) => setRange(e.target.value)}
                />
                <small>Usa intervalos como 1-3, 5. Deja el campo vacío para incluir todas.</small>
              </label>
            )}
            {action === 'pdfa' && (
              <>
                <div className="segments" role="group" aria-label="Cómo guardar">
                  <button aria-pressed={archiveMode === 'text'} onClick={() => setArchiveMode('text')}>
                    Conservar el texto
                  </button>
                  <button aria-pressed={archiveMode === 'image'} onClick={() => setArchiveMode('image')}>
                    Como imagen
                  </button>
                </div>
                <small>
                  {archiveMode === 'text'
                    ? 'El texto se puede buscar y copiar. Si el documento usa fuentes que no van dentro del archivo o tiene formularios, Pliego te dirá por qué no se puede y no entregará una copia dudosa.'
                    : 'Cada página se guarda como imagen a 200 ppp. Siempre cumple PDF/A, pero el texto ya no se puede buscar ni copiar.'}
                </small>
              </>
            )}
            {action === 'split' && (
              <>
                <div className="segments" role="group" aria-label="Cómo dividir">
                  <button aria-pressed={splitMode === 'every'} onClick={() => setSplitMode('every')}>
                    Cada N páginas
                  </button>
                  <button aria-pressed={splitMode === 'ranges'} onClick={() => setSplitMode('ranges')}>
                    Por partes
                  </button>
                </div>
                {splitMode === 'every' ? (
                  <label>
                    Páginas por archivo
                    <input
                      className="field"
                      type="number"
                      min={1}
                      max={Math.max(1, pages.length - 1)}
                      value={every}
                      onChange={(e) => setEvery(e.target.value)}
                    />
                    <small>
                      Con 1 cada página sale en su propio PDF. Este documento tiene {pages.length} páginas.
                    </small>
                  </label>
                ) : (
                  <label>
                    Partes
                    <input
                      className="field"
                      value={parts}
                      placeholder="1-3; 4-6; 7-10"
                      onChange={(e) => setParts(e.target.value)}
                    />
                    <small>Separa cada archivo con punto y coma. Dentro de una parte puedes usar comas: 1-2, 5; 3-4.</small>
                  </label>
                )}
              </>
            )}
            {action === 'outline' && (
              <>
                {!outline ? (
                  <p>Leyendo el índice actual…</p>
                ) : (
                  <>
                    {!outline.length && <p>Este documento todavía no tiene índice. Añade la primera entrada.</p>}
                    <div className="outlineList">
                      {outline.map((e, i) => {
                        const change = (patch: Partial<OutlineEntry>) =>
                          setOutline(tidyOutline(outline.map((x) => (x.id === e.id ? { ...x, ...patch } : x))))
                        const swap = (to: number) => {
                          const next = [...outline]
                          ;[next[i], next[to]] = [next[to], next[i]]
                          setOutline(tidyOutline(next))
                        }
                        return (
                          <div className="outlineRow" key={e.id} style={{ paddingLeft: (e.level - 1) * 18 }}>
                            <input
                              className="field"
                              aria-label={'Título de la entrada ' + (i + 1)}
                              placeholder="Título"
                              maxLength={200}
                              value={e.title}
                              onChange={(ev) => change({ title: ev.target.value })}
                            />
                            <input
                              className="field outlinePage"
                              aria-label={'Página de la entrada ' + (i + 1)}
                              title="Página"
                              type="number"
                              min={1}
                              max={pages.length}
                              value={e.page}
                              onChange={(ev) => change({ page: ev.target.value })}
                            />
                            <button title="Subir un nivel" disabled={e.level === 1} onClick={() => change({ level: e.level - 1 })}>
                              <IndentDecrease />
                            </button>
                            <button
                              title="Bajar un nivel"
                              disabled={i === 0 || e.level > outline[i - 1].level || e.level >= 6}
                              onClick={() => change({ level: e.level + 1 })}
                            >
                              <IndentIncrease />
                            </button>
                            <button title="Mover arriba" disabled={i === 0} onClick={() => swap(i - 1)}>
                              <ArrowUp />
                            </button>
                            <button title="Mover abajo" disabled={i === outline.length - 1} onClick={() => swap(i + 1)}>
                              <ArrowDown />
                            </button>
                            <button
                              title="Quitar entrada"
                              onClick={() => setOutline(tidyOutline(outline.filter((x) => x.id !== e.id)))}
                            >
                              <Trash2 />
                            </button>
                          </div>
                        )
                      })}
                    </div>
                    <button
                      className="outline"
                      disabled={outline.length >= 500}
                      onClick={() =>
                        setOutline([
                          ...outline,
                          {
                            id: ++outlineIds,
                            level: outline.length ? outline[outline.length - 1].level : 1,
                            title: '',
                            page: String(current + 1),
                          },
                        ])
                      }
                    >
                      <Plus />
                      Añadir entrada en la página {current + 1}
                    </button>
                    <small>
                      Usa las flechas de nivel para poner secciones dentro de un capítulo. Al aplicar, el índice
                      reemplaza al anterior; si lo dejas vacío, se quitan los marcadores.
                    </small>
                  </>
                )}
              </>
            )}
            {action === 'rotate' && (
              <div className="segments">
                {[90, 180, 270].map((d) => (
                  <button key={d} aria-pressed={degrees === d} onClick={() => setDegrees(d)}>
                    {d === 270 ? '−90' : d}°
                  </button>
                ))}
              </div>
            )}
            {action === 'number' && (
              <div className="row">
                <label>
                  Comenzar en
                  <input
                    className="field"
                    type="number"
                    value={start}
                    onChange={(e) => setStart(e.target.value)}
                  />
                </label>
                <label>
                  Posición
                  <select className="field" value={position} onChange={(e) => setPosition(e.target.value)}>
                    <option value="left">Izquierda</option>
                    <option value="center">Centro</option>
                    <option value="right">Derecha</option>
                  </select>
                </label>
              </div>
            )}
            {action === 'watermark' && (
              <>
                <label>
                  Texto
                  <input
                    className="field"
                    value={mark}
                    maxLength={100}
                    onChange={(e) => setMark(e.target.value)}
                  />
                </label>
                <label>
                  Opacidad · {Math.round(100 * opacity)} %
                  <input
                    type="range"
                    value={opacity}
                    min={0.05}
                    max={0.8}
                    step={0.05}
                    onChange={(e) => setOpacity(+e.target.value)}
                  />
                </label>
              </>
            )}
            {action === 'protect' && (
              <>
                <label>
                  Contraseña de apertura
                  <input
                    className="field"
                    type="password"
                    autoComplete="new-password"
                    maxLength={40}
                    value={password}
                    onChange={(e) => setPassword(e.target.value)}
                  />
                </label>
                <label>
                  Confirmar contraseña
                  <input
                    className="field"
                    type="password"
                    autoComplete="new-password"
                    maxLength={40}
                    value={repeat}
                    onChange={(e) => setRepeat(e.target.value)}
                  />
                </label>
                <small>Guárdala en un lugar seguro. Al exportar se usará cifrado AES-256.</small>
              </>
            )}
            {action === 'compress' && (
              <>
                <p>
                  Las imágenes de alta resolución se pueden reducir a 180 ppp. Revisa las ilustraciones de
                  detalle antes de imprimir.
                </p>
                <label className="checkRow">
                  <input type="checkbox" checked={useLimit} onChange={(e) => setUseLimit(e.target.checked)} />
                  Que no pase de un tamaño
                </label>
                {useLimit && (
                  <label>
                    Tamaño máximo (MB)
                    <input
                      className="field"
                      inputMode="decimal"
                      value={limitMb}
                      onChange={(e) => setLimitMb(e.target.value)}
                    />
                    <small>
                      Útil cuando una mesa de partes o un aula virtual pide, por ejemplo, menos de 2 MB. Pliego baja la
                      resolución de las fotos y escaneos poco a poco, hasta 96 ppp, y se detiene apenas entra.
                      Este documento pesa {kb(doc.bytes)}.
                    </small>
                  </label>
                )}
              </>
            )}
            {action === 'compare' && (
              <p>
                Se comparan las líneas de texto y cómo se ve cada página, para marcar también firmas, sellos o
                imágenes que cambiaron. Para leer el texto de un escaneo, usa OCR antes de comparar.
              </p>
            )}
            {action === 'txt' && (
              <textarea className="field extractedText" aria-label="Texto extraído" readOnly value={text} />
            )}
            {canApply && (
              <p className="toolNote">
                <ShieldCheck />
                Al aplicar, los cambios se integran en este PDF. Puedes deshacer con Ctrl+Z y exportar al
                terminar.
              </p>
            )}
            {done && (
              <div className="toolSuccess">
                <Check />
                {done}
              </div>
            )}
            {error && (
              <div role="alert" className="error2">
                {error}
              </div>
            )}
            <div className="buttons">
              <button className="toolCancel" disabled={busy} onClick={close}>
                {done ? 'Listo' : 'Cancelar'}
              </button>
              {canApply && (
                <button className="outline" disabled={busy} onClick={() => run(false)}>
                  <ArrowDownToLine /> Descargar copia
                </button>
              )}
              {action === 'txt' && (
                <button className="outline" onClick={() => run(false)}>
                  Descargar TXT
                </button>
              )}
              {action === 'txt' ? (
                <button
                  className="primary"
                  onClick={async () => {
                    try {
                      await navigator.clipboard.writeText(text)
                      setError('')
                      setDone('Texto copiado.')
                    } catch {
                      setError('Selecciona el texto y usa Ctrl+C para copiarlo.')
                    }
                  }}
                >
                  <Copy />
                  Copiar texto
                </button>
              ) : (
                <button
                  className="primary"
                  disabled={busy}
                  onClick={() => run(action !== 'split' && action !== 'pdfa')}
                >
                  {busy ? <LoaderCircle className="spin" /> : <Check />}
                  {action === 'compare'
                    ? 'Comparar ahora'
                    : action === 'sign'
                      ? 'Firmar y guardar'
                      : action === 'verify'
                        ? 'Revisar firmas'
                        : action === 'split'
                          ? 'Dividir y descargar'
                          : action === 'pdfa'
                            ? 'Guardar copia PDF/A'
                            : 'Aplicar al PDF'}
                </button>
              )}
            </div>
          </div>
        )}
      </div>
    </div>
  )
}
