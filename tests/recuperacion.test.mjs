// Pruebas de src/recovery.ts sin navegador: node --test tests/recuperacion.test.mjs
import { test } from 'node:test'
import assert from 'node:assert/strict'
import {
  createAutosaver,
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
