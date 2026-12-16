"""Exceptions raised by the Social Schools library."""

from __future__ import annotations


class SocialSchoolsError(Exception):
    """Base class for all Social Schools errors."""


class SocialSchoolsAuthError(SocialSchoolsError):
    """Credentials or tokens were rejected; sign in again to recover."""


class SocialSchoolsConnectionError(SocialSchoolsError):
    """Social Schools could not be reached or returned an unexpected response.

    Retrying later can recover from this error.
    """
