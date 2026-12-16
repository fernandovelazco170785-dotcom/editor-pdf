// Pruebas de src/files.ts sin navegador: node --test tests/archivos.test.mjs
import { test } from 'node:test'
import assert from 'node:assert/strict'
import {
  allowWrite,
  canSaveToDisk,
  droppedHandle,
  kindFor,
  pickToOpen,
  pickToSave,
  saveTypes,
  suggestedName,
  writeFile,
} from '../src/files.ts'

const abort = () => Object.assign(new Error('cancelado'), { name: 'AbortError' })

test('reconoce si el navegador puede guardar en el disco', () => {
  assert.equal(canSaveToDisk({}), false)
  assert.equal(canSaveToDisk({ showSaveFilePicker() {} }), false)
  assert.equal(canSaveToDisk({ showSaveFilePicker() {}, showOpenFilePicker() {} }), true)
})

test('elige el tipo por la extensión', () => {
  assert.equal(kindFor('informe.pliego'), 'pliego')
  assert.equal(kindFor('Informe.PLIEGO '), 'pliego')
  assert.equal(kindFor('informe.pdf'), 'pdf')
  assert.equal(kindFor('informe'), 'pdf')
})

test('sugiere un nombre sin repetir la extensión', () => {
  assert.equal(suggestedName('demo.pdf', 'pdf'), 'demo.pdf')
  assert.equal(suggestedName('demo.pdf', 'pliego'), 'demo.pliego')
  assert.equal(suggestedName('demo.pliego', 'pdf'), 'demo.pdf')
  assert.equal(suggestedName('acta 2026', 'pdf'), 'acta 2026.pdf')
  assert.equal(suggestedName('.pdf', 'pdf'), 'documento.pdf')
})

test('pone primero el tipo preferido en el diálogo', () => {
  assert.deepEqual(saveTypes('pdf')[0].accept, { 'application/pdf': ['.pdf'] })
  assert.ok(Object.values(saveTypes('pliego')[0].accept)[0].includes('.pliego'))
})

test('Guardar como devuelve el archivo elegido y null si se cancela', async () => {
  const handle = { name: 'nuevo.pdf' }
  let options
  const scope = {
    showSaveFilePicker: async (o) => ((options = o), handle),
  }
  assert.equal(await pickToSave('demo.pdf', 'pdf', scope), handle)
  assert.equal(options.suggestedName, 'demo.pdf')
  assert.equal(options.excludeAcceptAllOption, true)
  scope.showSaveFilePicker = async () => {
    throw abort()
  }
  assert.equal(await pickToSave('demo.pdf', 'pdf', scope), null)
  scope.showSaveFilePicker = async () => {
    throw new Error('disco lleno')
  }
  await assert.rejects(pickToSave('demo.pdf', 'pdf', scope), /disco lleno/)
})

test('Abrir devuelve el archivo con su ubicación', async () => {
  const file = { name: 'a.pdf' }
  const handle = { name: 'a.pdf', getFile: async () => file }
  assert.deepEqual(await pickToOpen({ showOpenFilePicker: async () => [handle] }), { file, handle })
  assert.equal(
    await pickToOpen({
      showOpenFilePicker: async () => {
        throw abort()
      },
    }),
    null,
  )
})

test('pide permiso de escritura solo cuando falta', async () => {
  let asked = 0
  const handle = (now, answer) => ({
    queryPermission: async () => now,
    requestPermission: async () => (asked++, answer),
  })
  assert.equal(await allowWrite(handle('granted', 'denied')), true)
  assert.equal(asked, 0)
  assert.equal(await allowWrite(handle('prompt', 'granted')), true)
  assert.equal(await allowWrite(handle('prompt', 'denied')), false)
  assert.equal(asked, 2)
  assert.equal(await allowWrite({}), true)
})

test('escribe el archivo y lo cierra', async () => {
  const log = []
  const handle = {
    createWritable: async () => ({
      write: async (b) => log.push(['write', b]),
      close: async () => log.push(['close']),
      abort: async () => log.push(['abort']),
    }),
  }
  await writeFile(handle, 'datos')
  assert.deepEqual(log, [['write', 'datos'], ['close']])
})

test('si la escritura falla, descarta el cambio y no cierra', async () => {
  const log = []
  const handle = {
    createWritable: async () => ({
      write: async () => {
        throw new Error('sin espacio')
      },
      close: async () => log.push('close'),
      abort: async () => log.push('abort'),
    }),
  }
  await assert.rejects(writeFile(handle, 'datos'), /sin espacio/)
  assert.deepEqual(log, ['abort'])
})

test('toma la ubicación de un archivo soltado si existe', async () => {
  const handle = { kind: 'file', name: 'x.pdf' }
  assert.equal(await droppedHandle({ getAsFileSystemHandle: async () => handle }), handle)
  assert.equal(await droppedHandle({ getAsFileSystemHandle: async () => ({ kind: 'directory' }) }), null)
  assert.equal(await droppedHandle({}), null)
  assert.equal(await droppedHandle(undefined), null)
  assert.equal(
    await droppedHandle({
      getAsFileSystemHandle: async () => {
        throw new Error('no')
      },
    }),
    null,
  )
})
