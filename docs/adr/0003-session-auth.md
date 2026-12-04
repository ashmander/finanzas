# ADR 0003: Autenticación con sesión server-side y CSRF

- **Estado**: Aceptado
- **Fecha**: 2026-12-02
- **Feature**: [001-account-transactions](../../specs/001-account-transactions/research.md) (R5)

## Contexto

La constitución (Principio V) exige proteger datos financieros personales: sesiones revocables,
ningún secreto accesible desde JavaScript y aislamiento estricto por usuario (FR-015).

## Decisión

- **Credenciales**: email + contraseña (mín. 12 caracteres), hash **Argon2id** (`argon2-cffi`).
  El login con email inexistente verifica un hash señuelo para no revelar qué emails existen.
- **Sesión server-side**: token aleatorio de 256 bits en cookie `HttpOnly`, `SameSite=Lax`,
  `Secure` en producción, `Path=/api`. En la base solo se guarda su **SHA-256**. Expiración de
  14 días, deslizante (se renueva al pasar la mitad).
- **CSRF**: double-submit token. `/me` y el login devuelven `csrf_token`; todo método mutante
  exige el header `X-CSRF-Token` (403 si falta o no coincide).
- **Rate limit** de login: 5 intentos por minuto por IP + email (429 con `Retry-After`).
- **Aislamiento**: toda consulta filtra por el `user_id` de la sesión; un recurso de otro usuario
  responde **404**, igual que uno inexistente, para no revelar que existe.
- **Logs**: nunca contienen emails, contraseñas, tokens, montos ni descripciones; los errores de
  SQL se registran sin parámetros (`hide_parameters=True`).

## Consecuencias

- Logout y expiración son inmediatos (se borra la fila de sesión); un JWT no lo permitiría sin
  lista negra.
- Sin tokens en `localStorage`: un XSS no puede robar la sesión.
- El frontend y la API deben compartir origen (proxy de Vite en desarrollo, mismo dominio en
  producción) para que la cookie `SameSite=Lax` funcione; CORS solo admite orígenes listados.
- Agregar OAuth/SSO más adelante es posible creando sesiones con este mismo mecanismo.
