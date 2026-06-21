"""Google OAuth helper for read-only Calendar access.

The user supplies a Google Cloud "Desktop app" OAuth client as
``%APPDATA%\\ax206-panel\\client_secret.json`` (created once in the Google
Cloud console). The first login opens a browser for consent; the resulting
token is cached next to it as ``google_token.json`` and refreshed
automatically, so the unattended logon task never needs a browser.

The ``google.*`` imports are deferred and guarded so a stats-only install
(without the optional ``[google]`` extra) keeps working.
"""

from __future__ import annotations

import logging
from pathlib import Path

from . import config

log = logging.getLogger(__name__)

CALENDAR_READONLY = "https://www.googleapis.com/auth/calendar.readonly"


class GoogleAuthError(Exception):
    """Missing libraries, missing client secret, or no usable credentials."""


def _paths() -> tuple[Path, Path]:
    base = config.config_path().parent
    return base / "client_secret.json", base / "google_token.json"


def get_credentials(scopes, *, allow_interactive: bool = True):
    """Return valid Google credentials for `scopes`.

    Loads and refreshes a cached token if present; otherwise (when
    `allow_interactive`) runs the browser consent flow. The unattended app
    passes allow_interactive=False so it never blocks on a browser - the user
    is expected to have run `ax206-panel --google-login` once.
    """
    try:
        from google.auth.transport.requests import Request
        from google.oauth2.credentials import Credentials
        from google_auth_oauthlib.flow import InstalledAppFlow
    except ImportError as exc:
        raise GoogleAuthError(
            "Google API libraries not installed - run "
            "'pip install -e \".[google]\"' from the repo root "
            "(see README)") from exc

    client_secret, token_path = _paths()

    creds = None
    if token_path.is_file():
        try:
            creds = Credentials.from_authorized_user_file(str(token_path),
                                                          scopes)
        except (OSError, ValueError) as exc:
            log.warning("ignoring unreadable Google token %s: %s",
                        token_path, exc)
    if creds and creds.valid:
        return creds
    if creds and creds.expired and creds.refresh_token:
        try:
            creds.refresh(Request())
            _save_token(token_path, creds)
            return creds
        except Exception as exc:
            log.warning("Google token refresh failed (%s) - re-authenticating",
                        exc)
            creds = None

    if not allow_interactive:
        raise GoogleAuthError(
            "no valid Google credentials - run 'ax206-panel --google-login' "
            "first")
    if not client_secret.is_file():
        raise GoogleAuthError(
            f"missing OAuth client file: {client_secret}\n"
            "Create a 'Desktop app' OAuth client in the Google Cloud console "
            "and save it there (see the README).")

    flow = InstalledAppFlow.from_client_secrets_file(str(client_secret), scopes)
    creds = flow.run_local_server(port=0)
    _save_token(token_path, creds)
    return creds


def _save_token(token_path: Path, creds) -> None:
    try:
        token_path.parent.mkdir(parents=True, exist_ok=True)
        token_path.write_text(creds.to_json(), encoding="utf-8")
    except OSError as exc:
        log.warning("could not save Google token to %s: %s", token_path, exc)


def login() -> None:
    """Interactive consent for the read-only Calendar scope
    (the `--google-login` CLI action)."""
    get_credentials([CALENDAR_READONLY], allow_interactive=True)
