// Autoguardado: una copia del proyecto (.pliego) en IndexedDB para recuperar el trabajo
// si el navegador o Pliego se cierran sin guardar. La copia nunca sale del equipo.

export type Recovery = { name: string; time: number; data: Blob; slot?: string }
// get, put y clear usan la copia de esta pestaña. entries y drop, si existen, ven las de todas.
export type RecoveryStore = {
  get(): Promise<unknown>
  put(value: Recovery): Promise<void>
  clear(): Promise<void>
  slot?(): Promise<string>
  entries?(): Promise<{ slot: string; value: unknown }[]>
  drop?(slot: string): Promise<void>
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

// Cada pestaña de Pliego guarda su copia en su propio espacio y lo reserva con un candado del
// navegador mientras está abierta. Al abrir, se ofrece la copia más reciente de una pestaña
// que ya no está abierta, nunca la de otra pestaña que sigue trabajando.
export const SLOT_KEY = 'pliego-pestana'
const LOCK_PREFIX = 'pliego-copia-'
export type Locks = {
  query(): Promise<{ held?: { name?: string }[] }>
  request(name: string, options: { ifAvailable: boolean }, callback: (lock: unknown) => Promise<void>): Promise<unknown>
}
type SlotStorage = Pick<Storage, 'getItem' | 'setItem'>

export async function claimSlot(
  storage: SlotStorage | undefined,
  locks: Locks | undefined,
  random: () => string = () => crypto.randomUUID(),
): Promise<{ slot: string; live: Set<string> }> {
  if (!locks) return { slot: 'actual', live: new Set() }
  const live = new Set(
    ((await locks.query()).held ?? [])
      .map((l) => l.name ?? '')
      .filter((n) => n.startsWith(LOCK_PREFIX))
      .map((n) => n.slice(LOCK_PREFIX.length)),
  )
  let slot = ''
  try {
    slot = storage?.getItem(SLOT_KEY) ?? ''
  } catch {
    // Sin almacenamiento de sesión, cada carga es una pestaña nueva.
  }
  // Una pestaña duplicada hereda el identificador: si ya está en uso, se elige otro.
  for (let attempt = 0; attempt < 5; attempt++) {
    if (!slot || live.has(slot)) slot = random()
    const held = await new Promise<boolean>((resolve) => {
      locks
        .request(LOCK_PREFIX + slot, { ifAvailable: true }, (lock) => {
          resolve(!!lock)
          // El candado se mantiene mientras la pestaña siga abierta.
          return lock ? new Promise<void>(() => {}) : Promise.resolve()
        })
        .catch(() => resolve(false))
    })
    if (held) break
    live.add(slot)
  }
  try {
    storage?.setItem(SLOT_KEY, slot)
  } catch {
    // Sin almacenamiento de sesión la copia sigue funcionando en esta carga.
  }
  return { slot, live }
}

export function pickRecovery(entries: { slot: string; value: unknown }[], live: Set<string>) {
  let best: Recovery | null = null
  for (const { slot, value } of entries) {
    const copy = live.has(slot) ? null : validRecovery(value)
    if (copy && (!best || copy.time > best.time)) best = { ...copy, slot }
  }
  return best
}

export function createAutosaver(store: RecoveryStore, live: Promise<Set<string>> = Promise.resolve(new Set())) {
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
      if (!store.entries) return validRecovery(await store.get())
      return pickRecovery(await store.entries(), await live)
    },
    // Descarta una copia recuperable, de esta pestaña o de otra que ya se cerró.
    async forget(slot?: string) {
      if (slot && store.drop && store.slot && slot !== (await store.slot())) await store.drop(slot)
      else {
        generation++
        await store.clear()
      }
    },
    // Tras recuperar la copia de otra pestaña, pasa a ser la copia de esta.
    async adopt(copy: Recovery) {
      if (!copy.slot || !store.drop || !store.slot || copy.slot === (await store.slot())) return
      await store.put({ name: copy.name, time: copy.time, data: copy.data })
      await store.drop(copy.slot)
    },
  }
}

const done = <T>(request: IDBRequest<T>) =>
  new Promise<T>((resolve, reject) => {
    request.onsuccess = () => resolve(request.result)
    request.onerror = () => reject(request.error)
  })

export function idbStore(factory: IDBFactory = indexedDB, slot: Promise<string> = Promise.resolve('actual')): RecoveryStore {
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
    get: async () => {
      const own = await slot
      return run('readonly', (s) => s.get(own))
    },
    put: async (value) => {
      const own = await slot
      await run('readwrite', (s) => s.put(value, own))
    },
    clear: async () => {
      const own = await slot
      await run('readwrite', (s) => s.delete(own))
    },
    slot: () => slot,
    entries: async () => {
      // Claves y copias en una sola lectura, para que no se mezclen con un guardado a la vez.
      const store = (await open()).transaction('recuperacion', 'readonly').objectStore('recuperacion')
      return new Promise((resolve, reject) => {
        const out: { slot: string; value: unknown }[] = []
        const request = store.openCursor()
        request.onsuccess = () => {
          const cursor = request.result
          if (!cursor) return resolve(out)
          out.push({ slot: String(cursor.key), value: cursor.value })
          cursor.continue()
        }
        request.onerror = () => reject(request.error)
      })
    },
    drop: async (other) => {
      await run('readwrite', (s) => s.delete(other))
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
