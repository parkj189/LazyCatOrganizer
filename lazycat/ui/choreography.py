"""Decides what the cat does, one frame at a time.

    nothing to do      it sits or lies there while file logos fly around overhead
    a file arrives     it hooks that file's logo out of the air with a paw
    being looked at    it rolls the file, now a ball, back and forth between both paws
    suggestion ready   it stops the ball in the middle with a front paw
    filed              it kicks the ball into the goal

There is no Qt and no drawing in here. The stage tells the choreographer how
things stand (`set_scene`, `finish`, `stumble`), calls `tick()` for every frame,
and draws the list that `picture()` returns. The cat follows events at its own
pace: if the user is quicker, the show speeds up instead of skipping parts.

Positions are in art pixels, measured from between the cat's feet; up is
negative. `clips` is the "cat" part of atlas.json, made by tools/make_sprites.py.
"""

import itertools
import math
import random
from dataclasses import dataclass, field

FPS = 12
CATCH_AT = (19, -49)
BALL_AT = (0, -7)
SKY = -46  # height at which logos fly
FLYING_SPEED = 6
SHOWN = 4  # waiting files on stage at once; more would only be a crowd
KINDS = ("pdf", "doc", "sheet", "slides", "image", "archive", "text", "code", "audio", "video", "app")
CONFETTI = ("#fda738", "#4f9d96", "#dc4438", "#fff1b8", "#8a56c9", "#2f6fd0")

SIT_FOR, LIE_FOR = 25 * FPS, 90 * FPS

READING, READY = "reading", "ready"
GOAL, AWAY, GONE, DROPPED = "goal", "away", "gone", "dropped"  # how a file can leave the cat


@dataclass(frozen=True)
class Star:
    """The file the cat should be busy with."""
    id: int
    kind: str
    ready: bool


@dataclass
class Flyer:
    """A file logo with wings. Without an id it's only there for decoration."""
    kind: str
    x: float
    y: float
    id: int | None = None
    speed: float = 0.0
    home: float = 0.0
    plan: str = "hover"  # drift, hover, summoned, leave, goal
    age: int = 0
    start: tuple = (0, 0)


@dataclass
class Effect:
    sprite: str
    frames: tuple
    x: float
    y: float
    dx: float = 0.0
    dy: float = 0.0
    age: int = 0


@dataclass
class Confetto:
    x: float
    y: float
    dx: float
    dy: float
    colour: str
    age: int = 0


@dataclass
class Ball:
    """A ball on its way to the net, or lying in it."""
    kind: str
    start: tuple
    age: int = 0
    landed: bool = False


@dataclass
class Goal:
    x: float = 0.0
    wanted: bool = False
    bulge: int = 0  # index into the goal sprites, 0 = at rest
    balls: list = field(default_factory=list)


class Choreographer:
    def __init__(self, clips, half_width=90, seed=None):
        self._clips = clips
        self._random = random.Random(seed)
        self.star = None
        self.asleep = False
        self._endings = {}  # file id -> how it left, until the cat has shown it
        self._held = None  # the file the cat is dealing with, which may be behind the star
        self._stumbled = False
        self._lying = False
        self._pose = ("sit", 0)
        self._prop = None  # (sprite, index, x, y) between the cat and its front paws
        self._flyers, self._effects, self._confetti = [], [], []
        self._to_goal, self._launch_pause = [], 0
        self.goal = Goal()
        self.resize(half_width)
        self.goal.x = self._goal_out
        self._decorate()
        self._script = self._live()

    def resize(self, half_width):
        self._half = half_width
        self._goal_in, self._goal_out = half_width - 46, half_width + 6

    # -- what's going on ----------------------------------------------------

    def set_scene(self, star, waiting=(), asleep=False):
        """`waiting` holds the (id, kind) of other files still in line."""
        self.star, self.asleep = star, asleep
        busy = {self._held, star and star.id}
        shown = [(i, kind) for i, kind in waiting if i not in busy][:SHOWN]
        wanted = {i for i, _ in shown} | busy
        for flyer in self._flyers:
            if flyer.plan == "hover" and flyer.id not in wanted:
                flyer.plan = "leave"
        present = {flyer.id for flyer in self._flyers}
        for number, kind in shown:
            if number not in present:
                self._flyers.append(self._newcomer(number, kind))
        if star or shown:
            for flyer in self._flyers:
                if flyer.id is None:
                    flyer.plan = "leave"

    def finish(self, number, how):
        """A file is done with: GOAL (filed), AWAY (skipped) or GONE. Files the
        cat hasn't got round to leave without its help."""
        if number == self._held:
            self._endings[number] = how
            return
        flyer = self._find(number)
        if flyer is None:
            if self.star is None or self.star.id != number:
                return  # it was one too many to be on stage
            flyer = self._newcomer(number, self.star.kind)
            self._flyers.append(flyer)
        if how == GOAL and len(self._to_goal) < SHOWN:
            flyer.plan = "queue"
            self._to_goal.append(flyer)
        elif how == AWAY:
            flyer.plan = "leave"
        else:  # gone, or one too many to wait for the goal
            self._flyers.remove(flyer)
            self._puff(flyer.x, flyer.y)

    def stumble(self):
        """Filing went wrong; the file is still waiting for an answer."""
        self._stumbled = True

    def pet(self):
        x, y = (32, -28) if self._lying else (18, -40)
        self._effects.append(Effect("heart", (0,) * 14, x, y, 0.3, -0.8))

    def is_cat(self, x, y):
        return abs(x) < (32 if self._lying else 20) and (-34 if self._lying else -46) < y < 0

    # -- one frame ----------------------------------------------------------

    def tick(self):
        # The user has already answered but the cat isn't that far yet: catch up.
        behind = self._endings.get(self._held) is not None and self._pose[0] in ("sit", "catch", "crumple", "roll")
        for _ in range(2 if behind else 1):
            next(self._script)
            self._move_flyers()
            self._move_goal()
            self._move_effects()

    def settle(self, limit=400):
        """Jump to where the current scene ends up, for people who have
        animations switched off."""
        for _ in range(limit):
            self.tick()
            if self._at_rest():
                break
        self._effects.clear(), self._confetti.clear()

    def _at_rest(self):
        if self._endings or self._to_goal or self.goal.balls or self._stumbled:
            return False
        if self.star is None:
            return self._held is None and self._pose[0] in ("sit", "lie")
        if self._held != self.star.id:
            return False
        return self._pose[0] == ("hold" if self.star.ready else "roll") and self.goal.x in (
            self._goal_in, self._goal_out)

    def picture(self):
        """Everything to draw, back to front: (sprite, index, x, y), where the
        sprite "cat" has a (clip, frame, layer) as index and "confetti" a colour."""
        things = [("shadow", 0, 0, 0)]
        self._draw_flyers(things, [f for f in self._flyers if f.plan != "goal"])
        in_net = [f for f in self._flyers if f.plan == "goal"]
        if self.goal.x < self._goal_out:
            things.append(("goal_back", self.goal.bulge, self.goal.x, 2))
            self._draw_flyers(things, in_net)
            for ball in self.goal.balls:
                if ball.landed or self._ball_position(ball)[0] > self.goal.x + 8:
                    self._draw_ball(things, ball)
            things.append(("goal_front", self.goal.bulge, self.goal.x, 2))
        clip, frame = self._pose
        things.append(("cat", (clip, frame, "back"), 0, 0))
        if self._prop:
            if self._prop[0].startswith("ball_"):
                things.append(("ball_shadow", 0, self._prop[2], 0))
            things.append(self._prop)
        if "front" in self._clips[clip][frame]:
            things.append(("cat", (clip, frame, "front"), 0, 0))
        for ball in self.goal.balls:
            if not ball.landed and self._ball_position(ball)[0] <= self.goal.x + 8:
                self._draw_ball(things, ball)
        things += [("confetti", c.colour, c.x, c.y) for c in self._confetti]
        things += [(e.sprite, e.frames[e.age], e.x, e.y) for e in self._effects]
        return things

    # -- the cat ------------------------------------------------------------

    def _live(self):
        while True:
            if self.star:
                yield from self._deal_with(self.star)
            elif self.asleep:
                yield from self._nap()
            else:
                yield from self._rest()

    def _show(self, clip, frame, prop=None):
        self._pose, self._prop = (clip, frame), prop

    def _rest(self):
        """Sit for a bit, lie down for longer, and so on."""
        clip, patience = ("lie", LIE_FOR) if self._lying else ("sit", SIT_FOR)
        length = len(self._clips[clip])
        for i in range(patience):
            self._show(clip, i % length)
            yield
            if self.star or self.asleep:
                return
        yield from self._get_up() if self._lying else self._lie_down()

    def _nap(self):
        if not self._lying:
            yield from self._lie_down()
        for i in itertools.count():
            if self.star or not self.asleep:
                return
            if i % 15 == 0:
                self._effects.append(Effect("snooze", (0,) * 6 + (1,) * 8 + (2,) * 10, 24, -36, 0.5, -0.8))
            self._show("lie", i % len(self._clips["lie"]))
            yield

    def _get_up(self):
        self._lying = False
        yield from self._play("sit_up")

    def _lie_down(self):
        yield from self._play("sit_up", reverse=True)
        self._lying = True

    def _play(self, clip, reverse=False):
        frames = range(len(self._clips[clip]))
        for i in reversed(frames) if reverse else frames:
            self._show(clip, i)
            yield

    def _status(self, number):
        """How the file the cat holds is doing by now."""
        if number in self._endings:
            return self._endings[number]
        if self.star is None or self.star.id != number:
            return DROPPED  # another file has become more important
        return READY if self.star.ready else READING

    def _deal_with(self, star):
        self._held, self._stumbled = star.id, False
        if self._lying:
            yield from self._get_up()
        yield from self._catch(star)
        yield from self._crumple(star)
        yield from self._roll(star)
        while self._status(star.id) == READY:
            yield from self._hold(star)
            if self._status(star.id) == READING:  # it's being looked at once more
                self.goal.wanted = False
                yield from self._roll(star)
        how = self._status(star.id)
        if how == GOAL:
            yield from self._kick(star)
        else:
            yield from self._let_go(star, how)
        self._endings.pop(star.id, None)
        self._held = None

    def _catch(self, star):
        flyer = self._find(star.id) or self._adopt(star) or self._newcomer(star.id, star.kind, close=True)
        if flyer not in self._flyers:
            self._flyers.append(flyer)
        flyer.plan = "summoned"
        while math.dist((flyer.x, flyer.y), CATCH_AT) > 3 * FLYING_SPEED:
            self._show("sit", 24)  # following it with its eyes
            yield
        for i, frame in enumerate(self._clips["catch"]):
            item = frame.get("item")
            if item and flyer in self._flyers:
                self._flyers.remove(flyer)
            self._show("catch", i, item and (f"file_{star.kind}", 0, *item))
            yield

    def _crumple(self, star):
        for i in range(len(self._clips["crumple"])):
            if i == 3:
                self._puff(*BALL_AT)
            sprite = f"file_{star.kind}" if i < 3 else f"ball_{star.kind}"
            self._show("crumple", i, (sprite, 0, BALL_AT[0] + (-1) ** i, BALL_AT[1]))
            yield

    def _roll(self, star):
        """Over to one paw, back, over to the other. Only stops in the middle."""
        length = len(self._clips["roll"])
        for i in itertools.count():
            if i and i % (length // 2) == 0 and self._status(star.id) != READING:
                return
            self._show_ball("roll", i % length, star.kind)
            yield

    def _hold(self, star):
        self.goal.wanted = True
        self._effects.append(Effect("alert", (0,) * 14, 25, -43))
        length = len(self._clips["hold"])
        i = 0
        while self._status(star.id) == READY:
            if self._stumbled:
                self._stumbled = False
                yield from self._worry(star)
            self._show_ball("hold", i % length, star.kind)
            i += 1
            yield

    def _worry(self, star):
        self._effects.append(Effect("sweat", (0,) * 20, 20, -40, 0, 0.3))
        for i in range(len(self._clips["worry"])):
            self._show("worry", i, (f"ball_{star.kind}", 0, 22, -7))
            yield

    def _kick(self, star):
        self.goal.wanted = True
        for i in itertools.count():
            if self.goal.x == self._goal_in:
                break
            self._show_ball("hold", i % 6, star.kind)
            yield
        for i, frame in enumerate(self._clips["kick"]):
            if "ball" in frame:
                self._show_ball("kick", i, star.kind)
            else:
                if "ball" in self._clips["kick"][i - 1]:
                    self.goal.balls.append(Ball(star.kind, (24, -10)))
                self._show("kick", i)
            yield
        for _ in range(1 if self.star and self.star.ready and self.star.id != star.id else 2):
            yield from self._play("cheer")
        self._leave_goal()

    def _let_go(self, star, how):
        """The file wasn't filed: it turns back into a logo and flies off, or
        simply isn't there any more."""
        self._puff(*BALL_AT)
        if how != GONE:
            flyer = Flyer(star.kind, *BALL_AT, id=star.id, home=self._free_spot(),
                          plan="hover" if how == DROPPED else "leave")
            self._flyers.append(flyer)
        self._leave_goal()
        for _ in range(4 if self.star else 12):
            self._show("sit", 16)  # looking up after it
            yield

    def _leave_goal(self):
        self.goal.wanted = self.star is not None and self.star.ready and self.star.id != self._held

    def _show_ball(self, clip, frame, kind):
        anchor = self._clips[clip][frame]
        self._show(clip, frame, (f"ball_{kind}", turn(anchor.get("spin", 0)), *anchor["ball"]))

    # -- logos in the air ---------------------------------------------------

    def _decorate(self):
        """Logos that only float by, going round and round."""
        for x, height in ((-70, 0), (-8, -1), (52, 2)):
            self._flyers.append(Flyer(self._random.choice(KINDS), x, SKY + height, speed=0.6, home=SKY + height,
                                      plan="drift", age=self._random.randrange(40)))

    def _find(self, number):
        return next((f for f in self._flyers if f.id == number and f.plan != "leave"), None)

    def _adopt(self, star):
        """If a logo of the right kind happens to be up there, that's the one."""
        for flyer in self._flyers:
            if flyer.id is None and flyer.kind == star.kind and abs(flyer.x) < self._half - 6:
                flyer.id = star.id
                return flyer
        return None

    def _newcomer(self, number, kind, close=False):
        side = 1 if close else self._random.choice((-1, 1))
        return Flyer(kind, side * (self._half + 12), SKY, id=number, home=self._free_spot())

    def _free_spot(self):
        taken = [f.home for f in self._flyers if f.plan == "hover"]
        spots = [-0.72, 0.5, -0.42, 0.78]
        free = [s * self._half for s in spots if all(abs(s * self._half - t) > 8 for t in taken)]
        return free[0] if free else self._random.uniform(-0.8, 0.8) * self._half

    def _move_flyers(self):
        idle = self.star is None and self._held is None and not self.asleep
        if idle and not self._flyers:
            self._decorate()
            for flyer in self._flyers:
                flyer.x -= 2 * self._half  # come in from the left, one after the other
        if self.asleep and self.star is None:
            for flyer in self._flyers:
                if flyer.id is None:
                    flyer.plan = "leave"
        self._launch_pause = max(0, self._launch_pause - 1)
        if self._to_goal and self.goal.x == self._goal_in and not self._launch_pause:
            flyer = self._to_goal.pop(0)
            flyer.plan, flyer.age, flyer.start = "goal", 0, (flyer.x, flyer.y)
            self._launch_pause = 4
        for flyer in list(self._flyers):
            flyer.age += 1
            if flyer.plan == "drift":
                flyer.x += flyer.speed
                flyer.y = flyer.home + 2 * math.sin(flyer.age / 7)
                if flyer.x > self._half + 14:
                    flyer.x = -self._half - 14
                    flyer.kind = self._random.choice(KINDS)
            elif flyer.plan in ("hover", "queue"):
                self._approach(flyer, (flyer.home + 4 * math.sin(flyer.age / 17), SKY + 2 * math.sin(flyer.age / 8)), 3)
            elif flyer.plan == "summoned":
                self._approach(flyer, CATCH_AT, FLYING_SPEED)
            elif flyer.plan == "leave":
                flyer.x += 2.5 if flyer.x >= 0 else -2.5
                flyer.y -= 3
                if flyer.y < -90 or abs(flyer.x) > self._half + 20:
                    self._flyers.remove(flyer)
            elif flyer.plan == "goal":
                t = min(1, flyer.age / 7)
                x, y = self._net()
                flyer.x = flyer.start[0] + (x - flyer.start[0]) * t
                flyer.y = flyer.start[1] + (y - flyer.start[1]) * t * t
                if t == 1:
                    self._flyers.remove(flyer)
                    self.goal.balls.append(Ball(flyer.kind, (x, y), landed=True))
                    self._score(big=False)

    @staticmethod
    def _approach(flyer, target, speed):
        distance = math.dist((flyer.x, flyer.y), target)
        share = 1 if distance <= speed else speed / distance
        flyer.x += (target[0] - flyer.x) * share
        flyer.y += (target[1] - flyer.y) * share

    def _draw_flyers(self, things, flyers):
        for flyer in flyers:
            quick = flyer.plan not in ("drift", "hover")
            flap = (0, 1, 2, 1)[(flyer.age // (1 if quick else 2)) % 4]
            things.append(("wing_left", flap, flyer.x - 6, flyer.y))
            things.append(("wing_right", flap, flyer.x + 7, flyer.y))
            things.append((f"file_{flyer.kind}", 0, flyer.x, flyer.y))

    # -- the goal -----------------------------------------------------------

    def _net(self):
        return self.goal.x + 24, -18

    def _move_goal(self):
        goal = self.goal
        target = self._goal_in if goal.wanted or self._to_goal or any(
            f.plan == "goal" for f in self._flyers) or any(b.age < 24 for b in goal.balls) else self._goal_out
        step = 9 if target < goal.x else 6
        goal.x += max(-step, min(step, target - goal.x))
        if goal.bulge:
            goal.bulge = (goal.bulge + 1) % 5
        for ball in list(goal.balls):
            ball.age += 1
            if not ball.landed and ball.age >= 6:
                ball.landed, ball.age = True, 0
                self._score(big=True)
        if goal.x == self._goal_out:
            goal.balls.clear()

    def _ball_position(self, ball):
        net_x, net_y = self._net()
        if not ball.landed:
            t = ball.age / 6
            x = ball.start[0] + (net_x - ball.start[0]) * t
            y = ball.start[1] + (net_y - ball.start[1]) * t - 26 * t * (1 - t)
            return x, y
        # Down the net, then two little hops on the floor.
        drop = (0, 4, 9, 11, 8, 7, 9, 11, 10, 11)
        return net_x - min(ball.age, 9) * 0.4, net_y + drop[min(ball.age, 9)]

    def _draw_ball(self, things, ball):
        x, y = self._ball_position(ball)
        spin = ball.age * 0.8 if not ball.landed else min(ball.age, 9) * -0.15
        things.append((f"ball_{ball.kind}", turn(spin), x, y))

    def _score(self, big):
        self.goal.bulge = 1
        x, y = self._net()
        for dx, dy in ((-14, -14), (12, -16), (-4, -24)):
            self._effects.append(Effect("sparkle", (0, 1, 2), x + dx, y + dy))
        if big:
            self._effects.append(Effect("goal_banner", (0,) * 16, self.goal.x + 18, -46, 0, -0.15))
            for _ in range(26):
                self._confetti.append(Confetto(self._random.uniform(-0.8, 1) * self._half,
                                               self._random.uniform(-75, -55), self._random.uniform(-0.5, 0.5),
                                               self._random.uniform(1.2, 2.6), self._random.choice(CONFETTI)))

    # -- effects ------------------------------------------------------------

    def _puff(self, x, y):
        self._effects.append(Effect("poof", (0, 1, 2, 3), x, y))

    def _move_effects(self):
        for effect in list(self._effects):
            effect.age += 1
            effect.x += effect.dx
            effect.y += effect.dy
            if effect.age >= len(effect.frames):
                self._effects.remove(effect)
        for piece in list(self._confetti):
            piece.age += 1
            piece.x += piece.dx + 0.6 * math.sin(piece.age / 3)
            piece.y += piece.dy
            if piece.y > 0:
                self._confetti.remove(piece)


def turn(radians):
    """Which of the six ball sprites shows this angle. The ball has five-fold
    symmetry, so they cover a fifth of a turn."""
    return int(radians / (2 * math.pi / 5) * 6) % 6
