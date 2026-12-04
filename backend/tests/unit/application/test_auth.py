from datetime import timedelta

import pytest

from finanzas.application.auth import AuthService
from finanzas.domain.errors import AuthenticationError, DuplicateEmailError, InvalidTimezoneError
from finanzas.domain.users import DEFAULT_TIMEZONE
from tests.fakes import FakeClock, FakeHasher, FakeTokens, FakeUnitOfWork

TTL = timedelta(days=14)
PASSWORD = "correct horse battery"


@pytest.fixture
def uow() -> FakeUnitOfWork:
    return FakeUnitOfWork()


@pytest.fixture
def clock() -> FakeClock:
    return FakeClock()


@pytest.fixture
def service(uow: FakeUnitOfWork, clock: FakeClock) -> AuthService:
    return AuthService(
        uow=uow, clock=clock, hasher=FakeHasher(), tokens=FakeTokens(), session_ttl=TTL
    )


class TestRegister:
    def test_normalizes_email_and_uses_default_timezone(
        self, service: AuthService, uow: FakeUnitOfWork
    ) -> None:
        user = service.register("  Ana@Example.COM ", PASSWORD)
        assert user.email == "ana@example.com"
        assert user.timezone == DEFAULT_TIMEZONE == "America/Bogota"
        assert uow.users.get(user.id) == user
        assert uow.commits == 1

    def test_stores_hash_not_plaintext(self, service: AuthService) -> None:
        user = service.register("ana@example.com", PASSWORD)
        assert user.password_hash != PASSWORD
        assert PASSWORD not in repr(user)

    def test_accepts_valid_timezone(self, service: AuthService) -> None:
        user = service.register("ana@example.com", PASSWORD, timezone="America/New_York")
        assert user.timezone == "America/New_York"

    @pytest.mark.parametrize("tz", ["Mars/Base", "", "UTC+5"])
    def test_rejects_invalid_timezone(self, service: AuthService, tz: str) -> None:
        with pytest.raises(InvalidTimezoneError):
            service.register("ana@example.com", PASSWORD, timezone=tz)

    def test_rejects_duplicate_email_case_insensitive(self, service: AuthService) -> None:
        service.register("ana@example.com", PASSWORD)
        with pytest.raises(DuplicateEmailError):
            service.register("ANA@example.com", PASSWORD)


class TestLogin:
    def test_creates_session_with_hashed_token(
        self, service: AuthService, uow: FakeUnitOfWork, clock: FakeClock
    ) -> None:
        user = service.register("ana@example.com", PASSWORD)
        result = service.login("Ana@Example.com", PASSWORD)

        assert result.user == user
        assert result.token
        assert result.csrf_token
        [session] = uow.sessions.items.values()
        assert session.user_id == user.id
        assert session.token_hash == f"sha::{result.token}"
        assert session.token_hash != result.token
        assert session.csrf_token == result.csrf_token
        assert session.expires_at == clock.now() + TTL

    def test_wrong_password_fails(self, service: AuthService) -> None:
        service.register("ana@example.com", PASSWORD)
        with pytest.raises(AuthenticationError):
            service.login("ana@example.com", "wrong password!!")

    def test_unknown_email_fails_with_same_error(self, service: AuthService) -> None:
        with pytest.raises(AuthenticationError):
            service.login("nobody@example.com", PASSWORD)


class TestAuthenticate:
    def test_valid_token_returns_user_and_session(self, service: AuthService) -> None:
        user = service.register("ana@example.com", PASSWORD)
        result = service.login("ana@example.com", PASSWORD)
        authed_user, session = service.authenticate(result.token)
        assert authed_user == user
        assert session.csrf_token == result.csrf_token

    def test_unknown_token_fails(self, service: AuthService) -> None:
        with pytest.raises(AuthenticationError):
            service.authenticate("nope")

    def test_expired_session_fails_and_is_removed(
        self, service: AuthService, uow: FakeUnitOfWork, clock: FakeClock
    ) -> None:
        service.register("ana@example.com", PASSWORD)
        result = service.login("ana@example.com", PASSWORD)
        clock.advance(TTL + timedelta(seconds=1))
        with pytest.raises(AuthenticationError):
            service.authenticate(result.token)
        assert uow.sessions.items == {}

    def test_sliding_expiration_extends_after_half_ttl(
        self, service: AuthService, uow: FakeUnitOfWork, clock: FakeClock
    ) -> None:
        service.register("ana@example.com", PASSWORD)
        result = service.login("ana@example.com", PASSWORD)
        [session] = uow.sessions.items.values()
        original_expiry = session.expires_at

        clock.advance(timedelta(days=1))
        service.authenticate(result.token)
        assert uow.sessions.items[session.id].expires_at == original_expiry

        clock.advance(TTL / 2)
        service.authenticate(result.token)
        assert uow.sessions.items[session.id].expires_at == clock.now() + TTL


class TestLogout:
    def test_logout_deletes_session(self, service: AuthService, uow: FakeUnitOfWork) -> None:
        service.register("ana@example.com", PASSWORD)
        result = service.login("ana@example.com", PASSWORD)
        _, session = service.authenticate(result.token)

        service.logout(session.id)

        assert uow.sessions.items == {}
        with pytest.raises(AuthenticationError):
            service.authenticate(result.token)
