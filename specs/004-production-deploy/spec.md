# Feature Specification: Despliegue a producción del MVP para usuarios invitados

**Feature Branch**: `feat/004-production-deploy`

**Created**: 2026-12-07

**Status**: Draft

**Input**: User description: "004 despliegue a producción para MVP con 2 usuarios invitados
adicionales. Alcance: (1) infraestructura de despliegue según ADR 0004: GCP Cloud Run
(min-instances=0, max-instances=1 porque los rate limiters son en memoria), Neon Postgres, Secret
Manager, HTTPS, mismo dominio para frontend y API (cookie SameSite=Lax), build estático del
frontend en producción (no el dev server de Vite), migraciones Alembic al desplegar; (2) registro
cerrado: solo emails invitados/allowlist pueden registrarse, para no exponer costos de OpenAI; (3)
configuración de producción validada al arrancar: FINANZAS_ENV=production exige
COOKIE_SECURE=true, VOICE_NOTE_SECRET, CORS con dominio real; (4) IP real del cliente detrás del
proxy de Cloud Run para el rate limit de login (proxy headers / forwarded-allow-ips confiables);
(5) mínimo Ley 1581 (ADR 0005) al abrir a terceros: checkbox de autorización no premarcado en el
registro guardando fecha y versión de la política, política de tratamiento de datos pública y
corta (responsable, finalidades, derechos, contacto, encargados OpenAI/GCP/Neon/Phoenix y países),
exportar y eliminar cuenta (puede ser procedimiento manual documentado inicialmente). Recomendado:
backups programados a Cloud Storage con Cloud Scheduler y restauración probada en Postgres, alerta
de presupuesto GCP y límite de gasto OpenAI, Phoenix con auth o Phoenix Cloud, logs en Cloud
Logging con retención 90 días, reset manual de contraseña documentado."

## Clarifications

### Session 2026-12-07

- Q: ¿Infraestructura como código y en qué repositorio? → A: Terraform en este mismo repo
  (carpeta `infra/`), no en un repo aparte: un solo dueño y producto, y los cambios de app e
  infra van en el mismo PR. Detalles (estado, secretos, imagen) en el plan y ADR 0006.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Usar la app desde cualquier lugar por una dirección segura (Priority: P1)

El dueño y dos personas invitadas abren la app desde el celular o el computador, en cualquier
momento y sin que la Mac del dueño esté encendida, por una dirección web con conexión cifrada.
Inician sesión y usan todo lo que hoy funciona en local: cuentas, movimientos, transferencias,
saldos y registro por voz. La sesión se mantiene entre visitas como en local.

**Why this priority**: es el objetivo de la feature; sin esto no hay MVP en producción.

**Independent Test**: desplegar, abrir la dirección pública desde un celular con datos móviles,
iniciar sesión, registrar un gasto (escrito y por voz) y ver el saldo actualizado; cerrar el
navegador, volver a abrir y seguir con la sesión activa.

**Acceptance Scenarios**:

1. **Given** la app desplegada, **When** un usuario abre la dirección pública, **Then** la
   conexión es cifrada y una solicitud por canal no cifrado se redirige o se rechaza.
2. **Given** un usuario con sesión iniciada, **When** registra un movimiento, **Then** se guarda
   y se ve en su saldo e historial igual que en local.
3. **Given** que nadie ha usado la app por horas, **When** un usuario la abre, **Then** carga y
   permite operar, aunque la primera respuesta tarde unos segundos más.
4. **Given** una nueva versión de la app con cambios en la estructura de datos, **When** se
   despliega, **Then** la base queda actualizada antes de que la nueva versión atienda usuarios y
   ningún dato existente se pierde.
5. **Given** que el dueño ya usaba la app en local, **When** se despliega por primera vez,
   **Then** puede llevar sus datos locales a producción (o empezar vacío, si así lo decide) con un
   procedimiento documentado.

---

### User Story 2 - Solo los invitados pueden crear cuenta (Priority: P1)

El operador (dueño) define qué emails pueden registrarse. Una persona invitada entra a la
dirección pública y crea su cuenta; cualquier otra persona que encuentre la dirección no puede
crear cuenta y, por tanto, no puede generar costos de transcripción e interpretación de voz.

**Why this priority**: la dirección es pública; sin registro cerrado cualquiera consume la cuota
de IA pagada por el dueño y deja datos personales de terceros no previstos.

**Independent Test**: con un email invitado y otro no invitado, intentar registrarse con ambos:
el primero crea la cuenta, el segundo recibe un mensaje claro de que el registro es solo por
invitación y no se crea nada.

**Acceptance Scenarios**:

1. **Given** un email en la lista de invitados, **When** la persona se registra (y acepta la
   política, ver US4), **Then** se crea su cuenta y puede iniciar sesión.
2. **Given** un email que no está en la lista, **When** intenta registrarse, **Then** se rechaza
   con un mensaje "El registro es solo por invitación" y no se crea cuenta.
3. **Given** un email invitado escrito con mayúsculas o espacios distintos, **When** se registra,
   **Then** se reconoce como invitado.
4. **Given** que el operador quita a alguien de la lista, **When** esa persona ya tenía cuenta,
   **Then** su cuenta sigue funcionando (la lista solo controla registros nuevos).

---

### User Story 3 - La app no arranca en producción con una configuración insegura (Priority: P1)

Si al desplegar falta o es insegura alguna configuración crítica (cookie de sesión sin marca de
conexión cifrada, clave de firma de notas de voz ausente o corta, orígenes permitidos que no
corresponden al dominio real, lista de invitados ausente), la app se niega a arrancar y dice qué
falta, en lugar de quedar funcionando de forma insegura.

**Why this priority**: un despliegue mal configurado expone sesiones o abre el registro sin que
nadie lo note; fallar al arrancar es la forma más barata de evitarlo.

**Independent Test**: arrancar en modo producción quitando una configuración crítica a la vez:
cada caso falla al arrancar con un mensaje que nombra la configuración, sin revelar su valor.

**Acceptance Scenarios**:

1. **Given** modo producción sin la marca de cookie segura, **When** la app arranca, **Then**
   falla y nombra la configuración faltante.
2. **Given** modo producción con orígenes permitidos de desarrollo (localhost) o vacíos,
   **When** la app arranca, **Then** falla.
3. **Given** modo producción con toda la configuración correcta, **When** la app arranca,
   **Then** atiende solicitudes normalmente.
4. **Given** modo desarrollo, **When** falta alguna de esas configuraciones, **Then** la app
   arranca igual que hoy (con los valores de desarrollo).

---

### User Story 4 - Autorización de datos y política visible (Ley 1581) (Priority: P1)

Al registrarse, la persona invitada ve un enlace a la Política de Tratamiento de Datos y una
casilla, sin marcar, para autorizar el tratamiento. No puede crear la cuenta sin marcarla. La
app guarda cuándo autorizó y qué versión de la política aceptó. La política se puede leer sin
iniciar sesión e indica quién es el responsable, para qué se usan los datos, los derechos del
titular, cómo contactar al responsable y qué proveedores procesan los datos y en qué países.

**Why this priority**: al abrir la app a terceros deja de aplicar la excepción de uso personal
del ADR 0005; la autorización previa, expresa e informada es obligatoria desde el primer
registro.

**Independent Test**: intentar registrarse sin marcar la casilla (no se permite); marcarla y
registrarse (queda guardada fecha y versión); abrir la política sin sesión y verificar que
contiene todas las secciones exigidas.

**Acceptance Scenarios**:

1. **Given** el formulario de registro, **When** se muestra, **Then** la casilla de autorización
   aparece sin marcar junto a un enlace a la política.
2. **Given** la casilla sin marcar, **When** la persona intenta registrarse, **Then** no se crea
   la cuenta y se indica que debe autorizar el tratamiento.
3. **Given** una cuenta creada con autorización, **When** el operador consulta el registro de
   autorizaciones, **Then** ve la fecha y hora y la versión de la política aceptada.
4. **Given** cualquier visitante sin sesión, **When** abre la política, **Then** la ve completa.
5. **Given** una solicitud de registro que no indica la autorización (p. ej. enviada fuera del
   formulario), **When** llega al servidor, **Then** se rechaza: la regla no depende solo de la
   pantalla.

---

### User Story 5 - Atender derechos del titular y soporte básico (Priority: P2)

Un usuario pide una copia de sus datos, pide eliminar su cuenta u olvida su contraseña. El
operador sigue un procedimiento documentado para cada caso, dentro de los plazos legales, sin
tocar datos de otros usuarios.

**Why this priority**: es obligatorio atender estas solicitudes, pero con 3 usuarios un
procedimiento manual documentado basta; hacerlo en la app puede esperar.

**Independent Test**: en un entorno con dos usuarios, seguir cada procedimiento para uno de
ellos: la exportación contiene solo sus datos, la eliminación borra solo su cuenta y datos, y el
cambio de contraseña le permite entrar con la nueva y cierra sus sesiones abiertas.

**Acceptance Scenarios**:

1. **Given** una solicitud de copia de datos, **When** el operador sigue el procedimiento,
   **Then** obtiene un archivo legible con las cuentas, categorías propias, movimientos y
   transferencias de ese usuario, y de nadie más.
2. **Given** una solicitud de eliminación, **When** el operador sigue el procedimiento, **Then**
   se borran la cuenta, sus sesiones, su autorización y todos sus datos financieros, y los demás
   usuarios no cambian.
3. **Given** un usuario que olvidó su contraseña, **When** el operador sigue el procedimiento,
   **Then** el usuario recibe una contraseña temporal por un canal acordado, sus sesiones previas
   se cierran y la contraseña nunca queda en logs ni en el historial de comandos.

---

### User Story 6 - Operación segura y con costo controlado (Priority: P2)

El dueño duerme tranquilo: hay copias diarias de la base fuera de ella y una restauración
probada; recibe una alerta si el gasto mensual supera lo previsto; el proveedor de IA tiene un
tope de gasto; los logs de producción siguen siendo consultables por 90 días y las trazas por 15 (plan gratis de Phoenix Cloud, ver research R17), sin
datos sensibles, y la herramienta de trazas no es accesible sin autenticación.

**Why this priority**: no bloquea que los invitados usen la app el primer día, pero sin esto un
error o un abuso se descubre tarde o sin forma de recuperarse.

**Independent Test**: forzar una copia programada y restaurarla en una base vacía; comprobar que
la alerta de presupuesto y el tope de IA están configurados; buscar una operación por su código
de referencia en los logs y trazas de producción; abrir la herramienta de trazas sin
credenciales (se rechaza).

**Acceptance Scenarios**:

1. **Given** la app en producción, **When** pasa un día, **Then** existe una copia nueva de la
   base fuera de ella y se conservan al menos las de los últimos 30 días.
2. **Given** una copia, **When** se restaura en una base vacía siguiendo el procedimiento,
   **Then** los saldos de cada cuenta coinciden con los del origen.
3. **Given** un gasto mensual que supera el umbral, **When** ocurre, **Then** el dueño recibe una
   alerta.
4. **Given** un usuario que reporta un error con su código de referencia, **When** el operador lo
   busca, **Then** encuentra la operación en producción con el mismo nivel de detalle que en
   local (feature 003).
5. **Given** la herramienta de trazas de producción, **When** alguien sin credenciales intenta
   abrirla o enviarle trazas, **Then** se rechaza.

---

### User Story 7 - El límite de intentos de login distingue a cada cliente (Priority: P2)

Detrás de la infraestructura en la nube, la app identifica la dirección real de quien intenta
iniciar sesión. Así, alguien que prueba contraseñas contra una cuenta queda bloqueado sin
bloquear a los demás usuarios, y nadie puede evadir el límite inventando su dirección.

**Why this priority**: sin esto el límite se aplica a la dirección de la infraestructura (todos
comparten el mismo contador) o se puede falsificar; afecta seguridad, pero con email en la clave
el riesgo inmediato es acotado.

**Independent Test**: desde dos clientes distintos, agotar los intentos para un email desde el
primero: el segundo aún puede intentar con ese email; enviar una dirección inventada en la
solicitud no reinicia el contador.

**Acceptance Scenarios**:

1. **Given** dos clientes con direcciones distintas, **When** uno agota los intentos para un
   email, **Then** el otro todavía puede intentar iniciar sesión con ese email.
2. **Given** un cliente que agrega una dirección falsa en la solicitud, **When** agota los
   intentos, **Then** sigue bloqueado (solo se confía en la dirección que informa la
   infraestructura propia).

---

### Edge Cases

- Dos personas intentan registrarse con el mismo email invitado: la segunda recibe "ya existe una
  cuenta", como hoy.
- La política de datos cambia de versión: los usuarios existentes conservan registrada la versión
  que aceptaron; cómo se pide re-aceptación queda fuera de esta feature (se documenta).
- Despliegue con una migración que falla: la versión anterior sigue atendiendo y la base no queda
  a medio migrar.
- La base serverless está "dormida": la primera solicitud la despierta; el usuario ve una espera
  y no un error (o, si se agota el tiempo, un mensaje con código de referencia y la opción de
  reintentar).
- El proveedor de IA alcanza el tope de gasto: el registro por voz responde con el mensaje de
  servicio no disponible que ya existe y el resto de la app sigue funcionando.
- Varias solicitudes simultáneas (p. ej. tres usuarios a la vez): se atienden sin que los límites
  por usuario (login, notas de voz) se dupliquen o se pierdan, porque hay una sola instancia.
- Falla la copia programada: el dueño se entera (alerta o registro visible), no pasa en silencio.
- Un invitado elimina su cuenta y luego quiere volver: debe seguir en la lista de invitados para
  registrarse de nuevo y empieza sin datos.

## Requirements *(mandatory)*

### Functional Requirements

**Disponibilidad y despliegue**

- **FR-001**: La app MUST estar disponible en una dirección pública única por conexión cifrada;
  la interfaz y la API MUST compartir el mismo origen, para que la sesión funcione igual que en
  local.
- **FR-002**: La interfaz MUST servirse como archivos ya compilados en producción, no con el
  servidor de desarrollo.
- **FR-003**: Cada despliegue MUST aplicar las migraciones pendientes de la base antes de que la
  nueva versión atienda usuarios; si una migración falla, el despliegue MUST detenerse sin
  reemplazar la versión que estaba atendiendo.
- **FR-004**: La API MUST ejecutarse en una sola instancia a la vez, porque los límites de login
  y de notas de voz se llevan en memoria; MUST poder escalar a cero cuando no hay uso.
- **FR-005**: Los secretos de producción (credenciales de base, clave del proveedor de IA, clave
  de firma de notas de voz) MUST guardarse en el gestor de secretos de la nube y nunca en el
  repositorio ni en la imagen.
- **FR-006**: El despliegue MUST ser repetible: la infraestructura se crea con un procedimiento
  documentado y cada nueva versión se publica con un solo comando, de modo que otra persona con
  acceso pueda desplegar siguiendo la guía.
- **FR-007**: MUST existir un procedimiento documentado para la carga inicial: empezar con la base
  vacía o migrar los datos locales del dueño, verificando que los saldos coinciden.

**Registro cerrado**

- **FR-008**: Solo emails presentes en la lista de invitados MUST poder registrarse; la
  comparación MUST usar el email normalizado (como el resto de la app).
- **FR-009**: Un registro con email no invitado MUST rechazarse con un mensaje genérico ("El
  registro es solo por invitación"), sin crear cuenta y sin registrar el email en logs ni trazas.
- **FR-010**: El operador MUST poder agregar o quitar invitados sin cambiar código; quitar un
  invitado MUST NOT afectar una cuenta ya creada.

**Configuración de producción**

- **FR-011**: En modo producción la app MUST negarse a arrancar si: la cookie de sesión no exige
  conexión cifrada; falta la clave de firma de notas de voz o tiene menos de 32 caracteres; los
  orígenes permitidos están vacíos o incluyen direcciones locales o sin cifrado; o la lista de
  invitados no está configurada.
- **FR-012**: El mensaje de error al no arrancar MUST nombrar la configuración que falla sin
  mostrar su valor.
- **FR-013**: En modo desarrollo y test el comportamiento actual MUST mantenerse.

**Dirección real del cliente**

- **FR-014**: Detrás de la infraestructura de la nube, la app MUST usar la dirección del cliente
  informada por esa infraestructura para el límite de intentos de login, y MUST ignorar
  direcciones informadas por fuentes no confiables.

**Protección de datos (Ley 1581, mínimo para terceros)**

- **FR-015**: El registro MUST incluir una casilla de autorización no premarcada y un enlace a la
  Política de Tratamiento de Datos; el servidor MUST rechazar registros sin autorización.
- **FR-016**: Por cada autorización MUST guardarse el usuario, la fecha y hora (UTC) y la versión
  de la política aceptada; la versión vigente MUST estar definida en un solo lugar.
- **FR-017**: La Política de Tratamiento de Datos MUST ser pública (sin sesión) y contener:
  responsable y contacto; finalidades; datos tratados (incluido que el audio de voz no se guarda
  ni se usa para identificar a la persona); derechos del titular (conocer, actualizar,
  rectificar, suprimir, revocar) y cómo ejercerlos con sus plazos (consultas ≤ 10 días hábiles,
  reclamos ≤ 15); encargados que procesan los datos y sus países; retención de logs y trazas
  (logs 90 días, trazas según el plan del proveedor: 15 días); versión y fecha de vigencia.
- **FR-018**: MUST existir un procedimiento documentado para exportar los datos de un usuario
  (solo los suyos, en un formato legible) y otro para eliminar su cuenta con todos sus datos,
  sesiones y autorización, sin afectar a otros usuarios.
- **FR-019**: MUST existir un procedimiento documentado para restablecer la contraseña de un
  usuario a pedido, que cierre sus sesiones abiertas y no deje la contraseña en logs ni en el
  historial de comandos.
- **FR-020**: Los logs y trazas de producción MUST cumplir las mismas reglas de redacción que en
  local (feature 003): sin montos, descripciones, nombres de cuenta, emails ni transcripciones.

**Operación**

- **FR-021**: MUST generarse una copia diaria automática de la base, guardada fuera de ella, con
  retención mínima de 30 días; una falla de la copia MUST ser visible para el dueño.
- **FR-022**: La restauración de una copia MUST estar probada sobre la base de producción (mismo
  motor) y documentada, verificando que los saldos coinciden.
- **FR-023**: MUST existir una alerta de presupuesto mensual en la nube y un tope de gasto en el
  proveedor de IA.
- **FR-024**: Los logs de producción MUST conservarse 90 días y permitir buscar por código de
  referencia y por usuario seudónimo + hora, como en local.
- **FR-025**: La herramienta de trazas de producción MUST exigir autenticación para consultar y
  para recibir trazas.

### Key Entities

- **Invitación**: email (normalizado) autorizado a crear cuenta. Gestionada por el operador; no
  ligada a la cuenta una vez creada.
- **Autorización de tratamiento de datos**: usuario, fecha y hora de aceptación, versión de la
  política aceptada. Se elimina junto con la cuenta.
- **Política de Tratamiento de Datos**: texto público versionado (versión + fecha de vigencia).
- **Copia de la base**: archivo fechado guardado fuera de la base, con su retención.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: Los 3 usuarios (dueño + 2 invitados) completan registro o inicio de sesión y
  registran al menos un movimiento escrito y uno por voz desde su celular, en su primer intento,
  sin ayuda del dueño más allá de la invitación.
- **SC-002**: Con la app ya activa, las pantallas principales cargan en menos de 2 segundos; tras
  un periodo sin uso, la primera carga tarda menos de 10 segundos y nunca termina en error por
  arranque en frío.
- **SC-003**: El 100 % de los intentos de registro con emails no invitados se rechazan sin crear
  cuenta (verificado con pruebas automáticas y una prueba manual en producción).
- **SC-004**: El 100 % de las configuraciones críticas faltantes o inseguras (FR-011) impiden el
  arranque en modo producción (verificado con pruebas automáticas, una por configuración).
- **SC-005**: El 100 % de las cuentas creadas en producción tienen registrada fecha y versión de
  autorización.
- **SC-006**: Una copia restaurada en una base vacía reproduce exactamente los saldos de todas las
  cuentas del origen, en menos de 30 minutos siguiendo el procedimiento.
- **SC-007**: Una solicitud de exportación, eliminación o cambio de contraseña se resuelve en
  menos de 30 minutos de trabajo del operador siguiendo el procedimiento (muy dentro del plazo
  legal de 10/15 días hábiles).
- **SC-008**: El costo fijo mensual de producción con 3 usuarios es ~USD 0 (menos de USD 1, sin
  contar dominio); el total con uso de voz se mantiene en ~USD 1–2. Si el gasto mensual llega al
  umbral de alerta (USD 5), el dueño recibe aviso antes de superarlo.
- **SC-009**: Un error reportado con código de referencia en producción se encuentra en menos de
  5 minutos.

## Assumptions

- Usuarios: el dueño y 2 invitados de confianza en Colombia; no hay cobro ni suscripción (los
  ítems de suscripción del ADR 0005 siguen fuera de alcance).
- La lista de invitados la gestiona el operador por configuración o por un comando; no hay
  pantalla de administración ni envío de invitaciones por email.
- No hay envío de emails desde la app: el restablecimiento de contraseña, la exportación y la
  eliminación son procedimientos manuales del operador, documentados (la versión en la app queda
  para una feature futura).
- La re-aceptación de la política cuando cambie de versión queda fuera de alcance; esta feature
  solo registra la versión aceptada.
- El responsable del tratamiento es el dueño como persona natural; sus datos de contacto se
  configuran al desplegar y no van en el repositorio si no se desea.
- La plataforma es la del ADR 0004 (GCP serverless en EE.UU., Postgres serverless, proveedor de
  IA en EE.UU.); un dominio propio es opcional si la dirección provista por la nube cumple FR-001.
- La cuenta y datos locales actuales del dueño pueden migrarse o no; se decide al desplegar
  (FR-007).
- Los límites actuales de notas de voz por usuario (3/min, 20/día) se mantienen y, junto con el
  tope de gasto del proveedor, acotan el costo de IA.
- La herramienta de trazas puede ser un servicio administrado o propio; la decisión se toma en el
  plan, siempre con autenticación (FR-025). Retención: la del plan (Phoenix Cloud gratis: 15
  días, verificado 2026-12-07); los logs conservan 90 días y el mismo código de referencia.
- Esto no es asesoría legal; la política se redacta siguiendo el ADR 0005 y se recomienda
  revisarla con un abogado antes de abrir a más usuarios o cobrar.
