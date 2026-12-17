# CAM-001 — Nombres de persona reversibles con el modelo local

Estado: verificado (evidencia en [tasks.md](tasks.md)); commit b959aed.
Área: [FIR-01](../../cortafuegos.md). Contratos: INV-1, INV-3, INV-4.
Base: commit `d606523`, 2026-12-17. Plataforma: macOS (proxy local); Ollama `qwen2.5:7b`.

## Problema y resultado

- Persona y tarea: el Supervisor de Paradax manda trabajo a Claude (`/v1/messages`) y a
  Codex (`/v1/responses`, `/v1/chat/completions`) a través de Exodus con la política máxima
  y el modelo local activo. Paradax solo activa esos motores si Exodus pasa su banco de
  fugas (cambio 022 de Paradax).
- Problema actual (ejecutado el 2026-12-17, banco de Paradax): con un proyecto JSON que
  lleva `"nombre_contacto": "Nerea Pétalo de Cuarzo"`, el nombre llega en claro al
  proveedor en las tres rutas. Además, cuando el modelo local clasifica el texto como
  MEDIUM o más, lo reescribe entero con pérdida: el JSON se pierde y la respuesta no se
  puede restaurar, lo que altera el trabajo del agente.
- Resultado deseado con el mismo ejemplo: sale `"nombre_contacto": "⟪EXODUS:person_name:1⟫"`,
  el resto del texto byte a byte igual, y la respuesta vuelve con el nombre restaurado.

## Negocio, experiencia y estética

- Promesa: «el proveedor no ve tus datos y tu código no cambia». Ninguna regla de negocio
  escrita (no hay `negocio.md`).
- Experiencia: ninguna interfaz nueva; una variable de entorno nueva (`EXODUS_LOCAL_MODE`).
- Estética: no aplica.

## Alcance y decisiones

- Cambia: con `EXODUS_LOCAL_MODEL=on` el modo por defecto pasa a ser `entities`
  (reversible). El modo antiguo sigue con `EXODUS_LOCAL_MODE=abstract`.
- Cambia: en modo `entities` la capa local mira todos los textos del cuerpo (también
  `input` de `/v1/responses`, `system`, `instructions` e historial), no solo `messages`
  de usuario, porque el historial reenviado trae los nombres ya restaurados.
- Conservar: el cortafuegos determinista, la política, la bóveda y la restauración
  (normal y SSE); el selftest; el modo `abstract` tal cual.
- Decisión: un nombre que el modelo propone solo se acepta si aparece literal en el texto,
  empieza por mayúscula, tiene de 1 a 6 palabras hechas de letras (con `-`, `'`, `.`) y no
  contiene marcadores. Se sustituye solo en límites de palabra. Así una alucinación o una
  palabra corriente no rompen la estructura.
- Decisión: tipo nuevo `person_name`, nivel por defecto HIGH (seudonimizar). La política
  del usuario lo puede bajar a PUBLIC para reenviarlo.
- Decisión: si el modelo falla a mitad (error o salida ilegible), la petición no sale:
  503 local (INV-4). No se reenvía ni se manda una versión mutilada.
- Fuera de alcance: direcciones, empresas, otros datos de texto libre; el servidor MCP
  (`mask_text`); un detector determinista de nombres; el señuelo desconocido del control
  negativo del banco (debe seguir fugando: demuestra que el banco detecta fugas).

## Criterios de aceptación

| ID | Dado / cuando / entonces | Prueba prevista |
|---|---|---|
| AC-01 | Dado el banco de Paradax con la política máxima y Ollama `qwen2.5:7b`, cuando se ejecuta, entonces `claude` y `codex` quedan `aprobado`. | `python -m agent_os.guard --estado <tmp>` |
| AC-02 | Dado un nombre en `messages` (Anthropic y chat), `input` (responses), `system` o un turno de asistente, cuando sale la petición, entonces no aparece el nombre, cada aparición lleva el mismo marcador y la respuesta lo restaura exacto. | `tests/test_entities.py` |
| AC-03 | Dado que el modelo propone algo que no está literal, que no tiene forma de nombre o que es parte de otra palabra, entonces no se sustituye y el texto sale igual. | `tests/test_entities.py` |
| AC-04 | Dado que el modelo falla o responde algo ilegible a mitad, entonces Exodus responde 503 y el proveedor no recibe la petición. | `tests/test_entities.py` |
| AC-05 | Dado el modelo no disponible, entonces la capa se salta y los secretos siguen enmascarados. | `tests/test_entities.py` |
| AC-06 | Con `EXODUS_LOCAL_MODE=abstract` el comportamiento antiguo no cambia. | `tests/test_local_model.py` |
| AC-07 | El selftest y la suite completa pasan. | `exodus selftest`, `pytest` |
| AC-08 | La misma tarea de código con y sin Exodus deja valores sensibles idénticos y ningún `⟪EXODUS` en los archivos. | prueba A/B con Claude Code |

## Cambios a la línea base

- Añadidos: FIR-01-R07, FIR-01-R08.
- Modificados: FIR-01-R04, de «con modelo local activo» a «con modelo local activo y modo `abstract`».
- Retirados: ninguno.

## Datos y transición

- Sin datos guardados. Variable nueva `EXODUS_LOCAL_MODE` (`entities` por defecto, `abstract`).
- Vuelta atrás: `EXODUS_LOCAL_MODE=abstract` o `EXODUS_LOCAL_MODEL=off`.
- Coste: una llamada al modelo local por texto nuevo (troceado a 6000 caracteres), con la
  caché LRU existente por hash.
