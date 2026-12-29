import type { Kind } from '../../shared/protocol'
import { logo } from '../cat/sprites'

/** The pixel-art logo the cat plays with, which stands for a kind of file */
export function FileIcon({ kind }: { kind: Kind }) {
  const { url, left, top, width, height } = logo(kind)
  return (
    <span style={{ flex: 'none', width, height, background: `url(${url}) ${-left}px ${-top}px`, imageRendering: 'pixelated' }} />
  )
}
