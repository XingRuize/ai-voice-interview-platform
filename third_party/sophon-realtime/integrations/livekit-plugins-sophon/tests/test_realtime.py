import os

import aiohttp
import pytest

from livekit.plugins import sophon


async def test_requires_base_url(monkeypatch):
    monkeypatch.delenv("SOPHON_BASE_URL", raising=False)
    with pytest.raises(ValueError):
        sophon.RealtimeModel()


async def test_defaults_and_env(monkeypatch):
    monkeypatch.setenv("SOPHON_BASE_URL", "http://example:8780/v1")
    monkeypatch.delenv("SOPHON_API_KEY", raising=False)
    async with aiohttp.ClientSession() as http:
        m = sophon.RealtimeModel(http_session=http)
        assert m.model == "sophon-realtime"
        assert m._opts.voice == "chelsie"
        assert m._opts.base_url.startswith("http://example:8780/v1")
        assert m._opts.api_key == "sophon"


async def test_explicit_args_win(monkeypatch):
    monkeypatch.setenv("SOPHON_BASE_URL", "http://env:1/v1")
    monkeypatch.setenv("SOPHON_API_KEY", "envkey")
    async with aiohttp.ClientSession() as http:
        m = sophon.RealtimeModel(base_url="http://arg:2/v1", api_key="argkey", voice="my_clone", http_session=http)
        assert m._opts.base_url.startswith("http://arg:2/v1")
        assert m._opts.api_key == "argkey"
        assert m._opts.voice == "my_clone"


@pytest.mark.skipif(not os.environ.get("SOPHON_TEST_URL"), reason="set SOPHON_TEST_URL to a running gateway")
async def test_live_gateway_session():
    async with aiohttp.ClientSession() as http:
        m = sophon.RealtimeModel(base_url=os.environ["SOPHON_TEST_URL"], http_session=http)
        s = m.session()
        await s.aclose()


async def test_live_model_defaults(monkeypatch):
    monkeypatch.setenv("SOPHON_BASE_URL", "http://example:8780/v1")
    async with aiohttp.ClientSession() as http:
        m = sophon.LiveModel(http_session=http)
        assert m._opts.delegation == "client"


async def test_live_model_rejects_responses(monkeypatch):
    monkeypatch.setenv("SOPHON_BASE_URL", "http://example:8780/v1")
    with pytest.raises(ValueError):
        sophon.LiveModel(delegation="responses")
