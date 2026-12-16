// Guardar en el disco con la API File System Access de Chrome y Edge.
// En navegadores sin esa API, Pliego sigue descargando el archivo.

export type SaveKind = 'pdf' | 'pliego'

type Permission = 'granted' | 'denied' | 'prompt'
export interface DiskFile {
  readonly name: string
  getFile(): Promise<File>
  createWritable(): Promise<{ write(data: Blob): Promise<void>; close(): Promise<void>; abort?(): Promise<void> }>
  queryPermission?(options: { mode: 'readwrite' }): Promise<Permission>
  requestPermission?(options: { mode: 'readwrite' }): Promise<Permission>
}
interface PickerType {
  description: string
  accept: Record<string, string[]>
}
interface Pickers {
  showOpenFilePicker?(options: { types: PickerType[]; excludeAcceptAllOption?: boolean; id?: string }): Promise<DiskFile[]>
  showSaveFilePicker?(options: {
    suggestedName: string
    types: PickerType[]
    excludeAcceptAllOption?: boolean
    id?: string
  }): Promise<DiskFile>
}

const PDF: PickerType = { description: 'Documento PDF', accept: { 'application/pdf': ['.pdf'] } }
const PROJECT: PickerType = { description: 'Proyecto de Pliego', accept: { 'application/octet-stream': ['.pliego'] } }

const pickers = (scope: unknown = globalThis) => scope as Pickers

/** Indica si el navegador deja elegir dónde guardar y escribir sobre un archivo. */
export const canSaveToDisk = (scope?: unknown) =>
  typeof pickers(scope).showSaveFilePicker === 'function' && typeof pickers(scope).showOpenFilePicker === 'function'

/** El tipo de archivo que corresponde a un nombre: un .pliego es proyecto y el resto se guarda como PDF. */
export const kindFor = (name: string): SaveKind => (/\.pliego$/i.test(name.trim()) ? 'pliego' : 'pdf')

/** Nombre sugerido para Guardar como, sin repetir la extensión. */
export function suggestedName(name: string, kind: SaveKind) {
  const base = name.trim().replace(/\.(pdf|pliego)$/i, '') || 'documento'
  return base + (kind === 'pliego' ? '.pliego' : '.pdf')
}

/** Tipos que ofrece el diálogo, con el preferido primero. */
export const saveTypes = (kind: SaveKind) => (kind === 'pliego' ? [PROJECT, PDF] : [PDF, PROJECT])

/** El usuario cerró el diálogo sin elegir: no es un error. */
export const cancelled = (e: unknown) => e instanceof Error && e.name === 'AbortError'

export async function pickToOpen(scope?: unknown): Promise<{ file: File; handle: DiskFile } | null> {
  try {
    const [handle] = await pickers(scope).showOpenFilePicker!({
      id: 'pliego',
      types: [{ description: 'PDF o proyecto de Pliego', accept: { 'application/pdf': ['.pdf', '.pliego'] } }],
    })
    return handle ? { file: await handle.getFile(), handle } : null
  } catch (e) {
    if (cancelled(e)) return null
    throw e
  }
}

export async function pickToSave(name: string, kind: SaveKind, scope?: unknown): Promise<DiskFile | null> {
  try {
    return await pickers(scope).showSaveFilePicker!({
      id: 'pliego',
      suggestedName: suggestedName(name, kind),
      types: saveTypes(kind),
      excludeAcceptAllOption: true,
    })
  } catch (e) {
    if (cancelled(e)) return null
    throw e
  }
}

/** Pide permiso de escritura si hace falta. Devuelve false si el usuario no lo concede. */
export async function allowWrite(handle: DiskFile) {
  if (!handle.queryPermission || !handle.requestPermission) return true
  if ((await handle.queryPermission({ mode: 'readwrite' })) === 'granted') return true
  return (await handle.requestPermission({ mode: 'readwrite' })) === 'granted'
}

/** Escribe el archivo completo. Si algo falla a mitad, el archivo anterior queda intacto. */
export async function writeFile(handle: DiskFile, blob: Blob) {
  const stream = await handle.createWritable()
  try {
    await stream.write(blob)
  } catch (e) {
    await stream.abort?.()
    throw e
  }
  await stream.close()
}

/** Toma el archivo soltado sobre la ventana con su ubicación, si el navegador la ofrece. */
export async function droppedHandle(item: DataTransferItem | undefined): Promise<DiskFile | null> {
  const get = (item as unknown as { getAsFileSystemHandle?: () => Promise<{ kind: string } | null> })
    ?.getAsFileSystemHandle
  if (typeof get !== 'function') return null
  try {
    const handle = await get.call(item)
    return handle && handle.kind === 'file' ? (handle as unknown as DiskFile) : null
  } catch {
    return null
  }
}
