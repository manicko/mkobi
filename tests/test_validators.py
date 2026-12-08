"""Tests for validator utility functions.

Tests:
- Password strength validation (including the bcrypt byte budget)
- User-role validation
- Account-identity canonicalization

Email-format validation is exercised through ``AuthService`` (see
``tests/test_auth_service.py``); the shared pattern is ``validators.EMAIL_REGEX``.
"""

import pytest

from mkobi.core.security import MAX_PASSWORD_LENGTH
from mkobi.models.enums import UserRole
from mkobi.utils.validators import (
    canonical_email,
    validate_password_or_raise,
    validate_user_role,
)


class TestValidateUserRole:
    """Tests for the raising validate_user_role function."""

    @pytest.mark.parametrize("member", list(UserRole))
    def test_each_role_string_is_accepted_and_returned(self, member: UserRole):
        """Every declared role value is accepted and mapped to its member."""
        assert validate_user_role(member.value) is member

    @pytest.mark.parametrize("member", list(UserRole))
    def test_each_role_member_passes_through_unchanged(self, member: UserRole):
        """Every declared role member is accepted and returned unchanged."""
        assert validate_user_role(member) is member

    def test_invalid_role_string_raises_with_message_shape(self):
        """An unknown role string raises with the published message shape."""
        allowed = ", ".join(member.value for member in UserRole)
        with pytest.raises(ValueError) as exc_info:
            validate_user_role("superadmin")
        assert str(exc_info.value) == (
            f"Invalid role: 'superadmin'. Allowed values: {allowed}"
        )

    def test_empty_role_string_raises_with_message_shape(self):
        """An empty role string raises with the published message shape."""
        allowed = ", ".join(member.value for member in UserRole)
        with pytest.raises(ValueError) as exc_info:
            validate_user_role("")
        assert str(exc_info.value) == f"Invalid role: ''. Allowed values: {allowed}"


class TestValidatePasswordOrRaise:
    """Tests for validate_password_or_raise function."""

    def test_valid_password_no_exception(self):
        """Test valid password does not raise."""
        validate_password_or_raise("SecurePass123")  # Should not raise

    def test_invalid_password_too_short_raises(self):
        """Test short password raises ValueError."""
        with pytest.raises(ValueError) as exc_info:
            validate_password_or_raise("short")
        assert "at least" in str(exc_info.value).lower()

    def test_invalid_password_no_digit_raises(self):
        """Test password without digit raises ValueError."""
        with pytest.raises(ValueError) as exc_info:
            validate_password_or_raise("NoDigitsHere")
        assert "digit" in str(exc_info.value).lower()

    def test_invalid_password_no_letter_raises(self):
        """Test password without letter raises ValueError."""
        with pytest.raises(ValueError) as exc_info:
            validate_password_or_raise("12345678")
        assert "letter" in str(exc_info.value).lower()

    def test_invalid_password_empty_raises(self):
        """Test empty password raises ValueError."""
        with pytest.raises(ValueError) as exc_info:
            validate_password_or_raise("")
        assert "required" in str(exc_info.value).lower()

    def test_min_length_parameter_is_honoured(self):
        """A custom min_length moves the boundary for the strength rule."""
        validate_password_or_raise("Short1", min_length=6)  # Should not raise
        with pytest.raises(ValueError) as exc_info:
            validate_password_or_raise("Short1", min_length=8)
        assert "at least" in str(exc_info.value).lower()


class TestPasswordByteBudget:
    """SECB-10: the mint validator must measure the bcrypt byte budget.

    The bound is bytes, not characters: a 72-character multibyte password is over
    the budget and must be refused, while a 72-byte ASCII password is accepted.
    """

    def test_72_byte_ascii_password_accepted(self):
        """Exactly the byte budget is accepted."""
        password = "a" * (MAX_PASSWORD_LENGTH - 1) + "1"
        assert len(password.encode("utf-8")) == MAX_PASSWORD_LENGTH
        validate_password_or_raise(password)  # Should not raise

    def test_73_byte_ascii_password_refused(self):
        """One byte over the budget is refused."""
        password = "a" * MAX_PASSWORD_LENGTH + "1"
        assert len(password.encode("utf-8")) == MAX_PASSWORD_LENGTH + 1
        with pytest.raises(ValueError) as exc_info:
            validate_password_or_raise(password)
        assert (
            "too long" in str(exc_info.value).lower()
            or "byte" in str(exc_info.value).lower()
        )

    def test_72_character_multibyte_password_refused(self):
        """A 72-character password over 72 bytes is refused.

        Each 'я' is 2 bytes in UTF-8, so 69 Cyrillic characters plus 'ab1'
        is 72 characters and 141 bytes: over the budget even though the
        character count equals the limit and the strength rules are met.
        """
        password = ("я" * 69) + "ab1"
        assert len(password) == 72
        assert len(password.encode("utf-8")) > MAX_PASSWORD_LENGTH
        with pytest.raises(ValueError):
            validate_password_or_raise(password)


class TestFormContractServiceBoundaries:
    """Task 225: the description and password limits hold at the DTO boundary.

    These are the contract the client form mirrors: the dashboard description is
    bounded in Unicode code points (Python ``len``), while the password is
    bounded in UTF-8 bytes. Constructing the request models exercises the exact
    validation a live request reaches, not the helper in isolation.
    """

    def test_dashboard_description_of_200_code_points_is_accepted(self):
        """Exactly the published bound is accepted by create and update."""
        from mkobi.models.dashboard import DashboardCreate, DashboardUpdate

        description = "a" * 200
        assert (
            DashboardCreate(name="Valid name", description=description).description
            == description
        )
        assert DashboardUpdate(description=description).description == description

    def test_dashboard_description_of_201_code_points_is_refused(self):
        """One code point over the bound is refused by create and update."""
        from pydantic import ValidationError

        from mkobi.models.dashboard import DashboardCreate, DashboardUpdate

        description = "a" * 201
        with pytest.raises(ValidationError):
            DashboardCreate(name="Valid name", description=description)
        with pytest.raises(ValidationError):
            DashboardUpdate(description=description)

    def test_astral_description_counts_code_points_not_utf16_units(self):
        """200 astral characters (400 UTF-16 units) are accepted; 201 are not.

        This proves the server bound is code points: a UTF-16-unit count would
        reject 200 emoji at 400 units.
        """
        from pydantic import ValidationError

        from mkobi.models.dashboard import DashboardCreate

        accepted = "😀" * 200
        assert len(accepted) == 200
        assert (
            DashboardCreate(name="Valid name", description=accepted).description
            == accepted
        )

        refused = "😀" * 201
        with pytest.raises(ValidationError):
            DashboardCreate(name="Valid name", description=refused)

    def test_password_at_72_bytes_is_accepted_at_the_request_boundary(self):
        """A 72-byte ASCII password is accepted by the register DTO."""
        from mkobi.models.auth import RegisterRequest

        password = "a" * (MAX_PASSWORD_LENGTH - 1) + "1"
        assert len(password.encode("utf-8")) == MAX_PASSWORD_LENGTH
        request = RegisterRequest(email="user@example.com", password=password)
        assert request.password == password

    def test_password_at_73_bytes_is_refused_at_the_request_boundary(self):
        """One byte over the budget is refused by the register DTO."""
        from pydantic import ValidationError

        from mkobi.models.auth import RegisterRequest

        password = "a" * MAX_PASSWORD_LENGTH + "1"
        assert len(password.encode("utf-8")) == MAX_PASSWORD_LENGTH + 1
        with pytest.raises(ValidationError):
            RegisterRequest(email="user@example.com", password=password)

    def test_multibyte_password_over_the_byte_budget_is_refused(self):
        """A 72-code-point password over 72 bytes is refused at the boundary."""
        from pydantic import ValidationError

        from mkobi.models.auth import RegisterRequest

        password = ("я" * 69) + "ab1"
        assert len(password) == 72
        assert len(password.encode("utf-8")) > MAX_PASSWORD_LENGTH
        with pytest.raises(ValidationError):
            RegisterRequest(email="user@example.com", password=password)

    def test_missing_letter_and_missing_digit_are_refused(self):
        """The ASCII-letter and decimal-digit rules are enforced at the boundary."""
        from pydantic import ValidationError

        from mkobi.models.auth import RegisterRequest

        with pytest.raises(ValidationError):
            RegisterRequest(email="user@example.com", password="12345678")
        with pytest.raises(ValidationError):
            RegisterRequest(email="user@example.com", password="abcdefgh")


class TestCanonicalEmail:
    """Tests for the single account-identity normalization rule."""

    def test_strips_surrounding_whitespace_and_lowercases(self):
        assert canonical_email("  Admin@Example.COM  ") == "admin@example.com"

    def test_is_idempotent(self):
        once = canonical_email("Mixed.Case@Example.Com")
        assert canonical_email(once) == once

    def test_normalizes_only_and_does_not_validate_or_repair(self):
        assert canonical_email("Not-An-Address") == "not-an-address"

    def test_leaves_a_password_like_value_to_its_own_owner(self):
        password = "  SecretPass123  "
        assert canonical_email(password) != password  # rule is address-only


class TestRequestModelsCanonicalizeEmail:
    """Every identity writer DTO normalizes the validated address, not passwords."""

    def test_login_request(self):
        from mkobi.models.auth import LoginRequest

        assert LoginRequest(email="  User@Example.COM ", password="x").email == (
            "user@example.com"
        )

    def test_register_request(self):
        from mkobi.models.auth import RegisterRequest

        request = RegisterRequest(
            email="  User@Example.COM ", password="  SecretPass123  "
        )
        assert request.email == "user@example.com"
        assert request.password == "  SecretPass123  "

    def test_registration_request_create(self):
        from mkobi.models.auth import RegistrationRequestCreate

        assert (
            RegistrationRequestCreate(email="  User@Example.COM ").email
            == "user@example.com"
        )

    def test_user_create_and_update(self):
        from mkobi.models.user import UserCreate, UserUpdate

        created = UserCreate(
            email="  User@Example.COM ", password="SecretPass123", role=UserRole.VIEWER
        )
        assert created.email == "user@example.com"

        updated = UserUpdate(email="  Other@Example.COM ")
        assert updated.email == "other@example.com"
        assert UserUpdate().email is None

    def test_user_create_request(self):
        from mkobi.models.user import UserCreateRequest

        request = UserCreateRequest(
            email="  User@Example.COM ",
            password="SecretPass123",
            role=UserRole.VIEWER,
        )
        assert request.email == "user@example.com"
