# Data Model: Despliegue a producción del MVP para usuarios invitados

**Feature**: [spec.md](./spec.md) · **Research**: [research.md](./research.md)

Un solo cambio de esquema (migración `0003_data_consents`, reversible). El resto es
configuración y contenido versionado.

## DataConsent (nueva tabla `data_consents`)

Autorización de tratamiento de datos del titular (FR-015, FR-016).

| Campo | Tipo | Reglas |
|---|---|---|
| `user_id` | UUID, PK, FK → `users.id` `ON DELETE CASCADE` | Una autorización vigente por usuario |
| `policy_version` | string(32) | Igual a la versión vigente al registrarse |
| `accepted_at` | datetime UTC | Reloj inyectado (`Clock`) |

- Se crea en la **misma transacción** que el `User` en `AuthService.register`; si falla una,
  no queda ninguna.
- Dominio: dataclass `DataConsent(user_id, policy_version, accepted_at)` en `domain/users.py`;
  repositorio `uow.consents.add/get`.
- Re-aceptación por cambio de versión: fuera de alcance (la PK por usuario se puede ampliar a
  historial con otra migración si hace falta).
- Usuarios creados antes de 004 (el dueño en local): sin fila. Si se migran sus datos, el
  procedimiento de carga inicial (quickstart V3) crea su fila con la versión vigente.

## Invitación (configuración, no tabla)

- `FINANZAS_INVITED_EMAILS`: lista JSON de emails. Al cargar se normalizan con
  `normalize_email` y se deduplican (`frozenset`).
- Regla: `register(email)` permitido si la lista está vacía y `env != production`, o si
  `normalize_email(email) ∈ lista`.
- Quitar un email no afecta cuentas existentes (solo se consulta al registrar).

## DataPolicy (contenido versionado, no tabla)

Fuente única en `backend/src/finanzas/application/data_policy.py`:

| Campo | Contenido |
|---|---|
| `version` | p. ej. `"1.0"`; constante `CURRENT_POLICY_VERSION` |
| `effective_date` | fecha de vigencia |
| `controller` | `{name, contact}` desde `FINANZAS_DATA_CONTROLLER_NAME` / `_CONTACT` |
| `sections[]` | `{id, title, paragraphs[]}`; ids obligatorios: `responsable`, `finalidades`, `datos`, `voz`, `derechos`, `encargados`, `retencion`, `seguridad`, `cambios` |
| `processors[]` | `{name, purpose, country}`: Google Cloud, Neon, OpenAI, Arize AX |

- Test: la política contiene todas las secciones exigidas (FR-017) y los 4 encargados.
- Cambiar el texto sin cambiar `version` está permitido solo para correcciones de redacción;
  un cambio de fondo sube la versión (documentado en el módulo).

## Settings (nuevas variables)

| Variable | Default | Producción |
|---|---|---|
| `FINANZAS_INVITED_EMAILS` | `[]` (registro abierto) | No vacía (secreto) |
| `FINANZAS_TRUSTED_PROXY_HOPS` | `0` | `1` |
| `FINANZAS_STATIC_DIR` | vacío (no sirve SPA) | `/app/static` |
| `FINANZAS_DATA_CONTROLLER_NAME` | `"Responsable (desarrollo)"` | Obligatoria |
| `FINANZAS_DATA_CONTROLLER_CONTACT` | `"contacto@example.invalid"` | Obligatoria |
| `FINANZAS_OTEL_HEADERS` | vacío | Secreto (`arize-space-id=…,arize-api-key=…` de Arize AX) |

Validación en producción: [research R9](./research.md#r9-validación-de-configuración-al-arrancar-fr-011fr-013).

## Exportación de datos (formato de salida de `ops users export`)

Campos tal como existen en los modelos (`infrastructure/models.py`); montos en unidades menores
(enteros) junto a su moneda, nunca float (constitución I).

```text
{
  "exported_at": "<UTC ISO-8601>",
  "user": {"email", "timezone", "created_at"},
  "consent": {"policy_version", "accepted_at"} | null,
  "accounts": [{"id", "name", "type", "currency", "initial_balance_minor", "status",
                "created_at"}],
  "categories": [{"id", "name", "kind"}],     # solo las propias (user_id = usuario), no las del sistema
  "transactions": [{"id", "account_id", "kind", "amount_minor", "signed_amount_minor",
                    "currency", "transaction_date", "recorded_at", "description",
                    "category_id", "transfer_id", "reverses_id"}],
  "transfers": [{"id", "from_account_id", "to_account_id", "amount_minor",
                 "transaction_date", "recorded_at", "description"}]
}
```

Reglas: solo filas con `user_id` del usuario pedido; incluye movimientos anulados y sus
reversos (`reverses_id`); fechas en ISO-8601 (UTC para `*_at`).

## Eliminación de cuenta

`DELETE FROM users WHERE id = :id` en una transacción: la cascada existente (`ON DELETE
CASCADE` en sesiones, cuentas, categorías propias, movimientos, transferencias, uso de voz) más
la nueva en `data_consents` borra todo. Test de integración en Postgres: los datos de otro
usuario quedan intactos y sus saldos no cambian.
