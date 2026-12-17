# FIR-01 — Cortafuegos de peticiones

Estado y base: línea base AS-IS del commit `d606523` (2026-12-17), más el delta de CAM-001.
Lectura **a fondo**: `transform/pipeline.py`, `transform/local_pass.py`,
`transform/pseudonymize.py`, `transform/abstract.py`, `classify/sensitivity.py`,
`policy/policy.py`, `proxy/server.py`, `local_model/runtime.py`, `selftest.py`.
**Por estructura**: `classify/detectors.py`, `transform/sse_restore.py`,
`local_model/embedded.py`, `proxy/anthropic_client.py`.

## Fuentes

[pipeline.py](../../src/exodus/transform/pipeline.py) ·
[local_pass.py](../../src/exodus/transform/local_pass.py) ·
[pseudonymize.py](../../src/exodus/transform/pseudonymize.py) ·
[policy.py](../../src/exodus/policy/policy.py) ·
[server.py](../../src/exodus/proxy/server.py) ·
[detectors.py](../../src/exodus/classify/detectors.py)

## Estado actual (antes de CAM-001)

Cada petición pasa por dos capas antes de salir: (1) opcional, con `EXODUS_LOCAL_MODEL=on`,
el modelo local clasifica cada texto de usuario de `messages` (PUBLIC/LOW/MEDIUM/HIGH) y,
desde MEDIUM, lo **reescribe entero** con pérdida; (2) el cortafuegos determinista recorre
todas las cadenas del JSON, detecta 28 tipos por regex/validadores y aplica la acción de
la política (forward / pseudonymize / block). Los marcadores `⟪EXODUS:tipo:n⟫` se
restauran en la respuesta (normal o SSE) con la bóveda de esa petición.

## Requisitos

| ID | Requisito | Estado |
|---|---|---|
| FIR-01-R01 | El cortafuegos determinista recorre todas las cadenas del cuerpo JSON y aplica a cada detección la acción de su nivel según la política; un tipo desconocido es SECRET. | actual |
| FIR-01-R02 | Los valores seudonimizados se sustituyen por marcadores estables por petición y la respuesta se restaura byte a byte, también en SSE. | actual |
| FIR-01-R03 | Un cuerpo no JSON o vacío sale sin tocar. | actual |
| FIR-01-R04 | Con modelo local activo y modo `abstract`, el texto de usuario de `messages` desde MEDIUM se reescribe con pérdida; si el modelo falla a mitad se sustituye por `[EXODUS-BLOCKED:local-model-failure]` (INV-4). | actual; desde CAM-001 solo en modo `abstract` |
| FIR-01-R05 | Si el modelo local no está disponible al arrancar o por petición, la capa local se salta y el cortafuegos determinista sigue actuando. | actual |
| FIR-01-R06 | Las decisiones del modelo local se guardan en una caché LRU en memoria por hash del texto (`EXODUS_LOCAL_CACHE_SIZE`, 4096 por defecto); los fallos no se guardan. | actual |
| FIR-01-R07 | Con modelo local activo y modo `entities` (por defecto), el modelo local localiza nombres de persona en los textos de la petición y cada aparición literal (en límite de palabra) se seudonimiza como `person_name` en todas las cadenas del cuerpo, sin reescribir nada más. Las palabras sueltas pasan una comprobación sí/no en contexto; `EXODUS_NAMES_FORWARD` lista nombres que nunca se enmascaran. | actual desde CAM-001 |
| FIR-01-R08 | En modo `entities`, si el modelo falla a mitad de petición, Exodus no reenvía la petición: responde 503 sin contactar con el proveedor (INV-4). | actual desde CAM-001 |

## Aceptación

Ver [CAM-001](cambios/CAM-001/spec.md) para R07-R08. R01-R03 los cubren
`tests/test_firewall.py`, `tests/test_sse_restore.py` y el selftest.

## Brechas

- 2026-12-17 · **Cerrada por CAM-001** (banco aprobado): antes, los nombres de persona salían en claro en `/v1/messages`,
  `/v1/responses` y `/v1/chat/completions` (banco de fugas de Paradax, cambio 022).
- 2026-12-17 · Sigue abierta solo para el modo `abstract`: la capa local solo mira `messages[].content` de rol
  `user`: no ve `input` de `/v1/responses`, ni `system`, ni el historial del asistente.
- 2026-12-17 · Sin la capa local (o con el modelo caído al arrancar) los nombres no se
  detectan: no hay detector determinista de nombres.
- 2026-12-17 · El modo `entities` solo cubre nombres de persona: direcciones, empresas y
  otros datos de texto libre sin firma salen en claro (lo demuestra el señuelo del control
  negativo del banco de Paradax).
- 2026-12-17 · `mask_text` (servidor MCP) no usa la capa de nombres.
