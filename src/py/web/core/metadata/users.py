"""User accounts (OAuth + local admin) and tenant-ownership claiming."""

import time
import uuid
from collections.abc import Mapping
from datetime import timedelta

from sqlalchemy.orm import Session

from web.core.clock import local_now
from web.core.metadata._base import DBBase
from web.core.metadata.models import RevokedSession, User


def _admin(session: Session, email: str, name: str) -> User:
    """The account with this email, made an administrator; a new local one if there is none."""
    user = session.query(User).filter(User.email == email.lower()).first()
    if not user:
        user = User(id=uuid.uuid4().hex, email=email.lower(), name=name, provider="local", provider_sub="admin")
        session.add(user)
    user.is_admin = True
    return user


class UserMixin(DBBase):
    """Provide user-account and tenant-ownership operations."""

    def get_user(self, user_id: str) -> User | None:
        """Return a user by id, or ``None`` if it does not exist."""
        with self.read_session() as session:
            user = session.get(User, user_id)
            if user:
                session.expunge(user)
            return user

    def get_user_by_email(self, email: str) -> User | None:
        """Return a user by case-insensitive email address, if present."""
        with self.read_session() as session:
            user = session.query(User).filter(User.email == email.lower()).first()
            if user:
                session.expunge(user)
            return user

    def upsert_oauth_user(self, profile: Mapping[str, str | None], *, is_admin: bool = False) -> User:
        """Create or refresh a user from an OAuth profile.

        The profile contains ``provider``, ``sub``, ``name``, ``avatar`` and, when the provider has vouched for
        one, ``email``. A person is their ``(provider, sub)``. A second sign-in method is joined to the same
        account only through a verified email; a provider without one (X) never matches by anything but its id,
        so a handle that changes hands can't land in the previous owner's account.
        """
        provider, sub = (profile.get(key) for key in ("provider", "sub"))
        email = profile.get("email") or None
        if not isinstance(provider, str) or not isinstance(sub, str):
            raise TypeError(profile)

        with self.write_session() as session:
            user = session.query(User).filter(User.provider == provider, User.provider_sub == sub).first()
            if not user and email:
                user = session.query(User).filter(User.email == email).first()
            if user:
                user.name = profile.get("name") or user.name
                user.avatar_url = profile.get("avatar") or user.avatar_url
                user.provider = provider
                user.provider_sub = sub
                user.email = user.email or email
                user.last_login_at = local_now()
                if is_admin:
                    user.is_admin = True
            else:
                user = User(
                    id=uuid.uuid4().hex,
                    email=email,
                    name=profile.get("name"),
                    avatar_url=profile.get("avatar"),
                    provider=provider,
                    provider_sub=sub,
                    is_admin=is_admin,
                    last_login_at=local_now(),
                )
                session.add(user)
            session.commit()
            session.refresh(user)
            session.expunge(user)
            return user

    def revoke_session(self, token_id: str, expires: int) -> None:
        """Refuse this login cookie (which dies at unix time `expires`) from now on, and forget the lapsed ones."""
        expires_at = local_now() + timedelta(seconds=max(0, expires - time.time()))
        with self.write_session() as session:
            session.query(RevokedSession).filter(RevokedSession.expires_at <= local_now()).delete()
            session.merge(RevokedSession(token_id=token_id, expires_at=expires_at))
            session.commit()

    def session_revoked(self, token_id: str) -> bool:
        """Whether this login cookie was signed out."""
        with self.read_session() as session:
            return session.get(RevokedSession, token_id) is not None

    def user_ids(self) -> set[str]:
        """Every user's id."""
        with self.read_session() as session:
            return {row[0] for row in session.query(User.id).all()}

    def list_users(self) -> list[User]:
        """Every user, by email."""
        with self.read_session() as session:
            users = session.query(User).order_by(User.email).all()
            session.expunge_all()
            return users

    def set_user_disk_quota(self, user_id: str, quota_mb: int | None) -> bool:
        """Set how much disk the user's files may take (None = no limit); False when there is no such user."""
        with self.write_session() as session:
            user = session.get(User, user_id)
            if not user:
                return False
            user.disk_quota_mb = quota_mb
            session.commit()
            return True

    def count_users(self) -> int:
        """Return the number of registered users."""
        with self.read_session() as session:
            return session.query(User).count()

    def ensure_admin(self, email: str, name: str = "Admin") -> User:
        """Create or promote an administrator account.

        Promoting an existing user does not change their sign-in provider.
        """
        with self.write_session() as session:
            user = _admin(session, email, name)
            session.commit()
            session.refresh(user)
            session.expunge(user)
            return user

    def set_user_api_keys(self, user_id: str, api_keys_json: str | None) -> None:
        """Store the user's (encrypted) provider keys blob."""
        with self.write_session() as session:
            user = session.get(User, user_id)
            if user:
                user.api_keys_json = api_keys_json
                session.commit()

    def set_user_upload_prefs(self, user_id: str, upload_prefs_json: str | None) -> None:
        """Store source-media hosting preferences for a user.

        Pass ``None`` to use the instance default.
        """
        with self.write_session() as session:
            user = session.get(User, user_id)
            if user:
                user.upload_prefs_json = upload_prefs_json
                session.commit()

    def list_api_key_blobs(self) -> list[str]:
        """Return non-empty API-key blobs stored for all users.

        Used to determine whether the database already contains encrypted keys.
        """
        with self.read_session() as session:
            return [user.api_keys_json for user in session.query(User) if user.api_keys_json]

    def create_local_admin(self, email: str, password_hash: str, name: str = "Admin") -> User:
        """Create or update a local email-and-password administrator.

        The caller enforces that the email is allowed for administration.
        """
        with self.write_session() as session:
            user = _admin(session, email, name)
            if user.password_hash:  # a new password ends the sessions the old one made
                user.session_version += 1
            user.password_hash = password_hash
            session.commit()
            session.refresh(user)
            session.expunge(user)
            return user

    def bump_session_version(self, user_id: str) -> int:
        """Invalidate every login cookie made so far for this user; return the version new ones carry."""
        with self.write_session() as session:
            user = session.get(User, user_id)
            if not user:
                return 0
            user.session_version += 1
            session.commit()
            return user.session_version

    def set_user_password(self, user_id: str, password_hash: str) -> None:
        """Replace a user's stored password hash (e.g. after a transparent rehash)."""
        with self.write_session() as session:
            user = session.get(User, user_id)
            if user:
                user.password_hash = password_hash
                session.commit()
