# Changelog

Todos los cambios visibles para el usuario se documentan aquí.
Formato basado en [Keep a Changelog](https://keepachangelog.com/es-ES/1.1.0/);
versionado [SemVer](https://semver.org/lang/es/).

## [Unreleased]

Registro de movimientos por voz ([spec 002](specs/002-voice-entries/spec.md)),
trazabilidad y calidad del registro ([spec 003](specs/003-traceability-voice-quality/spec.md))
y despliegue a producción para usuarios invitados
([spec 004](specs/004-production-deploy/spec.md)).

### Added (004)

- **Producción en GCP**: un solo servicio Cloud Run sirve la app y la API por HTTPS desde la
  misma dirección, con base Neon, secretos en Secret Manager y Terraform en `infra/`. Para
  desplegar: `infra/deploy.sh`, que migra la base antes de publicar y no despliega si la
  migración falla ([infra/README.md](infra/README.md)).
- **Registro solo por invitación**: un email que no está en la lista ve "El registro es solo
  por invitación". Fuera de producción, sin lista, el registro sigue abierto.
- **Autorización de datos (Ley 1581)**: el registro pide marcar una casilla, sin marcar por
  defecto, y guarda la fecha y la versión de la política aceptada.
- **Política de Tratamiento de Datos** pública en `/privacidad`: responsable, finalidades,
  derechos y plazos, proveedores y países, retención.
- Comandos de operador para los derechos del titular: exportar datos, eliminar la cuenta,
  contraseña temporal (`python -m finanzas.ops.users`).
- Copias diarias de la base con alerta si fallan, logs con 90 días de retención, trazas en
  Arize AX (15 días, plan Free; Phoenix Cloud cerró) y alerta de
  presupuesto.

### Changed (004)

- **Incompatible**: `POST /auth/register` exige `accepted_policy_version`. Se mantiene en
  `/api/v1` por la excepción de la constitución 1.1.0 (IV): el único cliente es la app,
  desplegada en la misma imagen.
- La imagen del backend ya no migra al arrancar: lo hace `docker compose` (`command:`) en
  local y un job en producción.

### Security (004)

- En producción la app **no arranca** si la configuración es insegura: cookie sin `Secure`,
  clave de notas de voz débil, orígenes `http://` o locales, sin lista de invitados, SQLite,
  sin responsable de datos o sin key de OpenAI. El error nombra las variables sin mostrar sus
  valores.
- El límite de intentos de login usa la IP real del cliente detrás del proxy, contando desde
  la derecha de `X-Forwarded-For`. Una IP inventada en la solicitud no lo evade.
- Encabezados de seguridad propios para la app (CSP sin `unsafe-inline`, micrófono solo en el
  propio sitio) y HSTS en producción.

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
