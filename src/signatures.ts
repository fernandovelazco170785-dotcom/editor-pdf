// Firmas y sellos guardados en este navegador. Nunca salen del equipo.

export type Signature = { id: string; name: string; data: string }
type Store = Pick<Storage, 'getItem' | 'setItem'>

export const SIGNATURES_KEY = 'pliego-firmas'
export const MAX_SIGNATURES = 8
const PNG = /^data:image\/png;base64,[A-Za-z0-9+/=]+$/

export function listSignatures(store: Store): Signature[] {
  try {
    const list = JSON.parse(store.getItem(SIGNATURES_KEY) || '[]')
    return Array.isArray(list)
      ? list.filter(
          (s) => s && typeof s.id === 'string' && typeof s.name === 'string' && PNG.test(String(s.data)),
        )
      : []
  } catch {
    return []
  }
}

/** Guarda la firma al principio de la lista. Devuelve la lista nueva o lanza un error si no cabe. */
export function addSignature(store: Store, signature: Signature): Signature[] {
  if (!PNG.test(signature.data)) throw Error('La firma debe ser una imagen PNG.')
  const list = [signature, ...listSignatures(store).filter((s) => s.id !== signature.id)].slice(0, MAX_SIGNATURES)
  try {
    store.setItem(SIGNATURES_KEY, JSON.stringify(list))
  } catch {
    throw Error('No hay espacio para guardar más firmas en este navegador. Borra alguna y prueba otra vez.')
  }
  return list
}

export function removeSignature(store: Store, id: string): Signature[] {
  const list = listSignatures(store).filter((s) => s.id !== id)
  store.setItem(SIGNATURES_KEY, JSON.stringify(list))
  return list
}

/**
 * Vuelve transparente el fondo claro de una firma escaneada (RGBA en el sitio).
 * Los píxeles más claros que `threshold` desaparecen y los intermedios se suavizan.
 */
export function clearBackground(pixels: Uint8ClampedArray, threshold = 225, soft = 25) {
  for (let i = 0; i < pixels.length; i += 4) {
    const light = 0.299 * pixels[i] + 0.587 * pixels[i + 1] + 0.114 * pixels[i + 2]
    if (light >= threshold) pixels[i + 3] = 0
    else if (light > threshold - soft) pixels[i + 3] = Math.round((pixels[i + 3] * (threshold - light)) / soft)
  }
  return pixels
}

/** Tamaño para guardar la firma sin ocupar demasiado: el lado mayor hasta `max` píxeles. */
export function fitSize(width: number, height: number, max = 900) {
  const factor = Math.min(1, max / Math.max(width, height))
  return { width: Math.max(1, Math.round(width * factor)), height: Math.max(1, Math.round(height * factor)) }
}

/** Convierte una imagen guardada (data:…;base64,…) en un archivo para enviarlo al firmar.
 *  No usa fetch(): la política de seguridad de Pliego solo deja pedir datos al propio servidor. */
export function dataUrlBlob(url: string): Blob {
  const match = /^data:([^;,]+);base64,(.*)$/s.exec(url)
  if (!match) throw Error('La imagen guardada está dañada. Vuelve a agregarla.')
  const bytes = Uint8Array.from(atob(match[2]), (c) => c.charCodeAt(0))
  return new Blob([bytes], { type: match[1] })
}
