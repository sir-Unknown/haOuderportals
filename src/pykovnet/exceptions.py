"""Exceptions raised by the KOVnet library."""

from __future__ import annotations


class KOVnetError(Exception):
    """Base class for all KOVnet errors."""


class KOVnetAuthError(KOVnetError):
    """Sign-in failed or the session was rejected; check the credentials."""


class KOVnetConnectionError(KOVnetError):
    """KOVnet could not be reached or returned an unexpected response.

    Retrying later can recover from this error.
    """
