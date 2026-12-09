# ADR 0005: Protección de datos personales (Ley 1581 de 2012)

- **Estado**: Aceptado (ítems marcados: cumplidos en las features 002–004)
- **Fecha**: 2026-12-04
- **Relacionado**: [ADR 0003](0003-session-auth.md), [ADR 0004](0004-cloud-gcp.md)

> Esto no es asesoría legal. Validar con un abogado de datos y consumo antes de abrir la app a
> terceros o cobrar suscripción.

## Contexto

La app trata datos personales y financieros de personas en Colombia. Aplican la **Ley 1581 de
2012** (Habeas Data) y el Decreto 1377 de 2013 (compilado en el Decreto 1074 de 2015), con la
**SIC** como autoridad. La feature 002 agrega audio de voz y envía texto a un proveedor de IA
en el exterior (OpenAI, EE.UU.). Al cobrar suscripción aplican además el Estatuto del
Consumidor (Ley 1480 de 2011) y obligaciones tributarias (DIAN).

## Decisión

Cumplir el siguiente checklist. Lo marcado **[uso personal]** puede esperar mientras el único
usuario sea el dueño; todo lo demás aplica desde el primer despliegue.

### Habeas Data (Ley 1581)

- [x] **Autorización** previa, expresa e informada en el registro (checkbox no premarcado),
      guardando fecha y versión de la política aceptada. *Hecho en 004* (`data_consents`).
- [x] **Política de Tratamiento de Datos** pública: responsable, finalidades, derechos, canal
      de contacto, proveedores (encargados) y países. *Hecho en 004* (`/privacidad`, versionada;
      revisar con un abogado antes de abrir a más usuarios).
- [x] **Derechos del titular**: conocer, actualizar, rectificar, suprimir y revocar. Exportar
      datos y eliminar cuenta; consultas en ≤ 10 días hábiles, reclamos en ≤ 15. *Hecho en 004*
      con procedimientos del operador (`python -m finanzas.ops.users`, infra/README.md); desde
      la app queda para una feature futura.
- [ ] **Transmisión internacional** (GCP, Neon, OpenAI y Arize AX procesan por cuenta de la app):
      listarlos en la política y tener una base para cada transmisión: el DPA del proveedor como
      contrato de transmisión (GCP, Neon, OpenAI) o, sin DPA, la autorización expresa del
      titular (Arize AX).
      *004*: listados en la política; aceptar los DPA es tarea manual (infra/README.md › DPA).
      Google Cloud y Neon: DPA por referencia en sus términos; OpenAI: firmado (2026-12-08).
      **Arize AX sin DPA** (el plan Free no lo ofrece y se decide no pedirlo): a Arize solo van
      datos técnicos sin identificador de usuario (`user.id` retirado de los spans); el código
      de referencia por operación es seudónimo (cruza con los logs). La transmisión se basa en
      la autorización expresa del titular, declarada en la política 1.1 con la lista de datos.
- [ ] **Transferencias** solo a países adecuados según la SIC (EE.UU. lo es; verificar la lista
      vigente). No usar proveedores que procesen en países no adecuados (p. ej. DeepSeek API
      oficial, China) sin autorización expresa.
- [x] **Audio de voz**: no se almacena; se transcribe y se descarta. Como la voz puede ser dato
      biométrico (sensible) si identifica a la persona, no se usa para identificar y se declara
      en la política. *Hecho en 002* (con test); declararlo queda con la política de datos.
- [ ] **Seguridad**: cifrado en tránsito (HTTPS) y reposo (proveedor), sesiones según ADR 0003,
      logs y trazas sin datos financieros ni transcripciones, backups probados.
      *Hecho en 002*: redacción de logs y trazas (con tests), backups probados. *Pendiente*:
      HTTPS y cifrado en reposo, al desplegar (ADR 0004). *Hecho en 004*: HTTPS con
      HSTS (Cloud Run), cifrado en reposo de los proveedores, copias diarias con restauración
      documentada.
      *Hecho en 003*: telemetría de **todas** las operaciones con lista blanca de campos
      (specs/003-traceability-voice-quality/data-model.md): solo identificador interno del
      usuario (seudónimo), operación, ruta como plantilla, resultado, códigos y versiones; nunca
      montos, saldos, descripciones, nombres de cuenta o categoría, emails, credenciales,
      transcripciones, User-Agent completo ni mensajes de excepciones (las trazas de pila van
      sin líneas de código). Test con datos centinela sobre todas las operaciones. Retención:
      trazas 90 días en Phoenix; logs rotados por tamaño en local (≈ 90 días), 90 días exactos
      al desplegar.
- [x] **Minimización**: al LLM solo se envía lo necesario (transcripción, cuentas, categorías,
      fecha); nada de emails ni otros datos de la cuenta.
- [ ] **Incidentes**: procedimiento para reportar a la SIC y a los titulares.
- [ ] **RNBD** (Registro Nacional de Bases de Datos): solo obligatorio para sociedades con
      activos > 100.000 UVT; revisar al constituir empresa.

### No aplica (hoy)

- **Ley 1266 de 2008** (datos crediticios): la app no reporta a centrales de riesgo.
- **Superfinanciera**: la app no mueve dinero. Reevaluar si se integran bancos (finanzas
  abiertas).

### Suscripción paga (cuando se cobre)

- [ ] Términos y condiciones; precio total con IVA visible antes de pagar.
- [ ] **Derecho de retracto** (5 días hábiles) y reversión del pago (Ley 1480, arts. 47 y 51).
- [ ] Cancelación sencilla de la suscripción.
- [ ] RUT, **facturación electrónica DIAN**, IVA 19 % sobre servicios digitales; evaluar SAS.
- [ ] Pasarela local (Wompi, PayU, Mercado Pago).
- [ ] Términos comerciales de los proveedores de IA permiten uso en producto propio (API, no
      planes de consumidor).

## Consecuencias

- Desplegar en EE.UU. y usar proveedores con DPA mantiene simples las transmisiones.
- Exportar y eliminar cuenta pasa a ser requisito antes de abrir a terceros.
- La elección de proveedor de IA tiene restricción legal, no solo técnica o de costo.
