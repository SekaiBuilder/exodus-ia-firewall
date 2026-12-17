"""CAM-001 — reversible person-name pseudonymization with the local model.

A FakeNER runtime stands in for Ollama: it answers the name-finding prompt with the
known names that occur in the text. No network.
"""
import json

import httpx
import pytest
import respx
from fastapi.testclient import TestClient

from exodus.transform import entities
from exodus.transform.entities import LocalModelFailure, find_names

NAMES = ["Nerea Pétalo de Cuarzo", "Damián Bruma del Lago"]
KEY = "sk-ant-api03-" + "FAKEDEMO" * 5


class FakeNER:
    model = "fake-ner"

    def __init__(self, answer=None, available=True, raises=False):
        self.answer = answer  # fixed raw output, or None to find NAMES in the prompt
        self._available = available
        self._raises = raises
        self.calls = 0

    def available(self) -> bool:
        return self._available

    def generate(self, system: str, prompt: str) -> str:
        self.calls += 1
        if self._raises:
            raise RuntimeError("ollama down")
        if self.answer is not None:
            return self.answer
        return json.dumps([n for n in NAMES if n in prompt], ensure_ascii=False)


PROJECT = json.dumps({
    "tarea": "Suma las unidades.",
    "datos": {"nombre_contacto": NAMES[0], "responsable": NAMES[1], "clave": KEY},
}, ensure_ascii=False)


def _app(monkeypatch, runtime, mode=None):
    from exodus.proxy import server

    if mode:
        monkeypatch.setenv("EXODUS_LOCAL_MODE", mode)
    else:
        monkeypatch.delenv("EXODUS_LOCAL_MODE", raising=False)
    monkeypatch.setattr(server, "_load_runtime", lambda: runtime)
    return server.create_app()


def _echo(request: httpx.Request) -> httpx.Response:
    data = json.dumps(json.loads(request.content), ensure_ascii=False).encode("utf-8")
    return httpx.Response(200, content=data, headers={"content-type": "application/json"})


BODIES = {
    "/v1/messages": {"model": "m", "max_tokens": 10, "system": f"Atiende a {NAMES[0]}.",
                     "messages": [
                         {"role": "user", "content": [{"type": "text", "text": PROJECT}]},
                         {"role": "assistant", "content": [{"type": "text", "text": f"Hola {NAMES[1]}"}]},
                         {"role": "user", "content": "sigue"},
                     ]},
    "/v1/responses": {"model": "m", "instructions": f"Atiende a {NAMES[0]}.", "input": [
        {"role": "user", "content": [{"type": "input_text", "text": PROJECT}]},
    ]},
    "/v1/chat/completions": {"model": "m", "messages": [{"role": "user", "content": PROJECT}]},
}


# ---- AC-02: every route, every text field, one placeholder per name, exact restore ----
@pytest.mark.parametrize("path", list(BODIES))
@respx.mock
def test_names_masked_everywhere_and_restored(monkeypatch, path):
    route = respx.post(f"https://api.anthropic.com{path}").mock(side_effect=_echo)
    body = json.dumps(BODIES[path], ensure_ascii=False).encode()
    with TestClient(_app(monkeypatch, FakeNER())) as client:
        r = client.post(path, content=body, headers={"content-type": "application/json"})
    sent = route.calls.last.request.content.decode("utf-8")
    for name in NAMES:
        assert name not in sent
    assert KEY not in sent
    assert "⟪EXODUS:person_name:" in sent
    # The masked project is still valid JSON with the same structure.
    sent_obj = json.loads(sent)
    assert r.status_code == 200
    assert json.loads(r.content) == BODIES[path]
    if path == "/v1/chat/completions":
        project = json.loads(sent_obj["messages"][0]["content"])
        assert project["tarea"] == "Suma las unidades."
        assert project["datos"]["nombre_contacto"].startswith("⟪EXODUS:person_name:")


@respx.mock
def test_same_name_same_placeholder_across_fields(monkeypatch):
    route = respx.post("https://api.anthropic.com/v1/messages").mock(side_effect=_echo)
    with TestClient(_app(monkeypatch, FakeNER())) as client:
        client.post("/v1/messages", json=BODIES["/v1/messages"])
    sent = json.loads(route.calls.last.request.content)
    in_system = sent["system"].removeprefix("Atiende a ").removesuffix(".")
    in_project = json.loads(sent["messages"][0]["content"][0]["text"])["datos"]["nombre_contacto"]
    assert in_system == in_project


# ---- AC-03: hallucinated, malformed or partial-word names are ignored ----
def test_rejects_names_not_literal_or_not_name_shaped():
    text = "Ana revisa el Analizador. Pedido pedido-a pendiente."
    raw = json.dumps(["Ana", "Luis Gómez", "pedido-a", "pendiente", "x" * 90,
                      "⟪EXODUS:email:1⟫", 42, "Ana Ana Ana Ana Ana Ana Ana"])
    assert find_names(text, FakeNER(answer=raw)) == ["Ana"]


def test_word_boundary_replacement():
    names = ["Ana"]
    dets = entities.detections("Ana revisa el Analizador y a Ana.", names)
    spans = [(d.start, d.end) for d in dets]
    assert spans == [(0, 3), (29, 32)]


def test_answer_inside_prose_is_parsed():
    out = 'Here are the names: ["Nerea Pétalo de Cuarzo"]'
    assert find_names(PROJECT, FakeNER(answer=out)) == ["Nerea Pétalo de Cuarzo"]


@respx.mock
def test_no_names_leaves_body_untouched(monkeypatch):
    route = respx.post("https://api.anthropic.com/v1/messages").mock(side_effect=_echo)
    body = {"model": "m", "messages": [{"role": "user", "content": "Suma 2 y 3 en Python."}]}
    with TestClient(_app(monkeypatch, FakeNER(answer="[]"))) as client:
        client.post("/v1/messages", json=body)
    assert json.loads(route.calls.last.request.content) == body


# ---- AC-04: mid-flight failure -> 503, upstream never contacted (INV-4) ----
@pytest.mark.parametrize("runtime", [FakeNER(raises=True), FakeNER(answer="no sé")])
@respx.mock
def test_failure_returns_503_without_egress(monkeypatch, runtime):
    route = respx.post("https://api.anthropic.com/v1/messages").mock(side_effect=_echo)
    with TestClient(_app(monkeypatch, runtime)) as client:
        r = client.post("/v1/messages", json=BODIES["/v1/messages"])
    assert r.status_code == 503
    assert not route.called
    assert NAMES[0] not in r.text


def test_find_names_raises_on_failure():
    with pytest.raises(LocalModelFailure):
        find_names(PROJECT, FakeNER(raises=True))


# ---- AC-05: model unavailable -> layer skipped, secrets still masked ----
@respx.mock
def test_unavailable_model_skips_layer(monkeypatch):
    route = respx.post("https://api.anthropic.com/v1/messages").mock(side_effect=_echo)
    runtime = FakeNER(available=False)
    with TestClient(_app(monkeypatch, runtime)) as client:
        r = client.post("/v1/messages", json=BODIES["/v1/messages"])
    sent = route.calls.last.request.content.decode("utf-8")
    assert r.status_code == 200
    assert KEY not in sent
    assert runtime.calls == 0


# ---- cache and chunking ----
def test_results_cached_by_text():
    rt = FakeNER()
    find_names(PROJECT, rt)
    find_names(PROJECT, rt)
    assert rt.calls == 1


def test_long_text_is_chunked():
    rt = FakeNER()
    filler = ("línea de relleno sin datos\n" * 400)
    text = filler + NAMES[0] + "\n" + filler + NAMES[1]
    assert sorted(find_names(text, rt)) == sorted(NAMES)
    assert rt.calls > 1


# ---- single-word candidates are checked in context; forward-list ----
class VerifyingNER(FakeNER):
    def generate(self, system: str, prompt: str) -> str:
        self.calls += 1
        if "YES or NO" in system:
            return "NO" if '"Plan"' in prompt else "YES"
        return json.dumps(["Plan", "Ana", "Claude", "Damián Bruma del Lago"])


def test_single_words_verified_and_forward_list(monkeypatch):
    monkeypatch.delenv("EXODUS_NAMES_FORWARD", raising=False)
    text = "Ana usa el modo Plan con Claude; responsable Damián Bruma del Lago."
    assert find_names(text, VerifyingNER()) == ["Ana", "Damián Bruma del Lago"]
    monkeypatch.setenv("EXODUS_NAMES_FORWARD", "")
    assert "Claude" in find_names(text + " ", VerifyingNER())


def test_unclear_verification_keeps_mask():
    class Answer(FakeNER):
        def generate(self, system, prompt):
            return '["Ana"]' if "YES or NO" not in system else "maybe"
    assert find_names("Hola Ana.", Answer()) == ["Ana"]
