"""Reversible free-text layer: the local model finds person names (CAM-001).

Instead of rewriting prose (lossy, see ``transform.abstract``), the local model only
*points at* the personal names present in the request. Each accepted name becomes an
ordinary detection of kind ``person_name``, so the deterministic firewall pseudonymizes
it with the same vault and the response is restored byte for byte. Nothing else in the
text changes, so code and structured data keep their exact shape.

A proposed name is accepted only if it occurs literally in the text and looks like a
name (1-6 capitalized-start words made of letters), and it is replaced only at word
boundaries. A hallucination or an ordinary word therefore cannot break the payload.

INV-4: if the model errors or answers something unreadable mid-flight, the caller must
not forward the request (``LocalModelFailure``).
"""
from __future__ import annotations

import json
import os
import re

from exodus.classify.detectors import Detection
from exodus.classify.sensitivity import Sensitivity
from exodus.transform.local_pass import CACHE, DecisionCache
from exodus.transform.pseudonymize import _CLOSE, _OPEN

ENTITY_KIND = "person_name"
CHUNK = 6000  # characters per model call; fits the 4096-token embedded context

SYSTEM_PROMPT = (
    "You find personal names in text. List every name of a real or fictional person "
    "(first names with surnames, with any particles such as de, del, la, van) exactly "
    "as written in the text, including names inside code, JSON values, data fields or "
    "comments. Do not list organisations, products, places, identifiers, keys, emails, "
    "placeholders or ordinary words. Answer ONLY with a JSON array of strings, [] if none."
)
# Single words are where a small model over-reports ("Claude", "Plan", "Explore"), so
# each one gets a yes/no check in context. Unclear answers keep the mask (fail-closed).
VERIFY_PROMPT = (
    "You check whether a word in a text is used as the name of a person. AI assistants, "
    "models, software, tools, commands, agents, modes, products, companies and places are "
    "not persons. Answer ONLY YES or NO."
)
_CONTEXT = 300  # characters of context on each side for the yes/no check

# Keys whose string values are protocol metadata, never prose worth asking about.
_SKIP_KEYS = frozenset({
    "model", "role", "type", "id", "tool_use_id", "call_id", "signature", "data",
    "media_type", "stop_reason", "status", "object", "encrypted_content",
})
# Names that are never masked: assistant/product names a small model may take for people.
# Override with EXODUS_NAMES_FORWARD (comma-separated; empty string masks everything).
DEFAULT_FORWARD = "Claude,Codex,ChatGPT,Gemini,Copilot,Exodus"
_NAME_WORD = re.compile(r"[^\W\d_](?:[^\W\d_]|['’.\-])*", re.UNICODE)
_ARRAY = re.compile(r"\[.*?\]", re.DOTALL)


class LocalModelFailure(RuntimeError):
    """The local model failed mid-flight; the request must not leave (INV-4)."""


def _looks_like_name(name: str) -> bool:
    words = name.split()
    if not 1 <= len(words) <= 6 or not 2 <= len(name) <= 80:
        return False
    if _OPEN in name or _CLOSE in name or not name[0].isupper():
        return False
    return all(_NAME_WORD.fullmatch(w) for w in words)


def _parse(raw: str) -> list:
    raw = raw.strip()
    for candidate in [raw, *_ARRAY.findall(raw)]:
        try:
            value = json.loads(candidate)
        except json.JSONDecodeError:
            continue
        if isinstance(value, list):
            return value
        if isinstance(value, dict):  # e.g. {"names": [...]} from a JSON-mode model
            lists = [v for v in value.values() if isinstance(v, list)]
            if len(lists) == 1:
                return lists[0]
    raise LocalModelFailure("local model answer is not a JSON array")


def _forward_list() -> set[str]:
    raw = os.getenv("EXODUS_NAMES_FORWARD", DEFAULT_FORWARD)
    return {n.strip() for n in raw.split(",") if n.strip()}


def _accept(proposed: list, text: str) -> list[str]:
    out: list[str] = []
    forward = _forward_list()
    for item in proposed:
        if not isinstance(item, str):
            continue
        name = " ".join(item.split())
        if name in out or name in forward or not _looks_like_name(name) or not _occurs(name, text):
            continue
        out.append(name)
    return out


def _pattern(name: str) -> re.Pattern:
    return re.compile(r"(?<!\w)" + re.escape(name) + r"(?!\w)")


def _occurs(name: str, text: str) -> bool:
    return _pattern(name).search(text) is not None


def _chunks(text: str) -> list[str]:
    if len(text) <= CHUNK:
        return [text]
    chunks, current = [], ""
    for line in text.splitlines(keepends=True):
        while len(line) > CHUNK:  # one huge line: hard split
            if current:
                chunks.append(current)
                current = ""
            chunks.append(line[:CHUNK])
            line = line[CHUNK:]
        if len(current) + len(line) > CHUNK:
            chunks.append(current)
            current = ""
        current += line
    if current:
        chunks.append(current)
    return chunks


def _generate(runtime, system: str, prompt: str) -> str:
    try:
        return runtime.generate(system, prompt)
    except Exception as exc:  # transport / runtime error
        raise LocalModelFailure(f"local model error: {type(exc).__name__}") from exc


def _is_person(name: str, chunk: str, runtime) -> bool:
    m = _pattern(name).search(chunk)
    start = max(0, m.start() - _CONTEXT) if m else 0
    snippet = chunk[start:(m.end() + _CONTEXT) if m else 2 * _CONTEXT]
    answer = _generate(runtime, VERIFY_PROMPT,
                       f"Text:\n{snippet}\n\nIs \"{name}\" used here as the name of a person?")
    return not answer.strip().upper().startswith("NO")


def _ask(chunk: str, runtime) -> list[str]:
    last: Exception | None = None
    for _ in range(2):  # one retry: small models sometimes answer in prose
        try:
            proposed = _accept(_parse(_generate(runtime, SYSTEM_PROMPT, chunk)), chunk)
            break
        except LocalModelFailure as exc:
            if str(exc).startswith("local model error"):
                raise
            last = exc
    else:
        raise LocalModelFailure(str(last))
    return [n for n in proposed if " " in n or _is_person(n, chunk, runtime)]


def find_names(text: str, runtime, cache: DecisionCache | None = None) -> list[str]:
    """Return the accepted person names in ``text``. Raises ``LocalModelFailure``."""
    cache = CACHE if cache is None else cache
    names: list[str] = []
    for chunk in _chunks(text):
        key = "entities:" + cache.key(chunk, runtime, Sensitivity.PUBLIC)
        hit = cache.get(key) if cache.size else None
        if hit is not None:
            found = json.loads(hit[0])
        else:
            found = _ask(chunk, runtime)
            cache.put(key, (json.dumps(found, ensure_ascii=False), "entities"))
        names.extend(n for n in found if n not in names)
    return names


def _worth_asking(text: str) -> bool:
    return any(c.isupper() for c in text) and any(c.isalpha() for c in text)


def texts(obj, key: str | None = None) -> list[str]:
    """Every prose-bearing string leaf of a request body (deduplicated, in order)."""
    out: list[str] = []

    def walk(value, k):
        if isinstance(value, str):
            if k not in _SKIP_KEYS and _worth_asking(value) and value not in out:
                out.append(value)
        elif isinstance(value, list):
            for item in value:
                walk(item, k)
        elif isinstance(value, dict):
            for kk, vv in value.items():
                walk(vv, kk)

    walk(obj, key)
    return out


def extract(body: bytes, runtime) -> list[str] | None:
    """Names found anywhere in a JSON request body.

    Returns ``None`` when the layer is skipped (non-JSON body or model unavailable).
    Raises ``LocalModelFailure`` on a mid-flight failure (INV-4).
    """
    if not body:
        return None
    try:
        obj = json.loads(body)
    except (json.JSONDecodeError, UnicodeDecodeError):
        return None
    if not runtime.available():
        return None
    names: list[str] = []
    for text in texts(obj):
        names.extend(n for n in find_names(text, runtime) if n not in names)
    # Longest first, so "Ana López" wins over a separately listed "Ana".
    return sorted(names, key=len, reverse=True)


def detections(text: str, names: list[str]) -> list[Detection]:
    """Word-boundary occurrences of each accepted name in ``text``."""
    found: list[Detection] = []
    for name in names:
        for m in _pattern(name).finditer(text):
            found.append(Detection(m.start(), m.end(), ENTITY_KIND, "local-model"))
    return found
