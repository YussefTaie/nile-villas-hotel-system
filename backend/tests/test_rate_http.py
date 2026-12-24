import httpx
import pytest

from app.services.rate_providers import RateClient, RateProvidersUnavailable


async def test_http_success_and_retries(monkeypatch):
    calls = []
    real_client = httpx.AsyncClient

    def handler(request):
        calls.append(request)
        if len(calls) < 3:
            return httpx.Response(503)
        return httpx.Response(200, json=[{"date": "2026-12-23", "base": "USD",
                                          "quote": "EGP", "rate": 53.91675}])

    async def no_wait(_seconds):
        pass

    monkeypatch.setattr("app.services.rate_providers.httpx.AsyncClient",
                        lambda **kw: real_client(transport=httpx.MockTransport(handler), **kw))
    monkeypatch.setattr("app.services.rate_providers.asyncio.sleep", no_wait)
    result = await RateClient().fetch()
    assert str(result.rate) == "53.91675"
    assert len(calls) == 3
    assert calls[0].url.params["base"] == "USD"
    assert calls[0].url.params["quotes"] == "EGP"
