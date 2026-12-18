"""Tests of adding a portal account, signing in again and reconfiguring."""

from __future__ import annotations

from homeassistant.config_entries import SOURCE_USER, ConfigFlowResult
from homeassistant.const import CONF_PASSWORD, CONF_USERNAME
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.ouderportalen.clients.errors import (
    PortalApiError,
    PortalAuthError,
    PortalConnectionError,
    PortalVerificationRequiredError,
)
from custom_components.ouderportalen.const import DOMAIN
from custom_components.ouderportalen.providers.model import Account

from .conftest import ACCOUNT, CONFIG, Portal

CREDENTIALS = {CONF_USERNAME: "ouder@example.com", CONF_PASSWORD: "secret"}


async def _start(hass: HomeAssistant, service: str) -> ConfigFlowResult:
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    assert result["type"] is FlowResultType.MENU
    return await hass.config_entries.flow.async_configure(
        result["flow_id"], {"next_step_id": service}
    )


async def test_add_account(hass: HomeAssistant, portal: Portal) -> None:
    """The account is added with the credentials and the token."""
    result = await _start(hass, "spond")
    assert (result["type"], result["step_id"]) == (FlowResultType.FORM, "spond")

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], CREDENTIALS
    )

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "Spond: Ouder Een"
    assert result["data"] == {**CONFIG, "token": "token-1"}
    assert result["result"].unique_id == "spond_900"


async def test_add_account_with_organization(
    hass: HomeAssistant, portal: Portal
) -> None:
    """WeScore asks for the swim school; an invalid name is refused."""
    result = await _start(hass, "wescore")
    schema = result["data_schema"]
    assert schema is not None
    assert set(schema.schema) == {"school", "username", "password"}

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"school": "zwem school", **CREDENTIALS}
    )
    assert result["errors"] == {"school": "invalid_organization"}

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"school": "zwemschool", **CREDENTIALS}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"]["school"] == "zwemschool"
    assert result["result"].unique_id == "wescore_900"


@pytest.mark.parametrize(
    ("error", "key"),
    [
        (PortalAuthError("wrong"), "invalid_auth"),
        (PortalConnectionError("down"), "cannot_connect"),
        (PortalApiError("not a parent"), "not_supported"),
        (RuntimeError("bug"), "unknown"),
    ],
)
async def test_sign_in_errors(
    hass: HomeAssistant, portal: Portal, error: Exception, key: str
) -> None:
    """A failed sign-in shows the error; trying again can succeed."""
    portal.logins = [error, ACCOUNT]
    result = await _start(hass, "kovnet")

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], CREDENTIALS
    )
    assert result["errors"] == {"base": key}

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], CREDENTIALS
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY


async def test_code(hass: HomeAssistant, portal: Portal) -> None:
    """A code is asked for when the portal sent one; a wrong one again."""
    portal.logins = [
        PortalVerificationRequiredError("code sent"),
        PortalVerificationRequiredError("wrong code"),
        ACCOUNT,
    ]
    result = await _start(hass, "kovnet")
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], CREDENTIALS
    )
    assert (result["type"], result["step_id"]) == (FlowResultType.FORM, "code")

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"code": "0000"}
    )
    assert result["errors"] == {"base": "invalid_code"}

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"code": "1234"}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    # The code continues on the provider that signed in: one in the flow, one
    # for the entry.
    assert portal.codes == [None, "0000", "1234"]
    assert len(portal.configs) == 2


async def test_choose_account(hass: HomeAssistant, portal: Portal) -> None:
    """With several parent accounts, one is chosen."""
    portal.choices = (Account(id="1", title="Opvang A"), Account(id="2", title="B"))
    result = await _start(hass, "kovnet")
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], CREDENTIALS
    )
    assert (result["type"], result["step_id"]) == (FlowResultType.FORM, "account")

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"account": "2"}
    )

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "KOVnet: B"
    assert result["result"].unique_id == "kovnet_2"


async def test_already_configured(
    hass: HomeAssistant, portal: Portal, entry: MockConfigEntry
) -> None:
    """An account is added once."""
    result = await _start(hass, "spond")
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], CREDENTIALS
    )

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"


async def test_reauth(
    hass: HomeAssistant, portal: Portal, entry: MockConfigEntry
) -> None:
    """Signing in again stores the new password and token."""
    result = await entry.start_reauth_flow(hass)
    assert result["step_id"] == "reauth_confirm"
    assert result["description_placeholders"] == {
        "name": "Spond: Ouder Een",
        "username": "ouder@example.com",
        "service": "Spond",
    }

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_PASSWORD: "new"}
    )

    await hass.async_block_till_done()
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reauth_successful"
    assert entry.data == {**CONFIG, CONF_PASSWORD: "new", "token": "token-1"}
    # The stored session is not used to sign in again.
    assert portal.configs[0]["token"] is None


async def test_reauth_other_account(
    hass: HomeAssistant, portal: Portal, entry: MockConfigEntry
) -> None:
    """Signing in to another account is refused."""
    portal.logins = [Account(id="other", title="Iemand")]
    result = await entry.start_reauth_flow(hass)

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_PASSWORD: "new"}
    )

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "wrong_account"
    assert entry.data[CONF_PASSWORD] == "secret"


async def test_reconfigure(
    hass: HomeAssistant, portal: Portal, entry: MockConfigEntry
) -> None:
    """The credentials change; the form starts with the stored username."""
    result = await entry.start_reconfigure_flow(hass)
    assert result["step_id"] == "reconfigure"
    schema = result["data_schema"]
    assert schema is not None
    defaults = {
        str(key): key.default() for key in schema.schema if callable(key.default)
    }
    assert defaults == {CONF_USERNAME: "ouder@example.com"}

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {CONF_USERNAME: "nieuw@example.com", CONF_PASSWORD: "new"},
    )

    await hass.async_block_till_done()
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reconfigure_successful"
    assert entry.data[CONF_USERNAME] == "nieuw@example.com"


async def test_reconfigure_other_account(
    hass: HomeAssistant, portal: Portal, entry: MockConfigEntry
) -> None:
    """Credentials of another account are refused."""
    portal.logins = [Account(id="other", title="Iemand")]
    result = await entry.start_reconfigure_flow(hass)

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], CREDENTIALS
    )

    assert result["reason"] == "wrong_account"
