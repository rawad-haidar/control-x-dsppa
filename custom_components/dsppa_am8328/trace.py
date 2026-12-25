"""A short record of recent events, included in the diagnostics download."""

from __future__ import annotations

import functools
import time
from collections import deque
from typing import Any

from homeassistant.util import dt as dt_util

MAX_EVENTS = 600


def short_url(value: Any) -> Any:
    """Drop the query and any login from a URL; they can hold secrets."""
    if not isinstance(value, str) or "://" not in value:
        return value
    scheme, rest = value.split("://", 1)
    rest = rest.split("?", 1)[0].split("#", 1)[0]
    host, slash, path = rest.partition("/")
    return f"{scheme}://{host.rsplit('@', 1)[-1]}{slash}{path}"


class Trace:
    """Keeps the most recent events, oldest first."""

    def __init__(self) -> None:
        self._events: deque[dict[str, Any]] = deque(maxlen=MAX_EVENTS)

    def add(self, event: str, **details: Any) -> None:
        self._events.append(
            {
                "time": dt_util.now().isoformat(timespec="milliseconds"),
                "event": event,
                **{key: short_url(value) for key, value in details.items()},
            }
        )

    def as_list(self) -> list[dict[str, Any]]:
        return list(self._events)


def traced(func):
    """Record a room's command: when it starts, and how and when it ends."""
    name = func.__name__.removeprefix("async_")

    @functools.wraps(func)
    async def wrapper(self, *args, **kwargs):
        trace = self.coordinator.trace
        details = {f"arg{i}": short_url(arg) for i, arg in enumerate(args)}
        details.update(
            {k: v for k, v in kwargs.items() if isinstance(v, (str, int, bool, list))}
        )
        trace.add(f"{name} start", zone=self._zone, **details)
        started = time.monotonic()
        result = "ok"
        try:
            return await func(self, *args, **kwargs)
        except BaseException as err:
            result = f"{type(err).__name__}: {err}"
            raise
        finally:
            trace.add(
                f"{name} end",
                zone=self._zone,
                seconds=round(time.monotonic() - started, 2),
                result=result,
            )

    return wrapper
