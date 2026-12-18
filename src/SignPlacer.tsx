import { useEffect, useRef, useState } from 'react'
import { api, spec, type Sheet } from './model'

/** Lugar del recuadro de la firma en fracciones de la hoja (0 a 1, desde arriba a la izquierda). */
export type Place = { x: number; y: number; w: number; h: number }

const MIN_W = 40,
  MIN_H = 20

/** El mismo recuadro que Pliego usa por defecto: 210 × 64 puntos en la esquina inferior derecha. */
export function cornerPlace(w: number, h: number): Place {
  const bw = Math.min(210, w * 0.9),
    bh = Math.min(64, h * 0.9)
  return {
    x: Math.max(0, w - 36 - bw) / w,
    y: Math.max(0, h - 36 - bh) / h,
    w: bw / w,
    h: bh / h,
  }
}

/** Mantiene el recuadro dentro de la hoja y con un tamaño mínimo legible. */
export function clampPlace(p: Place, w: number, h: number): Place {
  const bw = Math.min(1, Math.max(MIN_W / w, p.w)),
    bh = Math.min(1, Math.max(MIN_H / h, p.h))
  return {
    w: bw,
    h: bh,
    x: Math.min(1 - bw, Math.max(0, p.x)),
    y: Math.min(1 - bh, Math.max(0, p.y)),
  }
}

type Props = {
  docKey: string
  page: Sheet
  place: Place
  onPlace: (p: Place) => void
  image?: string
}

/** Vista de la hoja con el recuadro de la firma, que se arrastra y se agranda desde su esquina. */
export function SignPlacer({ docKey, page, place, onPlace, image }: Props) {
  const [url, setUrl] = useState(''),
    [error, setError] = useState('')
  const sheet = useRef<HTMLDivElement>(null)
  const drag = useRef<{ mode: 'move' | 'size'; x: number; y: number; start: Place } | null>(null)
  const payload = JSON.stringify(spec(page))

  useEffect(() => {
    const controller = new AbortController()
    let made = ''
    api('render', { key: docKey, page: JSON.parse(payload), preview: true, scale: 0.7 }, controller.signal)
      .then((r) => r.blob())
      .then((b) => {
        if (controller.signal.aborted) return
        made = URL.createObjectURL(b)
        setUrl(made)
        setError('')
      })
      .catch((e) => !controller.signal.aborted && setError((e as Error).message))
    return () => {
      controller.abort()
      if (made) URL.revokeObjectURL(made)
    }
  }, [docKey, payload])

  function start(mode: 'move' | 'size', e: React.PointerEvent) {
    e.preventDefault()
    e.stopPropagation()
    ;(e.target as Element).setPointerCapture(e.pointerId)
    drag.current = { mode, x: e.clientX, y: e.clientY, start: place }
  }
  function move(e: React.PointerEvent) {
    const d = drag.current,
      box = sheet.current?.getBoundingClientRect()
    if (!d || !box) return
    const dx = (e.clientX - d.x) / box.width,
      dy = (e.clientY - d.y) / box.height
    const next =
      d.mode === 'move'
        ? { ...d.start, x: d.start.x + dx, y: d.start.y + dy }
        : { ...d.start, w: Math.min(d.start.w + dx, 1 - d.start.x), h: Math.min(d.start.h + dy, 1 - d.start.y) }
    onPlace(clampPlace(next, page.w, page.h))
  }
  function stop() {
    drag.current = null
  }
  // Con el teclado: flechas mueven, Mayús + flechas cambian el tamaño.
  function key(e: React.KeyboardEvent) {
    const step = e.altKey ? 0.002 : 0.01
    const delta = { ArrowLeft: [-step, 0], ArrowRight: [step, 0], ArrowUp: [0, -step], ArrowDown: [0, step] }[
      e.key
    ]
    if (!delta) return
    e.preventDefault()
    const [dx, dy] = delta
    onPlace(
      clampPlace(
        e.shiftKey ? { ...place, w: place.w + dx, h: place.h + dy } : { ...place, x: place.x + dx, y: place.y + dy },
        page.w,
        page.h,
      ),
    )
  }

  const shown = sheet.current?.getBoundingClientRect()
  const pxHeight = (shown?.height || 400) * place.h,
    pxWidth = (shown?.width || 300) * place.w
  // Igual que en el PDF: si el recuadro es angosto, la imagen va arriba y el texto abajo.
  const tall = !!image && place.w * page.w < 1.3 * place.h * page.h
  // El texto se achica para caber, como en el PDF (unos 26 caracteres por línea).
  const textWidth = image && !tall ? pxWidth * 0.55 : pxWidth - 8
  const fontSize = Math.max(4, Math.min(11, (tall ? pxHeight * 0.45 : pxHeight) / 5.5, textWidth / 16))
  return (
    <div className="signPlacer">
      {error && <small className="error">{error}</small>}
      <div className="signSheet" ref={sheet} onPointerMove={move} onPointerUp={stop} onPointerCancel={stop}>
        {url ? <img src={url} alt="Hoja donde va la firma" draggable={false} /> : <div className="signLoading" />}
        <div
          className={'signBox' + (tall ? ' tall' : '')}
          role="slider"
          tabIndex={0}
          aria-label="Recuadro de la firma: arrástralo; con el teclado, flechas para mover y Mayús + flechas para el tamaño"
          aria-valuetext={`A ${Math.round(place.x * 100)}% del borde izquierdo y ${Math.round(place.y * 100)}% del borde superior`}
          style={{
            left: place.x * 100 + '%',
            top: place.y * 100 + '%',
            width: place.w * 100 + '%',
            height: place.h * 100 + '%',
            fontSize: fontSize + 'px',
          }}
          onPointerDown={(e) => start('move', e)}
          onKeyDown={key}
        >
          {image && <img src={image} alt="" draggable={false} />}
          <span>
            Firmado digitalmente por:
            <br />
            tu nombre
            <br />
            Fecha y hora
          </span>
          <i className="signHandle" onPointerDown={(e) => start('size', e)} aria-hidden="true" />
        </div>
      </div>
    </div>
  )
}
