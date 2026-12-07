# Changelog

Todos los cambios visibles para el usuario se documentan aquí.
Formato basado en [Keep a Changelog](https://keepachangelog.com/es-ES/1.1.0/);
versionado [SemVer](https://semver.org/lang/es/).

## [Unreleased]

Registro de movimientos por voz ([spec 002](specs/002-voice-entries/spec.md)) y
trazabilidad y calidad del registro ([spec 003](specs/003-traceability-voice-quality/spec.md)).

### Security

- Solo el usuario de una nota de voz puede registrar si la confirmó o descartó: el `note_id`
  que recibe el navegador va firmado para su usuario y uno ajeno o alterado responde 404. En
  producción hay que definir `FINANZAS_VOICE_NOTE_SECRET`, de 32 caracteres o más (la app no
  arranca sin ella). Un borrador abierto durante el despliegue de este cambio, o durante un
  cambio de clave, pierde el registro de su resultado (422 o 404); no afecta los movimientos.

### Added (003)

- **Código de referencia en todos los errores** (`Código: 7K3F-9QXA · 3:04 p. m.`): con él se
  encuentra la operación en los logs y en Phoenix. Si no hubo conexión, la app lo dice y da un
  código que confirma que la operación no llegó.
- Cada operación deja una línea de log y una traza con usuario seudónimo, operación, resultado,
  código de error y dónde falló, sin datos financieros ni personales.
- **Grabador por voz**: botón **Cancelar** mientras graba; no envía grabaciones de menos de 1 s
  ni silenciosas ("No escuché nada"); al llegar a 15 s pregunta **Enviar** o **Descartar** en
  vez de enviar sola. Nada de eso gasta notas del día.
- Interpretación: "transferí X a Juan" se registra como **gasto** (una transferencia es solo
  entre cuentas propias), y reconoce la cuenta aunque la transcripción escriba mal su nombre
  ("Nube" por "Nu"), pidiendo aclaración si hay dos parecidas.
- Calidad de la voz: trazas con versión de modelos e instrucciones, costo por nota en Phoenix,
  campos que el usuario corrigió al confirmar y un reporte de deriva
  (`python -m evals.voice.drift_report`).
- Phoenix con versión fija y retención de 90 días; logs del backend con rotación.

### Changed (003)

- Transcripción con **`gpt-transcribe`** (reemplaza a `gpt-4o-mini-transcribe`, que se retira el
  2027-02-26). Reconoce mejor nombres cortos como "Nu". Costo por nota ~USD 0,0015
  ([evaluación](backend/evals/voice/results/2026-12-07-stt.md)).
- Si la nota nombra solo lo que comparten dos cuentas ("Bancolombia" con "Bancolombia Ahorros"
  y "Bancolombia Corriente"), la cuenta queda por elegir aunque el modelo haya escogido una.

### Added

- **Registro por voz** (página *Voz*): se graba una nota de hasta 15 s y se recibe un
  **borrador** de gasto, ingreso o transferencia con cuenta, monto, fecha, descripción y
  categoría propuestos. Nada se registra hasta que el usuario revisa, corrige y **confirma**;
  la confirmación usa los mismos endpoints que el registro manual.
- Entiende expresiones coloquiales ("50 lucas", "2 palos", "ayer", "el lunes") y usa solo las
  cuentas activas y categorías del usuario.
- **Aclaración**: si falta la cuenta o el monto, el campo queda marcado y no se puede confirmar
  hasta completarlo; con una sola cuenta activa se propone esa. Avisos cuando la nota no es un
  movimiento, describe varios, trae fecha futura o un monto no interpretable.
- **Transferencias por voz** entre cuentas de la misma moneda; aviso si las monedas difieren o
  el origen y el destino son la misma cuenta.
- Límites: 3 notas por minuto y 20 por día (día local del usuario), con el contador visible.
- Proveedor por defecto OpenAI (transcripción + intérprete), intercambiable; con
  `FINANZAS_*_PROVIDER=disabled` la voz queda apagada y el registro manual sigue igual.
- Trazas OpenTelemetry opcionales hacia Arize Phoenix (modelo, latencia, tokens; sin textos).
- `docker compose up --build` levanta PostgreSQL, backend, frontend y Phoenix en local.

### Security

- El audio no se almacena: se transcribe y se descarta, con éxito o error.
- Transcripciones, montos, descripciones y nombres de cuenta nunca aparecen en logs, trazas ni
  mensajes de error. Al intérprete solo van la transcripción, la fecha y nombres de cuentas y
  categorías con referencias cortas (sin IDs ni emails).
- La transcripción se trata como dato, nunca como instrucciones para el intérprete.
- Los tests ignoran `backend/.env`: nunca usan una API key real.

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
