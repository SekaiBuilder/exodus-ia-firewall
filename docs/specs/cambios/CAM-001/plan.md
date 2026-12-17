# CAM-001 — Plan

1. `transform/entities.py` (nuevo): prompt, troceado, parseo de la lista JSON, filtro de
   forma y de literalidad, caché (reutiliza `DecisionCache`), recogida de textos del cuerpo.
   Error → `LocalModelFailure`.
2. `transform/pipeline.py`: `sanitize_request_body(body, policy, entities=None)` suma a las
   detecciones regex las apariciones (en límite de palabra) de cada nombre, en todas las
   cadenas; una sola bóveda.
3. `policy/policy.py`: `person_name: HIGH`.
4. `proxy/server.py`: lee `EXODUS_LOCAL_MODE`; en `entities` llama a la extracción en un
   hilo y devuelve 503 si falla; en `abstract`, lo de antes.
5. Pruebas: `tests/test_entities.py` (AC-02..05); suite completa y selftest (AC-06, AC-07).
6. Validación real: banco de Paradax (AC-01) y A/B con Claude Code (AC-08).
7. Docs: README (modo local), `.env.example` si nombra las variables.
