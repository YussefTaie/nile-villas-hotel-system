from datetime import date, datetime, timezone

from app.core.config import settings
from app.services.dashboard import DashboardService


async def test_reporting_settings_and_aggregation_use_configured_timezone(client, monkeypatch):
    monkeypatch.setattr(settings, "REPORTING_TIMEZONE", "America/New_York")
    response = await client.get("/api/v1/settings/reporting")
    assert response.json() == {"timezone": "America/New_York"}
    service = DashboardService(None)

    class Repository:
        async def summarize(self, *, interval_start, interval_end):
            assert interval_start == datetime(2026, 3, 8, 5, tzinfo=timezone.utc)
            assert interval_end == datetime(2026, 3, 9, 4, tzinfo=timezone.utc)
            return {}

    service.repository = Repository()
    result = await service.summarize(start_date=date(2026, 3, 8), end_date=date(2026, 3, 8))
    assert result["period"]["timezone"] == "America/New_York"
