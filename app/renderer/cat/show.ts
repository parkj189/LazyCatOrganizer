import type { CatMessage } from '../../shared/protocol'
import { Choreographer } from './choreographer'
import { clips } from './sprites'

/** The show itself. It goes on for as long as the app runs; the stage only displays it. */
export const show = new Choreographer(clips)

const audience = new Set<() => void>()

/** What the Python half tells the cat */
export function direct(message: CatMessage) {
  switch (message[0]) {
    case 'scene':
      show.setScene(message[1], message[2], message[3])
      audience.forEach((changed) => changed())
      break
    case 'finish':
      show.finish(message[1], message[2])
      break
    case 'stumble':
      show.stumble()
  }
}

/** Calls `changed` whenever there's another scene. Returns how to stop that. */
export function watch(changed: () => void) {
  audience.add(changed)
  return () => void audience.delete(changed)
}
