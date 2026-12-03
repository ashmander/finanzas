## Resumen

<!-- Qué cambia y por qué. Enlaza la spec/tarea (p. ej. specs/001-.../tasks.md T0xx). -->

## Checklist de la constitución

- [ ] **I. Integridad financiera**: dinero en `Decimal`/unidades menores con moneda; sin float; transacciones inmutables; UTC
- [ ] **II. Test-first**: tests escritos antes y vistos fallar; test de regresión para bugs; cobertura ≥ 90% dominio / ≥ 80% global
- [ ] **III. Capas**: `domain` sin imports de framework; lógica de negocio fuera de componentes UI
- [ ] **IV. Contrato primero**: cambios de API reflejados en OpenAPI y cliente TS regenerado; errores RFC 9457
- [ ] **V. Seguridad**: sin secretos en el repo; sin datos financieros/personales en logs; endpoints autenticados; aislamiento por usuario
- [ ] **VI. Calidad**: `mypy --strict`, ruff, ESLint, Prettier y `tsc` sin errores
- [ ] **VII. Observabilidad**: errores tipados, logs estructurados, sin `except: pass`
- [ ] **VIII. Simplicidad**: nada fuera de la spec; dependencias nuevas justificadas

## Quality gates

- [ ] CI en verde (lint, types, tests, cobertura, auditoría, build, E2E)
- [ ] `CHANGELOG.md` actualizado si hay cambios visibles para el usuario
- [ ] ADR en `docs/adr/` si hay decisión arquitectónica
- [ ] Commits con Conventional Commits
