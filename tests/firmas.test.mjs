// Pruebas de src/signatures.ts sin navegador: node --test tests/firmas.test.mjs
import { test } from 'node:test'
import assert from 'node:assert/strict'
import {
  addSignature,
  clearBackground,
  dataUrlBlob,
  fitSize,
  listSignatures,
  MAX_SIGNATURES,
  removeSignature,
  SIGNATURES_KEY,
} from '../src/signatures.ts'

const memory = (limit = Infinity) => {
  const data = new Map()
  return {
    getItem: (k) => (data.has(k) ? data.get(k) : null),
    setItem: (k, v) => {
      if (v.length > limit) throw new Error('QuotaExceededError')
      data.set(k, v)
    },
  }
}
const png = 'data:image/png;base64,iVBORw0KGgo='

test('guarda, ordena y borra firmas', () => {
  const store = memory()
  assert.deepEqual(listSignatures(store), [])
  addSignature(store, { id: 'a', name: 'Firma', data: png })
  const list = addSignature(store, { id: 'b', name: 'Sello', data: png })
  assert.deepEqual(
    list.map((s) => s.id),
    ['b', 'a'],
  )
  assert.deepEqual(
    removeSignature(store, 'b').map((s) => s.id),
    ['a'],
  )
})

test('limita la cantidad y rechaza lo que no es PNG', () => {
  const store = memory()
  for (let n = 0; n < MAX_SIGNATURES + 3; n++) addSignature(store, { id: String(n), name: 'F', data: png })
  assert.equal(listSignatures(store).length, MAX_SIGNATURES)
  assert.throws(() => addSignature(store, { id: 'x', name: 'F', data: 'data:text/html;base64,PGI+' }), /PNG/)
})

test('ignora datos dañados o ajenos', () => {
  const store = memory()
  store.setItem(SIGNATURES_KEY, '{roto')
  assert.deepEqual(listSignatures(store), [])
  store.setItem(SIGNATURES_KEY, JSON.stringify([{ id: 'a', name: 'F', data: 'javascript:alert(1)' }, null]))
  assert.deepEqual(listSignatures(store), [])
})

test('avisa cuando no hay espacio', () => {
  assert.throws(() => addSignature(memory(10), { id: 'a', name: 'F', data: png }), /espacio/)
})

test('vuelve transparente el fondo claro y conserva el trazo', () => {
  const px = new Uint8ClampedArray([255, 255, 255, 255, 20, 30, 120, 255, 215, 215, 215, 255])
  clearBackground(px)
  assert.equal(px[3], 0)
  assert.equal(px[7], 255)
  assert.ok(px[11] > 0 && px[11] < 255)
})

test('reduce firmas grandes sin deformarlas', () => {
  assert.deepEqual(fitSize(1800, 600), { width: 900, height: 300 })
  assert.deepEqual(fitSize(300, 100), { width: 300, height: 100 })
})

test('la imagen guardada se convierte en archivo sin fetch (la política del sitio lo bloquea)', async () => {
  const blob = dataUrlBlob('data:image/png;base64,iVBORw0KGgo=')
  assert.equal(blob.type, 'image/png')
  assert.deepEqual([...new Uint8Array(await blob.arrayBuffer())], [0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a])
  assert.throws(() => dataUrlBlob('https://otro.sitio/escudo.png'), /dañada/)
})
