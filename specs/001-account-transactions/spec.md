# Feature Specification: Registro de Transacciones y Saldos por Cuenta

**Feature Branch**: `001-account-transactions`

**Created**: 2026-12-02

**Status**: Draft

**Input**: User description: "registrar transacciones y ver saldos por cuenta"

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Crear cuentas (Priority: P1)

El usuario crea las cuentas donde guarda su dinero (cuenta de ahorros, efectivo, tarjeta de
crédito, billetera digital), indicando nombre, tipo, moneda y saldo inicial. Ve la lista de sus
cuentas.

**Why this priority**: sin cuentas no hay dónde registrar transacciones; es la base de todo.

**Independent Test**: crear una cuenta "Efectivo" en COP con saldo inicial 50.000 y verla
listada con ese saldo.

**Acceptance Scenarios**:

1. **Given** no existen cuentas, **When** el usuario crea "Bancolombia Ahorros" (tipo ahorros,
   COP, saldo inicial 1.200.000), **Then** la cuenta aparece en la lista con saldo 1.200.000 COP.
2. **Given** existe una cuenta "Efectivo", **When** el usuario intenta crear otra cuenta activa
   con el mismo nombre, **Then** el sistema lo rechaza con un mensaje claro.
3. **Given** el usuario crea una cuenta sin saldo inicial, **Then** su saldo es 0.

---

### User Story 2 - Registrar ingresos y gastos (Priority: P1)

El usuario registra una transacción en una cuenta: tipo (ingreso o gasto), monto, fecha,
descripción y categoría opcional. El saldo de la cuenta se actualiza de inmediato.

**Why this priority**: es el valor central del producto; junto con la Historia 1 forma el MVP.

**Independent Test**: sobre una cuenta con saldo 100.000, registrar un gasto de 30.000 y un
ingreso de 10.000; el saldo mostrado debe ser 80.000.

**Acceptance Scenarios**:

1. **Given** una cuenta con saldo 100.000 COP, **When** el usuario registra un gasto de 25.500
   "Mercado", **Then** el saldo pasa a 74.500 COP y la transacción aparece en el historial.
2. **Given** una cuenta, **When** el usuario registra un ingreso de 3.000.000 "Salario",
   **Then** el saldo aumenta en 3.000.000.
3. **Given** el formulario de transacción, **When** el usuario ingresa monto 0, negativo, vacío
   o con más decimales de los que admite la moneda, **Then** el sistema rechaza el registro e
   indica el error.
4. **Given** una transacción registrada por error, **When** el usuario la anula, **Then** se
   genera un registro de reverso, el saldo vuelve al valor previo y ambas quedan visibles en el
   historial marcadas como anulada/reverso.

---

### User Story 3 - Ver saldos e historial por cuenta (Priority: P2)

El usuario ve un resumen con el saldo actual de cada cuenta y puede abrir una cuenta para ver
su historial de transacciones, ordenado del más reciente al más antiguo, con filtro por rango
de fechas.

**Why this priority**: permite entender el estado financiero; depende de que existan datos (P1).

**Independent Test**: con 3 cuentas y varias transacciones, el resumen muestra cada saldo
igual a saldo inicial + ingresos − gastos, y el historial lista todas las transacciones.

**Acceptance Scenarios**:

1. **Given** varias cuentas con movimientos, **When** el usuario abre el resumen, **Then** ve
   cada cuenta con su saldo actual y moneda.
2. **Given** una cuenta con 50 transacciones, **When** el usuario filtra por un mes,
   **Then** ve solo las transacciones de ese mes y el saldo al cierre de ese período.
3. **Given** una transacción con fecha pasada registrada hoy, **When** se consulta el
   historial, **Then** aparece ordenada por su fecha de transacción, no por la de registro.

---

### User Story 4 - Transferencias entre cuentas (Priority: P3)

El usuario mueve dinero entre dos cuentas propias (p. ej. retiro del banco a efectivo, pago de
la tarjeta de crédito). La transferencia disminuye el origen y aumenta el destino en una sola
operación, y no cuenta como ingreso ni gasto.

**Why this priority**: muy común en la práctica, pero el MVP funciona registrando gasto e
ingreso por separado.

**Independent Test**: transferir 200.000 de "Banco" (saldo 1.000.000) a "Efectivo" (saldo 0);
resultado 800.000 y 200.000.

**Acceptance Scenarios**:

1. **Given** dos cuentas en la misma moneda, **When** el usuario transfiere 200.000,
   **Then** ambos saldos cambian de forma atómica y la transferencia aparece en ambos historiales.
2. **Given** origen y destino iguales, **When** el usuario intenta transferir, **Then** el
   sistema lo rechaza.
3. **Given** cuentas en monedas distintas, **When** el usuario intenta transferir, **Then** el
   sistema rechaza la operación (fuera de alcance en esta versión).

---

### Edge Cases

- Gasto que deja la cuenta en negativo: se permite (sobregiros, tarjetas de crédito) y el
  saldo negativo se muestra claramente.
- Cuenta de tarjeta de crédito: su saldo representa deuda y puede ser negativo de forma normal.
- Fecha de transacción futura: se rechaza.
- Archivar una cuenta con transacciones: se oculta del resumen pero conserva su historial; no
  admite nuevas transacciones. Las cuentas no se eliminan en esta versión; solo se archivan.
- Anular una transacción ya anulada: se rechaza.
- Montos muy grandes (hasta 999.999.999.999,99) se manejan sin pérdida de precisión.
- Descripción vacía: se permite si hay categoría; descripción máx. 200 caracteres.
- Dos registros simultáneos sobre la misma cuenta: ambos se aplican y el saldo es correcto.

## Requirements *(mandatory)*

### Functional Requirements

**Cuentas**

- **FR-001**: Users MUST be able to crear una cuenta con nombre, tipo (ahorros, corriente,
  efectivo, tarjeta de crédito, billetera digital, otro), moneda y saldo inicial (por defecto 0).
- **FR-002**: El sistema MUST impedir nombres duplicados entre cuentas activas (sin distinguir
  mayúsculas/minúsculas).
- **FR-003**: Users MUST be able to editar nombre y tipo de una cuenta; la moneda NO es
  editable una vez la cuenta tiene transacciones.
- **FR-004**: Users MUST be able to archivar y reactivar cuentas; las cuentas archivadas no
  aceptan transacciones nuevas.

**Transacciones**

- **FR-005**: Users MUST be able to registrar ingresos y gastos con: cuenta, monto positivo,
  fecha (por defecto hoy), descripción y categoría opcional.
- **FR-006**: El sistema MUST validar que el monto sea mayor que cero y respete los decimales
  de la moneda de la cuenta.
- **FR-007**: El sistema MUST rechazar transacciones con fecha futura.
- **FR-008**: Las transacciones registradas MUST NOT poder editarse ni eliminarse; la
  corrección se hace anulándolas, lo que crea un reverso enlazado al original.
- **FR-009**: El sistema MUST ofrecer un conjunto inicial de categorías (Alimentación,
  Transporte, Vivienda, Servicios, Salud, Entretenimiento, Salario, Otros) y permitir crear
  categorías propias.
- **FR-010**: Users MUST be able to transferir entre dos cuentas propias distintas de la misma
  moneda como una operación única y atómica, excluida de los totales de ingresos y gastos.

**Saldos e historial**

- **FR-011**: El saldo de una cuenta MUST ser siempre igual a saldo inicial + ingresos −
  gastos ± transferencias, considerando reversos; sin diferencias de redondeo.
- **FR-012**: Users MUST be able to ver un resumen con todas las cuentas activas, su saldo
  actual y su moneda, con totales agrupados por moneda.
- **FR-013**: Users MUST be able to ver el historial de una cuenta ordenado por fecha de
  transacción descendente, con filtro por rango de fechas, mostrando el saldo resultante tras
  cada movimiento.
- **FR-014**: Users MUST be able to consultar el saldo de una cuenta a una fecha dada.

**Acceso**

- **FR-015**: Solo el usuario autenticado MUST poder ver y registrar sus datos; cada usuario
  ve exclusivamente sus propias cuentas y transacciones.

### Key Entities

- **Cuenta**: lugar donde se guarda o debe dinero. Atributos: nombre, tipo, moneda, saldo
  inicial, estado (activa/archivada), fecha de creación. Su saldo actual se deriva de sus
  transacciones.
- **Transacción**: movimiento de dinero en una cuenta. Atributos: tipo (ingreso, gasto,
  transferencia entrante/saliente, reverso), monto, moneda, fecha de transacción, fecha de
  registro, descripción, categoría, estado (vigente/anulada), referencia a la transacción
  anulada (si es reverso).
- **Transferencia**: agrupa la salida de una cuenta y la entrada en otra como una sola
  operación.
- **Categoría**: clasificación de ingresos/gastos. Atributos: nombre, tipo aplicable
  (ingreso/gasto), predefinida o propia.
- **Usuario**: dueño de cuentas, categorías propias y transacciones.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: Un usuario registra un gasto en menos de 20 segundos desde que abre la aplicación.
- **SC-002**: El 100% de los saldos mostrados coincide exactamente (al centavo) con el cálculo
  manual de saldo inicial + movimientos, en un conjunto de prueba de 10.000 transacciones.
- **SC-003**: El resumen de saldos y el historial de una cuenta con 5.000 transacciones se
  muestran en menos de 1 segundo.
- **SC-004**: El 90% de usuarios nuevos crea su primera cuenta y registra su primera
  transacción sin ayuda en su primer intento.
- **SC-005**: Ninguna transacción anulada desaparece del historial: el 100% de las
  correcciones quedan trazables a su original.

## Assumptions

- Aplicación de uso personal; cada usuario gestiona solo sus propios datos (sin cuentas
  compartidas ni roles en esta versión).
- Moneda por defecto COP; se admiten cuentas en otras monedas (p. ej. USD), pero no hay
  conversión ni total consolidado entre monedas: los totales se muestran por moneda.
- Transferencias entre monedas distintas, transacciones recurrentes, presupuestos, importación
  de extractos bancarios y adjuntos (recibos) quedan fuera de alcance.
- Las fechas de transacción son de día calendario en la zona horaria del usuario, que se
  indica al registrarse (por defecto `America/Bogota`); cambiarla después queda fuera de alcance.
- El mecanismo de autenticación se define en el plan conforme a la constitución.
- Uso desde navegador web en escritorio y móvil.
