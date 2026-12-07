from fastapi import APIRouter, Request, Response, status

from finanzas.api.client_ip import client_ip
from finanzas.api.deps import (
    SESSION_COOKIE,
    AuthServiceDep,
    CurrentSessionDep,
    SettingsDep,
)
from finanzas.api.rate_limit import LoginRateLimiter
from finanzas.api.schemas import Credentials, Problem, Registration, SessionOut, UserOut
from finanzas.domain.users import normalize_email

router = APIRouter(tags=["auth"])

_problem = {"model": Problem, "content": {"application/problem+json": {}}}


@router.post(
    "/auth/register",
    status_code=status.HTTP_201_CREATED,
    summary="Registrar usuario",
    responses={403: _problem, 409: _problem, 422: _problem},
)
def register(body: Registration, auth: AuthServiceDep) -> UserOut:
    user = auth.register(
        body.email, body.password, body.accepted_policy_version, timezone=body.timezone
    )
    return UserOut.from_user(user)


@router.post(
    "/auth/login",
    summary="Iniciar sesión (setea cookie de sesión y devuelve csrf_token)",
    responses={401: _problem, 429: _problem},
)
def login(
    body: Credentials,
    request: Request,
    response: Response,
    auth: AuthServiceDep,
    settings: SettingsDep,
) -> SessionOut:
    limiter: LoginRateLimiter = request.app.state.login_limiter
    ip = client_ip(request, trusted_hops=settings.trusted_proxy_hops)
    limiter_key = f"{ip}|{normalize_email(body.email)}"
    limiter.hit(limiter_key)

    result = auth.login(body.email, body.password)
    limiter.reset(limiter_key)
    response.set_cookie(
        SESSION_COOKIE,
        result.token,
        max_age=int(settings.session_ttl.total_seconds()),
        httponly=True,
        secure=settings.cookie_secure,
        samesite="lax",
        path="/api",
    )
    return SessionOut(user=UserOut.from_user(result.user), csrf_token=result.csrf_token)


@router.post(
    "/auth/logout",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Cerrar sesión",
    responses={401: _problem, 403: _problem},
)
def logout(current: CurrentSessionDep, auth: AuthServiceDep, settings: SettingsDep) -> Response:
    auth.logout(current.session.id)
    response = Response(status_code=status.HTTP_204_NO_CONTENT)
    response.delete_cookie(
        SESSION_COOKIE, path="/api", secure=settings.cookie_secure, httponly=True, samesite="lax"
    )
    return response


@router.get("/me", summary="Usuario actual", responses={401: _problem})
def me(current: CurrentSessionDep) -> SessionOut:
    return SessionOut(user=UserOut.from_user(current.user), csrf_token=current.session.csrf_token)
