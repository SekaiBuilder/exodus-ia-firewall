# CAM-001 — Tareas

- [x] T1 Pruebas `tests/test_entities.py` (AC-02..AC-05); fallaban sin el código (módulo ausente).
- [x] T2 `entities.py` + cableado en `pipeline.py`, `policy.py`, `server.py`.
- [x] T3 Suite completa y selftest (AC-06, AC-07).
- [x] T4 Banco de Paradax (AC-01).
- [x] T5 A/B con y sin Exodus (AC-08).
- [x] T6 README, `.env.example`.

## Evidencia

Todo sobre la base `d606523` más los cambios de CAM-001 sin commit, macOS 27.2,
Python 3.14 (`.venv`), Ollama `qwen2.5:7b`, 2026-12-17.

- AC-02..AC-05: `.venv/bin/python -m pytest -q tests/test_entities.py` · correcto, 16 casos.
  Límite: modelo simulado (FakeNER), sin red.
- AC-06, AC-07: `.venv/bin/python -m pytest -q` · correcto, 98 casos, 0 fallos;
  `exodus selftest` · PASS 25/25, 0 fugas. `ruff check` limpio en los archivos de CAM-001
  (quedan 2 avisos previos en `tests/test_local_cache.py`, no tocados).
- AC-01: `cd ~/Proyectos/activos/paradax/local-agent-os && .venv/bin/python -m agent_os.guard --estado <tmp>`
  con `politica-maxima.yaml` y el modelo local activo · `claude: aprobado`, `codex: aprobado`
  en 3 ejecuciones seguidas. Control negativo (`--control-negativo`): falla solo por
  `senuelo_nuevo` (esperado: es un señuelo sin forma detectable). Antes del cambio:
  fuga de `nombre_contacto`, `nombre_responsable` en las tres rutas.
  Límite: estado escrito en un archivo temporal, no en `~/.paradax/guard/estado.json`.
- Medida del extractor (eval ad hoc con `qwen2.5:7b`, 6 textos con nombres en JSON, código,
  comentarios y prosa es/en + 129 textos de una petición real de Claude Code): recall 10/10,
  0 falsos positivos tras la comprobación sí/no y la lista `EXODUS_NAMES_FORWARD`.
  Sin la comprobación, el modelo marcaba «Claude», «Explore» y «Plan». Un prompt más
  estricto probado antes bajaba a recall 0 en el banco: descartado.
- AC-08: misma tarea con `claude -p` (Sonnet), una copia directa y otra con
  `ANTHROPIC_BASE_URL` → Exodus (política máxima, modelo local) · correcto: los cinco
  valores sensibles aparecen las mismas veces en ambas (4/3/1/1/1), 0 `⟪EXODUS` en los
  archivos, constantes intactas, las pruebas generadas pasan en ambas copias (2/2);
  en lo enviado al proveedor 0 apariciones de los valores (registro de inspección,
  borrado después). Límite: el código generado difiere en nombres de test y un docstring
  (no determinismo del modelo, no de Exodus); una sola tarea.

- Producción (2026-12-17, tras `b959aed`): Exodus del Supervisor reiniciado por launchd;
  banco con la ruta por defecto → `~/.paradax/guard/estado.json` claude y codex `aprobado`.
  `claude -p` (Haiku) por `127.0.0.1:8787` sobre la copia del proyecto de prueba · correcto:
  añade `contactos()` usando las constantes, 0 `⟪EXODUS` en el archivo; el log enmascara
  5 `person_name`, 2 `email`, 1 `anthropic_key`, 1 `credit_card` por petición.

## No ejecutado / no comprobado

- Codex real a través de Exodus (solo el banco cubre `/v1/responses` y `/v1/chat/completions`).
- Respuestas SSE reales con nombres partidos entre eventos: cubierto por el restaurador SSE
  existente, no por una prueba nueva.
- Backend embebido (llama.cpp) con este modo.
- Coste: la primera petición de Claude Code tarda ~60-90 s más (unos 130 textos al modelo
  local); después la caché la reduce a los textos nuevos.
