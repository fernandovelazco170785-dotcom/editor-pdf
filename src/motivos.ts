// Motivos de firma guardados en este navegador, como la lista de ReFirma. Nunca salen del equipo.

type Store = Pick<Storage, "getItem" | "setItem">;

export const REASONS_KEY = "pliego-motivos";
export const LAST_REASON_KEY = "pliego-motivo-elegido";
export const MAX_REASONS = 20;
export const DEFAULT_REASONS = [
  "Soy el autor del documento",
  "En señal de conformidad",
  "Doy V° B°",
  "Por encargo",
  "Doy fe",
];

const clean = (text: string) => text.replace(/\s+/g, " ").trim();

/** La lista guardada; la primera vez, la misma de ReFirma. */
export function listReasons(store: Store): string[] {
  try {
    const raw = store.getItem(REASONS_KEY);
    if (raw === null) return [...DEFAULT_REASONS];
    const list = JSON.parse(raw);
    return Array.isArray(list)
      ? list
          .filter((r) => typeof r === "string" && clean(r) && r.length <= 120)
          .map(clean)
          .slice(0, MAX_REASONS)
      : [...DEFAULT_REASONS];
  } catch {
    return [...DEFAULT_REASONS];
  }
}

function save(store: Store, list: string[]) {
  try {
    store.setItem(REASONS_KEY, JSON.stringify(list));
  } catch {
    throw Error("No hay espacio en este navegador para guardar el motivo.");
  }
  return list;
}

/** Agrega un motivo al final (si ya estaba, no lo repite). Devuelve la lista nueva. */
export function addReason(store: Store, text: string): string[] {
  const reason = clean(text);
  if (!reason) throw Error("Escribe el motivo.");
  if (reason.length > 120)
    throw Error("El motivo admite hasta 120 caracteres.");
  const list = listReasons(store);
  if (list.some((r) => r.toLowerCase() === reason.toLowerCase())) return list;
  if (list.length >= MAX_REASONS)
    throw Error(
      `Puedes guardar hasta ${MAX_REASONS} motivos. Quita alguno primero.`,
    );
  return save(store, [...list, reason]);
}

export function removeReason(store: Store, text: string): string[] {
  return save(
    store,
    listReasons(store).filter((r) => r !== text),
  );
}

/** El motivo elegido la última vez (o el primero de la lista). '' es «Sin motivo». */
export function lastReason(store: Store, list: string[]): string {
  try {
    const last = store.getItem(LAST_REASON_KEY);
    if (last === "" || (last !== null && list.includes(last))) return last;
  } catch {
    // Sin acceso al almacenamiento: se usa el primero.
  }
  return list[0] ?? "";
}

export function rememberReason(store: Store, reason: string) {
  try {
    store.setItem(LAST_REASON_KEY, reason);
  } catch {
    // No es importante si no se puede recordar.
  }
}
