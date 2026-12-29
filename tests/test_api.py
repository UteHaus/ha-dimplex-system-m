"""REST error handling of the UHI API client."""

from homeassistant.core import HomeAssistant
import pytest
from pytest_homeassistant_custom_component.test_util.aiohttp import (
    AiohttpClientMocker,
)

from custom_components.dimplex_uhi.api import (
    UhiApiClient,
    UhiApiError,
    UhiConnectionError,
)

URL = "http://uhi/api/system/version"


@pytest.mark.parametrize(
    ("response", "error"),
    [
        ({"exc": TimeoutError()}, UhiConnectionError),
        ({"text": "<html>proxy error</html>"}, UhiApiError),
    ],
    ids=["timeout", "invalid_json"],
)
async def test_request_errors_are_api_errors(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, response, error
) -> None:
    aioclient_mock.get(URL, **response)
    session = aioclient_mock.create_session(hass.loop)
    with pytest.raises(error):
        await UhiApiClient(session, "http://uhi").get_version()
    await session.close()
