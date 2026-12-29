"""REST error handling and Socket.IO push of the UHI API client."""

import asyncio
import json

from aiohttp import ClientSession, web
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
OPEN = '0{"sid":"s","pingInterval":%d,"pingTimeout":%d}'
BUNDLE = "42" + json.dumps(
    ["uhi.collector.operationdata.change-bundle", {"payload": {"E_Vorl_T": 35.5}}]
)
API_RESPONSE = "42" + json.dumps(
    [
        "api.response",
        {
            "request": {"headers": {"x-route": "operationmode"}, "path": "/"},
            "response": {"statusCode": 200, "body": '{"id": 1}'},
        },
    ]
)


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


@pytest.fixture
async def session():
    """Session in the running loop, like HA's shared session.

    The test client's own session can belong to another loop (older test
    plugins), where aiohttp's receive timeout refuses to run.
    """
    async with ClientSession() as session:
        yield session


async def _uhi(aiohttp_client, session, packets: list[str], pong: bool = True):
    """Fake UHI: socket.io 2.4 / Engine.IO 3 sending `packets`, then idle."""
    pings = asyncio.Event()

    async def handler(request: web.Request) -> web.WebSocketResponse:
        assert request.query["EIO"] == "3"
        ws = web.WebSocketResponse()
        await ws.prepare(request)
        for packet in packets:
            await ws.send_str(packet)
        async for msg in ws:
            if msg.data == "2":
                pings.set()
                if pong:
                    await ws.send_str("3")
        return ws

    app = web.Application()
    app.router.add_get("/broadcast/socket/", handler)
    server = await aiohttp_client(app)
    return UhiApiClient(session, str(server.make_url(""))), pings


async def test_socket_push(socket_enabled, aiohttp_client, session) -> None:
    client, pings = await _uhi(
        aiohttp_client, session, [OPEN % (50, 1000), "40", BUNDLE, API_RESPONSE]
    )
    connected, bundles, responses = [], [], []
    client.on_connect = lambda: connected.append(True)

    async def on_bundle(values):
        bundles.append(values)

    client.on_operationdata = on_bundle
    client.on_api_response = lambda *args: responses.append(args)

    task = asyncio.create_task(client.run_socket())
    await asyncio.wait_for(pings.wait(), 2)  # the client pings (Engine.IO 3)
    assert client.socket_connected
    assert connected == [True]
    assert bundles == [{"E_Vorl_T": 35.5}]
    assert responses == [("operationmode", {"id": 1}, "/")]

    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert not client.socket_connected


async def test_socket_survives_bad_event(
    socket_enabled, aiohttp_client, session
) -> None:
    client, pings = await _uhi(
        aiohttp_client, session, [OPEN % (50, 1000), '42["x"]', BUNDLE, API_RESPONSE]
    )

    async def broken(values):
        raise ValueError("handler bug")

    responses = []
    client.on_operationdata = broken
    client.on_api_response = lambda *args: responses.append(args)
    task = asyncio.create_task(client.run_socket())
    await asyncio.wait_for(pings.wait(), 2)
    assert client.socket_connected
    assert responses == [("operationmode", {"id": 1}, "/")]
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task


@pytest.mark.parametrize(
    ("packets", "pong"),
    [
        (["40"], True),  # no Engine.IO open packet
        ([OPEN % (25000, 5000), "40", "1"], True),  # UHI closes
        ([OPEN % (20, 20), "40"], False),  # no pong
    ],
    ids=["bad_handshake", "closed_by_uhi", "no_pong"],
)
async def test_socket_ends(
    socket_enabled, aiohttp_client, session, packets, pong
) -> None:
    """The session ends (or fails), so the coordinator's next poll reconnects."""
    client, _ = await _uhi(aiohttp_client, session, packets, pong)
    if packets[0].startswith("0"):
        await asyncio.wait_for(client.run_socket(), 2)
    else:
        with pytest.raises(UhiConnectionError):
            await asyncio.wait_for(client.run_socket(), 2)
    assert not client.socket_connected
