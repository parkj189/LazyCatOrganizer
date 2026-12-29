import { useEffect, useEffectEvent, useImperativeHandle, useLayoutEffect, useRef, type Ref } from 'react'
import { useDark, useStill, useVisible } from '../hooks'
import { FPS } from './choreographer'
import { show, watch } from './show'
import { FEET, type fit, paint, type Pictures } from './sprites'

export interface StageHandle {
  /** A click at this spot. Whoever hits the cat pets it. */
  touch(x: number, y: number): void
}

/** The cat's room: one small picture, enlarged so that every art pixel covers the same whole number of screen pixels. */
export function Stage({ size, pictures, handle }: {
  size: ReturnType<typeof fit>
  pictures: Pictures
  handle: Ref<StageHandle>
}) {
  const { columns, rows, unit, left, top } = size
  const canvas = useRef<HTMLCanvasElement>(null)
  const dark = useDark()
  const still = useStill()
  const visible = useVisible()

  const draw = useEffectEvent(() => {
    const pen = canvas.current!.getContext('2d', { alpha: false })!
    paint(pen, columns, rows, show.picture(), pictures, dark)
  })

  useLayoutEffect(() => {
    show.resize(columns / 2)
    draw()
  }, [columns, rows, dark])
  useEffect(() => {
    if (still) {
      // No movement: every change jumps straight to its final picture.
      const settle = () => {
        show.settle()
        draw()
      }
      settle()
      return watch(settle)
    }
    if (!visible) return
    const timer = setInterval(() => {
      show.tick()
      draw()
    }, 1000 / FPS)
    return () => clearInterval(timer)
  }, [still, visible])

  useImperativeHandle(handle, () => ({
    touch(x, y) {
      // Standing still, the heart would stay there.
      if (!still && show.isCat((x - left) / unit - columns / 2, (y - top) / unit - (rows - FEET))) show.pet()
    },
  }))

  return (
    <canvas
      ref={canvas}
      width={columns}
      height={rows}
      style={{ position: 'absolute', left, top, width: columns * unit, height: rows * unit, imageRendering: 'pixelated' }}
    />
  )
}
