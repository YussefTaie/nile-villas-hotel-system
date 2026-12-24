from app.services.rate_providers import RateClient, RateProvidersUnavailable


async def test_failed_feed_is_typed_and_never_returns_a_rate(monkeypatch):
    from app.services.rate_providers import RateProviderError
    async def down():
        raise RateProviderError("offline")
    client = RateClient()
    monkeypatch.setattr(client, "primary", down)
    monkeypatch.setattr(client, "fallback", down)
    try:
        await client.fetch()
    except RateProvidersUnavailable as exc:
        assert "Both" in str(exc)
    else:
        raise AssertionError("Expected provider failure")
