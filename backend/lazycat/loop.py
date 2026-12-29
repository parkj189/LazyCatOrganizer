"""One thread that does everything in order: what the engine reports, what the
windows ask for, and what is due by now. So nothing that the controller does
needs a lock."""

import heapq
import itertools
import queue
import time

from lazycat.core.log import log


class Loop:
    def __init__(self):
        self._tasks = queue.SimpleQueue()
        self._timers = []  # a heap of (when, number, timer)
        self._numbers = itertools.count()
        self._running = True

    def call_soon(self, task, *arguments):
        """After everything that's in line already. Can be called from any thread."""
        self._tasks.put((task, arguments))

    def run(self):
        while self._running:
            self.turn()

    def stop(self):
        self._running = False

    def turn(self, patience=None):
        """Do the next thing, and wait for it if need be, but not for longer
        than `patience` seconds. Returns whether there was one."""
        if self._timers:
            when, _, timer = self._timers[0]
            left = when - time.monotonic()
            if left <= 0:
                heapq.heappop(self._timers)
                timer.ring(when)
                return True
            patience = left if patience is None else min(patience, left)
        try:
            task, arguments = self._tasks.get(timeout=patience)
        except queue.Empty:
            return False
        self.do(task, *arguments)
        return True

    @staticmethod
    def do(task, *arguments):
        try:
            task(*arguments)
        except Exception:
            log.exception("Something went wrong")

    def remind(self, timer, when):
        heapq.heappush(self._timers, (when, next(self._numbers), timer))


class Timer:
    """Rings once. Started again before that, it starts over."""

    def __init__(self, loop, ring):
        self._loop, self._ring = loop, ring
        self._due = None

    @property
    def active(self):
        return self._due is not None

    def start(self, seconds):
        self._due = time.monotonic() + seconds
        self._loop.remind(self, self._due)

    def stop(self):
        self._due = None

    def ring(self, when):
        """For the loop. A reminder for a time that isn't the right one any more is ignored."""
        if when == self._due:
            self._due = None
            self._loop.do(self._ring)
