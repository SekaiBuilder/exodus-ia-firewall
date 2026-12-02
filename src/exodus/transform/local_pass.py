"""Contextual minimization: the optional local-model pass.

Sits on top of the deterministic secret firewall. For a piece of prose it asks the
local model "how sensitive is this?" and, if it crosses a threshold, rewrites it to
a less-identifying form. The deterministic firewall still handles secrets;
this layer handles *contextual* sensitivity that regex cannot see.

INV-4 (fail-closed): once we engage the local model and it fails mid-flight, we
block the content rather than forward it raw. If the model is simply unavailable
from the start, the layer is skipped (the deterministic firewall still applies).
"""
from __future__ import annotations

import hashlib
import os
import threading
from collections import OrderedDict

from exodus.classify.sensitivity import Sensitivity, classify_text
from exodus.transform.abstract import abstract

BLOCK_MARK = "[EXODUS-BLOCKED:local-model-failure]"


class DecisionCache:
    """In-memory LRU of local-model decisions, keyed by a SHA-256 of the text.

    Claude Code resends the whole conversation on every request, so without this
    the local model re-reads the same history each time (+10-20 s per request) and,
    being non-deterministic, may rewrite an old block differently, which also breaks
    the provider's prompt cache. Only the hash of the original is kept (never the
    plaintext); the value is the already-minimized text. Failures are not cached.
    Size: ``EXODUS_LOCAL_CACHE_SIZE`` (default 4096, 0 disables). Never persisted.
    """

    def __init__(self, size: int | None = None) -> None:
        if size is None:
            size = int(os.getenv("EXODUS_LOCAL_CACHE_SIZE", "4096") or 0)
        self.size = max(0, size)
        self._d: OrderedDict[str, tuple[str, str]] = OrderedDict()
        self._lock = threading.Lock()
        self.hits = 0
        self.misses = 0

    @staticmethod
    def key(text: str, runtime, min_tier: Sensitivity) -> str:
        model = str(getattr(runtime, "model", "") or type(runtime).__name__)
        raw = f"{model}\x00{min_tier.name}\x00{text}".encode("utf-8", "surrogatepass")
        return hashlib.sha256(raw).hexdigest()

    def get(self, k: str) -> tuple[str, str] | None:
        with self._lock:
            v = self._d.get(k)
            if v is None:
                self.misses += 1
                return None
            self._d.move_to_end(k)
            self.hits += 1
            return v

    def put(self, k: str, v: tuple[str, str]) -> None:
        if self.size == 0:
            return
        with self._lock:
            self._d[k] = v
            self._d.move_to_end(k)
            while len(self._d) > self.size:
                self._d.popitem(last=False)

    def clear(self) -> None:
        with self._lock:
            self._d.clear()
            self.hits = self.misses = 0


CACHE = DecisionCache()


def minimize_text(text: str, runtime, min_tier: Sensitivity = Sensitivity.MEDIUM,
                  cache: DecisionCache | None = None) -> tuple[str, str]:
    """Cached wrapper around :func:`_minimize` (same contract)."""
    cache = CACHE if cache is None else cache
    if cache.size == 0 or not runtime.available():
        return _minimize(text, runtime, min_tier)
    k = cache.key(text, runtime, min_tier)
    hit = cache.get(k)
    if hit is not None:
        return hit
    result = _minimize(text, runtime, min_tier)
    if result[1].startswith(("forwarded:", "abstracted:")):
        cache.put(k, result)
    return result


def _minimize(text: str, runtime, min_tier: Sensitivity = Sensitivity.MEDIUM) -> tuple[str, str]:
    """Return ``(new_text, status)``.

    status is one of:
      skipped:model-unavailable | forwarded:<tier> | abstracted:<tier> |
      blocked:empty-abstraction | blocked:inv4
    """
    if not runtime.available():
        return text, "skipped:model-unavailable"
    try:
        tier = classify_text(text, runtime)
        if tier < min_tier:
            return text, f"forwarded:{tier.name.lower()}"
        rewritten = abstract(text, runtime)
        if not rewritten:
            return BLOCK_MARK, "blocked:empty-abstraction"
        return rewritten, f"abstracted:{tier.name.lower()}"
    except Exception:
        # INV-4: we committed to local handling and it failed -> never forward raw.
        return BLOCK_MARK, "blocked:inv4"
