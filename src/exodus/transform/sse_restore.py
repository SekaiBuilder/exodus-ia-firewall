"""SSE-aware placeholder restoration for streamed Anthropic responses.

The byte-level ``StreamRestorer`` cannot restore a placeholder that the model
emits across several ``content_block_delta`` events (``⟪EXO`` … ``DUS:email:2⟫``),
because SSE framing sits between the halves. This restorer parses events, keeps a
per-block buffer of delta text, restores complete placeholders and holds back a
dangling ``⟪…`` until it closes or the block ends.

Thinking deltas are forwarded untouched: they are signed by the provider and are
sent back verbatim in later turns.
"""
from __future__ import annotations

import codecs
import json

from exodus.transform.pseudonymize import _CLOSE, _OPEN, Vault

_DELTA_KEYS = {"text_delta": "text", "input_json_delta": "partial_json"}
_MAX_HOLD = 96  # a placeholder is far shorter; beyond this it is not one


class SSERestorer:
    def __init__(self, vault: Vault) -> None:
        self.vault = vault
        self._decoder = codecs.getincrementaldecoder("utf-8")()
        self._raw = ""
        self._pending: dict[int, tuple[str, str]] = {}  # index -> (delta type, text)

    # -------------------------------------------------------------- public
    def feed(self, data: bytes) -> bytes:
        self._raw += self._decoder.decode(data).replace("\r\n", "\n")
        out = []
        while "\n\n" in self._raw:
            ev, self._raw = self._raw.split("\n\n", 1)
            out.append(self._event(ev))
        return "".join(out).encode("utf-8")

    def flush(self) -> bytes:
        self._raw += self._decoder.decode(b"", final=True)
        out = [self._event(self._raw)] if self._raw.strip() else []
        self._raw = ""
        for idx in list(self._pending):
            out.append(self._flush_index(idx))
        return "".join(out).encode("utf-8")

    # ------------------------------------------------------------ internals
    def _event(self, ev: str) -> str:
        lines = ev.split("\n")
        data_i = [i for i, ln in enumerate(lines) if ln.startswith("data:")]
        if len(data_i) != 1:
            return self.vault.restore(ev) + "\n\n"
        i = data_i[0]
        payload = lines[i][5:].lstrip()
        try:
            obj = json.loads(payload)
        except json.JSONDecodeError:
            return self.vault.restore(ev) + "\n\n"
        kind = obj.get("type")
        if kind == "content_block_delta":
            delta = obj.get("delta") or {}
            dtype = delta.get("type")
            key = _DELTA_KEYS.get(dtype)
            if key is None:  # thinking / signature / unknown: untouched
                return ev + "\n\n"
            idx = obj.get("index", 0)
            prev = self._pending.pop(idx, (dtype, ""))[1]
            emit = self._release(idx, dtype, prev + delta.get(key, ""))
            if not emit:
                return ""
            delta[key] = emit
            lines[i] = "data: " + json.dumps(obj, ensure_ascii=False, separators=(",", ":"))
            return "\n".join(lines) + "\n\n"
        prefix = ""
        if kind == "content_block_stop" and obj.get("index", 0) in self._pending:
            prefix = self._flush_index(obj.get("index", 0))
        if kind == "message_stop":
            prefix += "".join(self._flush_index(k) for k in list(self._pending))
        return prefix + self.vault.restore(ev) + "\n\n"

    def _release(self, idx: int, dtype: str, buf: str) -> str:
        buf = self.vault.restore(buf)
        j = buf.rfind(_OPEN)
        if j != -1 and _CLOSE not in buf[j:] and len(buf) - j < _MAX_HOLD:
            self._pending[idx] = (dtype, buf[j:])
            return buf[:j]
        return buf

    def _flush_index(self, idx: int) -> str:
        dtype, text = self._pending.pop(idx, ("text_delta", ""))
        if not text:
            return ""
        key = _DELTA_KEYS[dtype]
        obj = {"type": "content_block_delta", "index": idx,
               "delta": {"type": dtype, key: self.vault.restore(text)}}
        return ("event: content_block_delta\ndata: "
                + json.dumps(obj, ensure_ascii=False, separators=(",", ":")) + "\n\n")
