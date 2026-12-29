/** Paints the cat's room at art resolution (roughly 190 x 72 pixels). The stage enlarges it. */

import type { Kind } from '../../shared/protocol'
import atlas from '../assets/atlas.json'
import sheetUrl from '../assets/atlas.png'
import dayUrl from '../assets/room_day.png'
import nightUrl from '../assets/room_night.png'
import type { Clips, Thing } from './choreographer'

const APRON = 11 // height of the stage's front edge, where the status line goes
export const FEET = 14 // the cat's feet are this far above the bottom

export const clips: Clips = atlas.cat
const names: Record<string, number[]> = atlas.sprites
const frames = atlas.frames as [left: number, top: number, width: number, height: number, dx: number, dy: number][]

export interface Pictures {
  sheet: HTMLImageElement
  day: HTMLImageElement
  night: HTMLImageElement
}

export async function loadPictures(): Promise<Pictures> {
  const load = async (url: string) => {
    const image = new Image()
    image.src = url
    await image.decode()
    return image
  }
  const [sheet, day, night] = await Promise.all([load(sheetUrl), load(dayUrl), load(nightUrl)])
  return { sheet, day, night }
}

/** How to cover an area with whole, equally sized art pixels. `ratio` is screen pixels per CSS pixel. */
export function fit(width: number, height: number, ratio: number) {
  const pixel = Math.max(2, Math.floor(2 * ratio + 0.25)) // in screen pixels
  const columns = Math.ceil((width * ratio) / pixel - 0.01)
  const rows = Math.ceil((height * ratio) / pixel - 0.01)
  const unit = pixel / ratio // one art pixel in CSS pixels
  return {
    columns, rows, unit,
    left: -Math.floor((columns * pixel - width * ratio) / 2) / ratio,
    top: height - rows * unit,
    apron: APRON * unit,
  }
}

/** Paint one frame of the show. */
export function paint(
  canvas: CanvasRenderingContext2D,
  columns: number,
  rows: number,
  picture: Thing[],
  { sheet, day, night }: Pictures,
  dark: boolean,
) {
  const room = dark ? night : day
  canvas.drawImage(room, Math.floor((columns - room.width) / 2), rows - room.height)
  const middle = Math.floor(columns / 2)
  const floor = rows - FEET
  for (const [sprite, index, atX, atY] of picture) {
    const x = middle + nearest(atX)
    const y = floor + nearest(atY)
    if (sprite === 'confetti') {
      canvas.fillStyle = index as string
      canvas.fillRect(x, y, 2, 2)
      continue
    }
    const [left, top, width, height, dx, dy] = frames[frameNumber(sprite, index, dark)]!
    canvas.drawImage(sheet, left, top, width, height, x + dx, y + dy, width, height)
  }
}

function frameNumber(sprite: string, index: Thing[1], dark: boolean) {
  if (typeof index === 'object') {
    const [clip, frame, layer] = index
    return clips[clip]![frame]![layer]!
  }
  const name = sprite.endsWith('shadow') ? `${sprite}_${dark ? 'night' : 'day'}` : sprite
  return names[name]![index as number]!
}

/** The nearest whole number, and the even one if two are as near. So nothing that drifts slowly jitters. */
export function nearest(value: number) {
  const below = Math.floor(value)
  const rest = value - below
  return rest < 0.5 || (rest === 0.5 && below % 2 === 0) ? below : below + 1
}

/** Where the logo of a kind of file is on the sheet. */
export function logo(kind: Kind) {
  const [left, top, width, height] = frames[names[`file_${kind}`]![0]!]!
  return { left, top, width, height, url: sheetUrl }
}
