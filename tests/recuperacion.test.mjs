// Pruebas de src/recovery.ts sin navegador: node --test tests/recuperacion.test.mjs
import { test } from 'node:test'
import assert from 'node:assert/strict'
import {
  claimSlot,
  createAutosaver,
  pickRecovery,
  SLOT_KEY,
  MAX_RECOVERY_BYTES,
  recoveryAge,
  shouldAutosave,
  validRecovery,
} from '../src/recovery.ts'

const memory = () => {
  let value
  return {
    get: async () => value,
    put: async (v) => {
      value = v
    },
    clear: async () => {
      value = undefined
    },
  }
}
const doc = { name: 'contrato.pdf', protected: false, bytes: 1000 }
const blob = async () => new Blob(['PLIEGO-1\n'])

test('solo copia documentos propios, sin contraseña y de tamaño razonable', () => {
  assert.equal(shouldAutosave(doc), true)
  assert.equal(shouldAutosave(undefined), false)
  assert.equal(shouldAutosave({ ...doc, protected: true }), false)
  assert.equal(shouldAutosave({ ...doc, demo: true }), false)
  assert.equal(shouldAutosave({ ...doc, bytes: MAX_RECOVERY_BYTES + 1 }), false)
})

test('guarda, lee y borra la copia', async () => {
  const saver = createAutosaver(memory())
  assert.equal(await saver.read(), null)
  assert.equal(await saver.save(doc, blob, 1234), true)
  const copy = await saver.read()
  assert.equal(copy.name, 'contrato.pdf')
  assert.equal(copy.time, 1234)
  assert.equal(await copy.data.text(), 'PLIEGO-1\n')
  await saver.clear()
  assert.equal(await saver.read(), null)
})

test('no guarda un PDF protegido', async () => {
  const store = memory()
  let made = false
  const saved = await createAutosaver(store).save({ ...doc, protected: true }, async () => {
    made = true
    return new Blob(['x'])
  })
  assert.equal(saved, false)
  assert.equal(made, false)
  assert.equal(await store.get(), undefined)
})

test('una copia en preparación no reaparece después de guardar', async () => {
  const saver = createAutosaver(memory())
  let finish
  const slow = saver.save(doc, () => new Promise((r) => (finish = r)))
  await saver.clear()
  finish(new Blob(['tarde']))
  assert.equal(await slow, false)
  assert.equal(await saver.read(), null)
})

test('descarta copias dañadas', () => {
  assert.equal(validRecovery(undefined), null)
  assert.equal(validRecovery({ name: 'a.pdf', time: 1 }), null)
  assert.equal(validRecovery({ name: '', time: 1, data: new Blob(['x']) }), null)
  assert.equal(validRecovery({ name: 'a.pdf', time: NaN, data: new Blob(['x']) }), null)
  assert.equal(validRecovery({ name: 'a.pdf', time: 1, data: new Blob([]) }), null)
  assert.ok(validRecovery({ name: 'a.pdf', time: 1, data: new Blob(['x']) }))
})

test('describe la antigüedad de la copia', () => {
  const now = 10 * 86400000
  assert.equal(recoveryAge(now - 10000, now), 'hace un momento')
  assert.equal(recoveryAge(now - 60000, now), 'hace 1 minuto')
  assert.equal(recoveryAge(now - 5 * 60000, now), 'hace 5 minutos')
  assert.equal(recoveryAge(now - 3 * 3600000, now), 'hace 3 horas')
  assert.equal(recoveryAge(now - 2 * 86400000, now), 'hace 2 días')
})

// Navegador simulado: candados compartidos entre pestañas y un almacén con varias copias.
const browserLocks = () => {
  const held = new Set()
  return {
    held,
    query: async () => ({ held: [...held].map((name) => ({ name })) }),
    request: async (name, options, callback) => {
      if (held.has(name)) return callback(null)
      held.add(name)
      return callback({ name })
    },
  }
}
const session = () => {
  const data = new Map()
  return { getItem: (k) => data.get(k) ?? null, setItem: (k, v) => data.set(k, v) }
}
const shared = () => {
  const slots = new Map()
  return (own) => ({
    get: async () => slots.get(await own),
    put: async (v) => {
      slots.set(await own, v)
    },
    clear: async () => {
      slots.delete(await own)
    },
    slot: () => own,
    entries: async () => [...slots].map(([slot, value]) => ({ slot, value })),
    drop: async (slot) => {
      slots.delete(slot)
    },
    slots,
  })
}
let n = 0
const ids = () => 'tab' + ++n

test('cada pestaña reserva su propio espacio, también una pestaña duplicada', async () => {
  const locks = browserLocks()
  const first = session()
  const a = await claimSlot(first, locks, ids)
  assert.equal(first.getItem(SLOT_KEY), a.slot)
  // Duplicar la pestaña copia su almacenamiento de sesión.
  const copy = session()
  copy.setItem(SLOT_KEY, a.slot)
  const b = await claimSlot(copy, locks, ids)
  assert.notEqual(b.slot, a.slot)
  assert.ok(b.live.has(a.slot))
  assert.equal((await claimSlot(session(), undefined)).slot, 'actual')
})

test('al abrir se ofrece la copia de una pestaña cerrada, nunca la de una abierta', async () => {
  const make = shared()
  const locks = browserLocks()
  const open = await claimSlot(session(), locks, ids)
  const working = createAutosaver(make(Promise.resolve(open.slot)))
  await working.save(doc, blob, 2000)
  // Una pestaña que se cerró sin guardar dejó su copia, sin candado.
  const closed = createAutosaver(make(Promise.resolve('cerrada')))
  await closed.save({ ...doc, name: 'acta.pdf' }, blob, 1000)
  const fresh = await claimSlot(session(), locks, ids)
  const tab = createAutosaver(make(Promise.resolve(fresh.slot)), Promise.resolve(fresh.live))
  const offered = await tab.read()
  assert.equal(offered.name, 'acta.pdf')
  assert.equal(offered.slot, 'cerrada')
  // Al recuperarla pasa a ser la copia de esta pestaña.
  const store = make(Promise.resolve(fresh.slot))
  await tab.adopt(offered)
  assert.equal(store.slots.has('cerrada'), false)
  assert.equal(store.slots.get(fresh.slot).name, 'acta.pdf')
  assert.equal(store.slots.get(open.slot).name, 'contrato.pdf')
})

test('descartar borra solo la copia ofrecida', async () => {
  const make = shared()
  await createAutosaver(make(Promise.resolve('vieja'))).save(doc, blob, 1)
  await createAutosaver(make(Promise.resolve('otra'))).save(doc, blob, 2)
  const tab = createAutosaver(make(Promise.resolve('mia')))
  const store = make(Promise.resolve('mia'))
  const offered = await tab.read()
  assert.equal(offered.slot, 'otra')
  await tab.forget(offered.slot)
  assert.deepEqual([...store.slots.keys()], ['vieja'])
})

test('pickRecovery elige la copia válida más reciente fuera de las pestañas abiertas', () => {
  const copy = (time) => ({ name: 'a.pdf', time, data: new Blob(['x']) })
  const entries = [
    { slot: 'a', value: copy(1) },
    { slot: 'b', value: copy(3) },
    { slot: 'c', value: { roto: true } },
  ]
  assert.equal(pickRecovery(entries, new Set()).slot, 'b')
  assert.equal(pickRecovery(entries, new Set(['b'])).slot, 'a')
  assert.equal(pickRecovery(entries, new Set(['a', 'b'])), null)
})
