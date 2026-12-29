"""The cat's story, frame by frame, with the real sprites but without a screen."""

import json
import random

import pytest

from lazycat.core.paths import asset
from lazycat.ui.choreography import AWAY, FPS, GOAL, GONE, KINDS, SKY, Choreographer, Star

ATLAS = json.loads(asset("atlas.json").read_text(encoding="utf-8"))


class Show(Choreographer):
    """A choreographer that keeps a record and checks every picture."""

    def __init__(self, seed=1):
        super().__init__(ATLAS["cat"], 95, seed)
        self.clips = []  # every clip the cat went through

    def tick(self):
        super().tick()
        clip = self._pose[0]
        if not self.clips or self.clips[-1] != clip:
            self.clips.append(clip)
        for sprite, index, x, y in self.picture():
            assert abs(x) < 400 and -400 < y < 100
            if sprite == "cat":
                assert index[2] in ATLAS["cat"][index[0]][index[1]]
            elif sprite == "confetti":
                assert index.startswith("#")
            else:
                name = f"{sprite}_day" if sprite.endswith("shadow") else sprite
                assert 0 <= index < len(ATLAS["sprites"][name])

    def run(self, frames):
        for _ in range(frames):
            self.tick()
        return self

    def until(self, condition, limit=600):
        for i in range(limit):
            if condition():
                return i
            self.tick()
        raise AssertionError(f"never happened; the cat did {self.clips[-6:]}")

    def sprites(self, name):
        return [thing for thing in self.picture() if thing[0].startswith(name)]

    def logos(self):
        return self.sprites("file_")


@pytest.fixture
def show():
    return Show()


def test_waiting_with_logos_overhead(show):
    show.run(20)
    assert show.clips == ["sit"]
    before = [x for _, _, x, _ in show.logos()]
    assert len(before) == 3
    for _ in range(40 * FPS):
        show.tick()
        assert all(SKY - 4 < y < SKY + 6 for _, _, _, y in show.logos())
    assert show.clips == ["sit", "sit_up", "lie"]  # it lay down in the meantime
    assert [x for _, _, x, _ in show.logos()] != before


def test_the_whole_story(show):
    show.run(10)
    show.set_scene(Star(1, "pdf", ready=False))
    show.until(lambda: show._pose[0] == "catch")
    show.until(lambda: show._pose[0] == "roll")
    assert show.sprites("ball_pdf") and not show.logos()
    positions = set()
    for _ in range(5 * FPS):  # it keeps rolling for as long as it takes
        show.tick()
        assert show._pose[0] == "roll"
        positions.add(round(show.sprites("ball_pdf")[0][2]))
    assert min(positions) < -8 and max(positions) > 8  # to both sides
    assert not show.sprites("goal_")
    show.set_scene(Star(1, "pdf", ready=True))
    show.until(lambda: show._pose[0] == "hold", 2 * FPS)
    assert abs(show.sprites("ball_pdf")[0][2]) <= 2  # stopped in the middle
    show.run(FPS)
    assert show.sprites("goal_front")
    show.finish(1, GOAL)
    show.set_scene(None)
    show.until(lambda: show.sprites("goal_banner"), 4 * FPS)
    show.until(lambda: not show.sprites("goal_front"))
    assert show.clips == ["sit", "catch", "crumple", "roll", "hold", "kick", "cheer", "sit"]
    show.run(15 * FPS)
    assert not show.sprites("ball_") and len(show.logos()) == 3


@pytest.mark.parametrize("how", [AWAY, GONE])
def test_a_file_that_is_not_filed(show, how):
    show.set_scene(Star(1, "doc", ready=True))
    show.until(lambda: show._pose[0] == "hold")
    show.finish(1, how)
    show.set_scene(None)
    show.tick()
    show.tick()
    assert not show.sprites("ball_")
    assert bool(show.sprites("file_doc")) == (how == AWAY)
    show.run(10 * FPS)
    assert "kick" not in show.clips and not show.sprites("goal_")


def test_catches_up_with_a_quick_user():
    def frames_until_goal(approved_after):
        show = Show()
        show.set_scene(Star(1, "image", ready=True))
        show.run(approved_after)
        show.finish(1, GOAL)
        show.set_scene(None)
        frames = show.until(lambda: show.sprites("goal_banner"))
        assert show.clips[1:6] == ["catch", "crumple", "roll", "hold", "kick"]
        return approved_after + frames

    assert frames_until_goal(approved_after=6) < 0.75 * frames_until_goal(approved_after=60)


def test_approved_while_the_cat_is_busy_with_the_one_before(show):
    show.set_scene(Star(1, "image", ready=True))
    show.until(lambda: show._pose[0] == "hold")
    show.finish(1, GOAL)
    show.set_scene(Star(2, "sheet", ready=True))
    show.run(6)
    assert show._held == 1
    show.finish(2, GOAL)
    show.set_scene(None)
    show.until(lambda: show.sprites("ball_sheet"), 5 * FPS)  # it goes in by itself
    show.run(15 * FPS)
    assert show.clips.count("kick") == 1 and not show.sprites("ball_")


def test_approve_all_sends_the_others_in_by_themselves(show):
    waiting = [(2, "doc"), (3, "sheet"), (4, "image")]
    show.set_scene(Star(1, "pdf", ready=True), waiting)
    show.until(lambda: show._pose[0] == "hold")
    show.run(5 * FPS)
    homes = sorted(x for _, _, x, _ in show.logos())
    assert len(homes) == 3 and all(b - a > 15 for a, b in zip(homes, homes[1:]))  # not on top of each other
    for number in (1, 2, 3, 4):
        show.finish(number, GOAL)
    show.set_scene(None)
    seen = set()
    for _ in range(12 * FPS):
        show.tick()
        seen |= {sprite for sprite, *_ in show.sprites("ball_")}
    assert {"ball_pdf", "ball_doc", "ball_sheet", "ball_image"} <= seen
    assert show.clips.count("kick") == 1 and not show.sprites("ball_")


def test_more_files_than_fit(show):
    show.set_scene(Star(1, "pdf", ready=True), [(n, "doc") for n in range(2, 60)])
    show.until(lambda: show._pose[0] == "hold")
    assert len(show.logos()) <= 4
    show.finish(40, GOAL)  # one that was never on stage


def test_worries_when_filing_fails(show):
    show.set_scene(Star(1, "pdf", ready=True))
    show.until(lambda: show._pose[0] == "hold")
    show.stumble()
    show.until(lambda: show._pose[0] == "worry", 5)
    show.until(lambda: show._pose[0] == "hold")
    assert show.sprites("ball_pdf")


def test_a_second_look(show):
    """After a change of settings, a file can go back from ready to being read."""
    show.set_scene(Star(1, "pdf", ready=True))
    show.until(lambda: show._pose[0] == "hold" and show.sprites("goal_front"))
    show.set_scene(Star(1, "pdf", ready=False))
    show.until(lambda: show._pose[0] == "roll", 3)
    show.run(3 * FPS)
    assert show.sprites("ball_pdf") and not show.sprites("goal_")
    show.set_scene(Star(1, "pdf", ready=True))
    show.until(lambda: show._pose[0] == "hold", 2 * FPS)
    assert show.clips.count("catch") == 1  # it never let go of it


def test_sleeps_while_paused(show):
    show.run(5)
    show.set_scene(None, asleep=True)
    show.until(lambda: show._pose[0] == "lie")
    show.run(4 * FPS)
    assert show.sprites("snooze") and not show.logos()
    show.set_scene(None)
    show.run(20 * FPS)
    assert len(show.logos()) == 3


def test_petting(show):
    show.run(2)
    assert show.is_cat(0, -20) and not show.is_cat(60, -20)
    show.pet()
    assert show.sprites("heart")


@pytest.mark.parametrize("ready, clip", [(False, "roll"), (True, "hold")])
def test_settles_at_once_without_animations(show, ready, clip):
    show.set_scene(Star(1, "pdf", ready))
    show.settle()
    assert show._pose[0] == clip and not show.sprites("alert")
    show.finish(1, GOAL)
    show.set_scene(None)
    show.settle()
    assert show._pose[0] in ("sit", "lie") and not show.sprites("ball_") and not show.sprites("confetti")


def test_dozens_at_once_are_over_soon(show):
    files = [(number, "pdf") for number in range(60)]
    show.set_scene(Star(*files[0], ready=True), files[1:])
    show.until(lambda: show._pose[0] == "hold")
    for number, _ in files:
        show.finish(number, GOAL)
    show.set_scene(None)
    show.until(lambda: not show._to_goal and not show._endings and show._held is None, 20 * FPS)


@pytest.mark.parametrize("seed", range(8))
def test_never_gets_stuck(seed):
    """Anything can happen in any order. The cat must take it, and come to rest
    with an empty stage once everything is done."""
    chance, show = random.Random(seed), Show(seed)
    files, number, asleep = {}, 0, False
    for _ in range(250):
        event = chance.random()
        if event < 0.35 and len(files) < 9:
            number += 1
            files[number] = [chance.choice(KINDS), False]
        elif event < 0.6 and files:
            files[chance.choice(list(files))][1] = chance.random() < 0.9  # sometimes back to being read
        elif event < 0.85 and files:
            done = chance.choice(list(files))
            del files[done]
            show.finish(done, chance.choice((GOAL, GOAL, AWAY, GONE)))
        elif event < 0.9:
            show.stumble()
        elif event < 0.94:
            asleep = not asleep
        elif event < 0.96:
            show.resize(chance.choice((90, 95, 130)))
        order = sorted(files, key=lambda i: not files[i][1])
        star = Star(order[0], *files[order[0]]) if order else None
        show.set_scene(star, [(i, files[i][0]) for i in order[1:]], asleep)
        show.run(chance.choice((0, 1, 3, 12, 40)))
    for left in list(files):
        show.finish(left, GOAL)
    show.set_scene(None)
    show.run(60 * FPS)
    assert not show.sprites("ball_") and not show.sprites("goal_") and len(show.logos()) == 3
    assert not show._endings and show._held is None
