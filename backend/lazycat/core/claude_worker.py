"""The helper process that owns the Anthropic SDK.

Importing the SDK takes seconds of CPU time and well over a hundred megabytes.
In here that costs the user nothing: the window stays smooth while it loads, and
the memory goes back when the helper has been idle for a while.
"""

import functools
import json
import os
import threading
from concurrent.futures import ThreadPoolExecutor

MAX_TOKENS = 4096  # room for the model to think; the answer itself is tiny
PATIENCE = 20  # seconds; whoever is asked to wait longer than that gives up
_NO_EFFORT = ("claude-haiku-4", "claude-sonnet-4-5")
# These decline a harmless file now and then, a chemistry paper for example. The
# API can then pass the request on to another model.
_MAY_DECLINE = ("claude-fable-5", "claude-opus-5", "claude-sonnet-5-")
_PASS_ON = {"fallbacks": "default", "betas": ["server-side-fallback-2026-07-01"]}


def serve(pipe, api_key):
    import anthropic

    @functools.cache
    def client():
        # Without a key the SDK looks for ANTHROPIC_API_KEY or an
        # `ant auth login` session by itself.
        key = {"api_key": api_key} if api_key else {}
        http = anthropic.DefaultHttpxClient(event_hooks={"response": [no_long_waits]})
        return anthropic.Anthropic(timeout=anthropic.Timeout(45, connect=5), max_retries=2, http_client=http, **key)

    one_at_a_time = threading.Lock()  # a pipe can't take two messages at once

    def answer(number, request):
        try:
            reply = check(client(), request) if request.get("check") else ask(client(), request)
        except Exception as problem:
            reply = {"error": explain(anthropic, problem), "detail": f"{type(problem).__name__}: {problem}"[:500]}
            if reply["error"] == "answer":
                reply["said"] = (getattr(problem, "api_message", None) or "")[:200]
        with one_at_a_time:
            pipe.send((number, reply))

    with ThreadPoolExecutor(4) as pool:
        try:
            while True:
                pool.submit(answer, *pipe.recv())
        except (EOFError, OSError):
            os._exit(0)  # the app is gone; don't linger for a request nobody will read


def no_long_waits(response):
    """The SDK waits as long as the server asks it to, and that can be minutes."""
    try:
        if float(response.headers.get("retry-after", 0)) > PATIENCE:
            response.headers["x-should-retry"] = "false"
    except ValueError:
        pass  # a date, which nobody sends


def check(client, request):
    """Is the key valid, and is there such a model? Costs nothing."""
    client.models.retrieve(request["model"])
    return {"answer": {}, "tokens": (0, 0, 0)}


def ask(client, request):
    model = request["model"]
    output = {"format": {"type": "json_schema", "schema": request["schema"]}}
    if not model.startswith(_NO_EFFORT):
        output["effort"] = "low"  # filing one file is a quick judgement
    messages, extra = (client.beta.messages, _PASS_ON) if model.startswith(_MAY_DECLINE) else (client.messages, {})
    response = messages.create(
        model=model, max_tokens=MAX_TOKENS, system=request["system"], messages=request["messages"],
        output_config=output, **extra,
    )
    if response.stop_reason != "end_turn":
        return {"error": "answer", "detail": f"stopped with {response.stop_reason}"}
    text = next(block.text for block in reversed(response.content) if block.type == "text")
    usage = response.usage
    return {"answer": json.loads(text), "tokens": (usage.input_tokens, usage.cache_read_input_tokens or 0,
                                                   usage.output_tokens)}


def explain(anthropic, problem):
    """Which of claude.PROBLEMS this is. They are sorted by what can be done about them."""
    if isinstance(problem, anthropic.CredentialsError) or (
            isinstance(problem, TypeError) and "authentication" in str(problem)):
        return "nokey"  # the SDK found nothing to sign in with, so nothing was sent
    if isinstance(problem, (anthropic.AuthenticationError, anthropic.PermissionDeniedError)):
        return "key"
    if isinstance(problem, anthropic.NotFoundError):
        return "model"
    if isinstance(problem, anthropic.PaymentRequiredError) or (
            getattr(problem, "error_code", None) or "").endswith("spend_limit_reached"):
        return "credit"
    if isinstance(problem, anthropic.RateLimitError):
        return "busy"
    if isinstance(problem, anthropic.APIStatusError):
        return "busy" if problem.status_code >= 500 else "answer"
    if isinstance(problem, anthropic.APIConnectionError):
        return "network"
    return "answer"
