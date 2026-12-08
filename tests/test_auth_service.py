"""Unit tests for AuthService business logic."""

import asyncio
import re
import time
from datetime import UTC, datetime
from unittest.mock import AsyncMock, MagicMock
from uuid import UUID, uuid4

import pytest
from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from mkobi.core.security import hash_password
from mkobi.db.repositories.user_repo import UserRepository
from mkobi.interfaces.repository_interfaces import (
    RegistrationTransition,
    RegistrationTransitionOutcome,
)
from mkobi.models.enums import RegistrationStatus, UserRole
from mkobi.models.user import UserRead
from mkobi.services.auth_service import AuthService


def _claimed(email: str) -> RegistrationTransition:
    """Build the typed claimed transition a repository would return."""
    return RegistrationTransition(
        outcome=RegistrationTransitionOutcome.CLAIMED, email=email
    )


@pytest.mark.asyncio
class TestAuthService:
    """Unit tests for AuthService business logic."""

    @pytest.fixture
    def mock_user_repo(self):
        """Create a mock user repository."""
        mock = AsyncMock()
        mock.get_by_email.return_value = None
        mock.get_by_email_with_hash.return_value = None
        mock.get.return_value = None
        mock.get_all.return_value = []
        return mock

    @pytest.fixture
    def mock_reg_request_repo(self):
        """Create a mock registration request repository."""
        return AsyncMock()

    @pytest.fixture
    def auth_service(self, mock_user_repo, mock_reg_request_repo):
        """Create AuthService with mocked repositories."""
        return AuthService(mock_user_repo, mock_reg_request_repo)

    # --- register_user tests ---

    async def test_register_user_success(self, auth_service, mock_user_repo, mock_db):
        """Test successful user registration."""
        mock_user_repo.get_by_email.return_value = None
        mock_user_repo.create.return_value = MagicMock(
            id=uuid4(),
            email="test@example.com",
            role="viewer",
            is_active=True,
            password_hash=hash_password("TestPass123!"),
        )

        result = await auth_service.register_user(
            email="test@example.com",
            password="TestPass123!",
            db=mock_db,
            role="viewer",
        )

        assert isinstance(result, UserRead)
        assert result.email == "test@example.com"
        mock_user_repo.create.assert_called_once()

    async def test_register_user_admin_role(
        self, auth_service, mock_user_repo, mock_db
    ):
        """Test registration with admin role."""
        mock_user_repo.create.return_value = MagicMock(
            id=uuid4(),
            email="admin@example.com",
            role="admin",
            is_active=True,
            password_hash=hash_password("AdminPass123!"),
        )

        result = await auth_service.register_user(
            email="admin@example.com",
            password="AdminPass123!",
            db=mock_db,
            role="admin",
        )

        assert result.role == UserRole.ADMIN

    async def test_register_user_invalid_email(self, auth_service, mock_db):
        """Test registration rejects invalid email format."""
        with pytest.raises(ValueError, match="Invalid email format"):
            await auth_service.register_user(
                email="invalid-email",
                password="TestPass123!",
                db=mock_db,
                role="viewer",
            )

    async def test_register_user_invalid_role(self, auth_service, mock_db):
        """Test registration rejects invalid role."""
        with pytest.raises(ValueError, match="Invalid role"):
            await auth_service.register_user(
                email="test@example.com",
                password="TestPass123!",
                db=mock_db,
                role="invalid_role",
            )

    async def test_register_user_duplicate_email(
        self, auth_service, mock_user_repo, mock_db
    ):
        """Test registration fails when email already exists."""
        mock_user_repo.get_by_email.return_value = MagicMock(
            id=uuid4(), email="existing@example.com"
        )

        with pytest.raises(ValueError, match="already exists"):
            await auth_service.register_user(
                email="existing@example.com",
                password="TestPass123!",
                db=mock_db,
                role="viewer",
            )

    async def test_register_user_empty_password(
        self, auth_service, mock_user_repo, mock_db
    ):
        """Test registration rejects empty password.

        Password validation requires non-empty passwords with digits and letters.
        """
        empty_password = ""
        with pytest.raises(ValueError, match="Password is required"):
            await auth_service.register_user(
                email="empty@example.com",
                password=empty_password,
                db=mock_db,
                role="viewer",
            )

    # --- login_user tests ---

    async def test_login_user_success(self, auth_service, mock_user_repo, mock_db):
        """Test successful login."""
        from datetime import datetime

        test_password = "TestPass123!"
        mock_user = MagicMock()
        mock_user.password_hash = hash_password(test_password)
        mock_user.id = uuid4()
        mock_user.email = "test@example.com"
        mock_user.role = UserRole.ADMIN
        mock_user.is_active = True
        mock_user.created_at = datetime.now()
        mock_user_repo.get_by_email_with_hash.return_value = mock_user

        result = await auth_service.login_user(
            "test@example.com", test_password, mock_db
        )

        assert result is not None
        assert "access_token" in result
        assert result["token_type"] == "bearer"
        assert "user" in result
        assert result["user"].email == "test@example.com"
        assert hasattr(result["user"], "display_name")
        assert result["user"].display_name == "test"

    async def test_login_user_wrong_password(
        self, auth_service, mock_user_repo, mock_db
    ):
        """Test login with wrong password returns None."""
        mock_user = MagicMock()
        mock_user.password_hash = hash_password("CorrectPassword")
        mock_user_repo.get_by_email_with_hash.return_value = mock_user

        result = await auth_service.login_user(
            "test@example.com", "WrongPassword", db=mock_db
        )

        assert result is None

    async def test_login_user_not_found(self, auth_service, mock_user_repo, mock_db):
        """Test login with non-existent email returns None."""
        mock_user_repo.get_by_email_with_hash.return_value = None

        result = await auth_service.login_user(
            "nonexistent@example.com", "AnyPassword", db=mock_db
        )

        assert result is None

    async def test_login_user_nonexistent_email_performs_bcrypt_work(
        self, auth_service, mock_user_repo, mock_db
    ):
        """The non-existent-email path performs a real cost-12 bcrypt derivation.

        Primary (deterministic) guard: the dummy constant must be a valid bcrypt
        digest, so ``bcrypt.checkpw`` derives a key instead of raising
        ``ValueError: Invalid salt``. An invalid-salt literal makes the miss path
        return in ~0.1 ms against ~a full cost-12 verification (~196-270 ms) -- a
        user-enumeration oracle. This assertion alone catches a re-introduced
        invalid-salt literal.

        Secondary (tolerant) guard: measure the miss path and a real
        wrong-password login and assert the miss path is of the same order of
        magnitude. It is deliberately generous and never asserts equality, so CI
        jitter cannot turn it into a false failure.
        """
        import bcrypt

        from mkobi.services.auth_service import _DUMMY_PASSWORD_HASH

        # Primary: the constant is a syntactically valid cost-12 bcrypt digest.
        dummy_bytes = _DUMMY_PASSWORD_HASH.encode("latin-1")
        assert len(dummy_bytes) == 60
        assert _DUMMY_PASSWORD_HASH.startswith("$2b$12$")
        # Must NOT raise ValueError: Invalid salt -- a real derivation happens.
        assert bcrypt.checkpw(b"any-password", dummy_bytes) is False

        # Secondary: miss path is the same order of magnitude as a real verify.
        miss_times: list[float] = []
        for _ in range(3):
            mock_user_repo.get_by_email_with_hash.return_value = None
            start = time.perf_counter()
            await auth_service.login_user(
                "nobody@example.com", "SomePassword123!", db=mock_db
            )
            miss_times.append(time.perf_counter() - start)

        real_user = MagicMock()
        real_user.password_hash = hash_password("TheRealPassword123!")
        real_times: list[float] = []
        for _ in range(3):
            mock_user_repo.get_by_email_with_hash.return_value = real_user
            start = time.perf_counter()
            await auth_service.login_user(
                "real@example.com", "WrongPassword123!", db=mock_db
            )
            real_times.append(time.perf_counter() - start)

        miss_median = sorted(miss_times)[len(miss_times) // 2]
        real_median = sorted(real_times)[len(real_times) // 2]
        # Generous bound: the miss path must not be an order of magnitude faster.
        assert miss_median >= 0.1 * real_median

    async def test_login_user_empty_password(
        self, auth_service, mock_user_repo, mock_db
    ):
        """Test login with empty password."""
        mock_user = MagicMock()
        mock_user.password_hash = hash_password("ActualPassword")
        mock_user_repo.get_by_email_with_hash.return_value = mock_user

        result = await auth_service.login_user("test@example.com", "", db=mock_db)

        assert result is None

    # --- create_access_token tests ---

    async def test_create_access_token(self, auth_service):
        """Test access token creation."""
        user_id = uuid4()
        role = UserRole.ADMIN

        token = auth_service.create_access_token(user_id, role)

        assert isinstance(token, str)
        assert len(token.split(".")) == 3  # JWT format

    async def test_create_access_token_different_users(self, auth_service):
        """Test different users get different tokens."""
        token1 = auth_service.create_access_token(uuid4(), UserRole.ADMIN)
        token2 = auth_service.create_access_token(uuid4(), UserRole.VIEWER)

        assert token1 != token2

    # --- get_user_by_id tests ---

    async def test_get_user_by_id_found(self, auth_service, mock_user_repo, mock_db):
        """Test getting user by ID when user exists."""
        expected_user = MagicMock()
        expected_user.id = uuid4()
        expected_user.email = "found@example.com"
        expected_user.role = UserRole.ADMIN
        expected_user.password_hash = hash_password("password")
        expected_user.is_active = True
        mock_user_repo.get.return_value = expected_user

        result = await auth_service.get_user_by_id(expected_user.id, db=mock_db)

        assert result is not None
        assert isinstance(result, UserRead)
        assert result.id == expected_user.id

    async def test_get_user_by_id_not_found(
        self, auth_service, mock_user_repo, mock_db
    ):
        """Test getting user by ID when user doesn't exist."""
        mock_user_repo.get.return_value = None

        result = await auth_service.get_user_by_id(uuid4(), db=mock_db)

        assert result is None

    # --- create_user tests ---

    async def test_create_user_success(self, auth_service, mock_user_repo, mock_db):
        """Test admin creates user successfully."""
        mock_user_repo.create.return_value = MagicMock(
            id=uuid4(),
            email="new@example.com",
            role=UserRole.VIEWER,
            is_active=True,
            password_hash=hash_password("ValidPass123"),
        )

        result = await auth_service.create_user(
            email="new@example.com",
            password="ValidPass123",
            role=UserRole.VIEWER,
            db=mock_db,
        )

        assert isinstance(result, UserRead)
        assert result.email == "new@example.com"

    # --- register_request tests ---

    async def test_register_request_success(
        self, auth_service, mock_reg_request_repo, mock_db
    ):
        """Test successful registration request."""
        mock_reg_request_repo.get_by_email.return_value = None
        mock_reg_request_repo.create.return_value = MagicMock(
            id=uuid4(), email="request@example.com", status=MagicMock(value="pending")
        )

        result = await auth_service.register_request(
            "request@example.com", db=mock_db, ip="127.0.0.1"
        )

        assert "id" in result
        assert result["email"] == "request@example.com"

    async def test_register_request_invalid_email(self, auth_service, mock_db):
        """Test registration request rejects invalid email."""
        with pytest.raises(ValueError, match="Invalid email format"):
            await auth_service.register_request(
                "invalid-email", db=mock_db, ip="127.0.0.1"
            )

    async def test_register_request_duplicate(
        self, auth_service, mock_reg_request_repo, mock_db
    ):
        """Test registration request fails for duplicate email (PENDING status)."""
        mock_request = MagicMock()
        mock_request.status = RegistrationStatus.PENDING
        mock_reg_request_repo.get_by_email.return_value = mock_request

        with pytest.raises(ValueError, match="Unable to process registration request"):
            await auth_service.register_request(
                "duplicate@example.com", db=mock_db, ip="127.0.0.1"
            )

    async def test_register_request_duplicate_rejected(
        self, auth_service, mock_reg_request_repo, mock_db
    ):
        """Test registration request fails with rejected status message."""
        mock_request = MagicMock()
        mock_request.status = RegistrationStatus.REJECTED
        mock_reg_request_repo.get_by_email.return_value = mock_request

        with pytest.raises(ValueError, match="Unable to process registration request"):
            await auth_service.register_request(
                "rejected@example.com", db=mock_db, ip="127.0.0.1"
            )

    async def test_register_request_duplicate_approved(
        self, auth_service, mock_reg_request_repo, mock_db
    ):
        """Test registration request fails with approved status message."""
        mock_request = MagicMock()
        mock_request.status = RegistrationStatus.APPROVED
        mock_reg_request_repo.get_by_email.return_value = mock_request

        with pytest.raises(ValueError, match="Unable to process registration request"):
            await auth_service.register_request(
                "approved@example.com", db=mock_db, ip="127.0.0.1"
            )

    async def test_register_request_blocked_domain(
        self, auth_service, mock_reg_request_repo, mock_db
    ):
        """Test registration request rejects blocked email domains."""
        mock_reg_request_repo.get_by_email.return_value = None

        with pytest.raises(ValueError, match="Unable to process registration request"):
            await auth_service.register_request(
                "user@tempmail.com", db=mock_db, ip="127.0.0.1"
            )

    # --- reset_password_admin tests ---

    async def test_reset_password_admin_success(
        self, auth_service, mock_user_repo, mock_db
    ):
        """Test successful admin password reset."""
        target_user_id = uuid4()
        admin_user_id = uuid4()
        mock_user = MagicMock()
        mock_user.id = target_user_id
        mock_user_repo.get_with_hash = AsyncMock(return_value=mock_user)
        mock_user_repo.update = AsyncMock()

        result = await auth_service.reset_password_admin(
            user_id=target_user_id,
            admin_user_id=admin_user_id,
            db=mock_db,
        )

        assert result is not None
        assert "retrieval_token" in result
        assert "user_id" in result
        assert result["user_id"] == str(target_user_id)
        assert "message" in result

        # Verify user_repo.update was called with correct parameters
        mock_user_repo.update.assert_called_once()
        call_args = mock_user_repo.update.call_args
        # First positional arg is user_id
        assert call_args[0][0] == target_user_id
        # Verify password_hash is in kwargs
        assert "password_hash" in call_args.kwargs
        # Verify force_password_change is True
        assert call_args.kwargs["force_password_change"] is True

        mock_db.commit.assert_called_once()

    async def test_reset_password_admin_db_commit_called(
        self, auth_service, mock_user_repo, mock_db
    ):
        """Test db.commit() is called during reset."""
        target_user_id = uuid4()
        admin_user_id = uuid4()
        mock_user = MagicMock()
        mock_user.id = target_user_id
        mock_user_repo.get_with_hash = AsyncMock(return_value=mock_user)
        mock_user_repo.update = AsyncMock()

        await auth_service.reset_password_admin(
            user_id=target_user_id,
            admin_user_id=admin_user_id,
            db=mock_db,
        )

        mock_db.commit.assert_called_once()

    async def test_reset_password_admin_update_params(
        self, auth_service, mock_user_repo, mock_db
    ):
        """Test user_repo.update called with correct parameters."""
        target_user_id = uuid4()
        admin_user_id = uuid4()
        mock_user = MagicMock()
        mock_user.id = target_user_id
        mock_user_repo.get_with_hash = AsyncMock(return_value=mock_user)
        mock_user_repo.update = AsyncMock()

        result = await auth_service.reset_password_admin(
            user_id=target_user_id,
            admin_user_id=admin_user_id,
            db=mock_db,
        )

        # Verify update was called with password_hash and force_password_change=True
        mock_user_repo.update.assert_called_once()
        call_args = mock_user_repo.update.call_args
        assert "password_hash" in call_args.kwargs
        assert call_args.kwargs["force_password_change"] is True
        # Verify retrieval_token is returned (UUID string)
        assert "retrieval_token" in result

    async def test_reset_password_admin_with_temp_password_store(
        self, mock_user_repo, mock_reg_request_repo, mock_db
    ):
        """Test that temp_password_store.store is called when provided."""
        from mkobi.core.temp_password_store import TempPasswordStore

        mock_temp_password_store = AsyncMock(spec=TempPasswordStore)
        mock_temp_password_store.store.return_value = True
        auth_service = AuthService(
            mock_user_repo,
            mock_reg_request_repo,
            temp_password_store=mock_temp_password_store,
        )

        target_user_id = uuid4()
        admin_user_id = uuid4()
        mock_user = MagicMock()
        mock_user.id = target_user_id
        mock_user_repo.get_with_hash = AsyncMock(return_value=mock_user)
        mock_user_repo.update = AsyncMock()

        result = await auth_service.reset_password_admin(
            user_id=target_user_id,
            admin_user_id=admin_user_id,
            db=mock_db,
        )

        assert result is not None
        assert "retrieval_token" in result
        # Verify store was called with the retrieval token
        mock_temp_password_store.store.assert_called_once()
        call_args = mock_temp_password_store.store.call_args
        assert call_args[0][0] == result["retrieval_token"]  # token passed as first arg

    async def test_reset_password_admin_self_guard(
        self, auth_service, mock_user_repo, mock_db
    ):
        """Test self-reset guard raises ValueError."""
        same_id = uuid4()

        with pytest.raises(ValueError, match="Admin cannot reset own password"):
            await auth_service.reset_password_admin(
                user_id=same_id,
                admin_user_id=same_id,
                db=mock_db,
            )

    async def test_reset_password_admin_user_not_found(
        self, auth_service, mock_user_repo, mock_db
    ):
        """Test returns None for non-existent user."""
        mock_user_repo.get_with_hash = AsyncMock(return_value=None)

        result = await auth_service.reset_password_admin(
            user_id=uuid4(),
            admin_user_id=uuid4(),
            db=mock_db,
        )

        assert result is None
        mock_user_repo.update.assert_not_called()
        mock_db.commit.assert_not_called()

    # --- _generate_temp_password tests ---

    async def test_generate_temp_password_length(self, auth_service):
        """Test generated password is exactly 16 characters for security."""
        password = auth_service._generate_temp_password()

        assert len(password) == 16

    async def test_generate_temp_password_has_letter_and_digit(self, auth_service):
        """Test generated password contains at least one letter and one digit."""
        password = auth_service._generate_temp_password()

        assert re.search(r"[a-zA-Z]", password) is not None
        assert re.search(r"\d", password) is not None

    async def test_generate_temp_password_alphanumeric_only(self, auth_service):
        """Test password only contains characters from a-zA-Z0-9."""
        password = auth_service._generate_temp_password()

        assert re.fullmatch(r"[a-zA-Z0-9]+", password) is not None

    async def test_generate_temp_password_different_each_time(self, auth_service):
        """Test multiple invocations produce different passwords."""
        passwords = [auth_service._generate_temp_password() for _ in range(100)]

        # With 62 possible chars and 16 positions, we expect all to be unique
        unique_passwords = set(passwords)
        assert len(unique_passwords) > 90  # Allow some collision tolerance

    # --- approve_registration_request tests ---

    def _make_pending_request(self, email: str = "approve@example.com"):
        """Build a pending registration request double."""
        req = MagicMock()
        req.status = RegistrationStatus.PENDING
        req.email = email
        return req

    async def test_approve_registration_request_commit_precedes_store(
        self, mock_user_repo, mock_reg_request_repo
    ):
        """The commit must happen before the temporary password reaches the store.

        This is an ordering assertion about two collaborators: the session that
        records the commit and the store that records its write must be invoked
        in that order. It pins TOPO-006's fix.
        """
        order: list[str] = []

        mock_reg_request_repo.get_by_id = AsyncMock(
            return_value=self._make_pending_request()
        )
        mock_reg_request_repo.update_status = AsyncMock(
            return_value=_claimed("approve@example.com")
        )

        created = MagicMock(
            id=uuid4(),
            email="approve@example.com",
            role=UserRole.VIEWER,
            is_active=True,
            password_hash=hash_password("TempPass123!"),
        )
        mock_user_repo.get_by_email = AsyncMock(return_value=None)
        mock_user_repo.create = AsyncMock(return_value=created)
        mock_user_repo.update = AsyncMock()

        db = AsyncMock(spec=AsyncSession)

        async def _commit() -> None:
            order.append("commit")

        db.commit = AsyncMock(side_effect=_commit)

        store = AsyncMock()

        def _store(*a, **k) -> bool:
            order.append("store")
            return True

        store.store = AsyncMock(side_effect=_store)

        auth_service = AuthService(
            mock_user_repo, mock_reg_request_repo, temp_password_store=store
        )

        result = await auth_service.approve_registration_request(
            request_id=uuid4(), admin_user_id=uuid4(), db=db
        )

        assert result is not None
        # The credential must never be stored before a commit has made the user durable.
        assert order.index("store") > order.index("commit")
        assert order[-1] == "store"

    async def test_approve_registration_request_commits_once_before_store(
        self, mock_user_repo, mock_reg_request_repo
    ):
        """The approval path must commit exactly once, before the single store call.

        The three-row write (user + force_password_change + request status) is one
        transaction: ``register_user``'s own commit is suppressed via
        ``commit=False``, so only the single ``await db.commit()`` in
        ``approve_registration_request`` runs. The store must be called once and
        only after it.
        """
        order: list[str] = []

        mock_reg_request_repo.get_by_id = AsyncMock(
            return_value=self._make_pending_request()
        )
        mock_reg_request_repo.update_status = AsyncMock(
            return_value=_claimed("approve@example.com")
        )

        created = MagicMock(
            id=uuid4(),
            email="approve@example.com",
            role=UserRole.VIEWER,
            is_active=True,
            password_hash=hash_password("TempPass123!"),
        )
        mock_user_repo.get_by_email = AsyncMock(return_value=None)
        mock_user_repo.create = AsyncMock(return_value=created)
        mock_user_repo.update = AsyncMock()

        db = AsyncMock(spec=AsyncSession)

        async def _commit() -> None:
            order.append("commit")

        db.commit = AsyncMock(side_effect=_commit)

        store = AsyncMock()

        def _store(*a, **k) -> bool:
            order.append("store")
            return True

        store.store = AsyncMock(side_effect=_store)

        auth_service = AuthService(
            mock_user_repo, mock_reg_request_repo, temp_password_store=store
        )

        result = await auth_service.approve_registration_request(
            request_id=uuid4(), admin_user_id=uuid4(), db=db
        )

        assert result is not None
        # Exactly one commit on the success path.
        assert order.count("commit") == 1
        # The single commit precedes the single store call.
        assert order == ["commit", "store"]
        db.commit.assert_called_once()
        store.store.assert_called_once()

    async def test_approve_registration_request_failed_commit_leaves_no_credential(
        self, mock_user_repo, mock_reg_request_repo
    ):
        """A failed commit must not leave a retrievable credential behind.

        The store is a durable, non-transactional write; if the commit that
        makes the user real fails, the store must never be called.
        """
        mock_reg_request_repo.get_by_id = AsyncMock(
            return_value=self._make_pending_request()
        )
        mock_reg_request_repo.update_status = AsyncMock(
            return_value=_claimed("approve@example.com")
        )

        mock_user_repo.get_by_email = AsyncMock(return_value=None)
        mock_user_repo.create = AsyncMock(
            return_value=MagicMock(
                id=uuid4(),
                email="approve@example.com",
                role=UserRole.VIEWER,
                is_active=True,
                password_hash=hash_password("TempPass123!"),
            )
        )
        mock_user_repo.update = AsyncMock()

        db = AsyncMock(spec=AsyncSession)
        # The approval path commits exactly once (register_user's commit is
        # suppressed via commit=False); this is the one commit whose failure
        # must prevent the credential write.
        call_state = {"n": 0}

        async def _commit() -> None:
            call_state["n"] += 1
            if call_state["n"] >= 1:
                raise RuntimeError("commit failed")

        db.commit = AsyncMock(side_effect=_commit)

        store = AsyncMock()
        auth_service = AuthService(
            mock_user_repo, mock_reg_request_repo, temp_password_store=store
        )

        with pytest.raises(RuntimeError, match="commit failed"):
            await auth_service.approve_registration_request(
                request_id=uuid4(), admin_user_id=uuid4(), db=db
            )

        store.store.assert_not_called()

    async def test_approve_registration_request_store_failure_after_commit_keeps_user(
        self, mock_user_repo, mock_reg_request_repo
    ):
        """A store failure after a successful commit must not roll back the user.

        The store fails open by design, so the service must not treat its
        success as guaranteed, nor let its failure undo the committed user.
        """
        mock_reg_request_repo.get_by_id = AsyncMock(
            return_value=self._make_pending_request()
        )
        mock_reg_request_repo.update_status = AsyncMock(
            return_value=_claimed("approve@example.com")
        )

        mock_user_repo.get_by_email = AsyncMock(return_value=None)
        mock_user_repo.create = AsyncMock(
            return_value=MagicMock(
                id=uuid4(),
                email="approve@example.com",
                role=UserRole.VIEWER,
                is_active=True,
                password_hash=hash_password("TempPass123!"),
            )
        )
        mock_user_repo.update = AsyncMock()

        db = AsyncMock(spec=AsyncSession)
        db.commit = AsyncMock()

        # Mirrors TempPasswordStore.store's fail-open contract: log and return False.
        store = AsyncMock()
        store.store = AsyncMock(return_value=False)

        auth_service = AuthService(
            mock_user_repo, mock_reg_request_repo, temp_password_store=store
        )

        result = await auth_service.approve_registration_request(
            request_id=uuid4(), admin_user_id=uuid4(), db=db
        )

        assert result is not None
        assert "user_id" in result
        assert "retrieval_token" in result
        assert result["credential_stored"] is False
        mock_user_repo.create.assert_called_once()
        db.commit.assert_called()
        store.store.assert_called_once()

    async def test_approve_registration_request_missing_returns_absent(
        self, mock_user_repo, mock_reg_request_repo
    ):
        """A missing request returns the typed ABSENT refusal and writes nothing."""
        mock_reg_request_repo.update_status = AsyncMock(
            return_value=RegistrationTransition(
                outcome=RegistrationTransitionOutcome.ABSENT
            )
        )
        db = AsyncMock(spec=AsyncSession)
        store = AsyncMock()
        auth_service = AuthService(
            mock_user_repo, mock_reg_request_repo, temp_password_store=store
        )

        result = await auth_service.approve_registration_request(
            request_id=uuid4(), admin_user_id=uuid4(), db=db
        )

        assert isinstance(result, RegistrationTransition)
        assert result.outcome is RegistrationTransitionOutcome.ABSENT
        assert result.email is None
        mock_user_repo.create.assert_not_called()
        db.commit.assert_not_called()
        store.store.assert_not_called()

    async def test_approve_registration_request_non_pending_returns_not_pending(
        self, mock_user_repo, mock_reg_request_repo
    ):
        """An already-decided request returns NOT_PENDING, distinct from ABSENT."""
        mock_reg_request_repo.update_status = AsyncMock(
            return_value=RegistrationTransition(
                outcome=RegistrationTransitionOutcome.NOT_PENDING
            )
        )
        db = AsyncMock(spec=AsyncSession)
        store = AsyncMock()
        auth_service = AuthService(
            mock_user_repo, mock_reg_request_repo, temp_password_store=store
        )

        result = await auth_service.approve_registration_request(
            request_id=uuid4(), admin_user_id=uuid4(), db=db
        )

        assert isinstance(result, RegistrationTransition)
        assert result.outcome is RegistrationTransitionOutcome.NOT_PENDING
        assert result.outcome is not RegistrationTransitionOutcome.ABSENT
        mock_user_repo.create.assert_not_called()
        db.commit.assert_not_called()
        store.store.assert_not_called()

    # --- interface conformance ---

    async def test_auth_service_implements_iauth_service(self, auth_service):
        """AuthService must be a complete IAuthService implementation.

        A method added to the ABC but missed on the class is caught here.
        """
        from mkobi.interfaces.service_interfaces import IAuthService

        assert isinstance(auth_service, IAuthService)
        assert not getattr(auth_service, "__abstractmethods__", frozenset())

    # --- reset_password_admin ordering ---

    async def test_reset_password_admin_commit_precedes_store(
        self, mock_user_repo, mock_reg_request_repo
    ):
        """reset_password_admin must order commit before the Redis write too."""
        order: list[str] = []

        target_user_id = uuid4()
        mock_user = MagicMock()
        mock_user.id = target_user_id
        mock_user_repo.get_with_hash = AsyncMock(return_value=mock_user)

        async def _update(*_a, **_k):
            order.append("update")

        mock_user_repo.update = AsyncMock(side_effect=_update)

        db = AsyncMock(spec=AsyncSession)

        async def _commit() -> None:
            order.append("commit")

        db.commit = AsyncMock(side_effect=_commit)

        store = AsyncMock()

        def _store(*a, **k) -> bool:
            order.append("store")
            return True

        store.store = AsyncMock(side_effect=_store)

        auth_service = AuthService(
            mock_user_repo, mock_reg_request_repo, temp_password_store=store
        )

        result = await auth_service.reset_password_admin(
            user_id=target_user_id,
            admin_user_id=uuid4(),
            db=db,
        )

        assert result is not None
        assert order == ["update", "commit", "store"]

    # --- credential_stored reporting ---

    async def test_reset_password_admin_reports_credential_stored(
        self, mock_user_repo, mock_reg_request_repo
    ):
        """A successful store must report credential_stored True.

        This guards against polarity inversion - the most likely silent defect
        in the reporting path.
        """
        target_user_id = uuid4()
        admin_user_id = uuid4()
        mock_user = MagicMock()
        mock_user.id = target_user_id
        mock_user_repo.get_with_hash = AsyncMock(return_value=mock_user)
        mock_user_repo.update = AsyncMock()

        db = AsyncMock(spec=AsyncSession)
        db.commit = AsyncMock()

        store = AsyncMock()
        store.store = AsyncMock(return_value=True)

        auth_service = AuthService(
            mock_user_repo, mock_reg_request_repo, temp_password_store=store
        )

        result = await auth_service.reset_password_admin(
            user_id=target_user_id,
            admin_user_id=admin_user_id,
            db=db,
        )

        assert result is not None
        assert result["credential_stored"] is True
        assert result["user_id"] == str(target_user_id)
        assert "retrieval_token" in result
        store.store.assert_awaited_once()

    async def test_reset_password_admin_reports_credential_not_stored(
        self, mock_user_repo, mock_reg_request_repo
    ):
        """A swallowed Redis fault must report False and name both ids in a log.

        The committed user must survive: commit and update still happen.
        """
        from unittest.mock import patch

        target_user_id = uuid4()
        admin_user_id = uuid4()
        mock_user = MagicMock()
        mock_user.id = target_user_id
        mock_user_repo.get_with_hash = AsyncMock(return_value=mock_user)
        mock_user_repo.update = AsyncMock()

        db = AsyncMock(spec=AsyncSession)
        db.commit = AsyncMock()

        store = AsyncMock()
        store.store = AsyncMock(return_value=False)

        auth_service = AuthService(
            mock_user_repo, mock_reg_request_repo, temp_password_store=store
        )

        with patch("mkobi.services.auth_service.logger") as mock_logger:
            result = await auth_service.reset_password_admin(
                user_id=target_user_id,
                admin_user_id=admin_user_id,
                db=db,
            )

        assert result is not None
        assert result["credential_stored"] is False
        # The committed user is untouched.
        db.commit.assert_called_once()
        mock_user_repo.update.assert_called_once()
        assert mock_user_repo.update.call_args.kwargs["force_password_change"] is True

        # The ERROR must name both ids and neither secret.
        error_calls = [c for c in mock_logger.error.call_args_list]
        assert any(
            str(target_user_id) in str(c[0][0] % c[0][1:])
            and str(admin_user_id) in str(c[0][0] % c[0][1:])
            for c in error_calls
        ), "no ERROR named both the affected user and the administrator"
        formatted = [str(c[0][0] % c[0][1:]) for c in error_calls]
        generated_password = mock_user_repo.update.call_args.kwargs.get("password_hash")
        assert generated_password is not None
        for text in formatted:
            assert str(generated_password) not in text
        token = result["retrieval_token"]
        for text in formatted:
            assert token not in text

    async def test_reset_password_admin_no_store_wired_reports_not_stored(
        self, mock_user_repo, mock_reg_request_repo
    ):
        """With no store wired the response must report False and log both ids.

        This is the third failure variant: the None branch is a wiring defect,
        not a Redis outage.
        """
        from unittest.mock import patch

        target_user_id = uuid4()
        admin_user_id = uuid4()
        mock_user = MagicMock()
        mock_user.id = target_user_id
        mock_user_repo.get_with_hash = AsyncMock(return_value=mock_user)
        mock_user_repo.update = AsyncMock()

        db = AsyncMock(spec=AsyncSession)
        db.commit = AsyncMock()

        auth_service = AuthService(
            mock_user_repo, mock_reg_request_repo, temp_password_store=None
        )

        with patch("mkobi.services.auth_service.logger") as mock_logger:
            result = await auth_service.reset_password_admin(
                user_id=target_user_id,
                admin_user_id=admin_user_id,
                db=db,
            )

        assert result is not None
        assert result["credential_stored"] is False
        assert any(
            str(target_user_id) in str(c[0][0] % c[0][1:])
            and str(admin_user_id) in str(c[0][0] % c[0][1:])
            for c in mock_logger.error.call_args_list
        ), "no ERROR named both the affected user and the administrator"

    async def test_approve_registration_request_reports_credential_stored(
        self, mock_user_repo, mock_reg_request_repo
    ):
        """A successful store on the approval path must report True."""
        mock_reg_request_repo.get_by_id = AsyncMock(
            return_value=self._make_pending_request()
        )
        mock_reg_request_repo.update_status = AsyncMock(
            return_value=_claimed("approve@example.com")
        )

        mock_user_repo.get_by_email = AsyncMock(return_value=None)
        mock_user_repo.create = AsyncMock(
            return_value=MagicMock(
                id=uuid4(),
                email="approve@example.com",
                role=UserRole.VIEWER,
                is_active=True,
                password_hash=hash_password("TempPass123!"),
            )
        )
        mock_user_repo.update = AsyncMock()

        db = AsyncMock(spec=AsyncSession)
        db.commit = AsyncMock()

        store = AsyncMock()
        store.store = AsyncMock(return_value=True)

        auth_service = AuthService(
            mock_user_repo, mock_reg_request_repo, temp_password_store=store
        )

        result = await auth_service.approve_registration_request(
            request_id=uuid4(), admin_user_id=uuid4(), db=db
        )

        assert result is not None
        assert result["credential_stored"] is True
        assert "user_id" in result
        assert "retrieval_token" in result
        store.store.assert_awaited_once()

    async def test_approve_registration_request_reports_credential_not_stored(
        self, mock_user_repo, mock_reg_request_repo
    ):
        """A swallowed Redis fault on approval reports False and logs both ids."""
        from unittest.mock import patch

        admin_user_id = uuid4()
        created = MagicMock(
            id=uuid4(),
            email="approve@example.com",
            role=UserRole.VIEWER,
            is_active=True,
            password_hash=hash_password("TempPass123!"),
        )
        mock_reg_request_repo.get_by_id = AsyncMock(
            return_value=self._make_pending_request()
        )
        mock_reg_request_repo.update_status = AsyncMock(
            return_value=_claimed("approve@example.com")
        )

        mock_user_repo.get_by_email = AsyncMock(return_value=None)
        mock_user_repo.create = AsyncMock(return_value=created)
        mock_user_repo.update = AsyncMock()

        db = AsyncMock(spec=AsyncSession)
        db.commit = AsyncMock()

        store = AsyncMock()
        store.store = AsyncMock(return_value=False)

        auth_service = AuthService(
            mock_user_repo, mock_reg_request_repo, temp_password_store=store
        )

        with patch("mkobi.services.auth_service.logger") as mock_logger:
            result = await auth_service.approve_registration_request(
                request_id=uuid4(), admin_user_id=admin_user_id, db=db
            )

        assert result is not None
        assert result["credential_stored"] is False
        assert result["user_id"] == str(created.id)
        # The committed user survives.
        mock_user_repo.create.assert_called_once()
        db.commit.assert_called()
        store.store.assert_awaited_once()

        assert any(
            str(created.id) in str(c[0][0] % c[0][1:])
            and str(admin_user_id) in str(c[0][0] % c[0][1:])
            for c in mock_logger.error.call_args_list
        ), "no ERROR named both the affected user and the administrator"


def _configure_auth_lookup(mock_user_repo: AsyncMock, test_user: dict) -> None:
    """Make the mocked user repository resolve the authenticated test user.

    ``get_current_user_dependency`` now fetches the current user through
    ``AuthService.get_user_by_id``, which delegates to ``user_repo.get``. Tests
    that override ``get_auth_service`` with a service built on a mocked user
    repository must therefore let that lookup succeed for the token's user,
    otherwise authentication fails before the route under test runs.
    """
    mock_user_repo.get = AsyncMock(
        return_value=UserRead(
            id=test_user["id"],
            email=test_user["email"],
            role=test_user["role"],
            is_active=True,
            created_at=datetime.now(UTC),
        )
    )


class TestApproveRegistrationRouteOrdering:
    """Route-level assertions for the corrected approval sequence."""

    @pytest.fixture
    def mock_user_repo(self):
        """Create a mock user repository."""
        mock = AsyncMock()
        mock.get_by_email.return_value = None
        return mock

    @pytest.fixture
    def mock_reg_request_repo(self):
        """Create a mock registration request repository."""
        return AsyncMock()

    async def _seed_request(self, db_session):
        """Persist a pending registration request and return its id."""
        from mkobi.db.repositories.registration_request_repo import (
            RegistrationRequestRepository,
        )

        repo = RegistrationRequestRepository()
        req = await repo.create(
            email=f"route_approve_{uuid4().hex[:8]}@example.com",
            ip="127.0.0.1",
            db=db_session,
        )
        await db_session.commit()
        return req.id

    async def test_failed_commit_returns_rfc7807_and_no_credential(
        self,
        async_client,
        async_db_session,
        test_user,
        mock_user_repo,
        mock_reg_request_repo,
    ):
        """A commit failure yields the documented error and never stores a credential."""
        from mkobi.api.deps import (
            get_auth_service,
            get_registration_request_repository,
        )
        from mkobi.main import app

        request_id = await self._seed_request(async_db_session)

        mock_reg_request_repo.get_by_id = AsyncMock(
            return_value=MagicMock(
                status=RegistrationStatus.PENDING, email="route_approve@example.com"
            )
        )
        mock_reg_request_repo.update_status = AsyncMock(
            return_value=_claimed("approve@example.com")
        )
        mock_user_repo.get_by_email = AsyncMock(return_value=None)
        mock_user_repo.create = AsyncMock(
            return_value=MagicMock(
                id=uuid4(),
                email="route_approve@example.com",
                role=UserRole.VIEWER,
                is_active=True,
                password_hash=hash_password("TempPass123!"),
            )
        )
        mock_user_repo.update = AsyncMock()
        # Authentication now runs through the injected AuthService, so its
        # get_user_by_id must return the authenticated user for this token.
        _configure_auth_lookup(mock_user_repo, test_user)

        store = AsyncMock()
        failing_service = AuthService(
            mock_user_repo, mock_reg_request_repo, temp_password_store=store
        )
        # The approval path commits exactly once; that single commit is the one
        # forced to fail here.
        original_commit = async_db_session.commit
        commit_state = {"n": 0}

        async def _commit() -> None:
            commit_state["n"] += 1
            if commit_state["n"] >= 1:
                raise RuntimeError("commit failed")
            await original_commit()

        async_db_session.commit = _commit

        app.dependency_overrides[get_registration_request_repository] = lambda: (
            mock_reg_request_repo
        )
        app.dependency_overrides[get_auth_service] = lambda: failing_service

        try:
            response = await async_client.post(
                f"/admin/registration-requests/{request_id}/approve",
                headers={"Authorization": f"Bearer {test_user['token']}"},
            )
        finally:
            async_db_session.commit = original_commit

        assert response.status_code == 500
        assert response.json()["code"] == "INTERNAL_ERROR"
        store.store.assert_not_called()

    async def test_store_failure_after_commit_returns_success(
        self,
        async_client,
        async_db_session,
        test_user,
        mock_user_repo,
        mock_reg_request_repo,
    ):
        """A fail-open store after a successful commit must not turn the endpoint into a 500."""
        from mkobi.api.deps import (
            get_auth_service,
            get_registration_request_repository,
        )
        from mkobi.main import app

        request_id = await self._seed_request(async_db_session)

        mock_reg_request_repo.get_by_id = AsyncMock(
            return_value=MagicMock(
                status=RegistrationStatus.PENDING, email="route_approve@example.com"
            )
        )
        mock_reg_request_repo.update_status = AsyncMock(
            return_value=_claimed("approve@example.com")
        )
        mock_user_repo.get_by_email = AsyncMock(return_value=None)
        mock_user_repo.create = AsyncMock(
            return_value=MagicMock(
                id=uuid4(),
                email="route_approve@example.com",
                role=UserRole.VIEWER,
                is_active=True,
                password_hash=hash_password("TempPass123!"),
            )
        )
        mock_user_repo.update = AsyncMock()
        # Authentication now runs through the injected AuthService, so its
        # get_user_by_id must return the authenticated user for this token.
        _configure_auth_lookup(mock_user_repo, test_user)

        # Mirrors TempPasswordStore.store's fail-open contract: log and return False.
        store = AsyncMock()
        store.store = AsyncMock(return_value=False)

        service = AuthService(
            mock_user_repo, mock_reg_request_repo, temp_password_store=store
        )

        app.dependency_overrides[get_registration_request_repository] = lambda: (
            mock_reg_request_repo
        )
        app.dependency_overrides[get_auth_service] = lambda: service

        response = await async_client.post(
            f"/admin/registration-requests/{request_id}/approve",
            headers={"Authorization": f"Bearer {test_user['token']}"},
        )

        assert response.status_code == 200
        body = response.json()
        assert body["message"] == "Registration request approved"
        assert "user_id" in body
        assert "retrieval_token" in body
        assert body["credential_stored"] is False
        store.store.assert_called_once()


@pytest.mark.usefixtures("setup_test_database")
class TestIdentityLookupsStayOutOfAggregates:
    """A single-user identity lookup must never read ``aggregated_data``.

    ``User.dashboards`` is ``lazy="selectin"`` and ``Dashboard.aggregated_data``
    / ``Graph.aggregated_data`` are too, so an unadorned ``select(User)`` for a
    user who owns a dashboard eagerly materialises the whole aggregate set. On
    the representative B07 publication that made one identity lookup issue 14
    statements, two of them ``SELECT ... FROM aggregated_data`` over 132,104
    stored rows -- the login/status timeout this task fixes.

    The statements are recorded with a connection-level ``before_cursor_execute``
    listener (the pattern in ``tests/test_aggregated_read_path.py``), so the
    assertions are on the SQL that actually ran, not on a mock.
    """

    @staticmethod
    def _counter(connection):
        from sqlalchemy import event

        statements: list[str] = []

        def _record(conn, cursor, statement, parameters, context, executemany):
            statements.append(statement)

        event.listen(connection, "before_cursor_execute", _record)
        return statements, lambda: event.remove(
            connection, "before_cursor_execute", _record
        )

    async def _owned_dashboard_with_rows(self, db, owner_id):
        """A dashboard owned by ``owner_id`` holding real aggregate rows."""
        from mkobi.data.storage.manager import StorageManager
        from mkobi.db.repositories.access_repo import AccessRepository
        from mkobi.db.repositories.dashboard_repo import DashboardRepository
        from mkobi.db.repositories.graph_repo import GraphRepository
        from mkobi.models.enums import DashboardPermission
        from mkobi.models.graph import GraphCreate
        from mkobi.services.dashboard_service import DashboardService
        from mkobi.services.graph_service import GraphService

        service = DashboardService(DashboardRepository(), AccessRepository())
        dashboard = await service.create_dashboard(
            name=f"identity-bound-{uuid4().hex[:8]}",
            config={"graph_types": ["bar"]},
            owner_id=owner_id,
            db=db,
        )
        graph = await GraphService(GraphRepository()).create(
            GraphCreate(
                name="Identity Bound Graph",
                type="bar",
                dashboard_id=dashboard.id,
                config={},
                dimensions=["category"],
                metrics=["revenue"],
            ),
            db=db,
        )
        await AccessRepository().grant_access(
            db=db,
            user_id=owner_id,
            dashboard_id=dashboard.id,
            permission=DashboardPermission.VIEW,
        )
        await StorageManager(db=db).save_aggregates(
            dashboard_id=dashboard.id,
            aggregates=[
                {
                    "graph_id": graph.id,
                    "dims": {"category": f"cat-{i}"},
                    "metrics": {"revenue": i},
                }
                for i in range(5)
            ],
            clear_old=True,
        )
        await db.commit()
        return dashboard.id

    async def test_identity_lookup_never_selects_aggregates(
        self, async_db_session, test_user
    ):
        """``get`` resolves the identity with one statement and no aggregate read.

        Pre-fix this method issued 14 statements including
        ``SELECT aggregated_data... FROM aggregated_data`` twice; the assertion
        fails on that code and passes only once the lookup is bounded.
        """
        from mkobi.db.repositories.user_repo import UserRepository

        await self._owned_dashboard_with_rows(async_db_session, test_user["id"])
        user_id = test_user["id"]
        statements, remove = self._counter(
            (await async_db_session.connection()).sync_connection
        )
        try:
            user = await UserRepository().get(user_id, async_db_session)
        finally:
            remove()

        assert user is not None and user.id == user_id
        aggregate_reads = [s for s in statements if "aggregated_data" in s.lower()]
        assert aggregate_reads == []
        assert len(statements) == 1
        assert "from users" in " ".join(statements[0].split()).lower()

    async def test_every_identity_lookup_is_bounded(self, async_db_session, test_user):
        """All four identity/credential lookups read one row and no aggregates."""
        from mkobi.db.repositories.user_repo import UserRepository

        such_id = test_user["id"]
        email = test_user["email"]
        await self._owned_dashboard_with_rows(async_db_session, such_id)
        repository = UserRepository()
        cases = (
            ("get", lambda: repository.get(such_id, async_db_session)),
            ("get_by_email", lambda: repository.get_by_email(email, async_db_session)),
            (
                "get_by_email_with_hash",
                lambda: repository.get_by_email_with_hash(email, async_db_session),
            ),
            (
                "get_with_hash",
                lambda: repository.get_with_hash(such_id, async_db_session),
            ),
        )
        for name, call in cases:
            statements, remove = self._counter(
                (await async_db_session.connection()).sync_connection
            )
            try:
                result = await call()
            finally:
                remove()
            assert result is not None, name
            assert [s for s in statements if "aggregated_data" in s.lower()] == [], name
            assert len(statements) == 1, (name, statements)

    async def test_identity_object_cannot_silently_load_a_relationship(
        self, async_db_session, test_user
    ):
        """The returned identity refuses relationship access instead of loading.

        ``raiseload`` is the tripwire: a future caller that touches
        ``user.dashboards`` fails loudly rather than dragging the aggregate
        volume back into the login path.
        """
        from sqlalchemy.exc import InvalidRequestError

        from mkobi.db.repositories.user_repo import UserRepository

        await self._owned_dashboard_with_rows(async_db_session, test_user["id"])
        user = await UserRepository().get_with_hash(test_user["id"], async_db_session)
        assert user is not None
        with pytest.raises(InvalidRequestError):
            _ = user.dashboards


@pytest.mark.usefixtures("setup_test_database")
class TestRegistrationTransitionDecisions:
    """Real-PostgreSQL proof of the pending-only registration transition.

    The approval transaction and its two-session race live here because the
    decision is a row-level conditional ``UPDATE`` whose semantics only a real
    database demonstrates. Every test commits its own rows (the ``async_db_session``
    fixture does not undo committed work), so each one cleans up in ``finally``.
    """

    @pytest.fixture
    def mock_user_repo(self):
        """A user repository double for the mocked mapping tests."""
        mock = AsyncMock()
        mock.get_by_email.return_value = None
        return mock

    @pytest.fixture
    def mock_reg_request_repo(self):
        """A registration request repository double for the mocked tests."""
        return AsyncMock()

    @staticmethod
    async def _create_reviewer(session_maker, email: str, role=UserRole.ADMIN) -> UUID:
        from mkobi.db.repositories.user_repo import UserRepository

        async with session_maker() as session:
            user = await UserRepository().create(
                db=session,
                email=email,
                password_hash=hash_password("ReviewerPass123!"),
                role=role,
            )
            await session.commit()
            assert user is not None
            return user.id

    @staticmethod
    async def _seed_request(session_maker, email: str) -> UUID:
        from mkobi.db.repositories.registration_request_repo import (
            RegistrationRequestRepository,
        )

        async with session_maker() as session:
            request = await RegistrationRequestRepository().create(
                email, "127.0.0.1", session
            )
            assert request is not None
            await session.commit()
            return request.id

    @staticmethod
    async def _cleanup(
        session_maker, emails: tuple[str, ...], request_emails: tuple[str, ...]
    ) -> None:
        from mkobi.db.models.registration_request import RegistrationRequest
        from mkobi.db.models.user import User

        async with session_maker() as session:
            if request_emails:
                await session.execute(
                    delete(RegistrationRequest).where(
                        RegistrationRequest.email.in_(request_emails)
                    )
                )
            if emails:
                await session.execute(delete(User).where(User.email.in_(emails)))
            await session.commit()

    @staticmethod
    async def _approve(session_maker, request_id, admin_id, store):
        from mkobi.db.repositories.registration_request_repo import (
            RegistrationRequestRepository,
        )
        from mkobi.db.repositories.user_repo import UserRepository

        async with session_maker() as session:
            service = AuthService(
                UserRepository(),
                RegistrationRequestRepository(),
                temp_password_store=store,
            )
            return await service.approve_registration_request(
                request_id=request_id, admin_user_id=admin_id, db=session
            )

    @staticmethod
    async def _reject_through_endpoint(session_maker, request_id, admin_id):
        """Run the real reject endpoint handler on its own session."""
        from types import SimpleNamespace

        from mkobi.api.routes.admin import (
            reject_registration_request_admin_endpoint,
        )
        from mkobi.db.repositories.registration_request_repo import (
            RegistrationRequestRepository,
        )

        async with session_maker() as session:
            return await reject_registration_request_admin_endpoint(
                request_id=request_id,
                admin_user=SimpleNamespace(id=admin_id),
                db=session,
                repo=RegistrationRequestRepository(),
            )

    @staticmethod
    async def _read_decision(session_maker, request_id):
        from mkobi.db.models.registration_request import RegistrationRequest

        async with session_maker() as session:
            row = await session.get(RegistrationRequest, request_id)
            assert row is not None
            return row.status, row.reviewed_by

    @staticmethod
    async def _count_users(session_maker, email: str) -> int:
        from mkobi.db.models.user import User

        async with session_maker() as session:
            return int(
                await session.scalar(
                    select(func.count()).select_from(User).where(User.email == email)
                )
            )

    async def test_concurrent_approvals_commit_exactly_one(
        self, async_session_maker
    ) -> None:
        """Two approvals race; exactly one claims, provisions and stores."""
        email = f"race_approve_{uuid4().hex[:8]}@example.com"
        reviewer_a_email = f"reviewer_a_{uuid4().hex[:8]}@example.com"
        reviewer_b_email = f"reviewer_b_{uuid4().hex[:8]}@example.com"
        request_id = await self._seed_request(async_session_maker, email)
        admin_a = await self._create_reviewer(async_session_maker, reviewer_a_email)
        admin_b = await self._create_reviewer(async_session_maker, reviewer_b_email)
        store_a = AsyncMock()
        store_b = AsyncMock()
        store_a.store = AsyncMock(return_value=True)
        store_b.store = AsyncMock(return_value=True)

        try:
            results = await asyncio.gather(
                self._approve(async_session_maker, request_id, admin_a, store_a),
                self._approve(async_session_maker, request_id, admin_b, store_b),
                return_exceptions=True,
            )

            successes = [r for r in results if isinstance(r, dict)]
            refusals = [r for r in results if isinstance(r, RegistrationTransition)]
            assert len(successes) == 1, results
            assert len(refusals) == 1, results
            assert refusals[0].outcome is RegistrationTransitionOutcome.NOT_PENDING

            status, reviewer = await self._read_decision(
                async_session_maker, request_id
            )
            assert status is RegistrationStatus.APPROVED
            assert reviewer in {admin_a, admin_b}
            assert await self._count_users(async_session_maker, email) == 1

            # Exactly one post-commit credential publication.
            winner_store = store_a if reviewer == admin_a else store_b
            loser_store = store_b if reviewer == admin_a else store_a
            winner_store.store.assert_awaited_once()
            loser_store.store.assert_not_awaited()
        finally:
            await self._cleanup(
                async_session_maker,
                (email, reviewer_a_email, reviewer_b_email),
                (email,),
            )

    async def test_concurrent_approve_and_reject_commit_exactly_one(
        self, async_session_maker
    ) -> None:
        """Approve and reject race; the winner's decision is the only durable one."""
        await self._assert_approve_reject_race(async_session_maker, approve_first=True)

    async def test_concurrent_reject_and_approve_commit_exactly_one(
        self, async_session_maker
    ) -> None:
        """The same pair with the reject scheduled first."""
        await self._assert_approve_reject_race(async_session_maker, approve_first=False)

    async def _assert_approve_reject_race(
        self, session_maker, *, approve_first: bool
    ) -> None:
        from mkobi.models.auth import SuccessResponse

        email = f"race_mixed_{uuid4().hex[:8]}@example.com"
        approver_email = f"approver_{uuid4().hex[:8]}@example.com"
        rejecter_email = f"rejecter_{uuid4().hex[:8]}@example.com"
        request_id = await self._seed_request(session_maker, email)
        approver = await self._create_reviewer(session_maker, approver_email)
        rejecter = await self._create_reviewer(session_maker, rejecter_email)
        store = AsyncMock()
        store.store = AsyncMock(return_value=True)

        approve_call = self._approve(session_maker, request_id, approver, store)
        reject_call = self._reject_through_endpoint(session_maker, request_id, rejecter)
        ordered = (
            (approve_call, reject_call)
            if approve_first
            else (reject_call, approve_call)
        )

        try:
            results = await asyncio.gather(*ordered, return_exceptions=True)
            approve_result, reject_result = (
                (results[0], results[1]) if approve_first else (results[1], results[0])
            )

            approve_won = isinstance(approve_result, dict)
            reject_won = isinstance(reject_result, SuccessResponse)
            assert approve_won is not reject_won, results

            status, reviewer = await self._read_decision(session_maker, request_id)
            if approve_won:
                assert status is RegistrationStatus.APPROVED
                assert reviewer == approver
                assert await self._count_users(session_maker, email) == 1
                store.store.assert_awaited_once()
            else:
                assert status is RegistrationStatus.REJECTED
                assert reviewer == rejecter
                assert await self._count_users(session_maker, email) == 0
                store.store.assert_not_awaited()
        finally:
            await self._cleanup(
                session_maker, (email, approver_email, rejecter_email), (email,)
            )

    async def test_preexisting_user_email_returns_duplicate_and_keeps_pending(
        self, async_session_maker
    ) -> None:
        """A pre-existing user email is the 409 refusal; the request stays pending."""
        from mkobi.db.models.registration_request import RegistrationRequest
        from mkobi.db.repositories.user_repo import UserRepository
        from mkobi.utils.exceptions import AppException

        email = f"preexisting_{uuid4().hex[:8]}@example.com"
        reviewer_email = f"reviewer_{uuid4().hex[:8]}@example.com"
        request_id = await self._seed_request(async_session_maker, email)
        reviewer = await self._create_reviewer(async_session_maker, reviewer_email)
        async with async_session_maker() as session:
            existing = await UserRepository().create(
                db=session,
                email=email,
                password_hash=hash_password("ExistingPass123!"),
                role=UserRole.VIEWER,
            )
            await session.commit()
            assert existing is not None

        store = AsyncMock()
        try:
            with pytest.raises(AppException) as caught:
                await self._approve(async_session_maker, request_id, reviewer, store)

            assert caught.value.code.value == "DUPLICATE_RESOURCE"
            assert caught.value.status_code == 409
            store.store.assert_not_awaited()

            async with async_session_maker() as session:
                row = await session.get(RegistrationRequest, request_id)
                assert row is not None
                assert row.status is RegistrationStatus.PENDING
                assert row.reviewed_by is None
            assert await self._count_users(async_session_maker, email) == 1
        finally:
            await self._cleanup(async_session_maker, (email, reviewer_email), (email,))

    async def test_user_creation_race_returns_duplicate_refusal(
        self, mock_user_repo, mock_reg_request_repo
    ) -> None:
        """A losing unique-index race maps to 409, not a 500."""
        from mkobi.utils.exceptions import AppException

        mock_reg_request_repo.update_status = AsyncMock(
            return_value=_claimed("race@example.com")
        )
        mock_user_repo.get_by_email = AsyncMock(return_value=None)
        # The asyncpg wrapper drops the constraint name, so production reads the
        # user-email identity from the failing statement. The double mirrors that
        # shape; the real-driver proof lives in
        # ``test_real_duplicate_email_is_classified_and_refused``.
        mock_user_repo.create = AsyncMock(
            side_effect=IntegrityError(
                "INSERT INTO users (email) VALUES ($1)",
                ("race@example.com",),
                _Orig("23505"),
            )
        )
        db = AsyncMock(spec=AsyncSession)
        store = AsyncMock()
        service = AuthService(
            mock_user_repo, mock_reg_request_repo, temp_password_store=store
        )

        with pytest.raises(AppException) as caught:
            await service.approve_registration_request(uuid4(), uuid4(), db)

        assert caught.value.code.value == "DUPLICATE_RESOURCE"
        assert caught.value.status_code == 409
        db.rollback.assert_awaited()
        db.commit.assert_not_awaited()
        store.store.assert_not_awaited()

    async def test_unrelated_integrity_violation_is_not_a_duplicate(
        self, mock_user_repo, mock_reg_request_repo
    ) -> None:
        """A check-constraint failure keeps propagating to the 500 contract."""
        mock_reg_request_repo.update_status = AsyncMock(
            return_value=_claimed("check@example.com")
        )
        mock_user_repo.get_by_email = AsyncMock(return_value=None)
        mock_user_repo.create = AsyncMock(
            side_effect=IntegrityError(
                "INSERT INTO users (email) VALUES ($1)",
                ("check@example.com",),
                _Orig("23514", "users_email_length_check"),
            )
        )
        db = AsyncMock(spec=AsyncSession)
        service = AuthService(
            mock_user_repo, mock_reg_request_repo, temp_password_store=AsyncMock()
        )

        # Not an AppException/409: the unrelated integrity failure keeps its
        # type and reaches the central server-error handler.
        with pytest.raises(IntegrityError):
            await service.approve_registration_request(uuid4(), uuid4(), db)

    async def test_primary_key_unique_violation_is_not_a_duplicate(
        self, mock_user_repo, mock_reg_request_repo
    ) -> None:
        """A named users-primary-key 23505 is not the email duplicate; it propagates.

        When the driver does surface the constraint name, the classifier must
        trust the name over the shared ``INSERT INTO users`` statement. A users
        primary-key collision (``users_pkey``) is not the email unique index, so
        it keeps propagating instead of becoming a false 409. With a dropped
        name the shared statement prefix cannot separate the two, but a users
        primary-key collision is a ``uuid4``/``gen_random_uuid`` event, so it is
        out of practical reach.
        """
        mock_reg_request_repo.update_status = AsyncMock(
            return_value=_claimed("pk@example.com")
        )
        mock_user_repo.get_by_email = AsyncMock(return_value=None)
        mock_user_repo.create = AsyncMock(
            side_effect=IntegrityError(
                "INSERT INTO users (id, email) VALUES ($1, $2)",
                (uuid4(), "pk@example.com"),
                _Orig("23505", "users_pkey"),
            )
        )
        db = AsyncMock(spec=AsyncSession)
        service = AuthService(
            mock_user_repo, mock_reg_request_repo, temp_password_store=AsyncMock()
        )

        with pytest.raises(IntegrityError):
            await service.approve_registration_request(uuid4(), uuid4(), db)

    async def test_real_duplicate_email_is_classified_and_refused(
        self, async_session_maker
    ) -> None:
        """A duplicate users email through the real driver is a typed 409.

        The pre-check is blinded (``_PreCheckMissRepository``) so the real unique
        index is the authority: asyncpg raises the 23505 with no constraint name
        and an ``INSERT INTO users`` statement, which is exactly the branch the
        classifier takes in production.
        """
        from mkobi.services.auth_service import _is_users_email_unique_violation
        from mkobi.utils.exceptions import AppException

        email = f"driver_dup_{uuid4().hex[:8]}@example.com"
        await self._create_reviewer(async_session_maker, email, role=UserRole.VIEWER)

        try:
            async with async_session_maker() as session:
                with pytest.raises(IntegrityError) as raised:
                    await UserRepository().create(
                        db=session,
                        email=email,
                        password_hash=hash_password("Duplicate123!"),
                        role=UserRole.VIEWER,
                    )
                await session.rollback()

            driver_error = raised.value
            assert getattr(driver_error.orig, "sqlstate", None) == "23505"
            # The asyncpg wrapper drops the constraint name; the statement is the
            # identity the operative branch reads.
            assert getattr(driver_error.orig, "constraint_name", None) is None
            assert (
                (driver_error.statement or "")
                .lstrip()
                .lower()
                .startswith("insert into users ")
            )
            assert _is_users_email_unique_violation(driver_error) is True

            async with async_session_maker() as session:
                service = AuthService(_PreCheckMissRepository(), AsyncMock())
                with pytest.raises(AppException) as refusal:
                    await service.create_user(
                        email,
                        "Duplicate123!",
                        UserRole.VIEWER,
                        session,
                    )
            assert refusal.value.code.value == "DUPLICATE_RESOURCE"
            assert refusal.value.status_code == 409
            # No false success: the duplicate never became a second row.
            assert await self._count_users(async_session_maker, email) == 1
        finally:
            await self._cleanup(async_session_maker, (email,), ())

    async def test_real_preexisting_email_preecheck_refuses_as_duplicate(
        self, async_session_maker
    ) -> None:
        """The pre-check path also refuses through a real committed duplicate."""
        from mkobi.utils.exceptions import AppException

        email = f"driver_precheck_{uuid4().hex[:8]}@example.com"
        await self._create_reviewer(async_session_maker, email, role=UserRole.VIEWER)

        try:
            async with async_session_maker() as session:
                service = AuthService(UserRepository(), AsyncMock())
                with pytest.raises(AppException) as refusal:
                    await service.create_user(
                        email,
                        "Duplicate123!",
                        UserRole.VIEWER,
                        session,
                    )
            assert refusal.value.code.value == "DUPLICATE_RESOURCE"
            assert refusal.value.status_code == 409
            assert await self._count_users(async_session_maker, email) == 1
        finally:
            await self._cleanup(async_session_maker, (email,), ())

    async def test_failure_between_claim_and_commit_allows_retry(
        self, async_session_maker
    ) -> None:
        """A failure after the claim rolls it back with the user; retry succeeds."""
        from mkobi.db.models.registration_request import RegistrationRequest
        from mkobi.db.repositories.registration_request_repo import (
            RegistrationRequestRepository,
        )

        email = f"retry_{uuid4().hex[:8]}@example.com"
        reviewer_email = f"reviewer_{uuid4().hex[:8]}@example.com"
        request_id = await self._seed_request(async_session_maker, email)
        reviewer = await self._create_reviewer(async_session_maker, reviewer_email)
        store = AsyncMock()
        store.store = AsyncMock(return_value=True)

        failing_repo = _FailingFlagRepository()
        async with async_session_maker() as session:
            service = AuthService(
                failing_repo,
                RegistrationRequestRepository(),
                temp_password_store=store,
            )
            with pytest.raises(RuntimeError, match="injected failure"):
                await service.approve_registration_request(
                    request_id, reviewer, session
                )

        try:
            # The claim and the user insert were rolled back together.
            async with async_session_maker() as session:
                row = await session.get(RegistrationRequest, request_id)
                assert row is not None
                assert row.status is RegistrationStatus.PENDING
                assert row.reviewed_by is None
            assert await self._count_users(async_session_maker, email) == 0
            store.store.assert_not_awaited()

            # A retry from PENDING succeeds and creates exactly one user.
            result = await self._approve(
                async_session_maker, request_id, reviewer, store
            )
            assert isinstance(result, dict)
            assert await self._count_users(async_session_maker, email) == 1
            status, recorded = await self._read_decision(
                async_session_maker, request_id
            )
            assert status is RegistrationStatus.APPROVED
            assert recorded == reviewer
        finally:
            await self._cleanup(async_session_maker, (email, reviewer_email), (email,))

    async def test_update_status_on_already_approved_is_not_pending(
        self, async_session_maker
    ) -> None:
        """Rejecting an approved row is NOT_PENDING and changes nothing."""
        from mkobi.db.models.registration_request import RegistrationRequest
        from mkobi.db.repositories.registration_request_repo import (
            RegistrationRequestRepository,
        )

        email = f"approved_{uuid4().hex[:8]}@example.com"
        approver_email = f"approver_{uuid4().hex[:8]}@example.com"
        rejecter_email = f"rejecter_{uuid4().hex[:8]}@example.com"
        request_id = await self._seed_request(async_session_maker, email)
        approver = await self._create_reviewer(async_session_maker, approver_email)
        rejecter = await self._create_reviewer(async_session_maker, rejecter_email)
        repo = RegistrationRequestRepository()

        async with async_session_maker() as session:
            claimed = await repo.update_status(
                request_id,
                RegistrationStatus.APPROVED,
                session,
                reviewed_by=approver,
            )
            assert claimed.outcome is RegistrationTransitionOutcome.CLAIMED
            await session.commit()

        try:
            async with async_session_maker() as session:
                result = await repo.update_status(
                    request_id,
                    RegistrationStatus.REJECTED,
                    session,
                    reviewed_by=rejecter,
                )
                await session.rollback()
                assert result.outcome is RegistrationTransitionOutcome.NOT_PENDING

            async with async_session_maker() as session:
                row = await session.get(RegistrationRequest, request_id)
                assert row is not None
                assert row.status is RegistrationStatus.APPROVED
                assert row.reviewed_by == approver
        finally:
            await self._cleanup(
                async_session_maker, (email, approver_email, rejecter_email), (email,)
            )

    async def test_update_status_on_missing_row_is_absent(
        self, async_session_maker
    ) -> None:
        """A missing id is ABSENT, not NOT_PENDING, with no write."""
        from mkobi.db.repositories.registration_request_repo import (
            RegistrationRequestRepository,
        )

        async with async_session_maker() as session:
            result = await RegistrationRequestRepository().update_status(
                uuid4(), RegistrationStatus.REJECTED, session
            )
            await session.rollback()
        assert result.outcome is RegistrationTransitionOutcome.ABSENT

    async def test_conflicting_insert_leaves_one_request(
        self, async_session_maker
    ) -> None:
        """Two inserts of one email leave exactly one row; the loser is None."""
        from mkobi.db.models.registration_request import RegistrationRequest
        from mkobi.db.repositories.registration_request_repo import (
            RegistrationRequestRepository,
        )

        email = f"insert_race_{uuid4().hex[:8]}@example.com"
        repo = RegistrationRequestRepository()

        async with async_session_maker() as first_session:
            first = await repo.create(email, "127.0.0.1", first_session)
            assert first is not None
            await first_session.commit()

        try:
            async with async_session_maker() as second_session:
                second = await repo.create(email, "127.0.0.1", second_session)
                await second_session.commit()
            assert second is None

            async with async_session_maker() as count_session:
                count = await count_session.scalar(
                    select(func.count())
                    .select_from(RegistrationRequest)
                    .where(RegistrationRequest.email == email)
                )
            assert count == 1
        finally:
            await self._cleanup(async_session_maker, (), (email,))


class _Orig:
    """Minimal driver-error double exposing the SQLSTATE the classifier reads."""

    def __init__(self, sqlstate: str, constraint_name: str | None = None) -> None:
        self.sqlstate = sqlstate
        self.constraint_name = constraint_name


class _PreCheckMissRepository(UserRepository):
    """Real insert behind a pre-check that always reports no such email.

    Models the lost pre-check/insert race without stubbing the write: the
    duplicate pre-check sees nothing, so the unique index is the authority and
    the real driver's ``IntegrityError`` must be classified.
    """

    async def get_by_email(self, email: str, db: AsyncSession) -> UserRead | None:
        return None


class _FailingFlagRepository(UserRepository):
    """User repository whose flag write fails after the claim, before commit."""

    async def update(self, id, db, **kwargs):
        if kwargs.get("force_password_change"):
            raise RuntimeError("injected failure between claim and commit")
        return await super().update(id, db, **kwargs)
