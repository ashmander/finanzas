from collections.abc import Callable
from datetime import timedelta

import pytest

from finanzas.application.auth import AuthService
from finanzas.application.data_policy import CURRENT_POLICY_VERSION
from finanzas.domain.errors import (
    AuthenticationError,
    DuplicateEmailError,
    InvalidTimezoneError,
    PolicyVersionOutdatedError,
    RegistrationClosedError,
)
from finanzas.domain.users import DEFAULT_TIMEZONE
from tests.fakes import FakeClock, FakeHasher, FakeTokens, FakeUnitOfWork

TTL = timedelta(days=14)
PASSWORD = "correct horse battery"
POLICY = CURRENT_POLICY_VERSION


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


def invited(*emails: str) -> Callable[[str], bool]:
    allowed = frozenset(emails)
    return lambda email: email in allowed


class TestRegisterByInvitation:
    """spec 004 US2, data-model.md › Invitación."""

    def _service(self, uow: FakeUnitOfWork, clock: FakeClock, *emails: str) -> AuthService:
        return AuthService(
            uow=uow,
            clock=clock,
            hasher=FakeHasher(),
            tokens=FakeTokens(),
            session_ttl=TTL,
            is_invited=invited(*emails),
        )

    def test_rejects_email_not_invited(self, uow: FakeUnitOfWork, clock: FakeClock) -> None:
        service = self._service(uow, clock, "ana@example.com")

        with pytest.raises(RegistrationClosedError):
            service.register("bea@example.com", PASSWORD, POLICY)
        assert uow.commits == 0

    def test_not_invited_is_rejected_before_duplicate_check(
        self, uow: FakeUnitOfWork, clock: FakeClock
    ) -> None:
        open_service = AuthService(
            uow=uow, clock=clock, hasher=FakeHasher(), tokens=FakeTokens(), session_ttl=TTL
        )
        open_service.register("bea@example.com", PASSWORD, POLICY)
        closed = self._service(uow, clock, "ana@example.com")

        # Same answer whether or not the email has an account: nothing is revealed.
        with pytest.raises(RegistrationClosedError):
            closed.register("bea@example.com", PASSWORD, POLICY)

    def test_invited_email_is_compared_normalized(
        self, uow: FakeUnitOfWork, clock: FakeClock
    ) -> None:
        service = self._service(uow, clock, "ana@example.com")

        user = service.register("  ANA@Example.com ", PASSWORD, POLICY)

        assert user.email == "ana@example.com"

    def test_without_invitation_list_registration_is_open(self, service: AuthService) -> None:
        assert (
            service.register("anyone@example.com", PASSWORD, POLICY).email == "anyone@example.com"
        )


class TestRegisterConsent:
    """spec 004 US4, data-model.md › DataConsent."""

    def test_stores_consent_with_version_and_time(
        self, service: AuthService, uow: FakeUnitOfWork, clock: FakeClock
    ) -> None:
        user = service.register("ana@example.com", PASSWORD, POLICY)

        consent = uow.consents.get(user.id)
        assert consent is not None
        assert consent.policy_version == CURRENT_POLICY_VERSION
        assert consent.accepted_at == clock.now()
        assert uow.commits == 1

    def test_outdated_version_is_rejected_before_creating_anything(
        self, service: AuthService, uow: FakeUnitOfWork
    ) -> None:
        with pytest.raises(PolicyVersionOutdatedError):
            service.register("ana@example.com", PASSWORD, "0.1")
        assert uow.users.items == {}
        assert uow.consents.items == {}
        assert uow.commits == 0


class TestRegister:
    def test_normalizes_email_and_uses_default_timezone(
        self, service: AuthService, uow: FakeUnitOfWork
    ) -> None:
        user = service.register("  Ana@Example.COM ", PASSWORD, POLICY)
        assert user.email == "ana@example.com"
        assert user.timezone == DEFAULT_TIMEZONE == "America/Bogota"
        assert uow.users.get(user.id) == user
        assert uow.commits == 1

    def test_stores_hash_not_plaintext(self, service: AuthService) -> None:
        user = service.register("ana@example.com", PASSWORD, POLICY)
        assert user.password_hash != PASSWORD
        assert PASSWORD not in repr(user)

    def test_accepts_valid_timezone(self, service: AuthService) -> None:
        user = service.register("ana@example.com", PASSWORD, POLICY, timezone="America/New_York")
        assert user.timezone == "America/New_York"

    @pytest.mark.parametrize("tz", ["Mars/Base", "", "UTC+5"])
    def test_rejects_invalid_timezone(self, service: AuthService, tz: str) -> None:
        with pytest.raises(InvalidTimezoneError):
            service.register("ana@example.com", PASSWORD, POLICY, timezone=tz)

    def test_rejects_duplicate_email_case_insensitive(self, service: AuthService) -> None:
        service.register("ana@example.com", PASSWORD, POLICY)
        with pytest.raises(DuplicateEmailError):
            service.register("ANA@example.com", PASSWORD, POLICY)


class TestLogin:
    def test_creates_session_with_hashed_token(
        self, service: AuthService, uow: FakeUnitOfWork, clock: FakeClock
    ) -> None:
        user = service.register("ana@example.com", PASSWORD, POLICY)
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
        service.register("ana@example.com", PASSWORD, POLICY)
        with pytest.raises(AuthenticationError):
            service.login("ana@example.com", "wrong password!!")

    def test_unknown_email_fails_with_same_error(self, service: AuthService) -> None:
        with pytest.raises(AuthenticationError):
            service.login("nobody@example.com", PASSWORD)


class TestAuthenticate:
    def test_valid_token_returns_user_and_session(self, service: AuthService) -> None:
        user = service.register("ana@example.com", PASSWORD, POLICY)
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
        service.register("ana@example.com", PASSWORD, POLICY)
        result = service.login("ana@example.com", PASSWORD)
        clock.advance(TTL + timedelta(seconds=1))
        with pytest.raises(AuthenticationError):
            service.authenticate(result.token)
        assert uow.sessions.items == {}

    def test_sliding_expiration_extends_after_half_ttl(
        self, service: AuthService, uow: FakeUnitOfWork, clock: FakeClock
    ) -> None:
        service.register("ana@example.com", PASSWORD, POLICY)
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
        service.register("ana@example.com", PASSWORD, POLICY)
        result = service.login("ana@example.com", PASSWORD)
        _, session = service.authenticate(result.token)

        service.logout(session.id)

        assert uow.sessions.items == {}
        with pytest.raises(AuthenticationError):
            service.authenticate(result.token)
