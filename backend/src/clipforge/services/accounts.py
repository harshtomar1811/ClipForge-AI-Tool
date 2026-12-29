"""Your accounts on other platforms: connect, keep the keys fresh, and disconnect."""

import hashlib
import logging
import threading
import time
import uuid
from collections.abc import Sequence
from dataclasses import dataclass, replace
from datetime import timedelta

from sqlalchemy import CursorResult, delete, func, select, update
from sqlalchemy.orm import Session

from clipforge.core.config import Settings
from clipforge.core.errors import AppError, NotFoundError
from clipforge.db.models import Post, PostStatus, SocialAccount, SocialLogin
from clipforge.db.types import utc_now
from clipforge.social.registry import find_platform, new_secret
from clipforge.social.rules import TITLES
from clipforge.social.types import (
    AccountState,
    FoundAccount,
    PlatformName,
    SocialError,
    Tokens,
    Trouble,
)
from clipforge.social.vault import Vault

logger = logging.getLogger(__name__)

LOGIN_MINUTES = 10
# New keys are fetched a little earlier, so they never end in the middle of an upload.
REFRESH_BEFORE = timedelta(minutes=30)

# Two threads must not swap the same key at the same time.
_refreshing = threading.Lock()


class PlatformProblem(AppError):
    """A platform said no. The page shows the message as it is."""

    code = "platform_problem"

    def __init__(self, error: SocialError) -> None:
        details = {"trouble": error.trouble.value, "code": error.code, "log_id": error.log_id}
        super().__init__(error.message, details=details)


def list_accounts(session: Session) -> Sequence[SocialAccount]:
    return session.scalars(
        select(SocialAccount).order_by(SocialAccount.platform, SocialAccount.name)
    ).all()


def get_account(session: Session, account_id: uuid.UUID) -> SocialAccount:
    account = session.get(SocialAccount, account_id)
    if account is None:
        raise NotFoundError("This account is not connected any more.")
    return account


def count_planned(session: Session, account_id: uuid.UUID) -> int:
    waiting = (Post.account_id == account_id) & (Post.status == PostStatus.PLANNED)
    return session.scalar(select(func.count()).select_from(Post).where(waiting)) or 0


# Connecting


def begin_login(session: Session, settings: Settings, name: PlatformName) -> str:
    """The address of the platform's own sign-in page, with a one-time code inside."""
    now = utc_now()
    try:
        platform = find_platform(settings, name)
        state, verifier = new_secret(), new_secret()
        locked = Vault(settings).lock_text(verifier)
    except SocialError as error:
        raise PlatformProblem(error) from error
    session.execute(delete(SocialLogin).where(SocialLogin.expires_at < now))
    session.add(
        SocialLogin(
            state_hash=_hash(state),
            platform=name,
            verifier=locked,
            expires_at=now + timedelta(minutes=LOGIN_MINUTES),
        )
    )
    session.commit()
    return platform.login_address(state, verifier)


def finish_login(
    session: Session, settings: Settings, name: PlatformName, *, state: str, code: str
) -> list[SocialAccount]:
    """The platform sent you back. Check that ClipForge asked for this, then get the keys."""
    login = session.get(SocialLogin, _hash(state))
    is_ours = login is not None and login.platform == name and login.expires_at > utc_now()
    # Deleting is the check: of two requests with the same code, only one can do it.
    used = session.execute(delete(SocialLogin).where(SocialLogin.state_hash == _hash(state)))
    session.commit()
    if login is None or not is_ours or _count(used) != 1:
        raise PlatformProblem(
            SocialError(
                Trouble.SETUP,
                "This sign-in is too old or was used before. Press Connect once more.",
                code="login_expired",
            )
        )
    vault = Vault(settings)
    try:
        found = find_platform(settings, name).finish_login(code, vault.open_text(login.verifier))
        accounts = [_save(session, vault, name, account) for account in found]
    except SocialError as error:
        session.rollback()
        raise PlatformProblem(error) from error
    session.commit()
    logger.info("Connected accounts", extra={"platform": name.value, "count": len(accounts)})
    return accounts


def _save(session: Session, vault: Vault, name: PlatformName, found: FoundAccount) -> SocialAccount:
    account = session.scalar(
        select(SocialAccount).where(
            SocialAccount.platform == name, SocialAccount.external_id == found.external_id
        )
    )
    if account is None:
        account = SocialAccount(
            id=uuid.uuid4(), platform=name, external_id=found.external_id, tokens_number=0
        )
        session.add(account)
    account.name, account.display_name = found.name[:100], found.display_name[:100]
    account.tokens = vault.lock(found.tokens)
    account.tokens_number += 1
    account.expires_at = found.tokens.expires_at
    account.connected_at, account.problem = utc_now(), ""
    return account


def _hash(state: str) -> str:
    return hashlib.sha256(state.encode()).hexdigest()


# Using an account


def open_tokens(
    session: Session, settings: Settings, account: SocialAccount, *, force: bool = False
) -> Tokens:
    """The keys of an account, with new ones if the old ones end soon."""
    vault = Vault(settings)
    tokens = vault.open(account.tokens)
    if not force and not _ends_soon(tokens):
        return tokens
    if not tokens.refresh:
        return tokens
    with _refreshing:
        # Another thread or process may have been faster.
        session.refresh(account)
        number, current = account.tokens_number, vault.open(account.tokens)
        if current.access != tokens.access and not _ends_soon(current):
            return current
        try:
            fresh = find_platform(settings, PlatformName(account.platform)).refresh(current)
        except SocialError as error:
            if error.trouble == Trouble.RECONNECT and (
                newer := _wait_for_other(session, vault, account, number)
            ):
                return newer
            raise
        fresh = replace(fresh, refresh=fresh.refresh or current.refresh, person=current.person)
        saved = session.execute(
            update(SocialAccount)
            .where(SocialAccount.id == account.id, SocialAccount.tokens_number == number)
            .values(tokens=vault.lock(fresh), tokens_number=number + 1, expires_at=fresh.expires_at)
        )
        session.commit()
        session.refresh(account)
        return fresh if _count(saved) == 1 else vault.open(account.tokens)


def _wait_for_other(
    session: Session, vault: Vault, account: SocialAccount, number: int
) -> Tokens | None:
    """The platform did not know our second key any more.

    It can be used only once. So perhaps the worker or the web server swapped it a moment
    ago, and is just saving the new ones.
    """
    for pause in (0.0, 0.5, 1.5):
        time.sleep(pause)
        session.refresh(account)
        if account.tokens_number != number:
            return vault.open(account.tokens)
    return None


def _ends_soon(tokens: Tokens) -> bool:
    return tokens.expires_at is not None and tokens.expires_at < utc_now() + REFRESH_BEFORE


def check_account(session: Session, settings: Settings, account_id: uuid.UUID) -> AccountState:
    """Ask the platform if posting works, and what it allows."""
    account = get_account(session, account_id)
    try:
        platform = find_platform(settings, PlatformName(account.platform))
        tokens = open_tokens(session, settings, account)
        try:
            state = platform.check(account.external_id, tokens)
        except SocialError as error:
            if error.trouble != Trouble.RECONNECT or not tokens.refresh:
                raise
            # The key ended early. The second one can get a new one.
            tokens = open_tokens(session, settings, account, force=True)
            state = platform.check(account.external_id, tokens)
    except SocialError as error:
        note_problem(session, account, error)
        raise PlatformProblem(error) from error
    if account.problem:
        account.problem = ""
        session.commit()
    return state


def note_problem(session: Session, account: SocialAccount, error: SocialError) -> None:
    """Remember that you have to sign in again."""
    if error.trouble == Trouble.RECONNECT:
        account.problem = error.message
        session.commit()


# Disconnecting


@dataclass(frozen=True, slots=True)
class Goodbye:
    # The platform confirmed that the keys are worth nothing now.
    is_revoked: bool
    # Planned posts that are drafts again.
    changed_posts: int


def disconnect(session: Session, settings: Settings, account_id: uuid.UUID) -> Goodbye:
    """Give the permission back and forget the keys. The keys go in any case."""
    account = get_account(session, account_id)
    name = PlatformName(account.platform)
    busy = select(func.count()).select_from(Post)
    if session.scalar(
        busy.where(Post.account_id == account.id, Post.status == PostStatus.PUBLISHING)
    ):
        raise AppError(
            f"A post is on its way to {TITLES[name]} right now. Wait until it is finished."
        )
    is_revoked = False
    try:
        tokens = Vault(settings).open(account.tokens)
        find_platform(settings, name).revoke(tokens)
        is_revoked = True
    except SocialError as error:
        logger.warning("Could not give a permission back", extra={"reason": error.code})
    changed = session.execute(
        update(Post)
        .where(Post.account_id == account.id, Post.status == PostStatus.PLANNED)
        .values(status=PostStatus.DRAFT, approved_at=None, approved_content="", due_at=None)
    )
    session.delete(account)
    session.commit()
    logger.info("Disconnected an account", extra={"platform": name.value, "revoked": is_revoked})
    return Goodbye(is_revoked, _count(changed))


def _count(result: object) -> int:
    assert isinstance(result, CursorResult)  # noqa: S101 - SQLAlchemy's type for changes
    return result.rowcount
