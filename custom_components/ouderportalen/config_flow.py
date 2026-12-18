"""Config flow of the Ouderportalen integration: one entry per portal account."""

from __future__ import annotations

from collections.abc import Mapping
import logging
from typing import Any

from aiohttp import ClientSession
from homeassistant.config_entries import (
    SOURCE_REAUTH,
    SOURCE_RECONFIGURE,
    ConfigFlow,
    ConfigFlowResult,
)
from homeassistant.const import CONF_PASSWORD, CONF_USERNAME
from homeassistant.core import callback
from homeassistant.helpers.aiohttp_client import async_create_clientsession
from homeassistant.helpers.selector import (
    SelectOptionDict,
    SelectSelector,
    SelectSelectorConfig,
    TextSelector,
    TextSelectorConfig,
    TextSelectorType,
)
import probatio

from .clients.errors import (
    PortalApiError,
    PortalAuthError,
    PortalConnectionError,
    PortalVerificationRequiredError,
)
from .const import CONF_SERVICE, DOMAIN, SERVICE_NAMES
from .providers import PROVIDERS
from .providers.model import CONF_TOKEN, Account, Provider, Service
from .providers.ouderportaal import CONF_TENANT
from .providers.wescore import CONF_SCHOOL

_LOGGER = logging.getLogger(__name__)

CONF_CODE = "code"
CONF_ACCOUNT = "account"

# The field that names the organization, where the portal has one per school.
_ORGANIZATION_FIELD: dict[Service, str] = {
    Service.WESCORE: CONF_SCHOOL,
    Service.OUDERPORTAAL: CONF_TENANT,
}
_EMAIL = TextSelector(TextSelectorConfig(type=TextSelectorType.EMAIL))
_TEXT = TextSelector()
_PASSWORD = TextSelector(TextSelectorConfig(type=TextSelectorType.PASSWORD))


def _credentials_schema(
    service: Service, defaults: Mapping[str, Any]
) -> probatio.Schema:
    """Return the form of the organization (if any), username and password."""
    fields: dict[Any, Any] = {}
    if (organization := _ORGANIZATION_FIELD.get(service)) is not None:
        fields[
            probatio.Required(organization, default=defaults.get(organization, ""))
        ] = _TEXT
    username = _TEXT if service is Service.OUDERPORTAAL else _EMAIL
    fields[
        probatio.Required(CONF_USERNAME, default=defaults.get(CONF_USERNAME, ""))
    ] = username
    fields[probatio.Required(CONF_PASSWORD)] = _PASSWORD
    return probatio.Schema(fields)


def _error_key(err: Exception) -> str:
    """Return the form error of a failed sign-in."""
    if isinstance(err, PortalAuthError):
        return "invalid_auth"
    if isinstance(err, PortalConnectionError):
        return "cannot_connect"
    if isinstance(err, PortalApiError):
        _LOGGER.warning("The portal refused the account: %s", err)
        return "not_supported"
    _LOGGER.error("Unexpected error while signing in", exc_info=err)
    return "unknown"


class OuderportalenConfigFlow(ConfigFlow, domain=DOMAIN):
    """Add a portal account, sign in again, or change its credentials."""

    VERSION = 1

    def __init__(self) -> None:
        """Initialize the flow."""
        self._service: Service | None = None
        self._config: dict[str, Any] = {}
        self._session: ClientSession | None = None
        # The provider that signed in: a code or account choice continues on it.
        self._provider: Provider | None = None

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Choose the portal."""
        return self.async_show_menu(
            step_id="user", menu_options=[str(service) for service in Service]
        )

    async def async_step_wescore(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Sign in to WeScore."""
        return await self._async_step_credentials(Service.WESCORE, user_input)

    async def async_step_kovnet(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Sign in to KOVnet."""
        return await self._async_step_credentials(Service.KOVNET, user_input)

    async def async_step_ouderportaal(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Sign in to an ouderportaal."""
        return await self._async_step_credentials(Service.OUDERPORTAAL, user_input)

    async def async_step_socialschools(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Sign in to Social Schools."""
        return await self._async_step_credentials(Service.SOCIALSCHOOLS, user_input)

    async def async_step_spond(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Sign in to Spond."""
        return await self._async_step_credentials(Service.SPOND, user_input)

    async def async_step_reauth(
        self, entry_data: Mapping[str, Any]
    ) -> ConfigFlowResult:
        """Sign in again after the portal refused the stored session."""
        self._service = Service(entry_data[CONF_SERVICE])
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Ask for the password again."""
        entry = self._get_reauth_entry()
        errors: dict[str, str] = {}
        if user_input is not None:
            config = {
                **entry.data,
                CONF_PASSWORD: user_input[CONF_PASSWORD],
                CONF_TOKEN: None,
            }
            if result := await self._async_sign_in(config, errors):
                return result
        return self.async_show_form(
            step_id="reauth_confirm",
            data_schema=probatio.Schema({probatio.Required(CONF_PASSWORD): _PASSWORD}),
            description_placeholders={
                "username": entry.data[CONF_USERNAME],
                "service": SERVICE_NAMES[Service(entry.data[CONF_SERVICE])],
            },
            errors=errors,
        )

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Change the credentials of the account."""
        entry = self._get_reconfigure_entry()
        service = Service(entry.data[CONF_SERVICE])
        self._service = service
        errors: dict[str, str] = {}
        if user_input is not None:
            config = {**entry.data, **user_input, CONF_TOKEN: None}
            if result := await self._async_sign_in(config, errors):
                return result
        return self.async_show_form(
            step_id="reconfigure",
            data_schema=_credentials_schema(service, user_input or entry.data),
            description_placeholders={"service": SERVICE_NAMES[service]},
            errors=errors,
        )

    async def async_step_code(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Ask for the code the portal sent."""
        errors: dict[str, str] = {}
        if user_input is not None and (
            result := await self._async_login(user_input[CONF_CODE], errors)
        ):
            return result
        assert self._service is not None
        return self.async_show_form(
            step_id="code",
            data_schema=probatio.Schema({probatio.Required(CONF_CODE): _TEXT}),
            description_placeholders={"service": SERVICE_NAMES[self._service]},
            errors=errors,
        )

    async def async_step_account(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Choose one of the parent accounts of the e-mail address."""
        assert self._provider is not None
        if user_input is not None:
            provider = self._provider
            account = await provider.async_select_account(user_input[CONF_ACCOUNT])
            return await self._async_finish(account)
        options = [
            SelectOptionDict(value=account.id, label=account.title)
            for account in self._provider.account_choices
        ]
        return self.async_show_form(
            step_id="account",
            data_schema=probatio.Schema(
                {
                    probatio.Required(CONF_ACCOUNT): SelectSelector(
                        SelectSelectorConfig(options=options)
                    )
                }
            ),
        )

    @callback
    def async_remove(self) -> None:
        """Release the session of the flow; its connector is Home Assistant's."""
        if self._session is not None:
            self._session.detach()

    async def _async_step_credentials(
        self, service: Service, user_input: dict[str, Any] | None
    ) -> ConfigFlowResult:
        """Ask for the credentials of a portal and sign in."""
        self._service = service
        errors: dict[str, str] = {}
        if user_input is not None:
            config = {CONF_SERVICE: str(service), **user_input}
            if result := await self._async_sign_in(config, errors):
                return result
        return self.async_show_form(
            step_id=str(service),
            data_schema=_credentials_schema(service, user_input or {}),
            errors=errors,
        )

    async def _async_sign_in(
        self, config: dict[str, Any], errors: dict[str, str]
    ) -> ConfigFlowResult | None:
        """Sign in with a new config; return the next step, or None on errors."""
        assert self._service is not None
        if self._session is None:
            self._session = async_create_clientsession(self.hass, auto_cleanup=False)
        try:
            provider = PROVIDERS[self._service](self._session, config)
        except ValueError:
            errors[_ORGANIZATION_FIELD[self._service]] = "invalid_organization"
            return None
        self._config = config
        self._provider = provider
        return await self._async_login(None, errors)

    async def _async_login(
        self, code: str | None, errors: dict[str, str]
    ) -> ConfigFlowResult | None:
        """Sign in the provider; return the next step, or None on errors."""
        assert self._provider is not None
        try:
            account = await self._provider.async_login(code)
        except PortalVerificationRequiredError:
            if code is None:
                return await self.async_step_code()
            errors["base"] = "invalid_code"
            return None
        except Exception as err:  # A flow shows every error.
            errors["base"] = _error_key(err)
            return None
        if self._provider.account_choices:
            return await self.async_step_account()
        return await self._async_finish(account)

    async def _async_finish(self, account: Account) -> ConfigFlowResult:
        """Create or update the entry of the signed-in account."""
        assert self._provider is not None
        assert self._service is not None
        data = {**self._config, **self._provider.entry_data}
        await self.async_set_unique_id(f"{self._service}_{account.id}")
        if self.source == SOURCE_REAUTH:
            self._abort_if_unique_id_mismatch(reason="wrong_account")
            return self.async_update_reload_and_abort(
                self._get_reauth_entry(), data=data
            )
        if self.source == SOURCE_RECONFIGURE:
            self._abort_if_unique_id_mismatch(reason="wrong_account")
            return self.async_update_reload_and_abort(
                self._get_reconfigure_entry(), data=data
            )
        self._abort_if_unique_id_configured()
        return self.async_create_entry(
            title=f"{SERVICE_NAMES[self._service]}: {account.title}", data=data
        )
