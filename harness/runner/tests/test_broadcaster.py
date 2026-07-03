"""Tests for server.Broadcaster: publish/subscribe fan-out, output ring-buffer
replay, maxlen eviction and QueueFull tolerance.

server.py runs load_config() + _rehydrate() at import time. We point WORK_DIR
and TARGET_REPO at throwaway dirs *before* importing so the import has no
effect on the real project tree.
"""

import asyncio
import json
import os
import tempfile

# --- neutralize import-time side effects ------------------------------
_tmp = tempfile.mkdtemp(prefix="harness-bcast-")
os.environ.setdefault("WORK_DIR", os.path.join(_tmp, "work"))
os.environ.setdefault("TARGET_REPO", _tmp)

from runner.server import Broadcaster  # noqa: E402


def _events(payloads: list[str]) -> list[str]:
    """Extract the ``event:`` name from each SSE payload."""
    return [p.split("\n", 1)[0].removeprefix("event: ") for p in payloads]


def test_publish_fans_out_to_all_subscribers() -> None:
    bus = Broadcaster()
    a = bus.subscribe()
    b = bus.subscribe()
    bus.publish("output", {"text": "hi"})
    pa = a.get_nowait()
    pb = b.get_nowait()
    assert pa == pb
    assert pa.startswith("event: output\n")
    assert json.loads(pa.split("data: ", 1)[1].strip()) == {"text": "hi"}


def test_unsubscribe_stops_delivery() -> None:
    bus = Broadcaster()
    q = bus.subscribe()
    bus.unsubscribe(q)
    bus.publish("output", {"text": "x"})
    assert q.empty()


def test_only_output_events_buffered() -> None:
    bus = Broadcaster()
    bus.publish("output", {"text": "1"})
    bus.publish("state", {"phase": "TICKET"})
    bus.publish("output", {"text": "2"})
    assert _events(bus.history()) == ["output", "output"]


def test_history_replays_in_order_on_late_subscribe() -> None:
    bus = Broadcaster()
    bus.publish("output", {"text": "a"})
    bus.publish("output", {"text": "b"})
    # A subscriber that connects late gets nothing live, but history has the tail.
    late = bus.subscribe()
    assert late.empty()
    texts = [json.loads(p.split("data: ", 1)[1].strip())["text"] for p in bus.history()]
    assert texts == ["a", "b"]


def test_ring_buffer_evicts_oldest_beyond_maxlen() -> None:
    bus = Broadcaster(buffer_size=2)
    for i in range(4):
        bus.publish("output", {"text": str(i)})
    texts = [json.loads(p.split("data: ", 1)[1].strip())["text"] for p in bus.history()]
    assert texts == ["2", "3"]  # oldest two evicted


def test_queue_full_is_tolerated() -> None:
    bus = Broadcaster()
    # Inject a full queue directly; publish must not raise on QueueFull.
    full: asyncio.Queue[str] = asyncio.Queue(maxsize=1)
    full.put_nowait("already-here")
    bus._subscribers.add(full)
    bus.publish("output", {"text": "dropped"})  # must not raise
    # The pre-existing item is still the only one (the new one was dropped).
    assert full.get_nowait() == "already-here"
    assert full.empty()


def test_publish_returns_none_and_does_not_require_subscribers() -> None:
    bus = Broadcaster()
    assert bus.publish("state", {"phase": None}) is None  # no subscribers, no error
