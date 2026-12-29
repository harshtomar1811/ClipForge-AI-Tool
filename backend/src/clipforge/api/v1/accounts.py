"""Connecting your own accounts, through the official sign-in of each platform."""

import html
import uuid
from typing import Annotated

from fastapi import APIRouter, Query
from fastapi.responses import HTMLResponse, RedirectResponse, Response

from clipforge.api.deps import SessionDep, SettingsDep
from clipforge.schemas.social import (
    AccountRead,
    AccountStateRead,
    ConnectAnswer,
    GoodbyeRead,
    PlatformRead,
)
from clipforge.services import accounts as service
from clipforge.services.post_views import read_account, read_platforms, read_state
from clipforge.social.rules import TITLES
from clipforge.social.types import PlatformName

router = APIRouter(tags=["publishing"])


@router.get("/platforms", summary="List the platforms and what they need")
def list_platforms(settings: SettingsDep) -> list[PlatformRead]:
    return read_platforms(settings)


@router.get("/accounts", summary="List your connected accounts")
def list_accounts(session: SessionDep) -> list[AccountRead]:
    return [read_account(session, account) for account in service.list_accounts(session)]


@router.post("/accounts/{platform}/connect", summary="Begin to connect an account")
def connect_account(
    platform: PlatformName, session: SessionDep, settings: SettingsDep
) -> ConnectAnswer:
    """You sign in on the platform's own page. ClipForge never sees your password."""
    return ConnectAnswer(address=service.begin_login(session, settings, platform))


@router.post("/accounts/{account_id}/check", summary="Ask the platform what is allowed")
def check_account(
    account_id: uuid.UUID, session: SessionDep, settings: SettingsDep
) -> AccountStateRead:
    return read_state(service.check_account(session, settings, account_id))


@router.delete("/accounts/{account_id}", summary="Disconnect an account")
def disconnect_account(
    account_id: uuid.UUID, session: SessionDep, settings: SettingsDep
) -> GoodbyeRead:
    """Gives the permission back and deletes the keys. Planned posts become drafts."""
    goodbye = service.disconnect(session, settings, account_id)
    return GoodbyeRead(is_revoked=goodbye.is_revoked, changed_posts=goodbye.changed_posts)


@router.get(
    "/oauth/{platform}/callback",
    summary="Where a platform sends you after signing in",
    response_class=HTMLResponse,
    include_in_schema=False,
)
def finish_login(
    platform: PlatformName,
    session: SessionDep,
    settings: SettingsDep,
    state: Annotated[str, Query(max_length=200)] = "",
    code: Annotated[str, Query(max_length=4_000)] = "",
) -> Response:
    page = f"http://127.0.0.1:{settings.web_port}/accounts"
    if not state or not code:
        # You pressed "Cancel" on the page of the platform.
        return _explain(f"{TITLES[platform]} was not connected, because nothing was allowed.", page)
    try:
        service.finish_login(session, settings, platform, state=state, code=code)
    except service.PlatformProblem as problem:
        return _explain(problem.message, page)
    # The new address holds no code, so it is safe in the history of the browser.
    return RedirectResponse(f"{page}?connected={platform}", status_code=303)


def _explain(message: str, back: str) -> HTMLResponse:
    """A small page, because the browser is not inside of ClipForge at this moment."""
    return HTMLResponse(
        _PAGE.format(message=html.escape(message), back=html.escape(back)),
        headers={
            "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'",
            "Referrer-Policy": "no-referrer",
            "Cache-Control": "no-store",
        },
    )


_PAGE = """<!doctype html>
<html lang="en">
<head><meta charset="utf-8"><title>ClipForge AI</title>
<meta name="viewport" content="width=device-width, initial-scale=1">
<style>
body {{ background: #0b0e1a; color: #e8eaf4; font: 16px/1.5 system-ui, sans-serif;
  display: grid; place-content: center; min-height: 90vh; margin: 0; padding: 24px; }}
main {{ max-width: 32rem; }}
a {{ color: #a78bfa; }}
</style></head>
<body><main><h1>Not connected</h1><p>{message}</p>
<p><a href="{back}">Back to ClipForge</a></p></main></body></html>
"""
