// Pruebas de src/motivos.ts sin navegador: node --test tests/motivos.test.mjs
import { test } from "node:test";
import assert from "node:assert/strict";
import {
  addReason,
  DEFAULT_REASONS,
  lastReason,
  listReasons,
  MAX_REASONS,
  rememberReason,
  removeReason,
} from "../src/motivos.ts";

const memory = () => {
  const data = new Map();
  return {
    getItem: (k) => (data.has(k) ? data.get(k) : null),
    setItem: (k, v) => data.set(k, String(v)),
  };
};

test("empieza con los motivos de ReFirma", () => {
  assert.deepEqual(listReasons(memory()), DEFAULT_REASONS);
  assert.equal(DEFAULT_REASONS[0], "Soy el autor del documento");
});

test("agrega, no repite y quita motivos", () => {
  const store = memory();
  let list = addReason(store, "  Para  su trámite ");
  assert.equal(list.at(-1), "Para su trámite");
  assert.equal(addReason(store, "para su TRÁMITE").length, list.length);
  list = removeReason(store, "Doy fe");
  assert.ok(!list.includes("Doy fe"));
  assert.deepEqual(listReasons(store), list);
  // Quitar todos deja la lista vacía (no vuelven los de fábrica solos).
  for (const r of list) removeReason(store, r);
  assert.deepEqual(listReasons(store), []);
  assert.throws(() => addReason(store, "   "), /Escribe el motivo/);
  assert.throws(() => addReason(store, "x".repeat(121)), /120/);
});

test("tiene un límite y recuerda el último elegido", () => {
  const store = memory();
  for (let i = listReasons(store).length; i < MAX_REASONS; i++)
    addReason(store, "Motivo " + i);
  assert.throws(() => addReason(store, "Uno más"), /Quita alguno/);
  const list = listReasons(store);
  assert.equal(lastReason(store, list), list[0]);
  rememberReason(store, "Doy fe");
  assert.equal(lastReason(store, list), "Doy fe");
  rememberReason(store, "");
  assert.equal(lastReason(store, list), "");
  rememberReason(store, "Ya no existe");
  assert.equal(lastReason(store, list), list[0]);
});
