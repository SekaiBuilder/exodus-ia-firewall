# Specs de Exodus

Nivel: **mínimo-estándar**. Exodus es un proxy local de privacidad (una superficie HTTP,
sin datos de usuario que conservar). Esta carpeta nace el 2026-12-17 con CAM-001; antes
no había specs. La línea base cubre solo el área que toca CAM-001 (el cortafuegos de
peticiones); el resto queda inventariado sin spec.

Base de la línea base: commit `d606523`, rama `main`, 2026-12-17. Hay un worktree
`wip/readme-y-cli` (commit `0d7ea45`) sin fusionar; no toca `src/exodus/transform/`.

## Índice

| Spec | Qué cubre | Estado |
|---|---|---|
| [cortafuegos.md](cortafuegos.md) | `FIR-01`: pipeline de peticiones, capa local, bóveda y restauración | línea base + CAM-001 |
| [cambios/CAM-001/spec.md](cambios/CAM-001/spec.md) | Nombres de persona reversibles con el modelo local | ver la spec |

Áreas inventariadas, sin spec: atestación y TLS (`attest.py`, `tlsbind.py`, `verify.py`),
auditoría (`audit/`), registro de inspección (`inspectlog.py`), servidor MCP
(`mcp_server.py`), CLI (`cli.py`), selftest (`selftest.py`).

## Contratos (de `docs/threat-model.md` §7, citados tal cual)

- **INV-1:** ningún valor real `SECRET` aparece en lo que sale hacia el proveedor.
- **INV-2:** la bóveda nunca sale en una petición ni en un log.
- **INV-3:** una edición de archivo que da la vuelta reproduce los valores reales byte a byte.
- **INV-4:** si el modelo local falla, lo `HIGH`/`SECRET` se bloquea, nunca se reenvía.

## Registro de cambios

- 2026-12-17 · CAM-001 · nombres de persona reversibles con el modelo local (sustituye
  la abstracción con pérdida como modo por defecto).
