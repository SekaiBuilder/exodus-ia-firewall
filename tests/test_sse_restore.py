import json

from exodus.transform.pseudonymize import Vault
from exodus.transform.sse_restore import SSERestorer


def _ev(name, obj):
    return f"event: {name}\ndata: {json.dumps(obj, ensure_ascii=False)}\n\n"


def _delta(i, text, t="text_delta", key="text"):
    return _ev("content_block_delta", {"type": "content_block_delta", "index": i,
                                       "delta": {"type": t, key: text}})


def _texts(raw: str, key="text"):
    out = []
    for block in raw.split("\n\n"):
        for ln in block.split("\n"):
            if ln.startswith("data:"):
                d = json.loads(ln[5:]).get("delta") or {}
                if key in d:
                    out.append(d[key])
    return "".join(out)


def _vault():
    v = Vault()
    tok = v.placeholder_for("ana@example.com", "email")
    return v, tok


def test_placeholder_split_across_deltas_is_restored():
    v, tok = _vault()
    r = SSERestorer(v)
    stream = (_ev("message_start", {"type": "message_start"})
              + _delta(0, "mail: " + tok[:4]) + _delta(0, tok[4:9]) + _delta(0, tok[9:] + " fin")
              + _ev("content_block_stop", {"type": "content_block_stop", "index": 0}))
    raw = stream.encode()
    out = b"".join(r.feed(raw[i:i + 7]) for i in range(0, len(raw), 7)) + r.flush()
    assert _texts(out.decode()) == "mail: ana@example.com fin"
    assert "⟪" not in out.decode()


def test_tool_json_and_unclosed_flushed_at_block_stop():
    v, tok = _vault()
    r = SSERestorer(v)
    s = (_delta(1, '{"to":"' + tok[:6], "input_json_delta", "partial_json")
         + _delta(1, tok[6:] + '"}', "input_json_delta", "partial_json")
         + _delta(2, "abre ⟪ sin cerrar")
         + _ev("content_block_stop", {"type": "content_block_stop", "index": 2}))
    out = (r.feed(s.encode()) + r.flush()).decode()
    assert _texts(out, "partial_json") == '{"to":"ana@example.com"}'
    assert _texts(out) == "abre ⟪ sin cerrar"


def test_thinking_untouched():
    v, tok = _vault()
    r = SSERestorer(v)
    s = _delta(0, "piensa " + tok, "thinking_delta", "thinking")
    assert tok in r.feed(s.encode()).decode()
