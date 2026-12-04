# Changelog

Todos los cambios visibles para el usuario se documentan aquí.
Formato basado en [Keep a Changelog](https://keepachangelog.com/es-ES/1.1.0/);
versionado [SemVer](https://semver.org/lang/es/).

## [Unreleased]

## [0.1.0] - 2026-12-04

Primera versión: registro de transacciones y saldos por cuenta
([spec 001](specs/001-account-transactions/spec.md)).

### Added

- Registro, inicio y cierre de sesión con email y contraseña; la zona horaria se toma del
  navegador (por defecto `America/Bogota`).
- **Cuentas**: crear con nombre, tipo, moneda y saldo inicial; editar nombre, tipo y moneda
  (la moneda se bloquea cuando la cuenta tiene movimientos); archivar y reactivar. No se
  permiten dos cuentas activas con el mismo nombre.
- **Ingresos y gastos**: monto, fecha (hoy por defecto, nunca futura), descripción y categoría
  opcional. Categorías predefinidas (Alimentación, Transporte, Vivienda, Servicios, Salud,
  Entretenimiento, Salario, Otros) y propias, que se pueden crear desde el formulario.
- **Anular** un movimiento: se crea un reverso enlazado; el original queda marcado como anulado
  y ambos siguen visibles.
- **Transferencias** entre cuentas propias de la misma moneda, en una sola operación; no cuentan
  como ingreso ni gasto y se pueden anular completas.
- **Resumen** con el saldo de cada cuenta activa y totales por moneda (sin mezclar monedas).
- **Historial** por cuenta, del más reciente al más antiguo, con saldo después de cada
  movimiento, filtro por fechas, saldo al cierre del período, carga progresiva y consulta del
  saldo a cualquier fecha.
- Monedas soportadas: COP, USD, EUR, MXN y JPY.
- Script de backup y restauración de la base (`backend/scripts/backup.sh`).

### Security

- Contraseñas con Argon2id; sesión en cookie `HttpOnly` con protección CSRF y límite de intentos
  de inicio de sesión.
- Cada usuario solo ve sus propios datos.
- Los logs no registran datos personales ni montos.
