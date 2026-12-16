// Autoguardado: una copia del proyecto (.pliego) en IndexedDB para recuperar el trabajo
// si el navegador o Pliego se cierran sin guardar. La copia nunca sale del equipo.

export type Recovery = { name: string; time: number; data: Blob }
export type RecoveryStore = {
  get(): Promise<unknown>
  put(value: Recovery): Promise<void>
  clear(): Promise<void>
}
export const AUTOSAVE_MS = 90_000
export const MAX_RECOVERY_BYTES = 150 * 1024 ** 2

type Autosavable = { protected: boolean; bytes: number; demo?: boolean }
// Los PDF protegidos no se copian porque el proyecto guarda el texto sin cifrar.
export const shouldAutosave = (doc: Autosavable | undefined) =>
  !!doc && !doc.protected && !doc.demo && doc.bytes <= MAX_RECOVERY_BYTES

export function validRecovery(value: unknown): Recovery | null {
  const v = value as Partial<Recovery> | null
  if (
    !v ||
    typeof v.name !== 'string' ||
    !v.name ||
    !Number.isFinite(v.time) ||
    !(v.data instanceof Blob) ||
    !v.data.size
  )
    return null
  return { name: v.name, time: v.time!, data: v.data }
}

export function createAutosaver(store: RecoveryStore) {
  // Cada borrado invalida las copias que aún se estaban preparando.
  let generation = 0
  return {
    async save(doc: Autosavable & { name: string }, make: () => Promise<Blob>, now = Date.now()) {
      if (!shouldAutosave(doc)) return false
      const started = generation
      const data = await make()
      if (started !== generation) return false
      await store.put({ name: doc.name, time: now, data })
      return true
    },
    async clear() {
      generation++
      await store.clear()
    },
    async read() {
      return validRecovery(await store.get())
    },
  }
}

const done = <T>(request: IDBRequest<T>) =>
  new Promise<T>((resolve, reject) => {
    request.onsuccess = () => resolve(request.result)
    request.onerror = () => reject(request.error)
  })

export function idbStore(factory: IDBFactory = indexedDB): RecoveryStore {
  let db: Promise<IDBDatabase> | undefined
  const open = () => {
    if (!db) {
      const request = factory.open('pliego', 1)
      request.onupgradeneeded = () => request.result.createObjectStore('recuperacion')
      db = done(request)
    }
    return db
  }
  const run = async <T>(mode: IDBTransactionMode, act: (s: IDBObjectStore) => IDBRequest<T>) =>
    done(act((await open()).transaction('recuperacion', mode).objectStore('recuperacion')))
  return {
    get: () => run('readonly', (s) => s.get('actual')),
    put: async (value) => {
      await run('readwrite', (s) => s.put(value, 'actual'))
    },
    clear: async () => {
      await run('readwrite', (s) => s.delete('actual'))
    },
  }
}

export function recoveryAge(time: number, now = Date.now()) {
  const minutes = Math.max(0, Math.round((now - time) / 60000))
  if (minutes < 1) return 'hace un momento'
  if (minutes < 60) return minutes === 1 ? 'hace 1 minuto' : `hace ${minutes} minutos`
  const hours = Math.round(minutes / 60)
  if (hours < 24) return hours === 1 ? 'hace 1 hora' : `hace ${hours} horas`
  const days = Math.round(hours / 24)
  return days === 1 ? 'hace 1 día' : `hace ${days} días`
}
