/**
 * Decides what the cat does, one frame at a time.
 *
 *     nothing to do      it sits or lies there while file logos fly around overhead,
 *                        and once in a while it swings a paw at one and misses
 *     a file arrives     it hooks that file's logo out of the air with a paw
 *     being looked at    it rolls the file, now a ball, back and forth between both paws
 *     suggestion ready   it stops the ball in the middle with a front paw
 *     filed              it kicks the ball into the goal
 *
 * There is no drawing in here. The stage tells the choreographer how things stand
 * (`setScene`, `finish`, `stumble`), calls `tick()` for every frame, and draws the list
 * that `picture()` returns. The cat follows events at its own pace: if the user is
 * quicker, the show speeds up instead of skipping parts.
 *
 * Positions are in art pixels, measured from between the cat's feet; up is negative.
 * `clips` is the "cat" part of atlas.json, made by tools/make_sprites.py.
 */

import type { Ending, Kind, Star, Waiting } from '../../shared/protocol'

export const FPS = 12
export const SKY = -46 // height at which logos fly
const CATCH_AT: Spot = [19, -49]
const BALL_AT: Spot = [0, -7]
const FLYING_SPEED = 6
const SHOWN = 4 // waiting files on stage at once; more would only be a crowd
export const KINDS: Kind[] = [
  'pdf', 'doc', 'sheet', 'slides', 'image', 'archive', 'text', 'code', 'audio', 'video', 'app',
]
const CONFETTI = ['#fda738', '#4f9d96', '#dc4438', '#fff1b8', '#8a56c9', '#2f6fd0']

const SIT_FOR = 25 * FPS
const LIE_FOR = 90 * FPS
const SWINGS = [3, 9] // the frames of a swipe right before the paw goes up
const FRIGHT = 10 // frames that a logo takes to get out of the way

type Spot = readonly [x: number, y: number]
type Layer = 'back' | 'front'

export interface Frame {
  back: number
  front?: number
  /** Where the ball is, and how far it has turned */
  ball?: number[]
  spin?: number
  /** Where the logo is that hangs from the paw */
  item?: number[]
}
export type Clips = Record<string, Frame[]>

/** One thing to draw. The sprite "cat" has a [clip, frame, layer] as index and "confetti" a colour. */
export type Thing = readonly [sprite: string, index: number | string | readonly [string, number, Layer], x: number, y: number]

/** A file logo with wings. Without an id it's only there for decoration. */
interface Flyer {
  kind: Kind
  x: number
  y: number
  id: number | null
  speed: number
  home: number
  plan: 'drift' | 'hover' | 'summoned' | 'leave' | 'queue' | 'goal'
  age: number
  start: Spot
  /** Frames left of getting out of the way of a paw */
  fright: number
}

interface Effect {
  sprite: string
  frames: number[]
  x: number
  y: number
  dx: number
  dy: number
  age: number
}

interface Confetto {
  x: number
  y: number
  dx: number
  dy: number
  colour: string
  age: number
}

/** A ball on its way to the net, or lying in it. */
interface Ball {
  kind: Kind
  start: Spot
  age: number
  landed: boolean
}

/** How the file the cat holds is doing by now */
type Standing = 'reading' | 'ready' | Ending | 'dropped'
type Script = Generator<void, void, void>

export class Choreographer {
  star: Star | null = null
  asleep = false
  goal = { x: 0, wanted: false, bulge: 0, balls: [] as Ball[] } // `bulge` is an index into the sprites, 0 = at rest

  private endings = new Map<number, Ending>() // file id -> how it left, until the cat has shown it
  private held: number | null = null // the file the cat is dealing with, which may be behind the star
  private stumbled = false
  private lying = false
  private pose: readonly [clip: string, frame: number] = ['sit', 0]
  private prop: Thing | null = null // between the cat and its front paws
  private flyers: Flyer[] = []
  private effects: Effect[] = []
  private confetti: Confetto[] = []
  private toGoal: Flyer[] = []
  private launchPause = 0
  private half = 0
  private goalIn = 0
  private goalOut = 0
  private script: Script

  constructor(
    private readonly clips: Clips,
    halfWidth = 90,
    private readonly random: () => number = Math.random,
  ) {
    this.resize(halfWidth)
    this.goal.x = this.goalOut
    this.decorate()
    this.script = this.live()
  }

  resize(halfWidth: number) {
    this.half = halfWidth
    this.goalIn = halfWidth - 46
    this.goalOut = halfWidth + 6
  }

  // -- what's going on ----------------------------------------------------

  /** `waiting` holds the other files still in line. */
  setScene(star: Star | null, waiting: Waiting[] = [], asleep = false) {
    this.star = star
    this.asleep = asleep
    const busy = [this.held, star?.id ?? null]
    const shown = waiting.filter(({ id }) => !busy.includes(id)).slice(0, SHOWN)
    const wanted = [...shown.map(({ id }) => id), ...busy]
    for (const flyer of this.flyers) if (flyer.plan === 'hover' && !wanted.includes(flyer.id)) flyer.plan = 'leave'
    const present = this.flyers.map(({ id }) => id)
    for (const { id, kind } of shown) if (!present.includes(id)) this.flyers.push(this.newcomer(id, kind))
    if (star || shown.length) for (const flyer of this.flyers) if (flyer.id === null) flyer.plan = 'leave'
  }

  /** A file is done with. Files the cat hasn't got round to leave without its help. */
  finish(id: number, how: Ending) {
    if (id === this.held) {
      this.endings.set(id, how)
      return
    }
    let flyer = this.find(id)
    if (!flyer) {
      if (this.star?.id !== id) return // it was one too many to be on stage
      flyer = this.newcomer(id, this.star.kind)
      this.flyers.push(flyer)
    }
    if (how === 'goal' && this.toGoal.length < SHOWN) {
      flyer.plan = 'queue'
      this.toGoal.push(flyer)
    } else if (how === 'away') {
      flyer.plan = 'leave'
    } else {
      // gone, or one too many to wait for the goal
      remove(this.flyers, flyer)
      this.puff(flyer.x, flyer.y)
    }
  }

  /** Filing went wrong; the file is still waiting for an answer. */
  stumble() {
    this.stumbled = true
  }

  pet() {
    const [x, y] = this.lying ? [32, -28] : [18, -40]
    this.effect('heart', still(14), x, y, 0.3, -0.8)
  }

  isCat(x: number, y: number) {
    return Math.abs(x) < (this.lying ? 32 : 20) && y > (this.lying ? -34 : -46) && y < 0
  }

  // -- one frame ----------------------------------------------------------

  tick() {
    // The user has already answered but the cat isn't that far yet: catch up.
    const behind =
      this.held !== null && this.endings.has(this.held) && ['sit', 'catch', 'crumple', 'roll'].includes(this.pose[0])
    for (let i = 0; i < (behind ? 2 : 1); i++) {
      this.script.next()
      this.moveFlyers()
      this.moveGoal()
      this.moveEffects()
    }
  }

  /** Jump to where the current scene ends up, for people who have animations switched off. */
  settle(limit = 400) {
    for (let i = 0; i < limit; i++) {
      this.tick()
      if (this.atRest()) break
    }
    this.effects = []
    this.confetti = []
  }

  private atRest() {
    if (this.endings.size || this.toGoal.length || this.goal.balls.length || this.stumbled) return false
    if (!this.star) return this.held === null && ['sit', 'lie'].includes(this.pose[0])
    if (this.held !== this.star.id) return false
    return (
      this.pose[0] === (this.star.ready ? 'hold' : 'roll') && [this.goalIn, this.goalOut].includes(this.goal.x)
    )
  }

  /** Everything to draw, back to front. */
  picture(): Thing[] {
    const things: Thing[] = [['shadow', 0, 0, 0]]
    this.drawFlyers(things, this.flyers.filter(({ plan }) => plan !== 'goal'))
    const inNet = this.flyers.filter(({ plan }) => plan === 'goal')
    if (this.goal.x < this.goalOut) {
      things.push(['goal_back', this.goal.bulge, this.goal.x, 2])
      this.drawFlyers(things, inNet)
      for (const ball of this.goal.balls) {
        if (ball.landed || this.ballPosition(ball)[0] > this.goal.x + 8) this.drawBall(things, ball)
      }
      things.push(['goal_front', this.goal.bulge, this.goal.x, 2])
    }
    const [clip, frame] = this.pose
    things.push(['cat', [clip, frame, 'back'], 0, 0])
    if (this.prop) {
      if (this.prop[0].startsWith('ball_')) things.push(['ball_shadow', 0, this.prop[2], 0])
      things.push(this.prop)
    }
    if (this.frame(clip, frame).front !== undefined) things.push(['cat', [clip, frame, 'front'], 0, 0])
    for (const ball of this.goal.balls) {
      if (!ball.landed && this.ballPosition(ball)[0] <= this.goal.x + 8) this.drawBall(things, ball)
    }
    for (const { colour, x, y } of this.confetti) things.push(['confetti', colour, x, y])
    for (const { sprite, frames, age, x, y } of this.effects) things.push([sprite, frames[age]!, x, y])
    return things
  }

  // -- the cat ------------------------------------------------------------

  private *live(): Script {
    while (true) {
      if (this.star) yield* this.dealWith(this.star)
      else if (this.asleep) yield* this.nap()
      else yield* this.rest()
    }
  }

  private show(clip: string, frame: number, prop: Thing | null = null) {
    this.pose = [clip, frame]
    this.prop = prop
  }

  private length(clip: string) {
    return this.clips[clip]!.length
  }

  private frame(clip: string, number: number) {
    return this.clips[clip]![number]!
  }

  /** Sit for a bit, lie down for longer, and so on. */
  private *rest(): Script {
    const [clip, patience] = this.lying ? ['lie', LIE_FOR] as const : ['sit', SIT_FOR] as const
    let bored = this.between(4, 10) * FPS
    for (let i = 0; i < patience; i++) {
      this.show(clip, i % this.length(clip))
      yield
      if (this.star || this.asleep) return
      if (this.lying || i < bored) continue
      const flyer = this.flyers.find(({ plan, x }) => plan === 'drift' && ((x > 17 && x < 23) || (x > -30 && x < -24)))
      if (!flyer) continue
      yield* this.swipe(flyer)
      if (this.star || this.asleep) return
      bored = i + this.between(9, 16) * FPS
    }
    yield* this.lying ? this.getUp() : this.lieDown()
  }

  /** It never gets one. Something real to do comes first, though. */
  private *swipe(flyer: Flyer): Script {
    const clip = flyer.x < 0 ? 'swipe_left' : 'swipe_right'
    for (let i = 0; i < this.length(clip) && !this.star && !this.asleep; i++) {
      if (SWINGS.includes(i)) flyer.fright = FRIGHT
      this.show(clip, i)
      yield
    }
  }

  private *nap(): Script {
    if (!this.lying) yield* this.lieDown()
    for (let i = 0; !this.star && this.asleep; i++) {
      if (i % 15 === 0) {
        this.effect('snooze', [...still(6), ...still(8, 1), ...still(10, 2)], 24, -36, 0.5, -0.8)
      }
      this.show('lie', i % this.length('lie'))
      yield
    }
  }

  private *getUp(): Script {
    this.lying = false
    yield* this.play('sit_up')
  }

  private *lieDown(): Script {
    yield* this.play('sit_up', true)
    this.lying = true
  }

  private *play(clip: string, backwards = false): Script {
    const length = this.length(clip)
    for (let i = 0; i < length; i++) {
      this.show(clip, backwards ? length - 1 - i : i)
      yield
    }
  }

  private standing(id: number): Standing {
    const ending = this.endings.get(id)
    if (ending) return ending
    if (this.star?.id !== id) return 'dropped' // another file has become more important
    return this.star.ready ? 'ready' : 'reading'
  }

  private *dealWith(star: Star): Script {
    this.held = star.id
    this.stumbled = false
    if (this.lying) yield* this.getUp()
    yield* this.catch(star)
    yield* this.crumple(star)
    yield* this.roll(star)
    while (this.standing(star.id) === 'ready') {
      yield* this.hold(star)
      if (this.standing(star.id) === 'reading') {
        // it's being looked at once more
        this.goal.wanted = false
        yield* this.roll(star)
      }
    }
    const how = this.standing(star.id)
    if (how === 'goal') yield* this.kick(star)
    else yield* this.letGo(star, how)
    this.endings.delete(star.id)
    this.held = null
  }

  private *catch(star: Star): Script {
    const flyer = this.find(star.id) ?? this.adopt(star) ?? this.newcomer(star.id, star.kind, true)
    if (!this.flyers.includes(flyer)) this.flyers.push(flyer)
    flyer.plan = 'summoned'
    while (distance([flyer.x, flyer.y], CATCH_AT) > 3 * FLYING_SPEED) {
      this.show('sit', 24) // following it with its eyes
      yield
    }
    for (let i = 0; i < this.length('catch'); i++) {
      const { item } = this.frame('catch', i)
      if (item) remove(this.flyers, flyer)
      this.show('catch', i, item ? [`file_${star.kind}`, 0, item[0]!, item[1]!] : null)
      yield
    }
  }

  private *crumple(star: Star): Script {
    for (let i = 0; i < this.length('crumple'); i++) {
      if (i === 3) this.puff(...BALL_AT)
      const sprite = i < 3 ? `file_${star.kind}` : `ball_${star.kind}`
      this.show('crumple', i, [sprite, 0, BALL_AT[0] + (i % 2 ? -1 : 1), BALL_AT[1]])
      yield
    }
  }

  /** Over to one paw, back, over to the other. Only stops in the middle. */
  private *roll(star: Star): Script {
    const length = this.length('roll')
    for (let i = 0; ; i++) {
      if (i && i % (length / 2) === 0 && this.standing(star.id) !== 'reading') return
      this.showBall('roll', i % length, star.kind)
      yield
    }
  }

  private *hold(star: Star): Script {
    this.goal.wanted = true
    this.effect('alert', still(14), 25, -43)
    for (let i = 0; this.standing(star.id) === 'ready'; i++) {
      if (this.stumbled) {
        this.stumbled = false
        yield* this.worry(star)
      }
      this.showBall('hold', i % this.length('hold'), star.kind)
      yield
    }
  }

  private *worry(star: Star): Script {
    this.effect('sweat', still(20), 20, -40, 0, 0.3)
    for (let i = 0; i < this.length('worry'); i++) {
      this.show('worry', i, [`ball_${star.kind}`, 0, 22, -7])
      yield
    }
  }

  private *kick(star: Star): Script {
    this.goal.wanted = true
    for (let i = 0; this.goal.x !== this.goalIn; i++) {
      this.showBall('hold', i % 6, star.kind)
      yield
    }
    for (let i = 0; i < this.length('kick'); i++) {
      if (this.frame('kick', i).ball) {
        this.showBall('kick', i, star.kind)
      } else {
        if (this.frame('kick', i - 1).ball) {
          this.goal.balls.push({ kind: star.kind, start: [24, -10], age: 0, landed: false })
        }
        this.show('kick', i)
      }
      yield
    }
    const next = this.star?.ready && this.star.id !== star.id
    for (let i = 0; i < (next ? 1 : 2); i++) yield* this.play('cheer')
    this.leaveGoal()
  }

  /** The file wasn't filed: it turns back into a logo and flies off, or simply isn't there any more. */
  private *letGo(star: Star, how: Standing): Script {
    this.puff(...BALL_AT)
    if (how !== 'gone') {
      const [x, y] = BALL_AT
      const plan = how === 'dropped' ? 'hover' : 'leave'
      this.flyers.push(makeFlyer({ kind: star.kind, x, y, id: star.id, home: this.freeSpot(), plan }))
    }
    this.leaveGoal()
    const patience = this.star ? 4 : 12
    for (let i = 0; i < patience; i++) {
      this.show('sit', 16) // looking up after it
      yield
    }
  }

  private leaveGoal() {
    this.goal.wanted = this.star !== null && this.star.ready && this.star.id !== this.held
  }

  private showBall(clip: string, number: number, kind: Kind) {
    const { ball, spin = 0 } = this.frame(clip, number)
    this.show(clip, number, [`ball_${kind}`, turn(spin), ball![0]!, ball![1]!])
  }

  // -- logos in the air ---------------------------------------------------

  /** Logos that only float by, going round and round. */
  private decorate() {
    for (const [x, height] of [[-70, 0], [-8, -1], [52, 2]] as const) {
      const [y, home] = [SKY + height, SKY + height]
      const kind = this.choose(KINDS)
      const age = Math.floor(this.random() * 40)
      this.flyers.push(makeFlyer({ kind, x, y, home, speed: 0.6, plan: 'drift', age }))
    }
  }

  private find(id: number) {
    return this.flyers.find((flyer) => flyer.id === id && flyer.plan !== 'leave')
  }

  /** If a logo of the right kind happens to be up there, that's the one. */
  private adopt(star: Star) {
    const flyer = this.flyers.find(({ id, kind, x }) => id === null && kind === star.kind && Math.abs(x) < this.half - 6)
    if (flyer) flyer.id = star.id
    return flyer
  }

  private newcomer(id: number, kind: Kind, close = false) {
    const side = close ? 1 : this.choose([-1, 1])
    return makeFlyer({ kind, x: side * (this.half + 12), y: SKY, id, home: this.freeSpot() })
  }

  private freeSpot() {
    const taken = this.flyers.filter(({ plan }) => plan === 'hover').map(({ home }) => home)
    const spots = [-0.72, 0.5, -0.42, 0.78].map((share) => share * this.half)
    return spots.find((spot) => taken.every((home) => Math.abs(spot - home) > 8)) ?? this.between(-0.8, 0.8) * this.half
  }

  private moveFlyers() {
    const idle = !this.star && this.held === null && !this.asleep
    if (idle && !this.flyers.length) {
      this.decorate()
      for (const flyer of this.flyers) flyer.x -= 2 * this.half // come in from the left, one after the other
    }
    if (this.asleep && !this.star) for (const flyer of this.flyers) if (flyer.id === null) flyer.plan = 'leave'
    this.launchPause = Math.max(0, this.launchPause - 1)
    if (this.toGoal.length && this.goal.x === this.goalIn && !this.launchPause) {
      const flyer = this.toGoal.shift()!
      Object.assign(flyer, { plan: 'goal', age: 0, start: [flyer.x, flyer.y] })
      this.launchPause = 4
    }
    for (const flyer of [...this.flyers]) {
      flyer.age += 1
      switch (flyer.plan) {
        case 'drift':
          flyer.x += flyer.speed * (!flyer.fright ? 1 : flyer.x < 0 ? -1 : 2) // away from the cat
          flyer.y = flyer.home + 2 * Math.sin(flyer.age / 7) - 6 * Math.sin((Math.PI * flyer.fright) / FRIGHT)
          flyer.fright = Math.max(0, flyer.fright - 1)
          // Not right behind another one, if that was held up on its way.
          if (flyer.x > this.half + 14 && !this.flyers.some(({ x }) => x < 46 - this.half)) {
            flyer.x = -this.half - 14
            flyer.kind = this.choose(KINDS)
          }
          break
        case 'hover':
        case 'queue':
          approach(flyer, [flyer.home + 4 * Math.sin(flyer.age / 17), SKY + 2 * Math.sin(flyer.age / 8)], 3)
          break
        case 'summoned':
          approach(flyer, CATCH_AT, FLYING_SPEED)
          break
        case 'leave':
          flyer.x += flyer.x >= 0 ? 2.5 : -2.5
          flyer.y -= 3
          if (flyer.y < -90 || Math.abs(flyer.x) > this.half + 20) remove(this.flyers, flyer)
          break
        case 'goal': {
          const t = Math.min(1, flyer.age / 7)
          const [x, y] = this.net()
          flyer.x = flyer.start[0] + (x - flyer.start[0]) * t
          flyer.y = flyer.start[1] + (y - flyer.start[1]) * t * t
          if (t === 1) {
            remove(this.flyers, flyer)
            this.goal.balls.push({ kind: flyer.kind, start: [x, y], age: 0, landed: true })
            this.score(false)
          }
        }
      }
    }
  }

  private drawFlyers(things: Thing[], flyers: Flyer[]) {
    for (const { kind, plan, age, x, y, fright } of flyers) {
      const quick = fright > 0 || (plan !== 'drift' && plan !== 'hover')
      const flap = [0, 1, 2, 1][Math.floor(age / (quick ? 1 : 2)) % 4]!
      things.push(['wing_left', flap, x - 6, y], ['wing_right', flap, x + 7, y], [`file_${kind}`, 0, x, y])
    }
  }

  // -- the goal -----------------------------------------------------------

  private net(): Spot {
    return [this.goal.x + 24, -18]
  }

  private moveGoal() {
    const { goal } = this
    const wanted =
      goal.wanted ||
      this.toGoal.length > 0 ||
      this.flyers.some(({ plan }) => plan === 'goal') ||
      goal.balls.some(({ age }) => age < 24)
    const target = wanted ? this.goalIn : this.goalOut
    const step = target < goal.x ? 9 : 6
    goal.x += Math.max(-step, Math.min(step, target - goal.x))
    if (goal.bulge) goal.bulge = (goal.bulge + 1) % 5
    for (const ball of [...goal.balls]) {
      ball.age += 1
      if (!ball.landed && ball.age >= 6) {
        ball.landed = true
        ball.age = 0
        this.score(true)
      }
    }
    if (goal.x === this.goalOut) goal.balls = []
  }

  private ballPosition({ start, age, landed }: Ball): Spot {
    const [x, y] = this.net()
    if (!landed) {
      const t = age / 6
      return [start[0] + (x - start[0]) * t, start[1] + (y - start[1]) * t - 26 * t * (1 - t)]
    }
    // Down the net, then two little hops on the floor.
    const drop = [0, 4, 9, 11, 8, 7, 9, 11, 10, 11]
    return [x - Math.min(age, 9) * 0.4, y + drop[Math.min(age, 9)]!]
  }

  private drawBall(things: Thing[], ball: Ball) {
    const spin = ball.landed ? Math.min(ball.age, 9) * -0.15 : ball.age * 0.8
    things.push([`ball_${ball.kind}`, turn(spin), ...this.ballPosition(ball)])
  }

  private score(big: boolean) {
    this.goal.bulge = 1
    const [x, y] = this.net()
    for (const [dx, dy] of [[-14, -14], [12, -16], [-4, -24]] as const) this.effect('sparkle', [0, 1, 2], x + dx, y + dy)
    if (!big) return
    this.effect('goal_banner', still(16), this.goal.x + 18, -46, 0, -0.15)
    for (let i = 0; i < 26; i++) {
      this.confetti.push({
        x: this.between(-0.8, 1) * this.half,
        y: this.between(-75, -55),
        dx: this.between(-0.5, 0.5),
        dy: this.between(1.2, 2.6),
        colour: this.choose(CONFETTI),
        age: 0,
      })
    }
  }

  // -- effects ------------------------------------------------------------

  private effect(sprite: string, frames: number[], x: number, y: number, dx = 0, dy = 0) {
    this.effects.push({ sprite, frames, x, y, dx, dy, age: 0 })
  }

  private puff(x: number, y: number) {
    this.effect('poof', [0, 1, 2, 3], x, y)
  }

  private moveEffects() {
    for (const effect of this.effects) {
      effect.age += 1
      effect.x += effect.dx
      effect.y += effect.dy
    }
    this.effects = this.effects.filter(({ age, frames }) => age < frames.length)
    for (const piece of this.confetti) {
      piece.age += 1
      piece.x += piece.dx + 0.6 * Math.sin(piece.age / 3)
      piece.y += piece.dy
    }
    this.confetti = this.confetti.filter(({ y }) => y <= 0)
  }

  // -- chance -------------------------------------------------------------

  private choose<T>(options: readonly T[]) {
    return options[Math.floor(this.random() * options.length)]!
  }

  private between(low: number, high: number) {
    return low + (high - low) * this.random()
  }
}

/** Which of the six ball sprites shows this angle. The ball has five-fold symmetry, so they cover a fifth of a turn. */
export function turn(radians: number) {
  const step = Math.trunc((radians / ((2 * Math.PI) / 5)) * 6) % 6
  return step < 0 ? step + 6 : step
}

function makeFlyer(flyer: Partial<Flyer> & Pick<Flyer, 'kind' | 'x' | 'y'>): Flyer {
  return { id: null, speed: 0, home: 0, plan: 'hover', age: 0, start: [0, 0], fright: 0, ...flyer }
}

function approach(flyer: Flyer, target: Spot, speed: number) {
  const left = distance([flyer.x, flyer.y], target)
  const share = left <= speed ? 1 : speed / left
  flyer.x += (target[0] - flyer.x) * share
  flyer.y += (target[1] - flyer.y) * share
}

function distance(a: Spot, b: Spot) {
  return Math.hypot(a[0] - b[0], a[1] - b[1])
}

function still(frames: number, index = 0) {
  return Array<number>(frames).fill(index)
}

function remove<T>(list: T[], thing: T) {
  const place = list.indexOf(thing)
  if (place >= 0) list.splice(place, 1)
}
