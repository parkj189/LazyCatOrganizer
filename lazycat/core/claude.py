"""The app's end of the line to Claude. See claude_worker.py for the other end."""

import itertools
import multiprocessing
import threading
import time
from concurrent.futures import Future

from lazycat.core import claude_worker
from lazycat.core.log import log

IDLE_SECONDS = 600
ANSWER_SECONDS = 150

PROBLEMS = {
    "nokey": "There is no API key for Claude yet.",
    "key": "Claude didn't accept the API key.",
    "model": "Claude doesn't know the model chosen in Settings.",
    "busy": "Claude is busy right now.",
    "network": "Claude can't be reached.",
    "answer": "Claude didn't give a usable answer.",
}
# Trying again won't fix these; something in Settings has to change first.
NEEDS_SETTINGS = ("nokey", "key", "model")
_STOPPED = {"error": "answer", "detail": "the helper process stopped"}


class ClaudeError(Exception):
    def __init__(self, kind):
        super().__init__(PROBLEMS[kind])
        self.kind = kind


class Claude:
    def __init__(self, api_key, model):
        self._api_key, self._model = api_key, model
        self._lock = threading.Lock()
        self._helper = None
        self._closed = False
        self.state = ""  # how things stand: "ok" or one of PROBLEMS, or "" before the first request
        self._retry_at = 0.0

    def warm_up(self):
        """Start the helper ahead of time; called when a download begins."""
        if not self._closed and not self._is_blocked():
            self._running_helper()

    def ask(self, request):
        """Claude's answer as a dict, or ClaudeError."""
        if self._is_blocked():
            raise ClaudeError(self.state)
        reply = self._running_helper().ask({**request, "model": self._model})
        if reply is _STOPPED:
            reply = self._running_helper().ask({**request, "model": self._model})
        if "error" not in reply:
            self.state, self._retry_at = "ok", 0.0
            log.info("Claude answered; tokens in/cached/out: %s", reply["tokens"])
            return reply["answer"]
        kind = reply["error"]
        log.warning("Claude: %s (%s)", kind, reply["detail"])
        if kind != "answer":  # that says something about one file, not about the connection
            self.state = kind
            self._retry_at = float("inf") if kind in NEEDS_SETTINGS else time.monotonic() + 30
        raise ClaudeError(kind)

    def check(self):
        """Bring `state` up to date without a file to ask about."""
        self._retry_at = 0.0
        try:
            self.ask({"check": True})
        except ClaudeError as problem:
            self.state = problem.kind

    def close(self):
        with self._lock:
            self._closed = True
            if self._helper:
                self._helper.stop()

    def _is_blocked(self):
        return time.monotonic() < self._retry_at

    def _running_helper(self):
        with self._lock:
            if self._closed:
                raise ClaudeError("answer")
            if self._helper is None or not self._helper.is_alive():
                self._helper = _Helper(self._api_key)
            return self._helper


class _Helper:
    """One run of the helper process. It ends itself after a while without work."""

    def __init__(self, api_key):
        context = multiprocessing.get_context("spawn")
        self._pipe, theirs = context.Pipe()
        self._process = context.Process(target=claude_worker.serve, args=(theirs, api_key), daemon=True, name="claude")
        self._process.start()
        theirs.close()
        self._numbers = itertools.count()
        self._waiting = {}
        self._sending = threading.Lock()
        self._last_used = time.monotonic()
        self._ended = False
        threading.Thread(target=self._listen, daemon=True, name="claude-replies").start()

    def is_alive(self):
        return not self._ended and self._process.is_alive()

    def stop(self):
        self._ended = True
        self._process.terminate()  # it holds nothing worth saving

    def ask(self, request):
        future = Future()
        with self._sending:
            number = next(self._numbers)
            self._last_used = time.monotonic()
            self._waiting[number] = future
            try:
                self._pipe.send((number, request))
            except OSError:
                return _STOPPED
        try:
            return future.result(ANSWER_SECONDS)
        except TimeoutError:
            return {"error": "network", "detail": "no answer in time"}
        finally:
            self._waiting.pop(number, None)

    def _listen(self):
        try:
            while True:
                if self._pipe.poll(30):
                    number, reply = self._pipe.recv()
                    if future := self._waiting.get(number):
                        future.set_result(reply)
                elif not self._waiting and time.monotonic() - self._last_used > IDLE_SECONDS:
                    self.stop()
        except (EOFError, OSError):
            self._ended = True
            for future in list(self._waiting.values()):
                if not future.done():
                    future.set_result(_STOPPED)
            self._pipe.close()
