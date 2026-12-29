"""Which platforms can be used, and what is still missing."""

import secrets
from dataclasses import dataclass

from clipforge.core.config import Settings
from clipforge.social.instagram import Instagram
from clipforge.social.rules import TITLES
from clipforge.social.tiktok import TikTok
from clipforge.social.types import Platform, PlatformName, SocialError, Trouble


@dataclass(frozen=True, slots=True)
class Setup:
    """How far a platform is prepared on this computer."""

    name: PlatformName
    # False: ClipForge only prepares the post, and you upload it.
    can_connect: bool
    # Names of settings in .env that are still empty.
    missing: tuple[str, ...] = ()
    # The address that you must enter in the app at Meta or TikTok.
    redirect: str = ""


def read_setup(settings: Settings, name: PlatformName) -> Setup:
    if name == PlatformName.YOUTUBE:
        # ClipForge can fetch videos from pasted YouTube links. YouTube forbids an app that does
        # this to use its interface as well (developer policies, III.E.1). So nothing in ClipForge
        # talks to the YouTube Data API.
        return Setup(name, can_connect=False)
    if name == PlatformName.INSTAGRAM:
        values = {
            "CLIPFORGE_META_APP_ID": settings.meta_app_id,
            "CLIPFORGE_META_APP_SECRET": settings.meta_app_secret.get_secret_value(),
        }
        # Meta accepts an address without https only for the name "localhost".
        host = "localhost"
    else:
        values = {
            "CLIPFORGE_TIKTOK_CLIENT_KEY": settings.tiktok_client_key,
            "CLIPFORGE_TIKTOK_CLIENT_SECRET": settings.tiktok_client_secret.get_secret_value(),
        }
        host = "127.0.0.1"
    return Setup(
        name,
        can_connect=True,
        missing=tuple(key for key, value in values.items() if not value),
        redirect=f"http://{host}:{settings.api_port}/api/v1/oauth/{name}/callback",
    )


def find_platform(settings: Settings, name: PlatformName) -> Platform:
    """The adapter of a platform, or an explanation of what is missing."""
    setup = read_setup(settings, name)
    if not setup.can_connect:
        raise SocialError(
            Trouble.SETUP,
            f"ClipForge prepares posts for {TITLES[name]}, and you upload them yourself.",
            code="by_hand",
        )
    if setup.missing:
        raise SocialError(
            Trouble.SETUP,
            f"{TITLES[name]} needs these lines in the file .env: {', '.join(setup.missing)}. "
            "Then start ClipForge again.",
            code="settings_missing",
        )
    test = settings.social_test_server
    if name == PlatformName.INSTAGRAM:
        return Instagram(
            settings.meta_app_id,
            settings.meta_app_secret.get_secret_value(),
            setup.redirect,
            config_id=settings.meta_config_id,
            **({"graph": test, "upload": test, "login": test} if test else {}),
        )
    return TikTok(
        settings.tiktok_client_key,
        settings.tiktok_client_secret.get_secret_value(),
        setup.redirect,
        is_audited=settings.tiktok_audited,
        **({"api": test, "login": test} if test else {}),
    )


def new_secret() -> str:
    """A long random text for one sign-in. Nobody can guess it."""
    return secrets.token_urlsafe(48)
