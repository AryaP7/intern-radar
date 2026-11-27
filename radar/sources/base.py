"""Source registry.

Every fetcher is `async fetch(client, entry: dict) -> list[Posting]` and must be
fail-soft: a dead board token, a schema change, or a timeout returns [] rather
than killing the whole poll. One broken company must never cost you the others.
"""
from __future__ import annotations

from typing import Awaitable, Callable

FETCHERS: dict[str, Callable[..., Awaitable[list]]] = {}
PROBES: dict[str, Callable[..., Awaitable[bool]]] = {}


def fetcher(name: str):
    def deco(fn):
        FETCHERS[name] = fn
        return fn
    return deco


def probe(name: str):
    """Registers a `async probe(client, slug) -> bool` used by `radar discover`."""
    def deco(fn):
        PROBES[name] = fn
        return fn
    return deco
