"""Regression tests for actual Recorder coverage at physical meter anchors."""
from __future__ import annotations

from datetime import UTC, datetime, timedelta
import importlib
from pathlib import Path
import sys
from types import ModuleType, SimpleNamespace
import unittest
from unittest.mock import AsyncMock, patch


PACKAGE = "duon_gaz_builder_test"
MODULE_PATH = Path(__file__).resolve().parents[1] / "custom_components" / "duon_gaz"


class CanonicalBuilderTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        self.start = datetime(2026, 11, 28, 16, tzinfo=UTC)
        package = ModuleType(PACKAGE)
        package.__path__ = [str(MODULE_PATH)]
        dt = ModuleType("homeassistant.util.dt")
        dt.parse_datetime = datetime.fromisoformat
        dt.utcnow = lambda: self.start + timedelta(hours=5)
        dt.DEFAULT_TIME_ZONE = UTC
        util = ModuleType("homeassistant.util")
        util.dt = dt
        ha = ModuleType("homeassistant")
        ha.util = util
        recorder = ModuleType(f"{PACKAGE}.recorder_stats")
        self.fetch = AsyncMock()
        recorder.async_get_hourly_recorder_series = self.fetch
        with patch.dict(sys.modules, {
            PACKAGE: package,
            "homeassistant": ha,
            "homeassistant.util": util,
            "homeassistant.util.dt": dt,
            recorder.__name__: recorder,
        }):
            self.builder = importlib.import_module(f"{PACKAGE}.canonical_builder")

    def reading(self, offset: timedelta, meter: float) -> dict:
        return {"timestamp": (self.start + offset).isoformat(),
                "meter_m3": meter, "source": "manual"}

    def points(self, count: int) -> list:
        return [
            SimpleNamespace(
                timestamp=self.start + timedelta(hours=i),
                heating_sum_kwh=float(i * 2),
                dhw_sum_kwh=float(i),
            )
            for i in range(count)
        ]

    def runtime(self, newest: timedelta) -> SimpleNamespace:
        readings = [
            self.reading(timedelta(), 100.0),
            self.reading(timedelta(hours=1), 103.0),
            self.reading(newest, 108.0),
        ]
        return SimpleNamespace(
            _readings=lambda: readings,
            co_m3_per_kwh=1.0,
            dhw_m3_per_kwh=1.0,
            hass=object(),
            heating_entity="sensor.co",
            dhw_entity="sensor.dhw",
        )

    async def test_waiting_anchor_does_not_block_build_and_settles_later(self):
        # Recorder has a last sum point at 18:00 UTC; the reading is at 18:54.
        runtime = self.runtime(timedelta(hours=2, minutes=54))
        self.fetch.return_value = self.points(3)
        waiting = await self.builder.async_build_canonical_bundle(runtime)
        self.assertEqual(waiting.summary["source_end"],
                         (self.start + timedelta(hours=2)).isoformat())
        self.assertEqual(waiting.summary["anchor_count_total"], 3)
        self.assertEqual(waiting.summary["anchor_count"], 2)
        self.assertEqual(waiting.summary["anchor_count_without_recorder"], 1)
        self.assertEqual(waiting.summary["end_meter_m3"], 103.0)
        self.assertEqual(waiting.summary["closure_error_m3"], 0.0)
        self.assertAlmostEqual(waiting.summary["provisional_m3"], 3.0)

        # The next sum point closes the interval containing the physical reading.
        self.fetch.return_value = self.points(4)
        settled = await self.builder.async_build_canonical_bundle(runtime)
        self.assertEqual(settled.summary["anchor_count"], 3)
        self.assertEqual(settled.summary["anchor_count_without_recorder"], 0)
        self.assertEqual(settled.summary["end_meter_m3"], 108.0)
        self.assertEqual(settled.summary["physical_total_m3"], 8.0)
        self.assertEqual(settled.summary["canonical_total_m3"], 8.0)
        self.assertEqual(settled.summary["closure_error_m3"], 0.0)
        self.assertAlmostEqual(settled.summary["provisional_m3"], 0.3)

    async def test_anchor_exactly_at_last_sum_point_is_covered(self):
        self.fetch.return_value = self.points(3)
        result = await self.builder.async_build_canonical_bundle(
            self.runtime(timedelta(hours=2))
        )
        self.assertEqual(result.summary["anchor_count"], 3)
        self.assertEqual(result.summary["end_meter_m3"], 108.0)
        self.assertEqual(result.summary["closure_error_m3"], 0.0)
        self.assertEqual(result.summary["provisional_hour_count"], 0)


if __name__ == "__main__":
    unittest.main()
