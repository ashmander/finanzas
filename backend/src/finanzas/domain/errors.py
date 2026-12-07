"""Typed domain errors.

Messages are safe to show to users: they MUST NOT contain amounts, emails or other personal
data (constitution V). The API layer maps each family to an HTTP status (data-model.md ›
Errores de dominio → HTTP).
"""


class DomainError(Exception):
    """Base class for every expected business error."""

    code = "domain_error"
    title = "Domain error"

    def __init__(self, message: str | None = None, *, field: str | None = None) -> None:
        self.message = message or self.title
        self.field = field
        super().__init__(self.message)


# --- 422: validation / business rule violations ------------------------------------------


class BusinessRuleError(DomainError):
    code = "validation_error"
    title = "Validation error"


class InvalidAmountError(BusinessRuleError):
    code = "invalid_amount"
    title = "Invalid amount"


class AmountOutOfRangeError(BusinessRuleError):
    code = "amount_out_of_range"
    title = "Amount out of range"


class UnsupportedCurrencyError(BusinessRuleError):
    code = "unsupported_currency"
    title = "Unsupported currency"


class CurrencyMismatchError(BusinessRuleError):
    code = "currency_mismatch"
    title = "Currency mismatch"


class InvalidTimezoneError(BusinessRuleError):
    code = "invalid_timezone"
    title = "Invalid timezone"


class FutureDateError(BusinessRuleError):
    code = "future_date"
    title = "Date cannot be in the future"


class InvalidAccountError(BusinessRuleError):
    code = "invalid_account"
    title = "Invalid account data"


class InvalidCategoryError(BusinessRuleError):
    code = "invalid_category"
    title = "Invalid category data"


class CategoryKindMismatchError(BusinessRuleError):
    code = "category_kind_mismatch"
    title = "Category does not match the transaction kind"


class InvalidTransactionError(BusinessRuleError):
    code = "invalid_transaction"
    title = "Invalid transaction data"


class NotVoidableError(BusinessRuleError):
    code = "not_voidable"
    title = "This transaction cannot be voided"


class InvalidCursorError(BusinessRuleError):
    code = "invalid_cursor"
    title = "Invalid pagination cursor"


class InvalidDateRangeError(BusinessRuleError):
    code = "invalid_date_range"
    title = "Start date must not be after end date"


class AccountArchivedError(BusinessRuleError):
    code = "account_archived"
    title = "Account is archived"


class CurrencyLockedError(BusinessRuleError):
    code = "currency_locked"
    title = "Currency cannot change once the account has transactions"


class SameAccountTransferError(BusinessRuleError):
    code = "same_account_transfer"
    title = "Source and destination accounts must differ"


# --- voice notes (feature 002, research.md R11) ---------------------------------------------


class AudioTooLargeError(BusinessRuleError):
    code = "audio_too_large"
    title = "Audio file is too large"


class AudioTooLongError(BusinessRuleError):
    code = "audio_too_long"
    title = "Audio is too long"


class AudioEmptyError(BusinessRuleError):
    code = "audio_empty"
    title = "Audio is empty"


class AudioUnsupportedError(BusinessRuleError):
    code = "audio_unsupported"
    title = "Audio format not supported"


class AudioUnintelligibleError(BusinessRuleError):
    code = "audio_unintelligible"
    title = "The note could not be understood"


class VoiceQuotaExceededError(DomainError):
    code = "daily_quota_exceeded"
    title = "Daily voice note limit reached"

    def __init__(self, retry_after_seconds: int) -> None:
        super().__init__()
        self.retry_after_seconds = retry_after_seconds


class VoiceProviderError(DomainError):
    """Transcription or interpretation provider failed. Never carries the provider's text."""

    code = "voice_provider_error"
    title = "Voice service is unavailable, try again or register manually"


class VoiceDisabledError(DomainError):
    code = "voice_disabled"
    title = "Voice registration is disabled"


# --- 409: conflicts ------------------------------------------------------------------------


class ConflictError(DomainError):
    code = "conflict"
    title = "Conflict"


class DuplicateEmailError(ConflictError):
    code = "duplicate_email"
    title = "Email already registered"


class PolicyVersionOutdatedError(ConflictError):
    """The accepted data-policy version is not the current one (spec 004 FR-016)."""

    code = "policy_version_outdated"
    title = "The data policy changed, review and accept the current version"


class DuplicateAccountNameError(ConflictError):
    code = "duplicate_account_name"
    title = "An active account with this name already exists"


class DuplicateCategoryError(ConflictError):
    code = "duplicate_category"
    title = "A category with this name already exists"


class NoActiveAccountsError(ConflictError):
    code = "no_active_accounts"
    title = "Create an account before registering by voice"


class AlreadyVoidedError(ConflictError):
    code = "already_voided"
    title = "Already voided"


# --- 404 / 401 -----------------------------------------------------------------------------


class RegistrationClosedError(DomainError):
    """The email is not on the invitation list (spec 004 FR-008). Says nothing about whether
    an account with that email exists."""

    code = "registration_invite_only"
    title = "Registration is by invitation only"


class NotFoundError(DomainError):
    """Also used for resources owned by another user, so existence is never revealed."""

    code = "not_found"
    title = "Not found"


class AuthenticationError(DomainError):
    code = "unauthenticated"
    title = "Authentication required"
