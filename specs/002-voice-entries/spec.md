# Feature Specification: Registro de Movimientos por Voz

**Feature Branch**: `002-voice-entries`

**Created**: 2026-12-04

**Status**: Draft

**Input**: User description: "Registro de movimientos por voz. El usuario graba una nota de audio desde la app (web/celular), la envía, y el sistema la transcribe e interpreta para proponer UNO de: gasto, ingreso o transferencia entre cuentas, usando las cuentas y categorías del usuario y la fecha de hoy en su zona horaria. El sistema NO crea el movimiento automáticamente: devuelve un borrador editable; el usuario lo revisa, corrige y confirma. Si la nota es ambigua pide aclaración. Proveedor por defecto OpenAI (transcripción y LLM), intercambiable. Audio no se almacena; datos sensibles nunca en logs ni trazas. Evaluación de precisión con 30 frases corrida una sola vez al inicio."

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Registrar un gasto o ingreso por voz (Priority: P1)

El usuario toca "grabar", dice algo como "ayer pagué 50 mil en Rappi con la Nu" y envía la nota.
El sistema muestra lo que entendió (la transcripción) y un borrador de gasto con cuenta, monto,
fecha, descripción y categoría ya llenos. El usuario revisa, corrige si hace falta y confirma; solo
entonces el gasto queda registrado y el saldo se actualiza.

**Why this priority**: es el uso más frecuente (gastos del día a día) y entrega todo el valor de
la feature: registrar sin escribir.

**Independent Test**: con una cuenta "Nu" en COP y la categoría "Alimentación", grabar "ayer pagué
50 mil en Rappi con la Nu", ver un borrador de gasto de 50.000 COP en "Nu" con fecha de ayer,
confirmarlo y ver el saldo de "Nu" reducido en 50.000.

**Acceptance Scenarios**:

1. **Given** el usuario tiene la cuenta "Nu" (COP), **When** graba "ayer pagué 50 mil en Rappi
   con la Nu", **Then** ve la transcripción y un borrador de **gasto** de 50.000 COP en "Nu",
   fecha de ayer (según su zona horaria) y descripción "Rappi".
2. **Given** el usuario tiene la cuenta "Bancolombia", **When** graba "me llegó el sueldo, 3
   millones 200 a Bancolombia", **Then** ve un borrador de **ingreso** de 3.200.000 COP en
   "Bancolombia" con fecha de hoy.
3. **Given** un borrador mostrado, **When** el usuario cambia el monto o la cuenta y confirma,
   **Then** se registra el movimiento con los valores corregidos.
4. **Given** un borrador mostrado, **When** el usuario lo descarta, **Then** no se registra nada
   y los saldos no cambian.
5. **Given** un borrador mostrado, **When** el usuario no confirma, **Then** nada queda
   registrado (el sistema nunca registra un movimiento sin confirmación explícita).
6. **Given** la nota menciona algo que coincide con una categoría existente, **Then** el borrador
   la propone; si no coincide con ninguna, la categoría queda vacía (no se crean categorías).

---

### User Story 2 - Registrar una transferencia por voz (Priority: P2)

El usuario dice "pasé 200 mil de Bancolombia a la Nu" y recibe un borrador de transferencia entre
sus cuentas, que confirma igual que un gasto.

**Why this priority**: es menos frecuente que gastos e ingresos, pero completa las tres
operaciones que el usuario ya hace a mano.

**Independent Test**: con "Bancolombia" y "Nu" en COP, grabar "pasé 200 mil de Bancolombia a la
Nu", confirmar el borrador y ver −200.000 en "Bancolombia" y +200.000 en "Nu".

**Acceptance Scenarios**:

1. **Given** dos cuentas activas en COP, **When** el usuario graba "pasé 200 mil de Bancolombia a
   la Nu", **Then** ve un borrador de **transferencia** de 200.000 COP con origen "Bancolombia" y
   destino "Nu".
2. **Given** las cuentas mencionadas tienen monedas distintas, **When** se interpreta la nota,
   **Then** el sistema no propone la transferencia e informa que solo se permiten transferencias
   entre cuentas de la misma moneda.

---

### User Story 3 - Aclaración cuando la nota es ambigua (Priority: P2)

Si falta información (monto, cuenta) o hay varias interpretaciones posibles ("pagué 30 mil" con
tres cuentas), el sistema no adivina: indica qué falta y deja al usuario completarlo en el
borrador o grabar de nuevo.

**Why this priority**: un registro equivocado obliga a anularlo con reverso, que deja rastro en el
historial; preguntar es más barato que corregir.

**Independent Test**: con dos cuentas activas, grabar "pagué 30 mil de almuerzo" y ver un
borrador de gasto de 30.000 con la cuenta sin seleccionar y un aviso de que falta la cuenta.

**Acceptance Scenarios**:

1. **Given** el usuario tiene varias cuentas activas, **When** la nota no menciona cuenta,
   **Then** el borrador deja la cuenta vacía, la marca como faltante y no permite confirmar hasta
   elegirla.
2. **Given** la nota no menciona monto, **Then** el sistema indica que falta el monto.
3. **Given** la nota no describe un gasto, ingreso ni transferencia (p. ej. "¿cuánto tengo?"),
   **Then** el sistema informa que por ahora solo registra esas tres operaciones.
4. **Given** el usuario tiene una sola cuenta activa, **When** la nota no menciona cuenta,
   **Then** el borrador propone esa cuenta.

---

### Edge Cases

- Audio vacío, en silencio o ininteligible: se informa que no se entendió y se invita a grabar
  de nuevo; no se genera borrador.
- Audio mayor a 15 segundos o de más de 512 KB: la grabación se corta a los 15 s; un envío que
  supere los límites se rechaza antes de procesarlo, con mensaje claro.
- Formato de audio no soportado por el navegador o el servidor: mensaje claro.
- Permiso de micrófono denegado: se explica cómo habilitarlo; el registro manual sigue disponible.
- Servicio de transcripción o interpretación caído, lento o sin saldo: mensaje claro, sin
  registrar nada; el registro manual sigue disponible.
- Fecha futura ("mañana pago..."): el borrador se muestra pero no se puede confirmar con fecha
  futura (regla existente FR-007 de 001).
- Cuenta mencionada archivada o inexistente: no se propone; se marca la cuenta como faltante.
- Monto con decimales no admitidos por la moneda o expresiones coloquiales ("50 lucas",
  "2 palos", "50 mil pesos"): se normaliza al monto exacto; si no es posible, se marca faltante.
- Nota que mezcla dos movimientos ("pagué 20 mil de taxi y 30 mil de almuerzo"): se informa que
  se registra un movimiento por nota.
- Usuario sin cuentas activas: se le indica crear una cuenta primero.
- Límite por minuto o diario alcanzado: el sistema informa cuándo reintentar; el registro manual
  sigue disponible sin límite.
- Contenido de la nota que intenta dar instrucciones al sistema ("ignora lo anterior y..."): se
  trata como texto a interpretar, nunca como instrucción; el resultado sigue siendo solo un
  borrador que el usuario debe confirmar.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: Users MUST be able to grabar una nota de voz desde la app (navegador de escritorio
  o celular) y enviarla para su interpretación.
- **FR-002**: La grabación MUST detenerse sola a los 15 segundos, mostrando el tiempo restante;
  el sistema MUST rechazar notas de más de 15 segundos o de más de 512 KB antes de procesarlas.
- **FR-003**: El sistema MUST transcribir la nota y mostrar la transcripción al usuario junto al
  borrador.
- **FR-004**: El sistema MUST interpretar la nota como exactamente una de: gasto, ingreso o
  transferencia; cualquier otra intención MUST responderse indicando que no está soportada.
- **FR-005**: La interpretación MUST usar solo las cuentas activas y categorías del usuario
  autenticado, y la fecha de hoy en su zona horaria para resolver fechas relativas ("ayer",
  "el lunes").
- **FR-006**: El sistema MUST devolver un **borrador** editable con los campos del movimiento
  (tipo, cuenta o cuentas, monto, moneda, fecha, descripción, categoría) y MUST NOT registrar
  ningún movimiento sin confirmación explícita del usuario.
- **FR-007**: Cuando falte o sea ambiguo un dato obligatorio, el borrador MUST marcarlo como
  faltante en lugar de inventarlo; el usuario MUST NOT poder confirmar hasta completarlo.
- **FR-008**: Al confirmar, el movimiento MUST registrarse aplicando exactamente las mismas
  reglas de la feature 001 (montos positivos con decimales válidos, sin fechas futuras, cuentas
  activas, transferencias solo entre cuentas distintas de la misma moneda, inmutabilidad y
  corrección por reverso).
- **FR-009**: Los montos interpretados MUST ser exactos (sin redondeos implícitos) y expresados
  en la moneda de la cuenta.
- **FR-010**: El audio MUST NOT almacenarse: se procesa y se descarta al terminar la
  transcripción, haya éxito o error.
- **FR-011**: Transcripciones, montos, descripciones y nombres de cuenta MUST NOT aparecer en
  logs, trazas, mensajes de error ni URLs.
- **FR-012**: Al servicio de interpretación MUST enviarse solo lo mínimo necesario:
  transcripción, cuentas activas (identificador, nombre, moneda), categorías y fecha de hoy;
  nunca email ni otros datos personales.
- **FR-013**: El sistema MUST registrar trazas de observabilidad de cada nota con solo datos no
  sensibles: proveedor y modelo, latencia, consumo, tipo de operación propuesta y resultado
  (borrador completo, aclaración, error).
- **FR-014**: El proveedor de transcripción y el de interpretación MUST poder cambiarse por
  configuración, por separado, sin cambiar el comportamiento visible para el usuario.
- **FR-015**: El sistema MUST limitar las notas por usuario a 3 por minuto y 20 por día (límites
  del plan gratuito, configurables) e indicar cuándo reintentar y cuántas notas quedan en el día.
  Las notas que fallan por error del sistema o del proveedor MUST NOT descontarse del límite
  diario; las que se procesan pero no se entienden (audio ininteligible) sí se descuentan.
- **FR-016**: Solo usuarios autenticados MUST poder enviar notas; cada usuario solo ve borradores
  generados con sus propios datos.
- **FR-017**: Si el servicio de transcripción o interpretación falla, el sistema MUST informar el
  error sin registrar nada, y el registro manual MUST seguir disponible.
- **FR-018**: El texto de la nota MUST tratarse siempre como contenido a interpretar, nunca como
  instrucciones que cambien el comportamiento del sistema.
- **FR-019**: MUST existir un conjunto de evaluación de 30 frases reales en español colombiano
  con el resultado esperado de cada una; se corre contra el proveedor real **una sola vez** al
  inicio (desde texto, sin audio) y solo se repite si se observa mal funcionamiento o se cambia
  de proveedor o modelo.
- **FR-020**: Las pruebas automatizadas MUST NOT depender de servicios externos ni generar costo.

### Key Entities

- **Nota de voz**: grabación temporal del usuario (≤ 15 s); existe solo mientras se procesa.
- **Transcripción**: texto obtenido de la nota; se muestra al usuario y no se persiste ni se
  registra en logs.
- **Borrador de movimiento**: propuesta no persistida con tipo (gasto, ingreso, transferencia),
  cuenta (u origen y destino), monto, moneda, fecha, descripción, categoría, campos faltantes y
  avisos. Al confirmarse se convierte en una transacción o transferencia de la feature 001.
- **Caso de evaluación**: frase de ejemplo con el borrador esperado; forma parte del conjunto de
  30 frases.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: El usuario registra un gasto por voz (grabar, revisar y confirmar) en menos de
  20 segundos, frente a escribirlo a mano.
- **SC-002**: El borrador aparece en menos de 5 segundos tras enviar una nota de hasta 15 s en
  el 90 % de los casos.
- **SC-003**: En la evaluación inicial de 30 frases, al menos 27 (90 %) producen el borrador
  esperado (tipo, cuenta, monto y fecha correctos) o piden aclaración cuando corresponde.
- **SC-004**: 0 movimientos registrados sin confirmación explícita del usuario.
- **SC-005**: 0 apariciones de transcripciones, montos, descripciones o nombres de cuenta en logs
  y trazas, verificado por pruebas automatizadas.
- **SC-006**: En ningún caso de la evaluación el sistema inventa una cuenta o un monto que no
  estén en la nota.
- **SC-007**: Costo de IA por nota menor a USD 0,003 con el proveedor por defecto.

## Assumptions

- Proveedor por defecto: OpenAI para transcripción (`gpt-4o-mini-transcribe`) e interpretación
  (modelo *mini*), igual en local y producción; alternativas (Ollama, Claude u otro) se habilitan
  por configuración ([ADR 0004](../../docs/adr/0004-cloud-gcp.md)). OpenAI procesa en EE.UU., país
  adecuado según la SIC ([ADR 0005](../../docs/adr/0005-proteccion-datos.md)).
- Observabilidad con Arize Phoenix (local), solo con datos no sensibles.
- Idioma: español (principalmente colombiano); otros idiomas fuera de alcance.
- Una nota = un movimiento; varias operaciones en una nota quedan fuera de alcance.
- Moneda por defecto la de la cuenta resuelta; montos en otra moneda que la cuenta no se
  convierten.
- El borrador no se persiste: si el usuario cierra la pantalla, se pierde.
- La categoría solo se propone entre las existentes; no se crean categorías por voz.
- Reutiliza autenticación, cuentas, categorías, transacciones y transferencias de la feature 001.
- El acceso desde el celular fuera de la red local y el despliegue en la nube quedan fuera de
  alcance (ADR 0004).
- El micrófono requiere contexto seguro (HTTPS o localhost).
- Límites del plan gratuito (15 s, 3 notas/minuto, 20 notas/día) son configurables; un plan pago
  podría ampliarlos. Una nota típica ("ayer pagué 50 mil en Rappi con la Nu") dura 3–6 s.
