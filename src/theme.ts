// Tema claro u oscuro de la interfaz. El PDF siempre se ve como se imprime.
export type Theme = 'light' | 'dark'
export const THEME_KEY = 'pliego-tema'

type Store = Pick<Storage, 'getItem' | 'setItem'>

export function savedTheme(store: Store | undefined, prefersDark: boolean): Theme {
  try {
    const saved = store?.getItem(THEME_KEY)
    if (saved === 'light' || saved === 'dark') return saved
  } catch {
    // Almacenamiento bloqueado: se usa la preferencia del sistema.
  }
  return prefersDark ? 'dark' : 'light'
}

export function saveTheme(store: Store | undefined, theme: Theme) {
  try {
    store?.setItem(THEME_KEY, theme)
  } catch {
    // Sin almacenamiento el tema dura solo esta sesión.
  }
}

export function applyTheme(root: { classList: DOMTokenList }, theme: Theme) {
  root.classList.toggle('dark', theme === 'dark')
}

export function systemPrefersDark() {
  return typeof matchMedia === 'function' && matchMedia('(prefers-color-scheme: dark)').matches
}
