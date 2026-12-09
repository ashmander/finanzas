# Feature Specification: Trazabilidad, depuración y calidad del registro

**Feature Branch**: `feat/003-traceability-voice-quality`

**Created**: 2026-12-06

**Status**: Draft

**Input**: User description: "Feature 003 — Trazabilidad, depuración y calidad del registro (por
voz y general). Que cuando un usuario reporte 'la app funciona mal: guardé una transferencia a las
3 pm y salió error', el operador pueda ir a Phoenix o a los logs de Docker y encontrar ESA
operación (por usuario seudónimo + hora + tipo de acción, o por un código de referencia que la app
muestra en el mensaje de error) y ver qué pasó, sin exponer datos financieros ni personales. Cubre
todas las operaciones. En notas de voz: qué se detectó, qué se interpretó y si se interpretó bien
(feedback por campo al confirmar, tasa de corrección como señal de deriva). Versionar modelos,
prompt y esquema en las trazas; costo visible. Arreglos de interpretación ('transferí a
[tercero]' es gasto; nombres de cuenta cortos). Botón Cancelar y detección de silencio en el
navegador. Migrar el modelo de transcripción antes de su retiro. No incluido: guardar
transcripciones."

## Clarifications

### Session 2026-12-06

- Q: ¿Fallos del cliente sin respuesta del servidor? → A: se muestran con un código generado en
  el navegador y la hora; no se envían al servidor.
- Q: ¿Retención de logs y trazas? → A: 90 días.
- Q: ¿Reconocer "Nu" cuando se transcribe "Nube" es una regla fija? → A: no, es genérica: se
  compara con las cuentas del usuario y el contexto, sin equivalencias por nombre.
- Q: ¿Qué pasa al llegar a 15 s? → A: se detiene sin enviar; el usuario elige Enviar o Descartar.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Encontrar y diagnosticar una operación reportada por un usuario (Priority: P1)

Un usuario escribe: "guardé una transferencia como a las 3 pm y salió error". El operador abre la
herramienta de trazas o los logs y, filtrando por ese usuario (identificador seudónimo; desde la
004 solo en los logs), la franja horaria y el tipo de operación, o directamente por el **código
de referencia** que el usuario vio
en el mensaje de error, encuentra esa operación y ve: qué operación era, cuándo ocurrió, cuánto
tardó, en qué paso falló, el código de error de dominio (p. ej. "cuenta archivada", "moneda
distinta") o, si fue un fallo inesperado, el tipo de excepción y dónde ocurrió. Nada de eso
incluye montos, descripciones, nombres de cuenta ni transcripciones.

**Why this priority**: hoy solo las notas de voz dejan trazas; el resto deja una línea por request
sin usuario ni motivo del error, así que un reporte como este no se puede verificar. Es la razón
principal de la feature.

**Independent Test**: provocar una transferencia que falle (p. ej. hacia una cuenta archivada),
anotar el código de referencia que muestra la app y la hora; con solo esos datos (o con el
identificador del usuario y la hora), encontrar la operación en las trazas y en los logs y leer
el código de error `account_archived`, sin ver ningún dato financiero.

**Acceptance Scenarios**:

1. **Given** una operación que falla con un error de negocio, **When** la app muestra el error,
   **Then** el mensaje incluye un código de referencia corto que el usuario puede copiar o
   dictar.
2. **Given** un código de referencia, **When** el operador lo busca en trazas o logs, **Then**
   encuentra exactamente una operación con: tipo de operación, ruta, resultado, código de error,
   duración, hora y usuario seudónimo.
3. **Given** un usuario y una franja horaria (sin código), **When** el operador filtra por ese
   usuario, franja y tipo de operación, **Then** ve todas sus operaciones de esa franja,
   exitosas y fallidas, en orden.
4. **Given** un fallo inesperado (error 500), **When** el operador abre esa operación, **Then**
   ve el tipo de excepción y el paso o componente donde ocurrió; el usuario solo ve un mensaje
   genérico con el código de referencia.
5. **Given** cualquier operación registrada, **Then** ni su traza ni sus logs contienen montos,
   saldos, descripciones, nombres de cuenta o categoría, email, contraseñas, tokens ni
   transcripciones.
6. **Given** una operación con varios pasos (p. ej. una transferencia que lee dos cuentas y
   escribe dos movimientos), **When** el operador la abre en la herramienta de trazas, **Then**
   ve los pasos principales con su duración y cuál falló.

---

### User Story 2 - Saber qué detectó e interpretó una nota de voz (Priority: P1)

El usuario dice "grabé 'pagué 20 mil con la Nu' y me puso otra cuenta". El operador encuentra la
nota y ve, sin el contenido: qué modelo transcribió, duración del audio, número de palabras
transcritas, si fue éxito, silencio o error; qué tipo de movimiento se interpretó, qué campos
quedaron vacíos, qué avisos se dieron, si la cuenta y la categoría se resolvieron a una existente
o no, y con qué versión de modelos, instrucciones y esquema se hizo. Si el usuario corrigió el
borrador al confirmar, ve qué campos cambió (no los valores).

**Why this priority**: es el caso de soporte más probable (la voz es la parte no determinista)
y sin esto no se distingue "transcribió mal" de "interpretó mal".

**Independent Test**: enviar una nota, cambiar la cuenta en el borrador y confirmar; en las
trazas ver la nota con modelo, duración, palabras, tipo interpretado, cuenta resuelta = sí, y la
confirmación enlazada a esa nota con "campos corregidos: cuenta".

**Acceptance Scenarios**:

1. **Given** una nota procesada, **Then** su traza muestra por separado la etapa de
   transcripción (modelo con versión fechada, duración en rango, palabras, resultado) y la de
   interpretación (modelo con versión fechada, versión de instrucciones y de esquema, tipo
   propuesto, campos vacíos, n.º de avisos, cuenta/categoría resueltas sí/no, n.º de cuentas y
   categorías disponibles).
2. **Given** una nota, **Then** su traza muestra tokens y costo estimado de cada etapa de forma
   que la herramienta de trazas los sume.
3. **Given** un borrador de voz confirmado, **When** el usuario cambió algunos campos, **Then**
   queda registrada la lista de campos cambiados (tipo, cuenta, cuenta destino, monto, fecha,
   descripción, categoría) enlazada a la nota original, sin valores.
4. **Given** un borrador de voz confirmado sin cambios, **Then** queda registrado "0 campos
   corregidos".
5. **Given** un borrador descartado, **Then** queda registrado como descartado, enlazado a la
   nota.
6. **Given** la traza de una nota, **Then** también registra navegador y formato de audio, para
   detectar problemas propios de un dispositivo.

---

### User Story 3 - Vigilar la deriva de la calidad de la voz (Priority: P2)

El operador revisa periódicamente la tasa de corrección por campo (p. ej. "la cuenta se corrige
en el 25 % de las notas esta semana, antes 5 %"). Si sube, compara por versión de modelo o de
instrucciones para ver si coincide con un cambio, y solo entonces repite la evaluación de 30
frases (ahora ampliada).

**Why this priority**: es la señal de que el proveedor cambió algo o de que las instrucciones
empeoraron, pero solo es útil cuando ya existe la trazabilidad de US2.

**Independent Test**: con varias notas confirmadas con y sin correcciones, obtener en la
herramienta de trazas la tasa de corrección por campo de un periodo, agrupada por versión.

**Acceptance Scenarios**:

1. **Given** notas confirmadas en un periodo, **Then** el operador puede obtener el porcentaje
   de notas en que se corrigió cada campo, agrupable por versión de modelo y de instrucciones.
2. **Given** una alarma (tasa de corrección alta o un reporte de usuario), **Then** existe un
   procedimiento documentado para repetir la evaluación y compararla con la anterior.

---

### User Story 4 - Interpretar bien transferencias a terceros y cuentas de nombre corto (Priority: P2)

El usuario dice "transferí 80 mil a Juan desde Bancolombia" y obtiene un borrador de **gasto**
(no de transferencia), porque Juan no es una de sus cuentas. Dice "pagué con la Nu" y la cuenta
"Nu" se reconoce aunque la transcripción salga como "Nube" o similar.

**Why this priority**: son los dos errores observados con notas reales en la 002.

**Independent Test**: correr la evaluación ampliada con los nuevos casos y que pasen.

**Acceptance Scenarios**:

1. **Given** "transferí/pasé/envié X a [persona o comercio que no es una cuenta del usuario]",
   **Then** el borrador es un **gasto** en la cuenta mencionada como origen, con el tercero como
   descripción.
2. **Given** "pasé X de [cuenta propia] a [cuenta propia]", **Then** sigue siendo transferencia.
3. **Given** una cuenta de nombre corto ("Nu") y una transcripción con una variante cercana
   ("Nube", "nú"), **Then** el borrador propone esa cuenta, o pide aclaración si hay más de una
   candidata; nunca propone una cuenta inexistente.
4. **Given** otro usuario con una cuenta de nombre distinto (p. ej. "Davi" transcrita como
   "Davis"), **Then** se reconoce igual, sin haber configurado nada para ese nombre (la regla es
   genérica, no una lista de equivalencias).

---

### User Story 5 - No gastar notas en grabaciones inútiles (Priority: P3)

Mientras graba, el usuario se equivoca y toca **Cancelar**: la grabación se descarta y no cuenta
en su límite diario. Si graba sin hablar o suelta el botón casi de inmediato, la app dice "No
escuché nada" sin enviar la nota. Si llega al límite de 15 s, la grabación se detiene pero no se
envía sola: el usuario elige **Enviar** (lo grabado hasta el límite) o **Descartar** (y volver a
grabar más corto).

**Why this priority**: ahorra cuota y costo, pero no bloquea el diagnóstico.

**Independent Test**: grabar y cancelar; grabar 3 s de silencio; grabar menos de 1 s; llegar a 15 s y descartar.
En los cuatro casos la cuota del día no baja y el servidor no recibe ninguna nota.

**Acceptance Scenarios**:

1. **Given** una grabación en curso, **When** el usuario toca Cancelar, **Then** el audio se
   descarta, no se envía y la cuota no cambia.
2. **Given** una grabación cuyo nivel de sonido nunca supera el umbral de voz, **When** termina,
   **Then** no se envía y se muestra "No escuché nada".
3. **Given** una grabación de menos de 1 segundo, **Then** no se envía y se muestra el mismo
   mensaje.
4. **Given** una grabación con voz normal, **Then** se envía como hoy (sin falsos descartes en
   la evaluación de notas reales).
5. **Given** una grabación que llega a 15 s, **When** se detiene, **Then** la app avisa que se
   alcanzó el límite y ofrece **Enviar** o **Descartar**; no envía nada hasta que el usuario
   elija.
6. **Given** ese aviso, **When** el usuario elige Descartar, **Then** no se envía y la cuota no
   cambia; **When** elige Enviar, **Then** se procesa como cualquier nota.

---

### User Story 6 - Migrar el modelo de transcripción antes de su retiro (Priority: P3)

Antes de que el proveedor retire el modelo de transcripción actual, el sistema pasa a un modelo
vigente sin que el usuario note diferencia, y la traza refleja la nueva versión.

**Why this priority**: tiene fecha límite externa (2027-02-26, por confirmar) pero es un cambio
de configuración acotado.

**Independent Test**: tras el cambio, repetir la evaluación con audio real y comparar con la
anterior; las trazas muestran el nuevo modelo.

**Acceptance Scenarios**:

1. **Given** el nuevo modelo configurado, **Then** la evaluación con notas reales no empeora
   respecto a la anterior y el costo por nota sigue bajo el tope de la 002.

---

### Edge Cases

- El usuario no tiene el código de referencia (cerró el mensaje): se busca por usuario + franja
  horaria + tipo de operación.
- El usuario solo da su email: el operador obtiene su identificador seudónimo consultando la base
  de datos; el email nunca se usa como filtro en trazas ni logs.
- El error ocurrió antes de llegar al servidor (sin conexión, el servidor no respondió): la app
  lo indica con un código del navegador (FR-006). Si el operador no encuentra ese código en los
  registros, confirma que la operación nunca llegó y que no se guardó nada.
- El servicio de trazas está caído o no configurado: la app funciona igual y los logs siguen
  teniendo la información para diagnosticar.
- Dos operaciones a la misma hora del mismo usuario: cada una tiene su propio código y se
  distinguen por tipo y resultado.
- Peticiones sin sesión (login fallido, registro): se trazan sin usuario; nunca se registra el
  email intentado.
- Un borrador de voz se confirma después de perder el enlace con la nota (recarga u otra
  sesión): la confirmación funciona igual, pero no se registra su resultado. Es mejor no tener
  métrica que tener una falsa.
- Ruido de fondo que supera el umbral sin voz: se envía (la 002 ya devuelve "no se entendió").
- Navegador sin soporte para medir el nivel de audio: se omite la detección de silencio y se
  envía como hoy.

## Requirements *(mandatory)*

### Functional Requirements

**Trazabilidad general**

- **FR-001**: Cada operación que llega al servidor MUST tener un código de referencia único,
  presente en todos sus logs y en su traza, y devuelto al cliente.
- **FR-002**: Todo mensaje de error que la app muestre al usuario (de negocio, de validación,
  inesperado, de límite o del proveedor) MUST incluir el código de referencia en un formato corto
  que se pueda leer o copiar.
- **FR-003**: Cada operación MUST registrar en logs y trazas: código de referencia, usuario
  seudónimo (identificador interno, nunca email ni nombre) cuando hay sesión, tipo de operación
  legible (p. ej. "crear transferencia", "archivar cuenta", "confirmar nota"), ruta, resultado
  (éxito / error de negocio / error inesperado), código de error de dominio cuando aplique,
  estado HTTP y duración.
- **FR-004**: Los errores inesperados MUST registrar tipo de excepción y traza de pila en logs y
  marcar la operación como fallida en la herramienta de trazas; los datos sensibles MUST NOT
  aparecer en los mensajes ni en la pila registrada.
- **FR-005**: Las operaciones de escritura (cuentas, categorías, movimientos, transferencias,
  anulaciones, notas de voz, confirmaciones) MUST mostrar en la traza sus pasos principales
  (validación, lectura, escritura, llamadas a proveedores) con duración y resultado de cada
  uno.
- **FR-006**: Los fallos que ocurren en el cliente sin respuesta del servidor (sin conexión,
  tiempo agotado) MUST mostrarse al usuario con un código generado en el navegador, la hora y el
  aviso de que la operación no llegó al servidor; no se envían al servidor ni se registran.
- **FR-007**: El operador MUST poder encontrar operaciones filtrando por código de referencia, por
  usuario seudónimo, por franja horaria y por tipo de operación, tanto en la herramienta de
  trazas como en los logs. *Enmienda 004 (T074)*: el filtro por usuario seudónimo queda solo en
  los logs; las trazas ya no llevan `user.id` y se abren por el código de referencia.
- **FR-008**: Si la herramienta de trazas no está disponible, la app MUST seguir funcionando y
  los logs MUST contener suficiente información (FR-003, FR-004) para diagnosticar.
- **FR-009**: Las reglas de privacidad existentes (constitución V, ADR 0005, FR-011 de la 002)
  MUST aplicar a todo lo nuevo: sin montos, saldos, descripciones, nombres de cuenta o categoría,
  email, credenciales, tokens ni transcripciones en logs, trazas, mensajes de error ni URLs.
- **FR-010**: Las trazas MUST conservarse 90 días y borrarse después. Los logs MUST
  rotarse para que, con el uso esperado, no superen aproximadamente 90 días en local; al
  desplegar en la nube, su retención MUST ser exactamente 90 días.

**Calidad de la voz**

- **FR-011**: La traza de cada nota MUST registrar, en etapas separadas de transcripción e
  interpretación: proveedor, modelo con versión fechada, versión de instrucciones y de esquema,
  tokens y costo estimado en un formato que la herramienta de trazas reconozca, navegador y
  formato de audio, rango de duración, número de palabras transcritas, número de cuentas y
  categorías disponibles, tipo propuesto, campos vacíos, número de avisos, cuenta/categoría
  resueltas (sí/no) y resultado.
- **FR-012**: Al confirmar o descartar un borrador de voz, el sistema MUST registrar el resultado
  enlazado a la nota original: descartado, o confirmado con la lista de campos cambiados
  respecto al borrador (sin valores).
- **FR-013**: El operador MUST poder obtener la tasa de corrección por campo en un periodo,
  agrupable por versión de modelo y de instrucciones.
- **FR-014**: MUST existir un procedimiento documentado para repetir la evaluación ante una
  alarma (subida de la tasa de corrección, reporte de usuario o cambio de modelo) y comparar
  con el resultado anterior; no se repite de forma periódica.
- **FR-015**: Una nota que diga que se transfirió, pasó o envió dinero a alguien o algo que no
  es una cuenta del usuario MUST interpretarse como gasto; la transferencia queda solo para
  movimientos entre cuentas propias.
- **FR-016**: El sistema MUST reconocer una cuenta del usuario aunque la transcripción traiga
  una variante cercana de su nombre ("Nube" o "nú" por "Nu"), comparando con la lista de cuentas
  de ese usuario y el contexto de la frase. La regla MUST ser genérica (sirve para cualquier
  nombre de cuenta, de cualquier usuario), sin equivalencias fijas por nombre. Con varias
  candidatas pide aclaración; sin ninguna cercana deja la cuenta vacía; nunca propone una cuenta
  inexistente.
- **FR-017**: El conjunto de evaluación MUST ampliarse con casos de FR-015 y FR-016 (al menos 5
  de cada uno).

**Grabación**

- **FR-018**: Durante la grabación MUST existir un botón Cancelar que descarte el audio sin
  enviarlo ni descontar cuota.
- **FR-019**: Al alcanzar los 15 segundos, la grabación MUST detenerse sin enviarse; la app
  MUST ofrecer Enviar o Descartar, y solo Enviar consume cuota. (Reemplaza el envío automático
  al límite de la 002, FR-002.)
- **FR-020**: Una grabación de menos de 1 segundo, o cuyo nivel de sonido nunca supere el
  umbral de voz, MUST NOT enviarse; la app muestra "No escuché nada" y la cuota no cambia.

**Proveedor**

- **FR-021**: El modelo de transcripción MUST migrarse a uno vigente antes de la fecha de retiro
  del actual, verificando con la evaluación que la calidad no empeora y el costo sigue bajo el
  tope de la 002 (SC-007).

### Key Entities

- **Operación**: una petición del usuario al sistema; tiene código de referencia, usuario
  seudónimo, tipo, ruta, resultado, código de error, duración y hora. No se persiste en la base
  de datos: vive en logs y trazas.
- **Código de referencia**: identificador corto y único de una operación, visible para el
  usuario en los errores.
- **Paso**: parte de una operación (validación, lectura, escritura, llamada a proveedor) con su
  duración y resultado.
- **Resultado de borrador**: confirmación o descarte de un borrador de voz, enlazado a la nota,
  con la lista de campos corregidos.
- **Versión de interpretación**: combinación de modelos (con versión fechada), instrucciones y
  esquema con la que se procesó una nota.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: Con un código de referencia, el operador encuentra la operación y su causa en menos
  de 2 minutos; con usuario + franja de 1 hora + tipo, en menos de 5 minutos.
- **SC-002**: El 100 % de los errores mostrados al usuario incluyen código de referencia.
- **SC-003**: El 100 % de las operaciones fallidas tienen en su registro el código de error de
  dominio o el tipo de excepción.
- **SC-004**: 0 apariciones de montos, saldos, descripciones, nombres de cuenta o categoría,
  email, credenciales o transcripciones en logs y trazas, verificado por pruebas automatizadas
  sobre todas las operaciones.
- **SC-005**: Para cualquier nota, el operador distingue si el problema fue de transcripción
  (silencio, pocas palabras, error del proveedor) o de interpretación (tipo, campos vacíos,
  cuenta no resuelta) sin ver su contenido.
- **SC-006**: Con conexión normal, al menos el 95 % de los borradores de voz confirmados o
  descartados quedan enlazados a su nota con la lista de campos corregidos (el registro es
  telemetría: si falla, no se bloquea al usuario).
- **SC-007**: En la evaluación ampliada, los casos de transferencia a terceros y de cuentas de
  nombre corto pasan en al menos 90 %, sin bajar el resultado de los 30 casos originales.
- **SC-008**: 0 notas enviadas al servidor tras Cancelar, silencio, duración < 1 s o Descartar
  al límite de 15 s.
- **SC-009**: Registrar la trazabilidad no hace perceptiblemente más lenta la app (cada
  operación tarda como mucho 2 ms más en promedio; redefinido 2026-12-07 desde "≤ 5 %",
  porque con operaciones de ~4 ms el umbral relativo exigía < 0,2 ms, por debajo de lo perceptible).

## Assumptions

- El operador es el propio desarrollador; tiene acceso a los logs del contenedor, a la
  herramienta de trazas local y a la base de datos para pasar de email a identificador.
- "Usuario seudónimo" es el identificador interno del usuario; se considera dato seudonimizado
  aceptable bajo ADR 0005 porque solo se resuelve a una persona con acceso a la base de datos.
- Los logs y trazas siguen siendo locales (Docker). La retención de 90 días (FR-010) cubre
  reportes recientes y deja historial suficiente para ver la deriva.
- La tasa de corrección se consulta en la herramienta de trazas; no se construye un panel
  propio.
- Lectura de solo consulta (listar, ver saldos) también se traza, con menos detalle de pasos.
- El umbral de voz y la duración mínima son configurables y se calibran con notas reales.
- La fecha de retiro del modelo (2027-02-26) está por confirmar con el proveedor.
- Fuera de alcance: guardar transcripciones (ni enmascaradas ni con consentimiento), alertas
  automáticas, paneles propios, trazas de usuario en el navegador más allá de FR-006.
