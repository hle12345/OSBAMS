"""Deterministic tests for the live battery intelligence layer."""
import os
import shutil
import sys
import tempfile
import unittest

ROOT = os.path.join(os.path.dirname(__file__), "..")
sys.path.insert(0, os.path.join(ROOT, "desktop"))

from services.battery_intelligence import (
    BatteryHealthEngine,
    CycleAccounting,
    EstimatorConfig,
    FuelGaugeEngine,
    HealthEvidence,
    MeasurementQuality,
    OperatingMode,
    TelemetrySample,
)


def sample(t, current, voltage=40.0, battery_id="BAT-1", **kwargs):
    kwargs.setdefault("power_w", voltage * current)
    return TelemetrySample(
        timestamp_s=t,
        voltage_v=voltage,
        current_a=current,
        temperature_c=25.0,
        battery_id=battery_id,
        **kwargs,
    )


class TestFuelGauge(unittest.TestCase):
    def test_requires_qualified_capacity_and_initial_reference(self):
        unknown = FuelGaugeEngine("BAT-1", None)
        snap = unknown.ingest(sample(0, 1.0))
        snap = unknown.ingest(sample(10, 1.0))
        self.assertIsNone(snap.soc_pct)
        self.assertIsNone(snap.c_rate)
        self.assertIsNone(snap.time_to_empty_s)
        self.assertEqual(snap.soc_quality, MeasurementQuality.UNAVAILABLE)

        no_reference = FuelGaugeEngine("BAT-1", 10.0)
        self.assertIsNone(no_reference.ingest(sample(0, 0)).soc_pct)

    def test_signed_coulomb_counting_charge_and_discharge(self):
        gauge = FuelGaugeEngine("BAT-1", 10.0, initial_soc_pct=80.0,
                                initial_soc_source="KNOWN_ENDPOINT",
                                config=EstimatorConfig(max_gap_s=4000.0))
        gauge.ingest(sample(0, 0.0))
        gauge.ingest(sample(3600, 2.0))
        snap = gauge.ingest(sample(7200, -1.0))
        # The second interval crosses zero.  Linear interpolation gives
        # 0.667 Ah discharge and 0.167 Ah charge in that interval.
        self.assertAlmostEqual(snap.discharged_ah, 1.0 + 2.0 / 3.0)
        self.assertAlmostEqual(snap.charged_ah, 1.0 / 6.0)
        self.assertAlmostEqual(snap.remaining_ah, 6.5)
        self.assertAlmostEqual(snap.soc_pct, 65.0)
        self.assertAlmostEqual(snap.c_rate, 0.1)
        self.assertEqual(snap.mode, OperatingMode.CHARGING)

    def test_irregular_gap_is_not_integrated(self):
        gauge = FuelGaugeEngine("BAT-1", 10.0, initial_soc_pct=100.0,
                                initial_soc_source="BMS")
        gauge.ingest(sample(0, 1.0))
        snap = gauge.ingest(sample(20, 1.0))
        self.assertEqual(snap.discharged_ah, 0.0)
        self.assertIn("SAMPLE_GAP_NOT_INTEGRATED", snap.quality_events)

    def test_battery_swap_is_not_integrated(self):
        gauge = FuelGaugeEngine("BAT-1", 10.0, initial_soc_pct=50.0,
                                initial_soc_source="BMS")
        gauge.ingest(sample(0, 1.0))
        snap = gauge.ingest(sample(1, 1.0, battery_id="BAT-2"))
        self.assertEqual(snap.discharged_ah, 0.0)
        self.assertTrue(snap.stale)
        self.assertIn("BATTERY_ID_CHANGED", snap.quality_events)

    def test_power_disagreement_uses_terminal_measurements(self):
        gauge = FuelGaugeEngine("BAT-1", 10.0, initial_soc_pct=50.0,
                                initial_soc_source="BMS")
        gauge.ingest(sample(0, 1.0, power_w=1000.0))
        snap = gauge.ingest(sample(1, 1.0, power_w=1000.0))
        self.assertAlmostEqual(snap.discharged_wh, 40.0 / 3600.0)
        self.assertIn("POWER_CHANNEL_DISAGREEMENT", snap.quality_events)

    def test_rest_is_measured_without_inventing_self_discharge(self):
        cfg = EstimatorConfig(rest_stability_window_s=10.0,
                              rest_stability_spread_v=0.01)
        gauge = FuelGaugeEngine("BAT-1", 10.0, initial_soc_pct=60.0,
                                initial_soc_source="BMS", config=cfg)
        for t in (0, 5, 10, 15):
            snap = gauge.ingest(sample(t, 0.0, voltage=40.0 + t / 10000.0))
        self.assertEqual(snap.mode, OperatingMode.REST)
        self.assertGreaterEqual(snap.rest_elapsed_s, 10.0)
        self.assertTrue(snap.rest_voltage_stable)
        self.assertEqual(snap.discharged_ah, 0.0)

    def test_rest_timer_starts_after_load_stops(self):
        cfg = EstimatorConfig(rest_stability_window_s=10.0)
        gauge = FuelGaugeEngine("BAT-1", 10.0, initial_soc_pct=60.0,
                                initial_soc_source="BMS", config=cfg)
        gauge.ingest(sample(0, 1.0))
        snap = gauge.ingest(sample(100, 0.0))
        self.assertEqual(snap.rest_elapsed_s, 0.0)
        snap = gauge.ingest(sample(110, 0.0))
        self.assertAlmostEqual(snap.rest_elapsed_s, 10.0)

    def test_invalid_sample_is_stale(self):
        gauge = FuelGaugeEngine("BAT-1", 10.0, initial_soc_pct=50.0,
                                initial_soc_source="BMS")
        gauge.ingest(sample(0, 0.0))
        snap = gauge.ingest(sample(1, 1.0, source_valid=False))
        self.assertTrue(snap.stale)
        self.assertEqual(snap.discharged_ah, 0.0)


class TestHealthAndEfficiency(unittest.TestCase):
    def test_overall_soh_requires_valid_energy_reference(self):
        engine = BatteryHealthEngine()
        base = dict(
            measured_capacity_ah=8.0,
            reference_capacity_ah=10.0,
            measured_discharge_energy_wh=160.0,
            qualified_cycle=True,
            measurement_quality=MeasurementQuality.VERIFIED,
            temperature_c=25.0,
            c_rate=0.2,
            history_cycles=1,
        )
        self.assertIsNone(engine.evaluate(HealthEvidence(**base)).soh_pct)
        self.assertIsNone(engine.evaluate(HealthEvidence(
            **base, reference_energy_wh=0.0,
        )).soh_pct)
        qualified = engine.evaluate(HealthEvidence(
            **base, reference_energy_wh=200.0,
        ))
        self.assertAlmostEqual(qualified.capacity_soh_pct, 80.0)
        self.assertAlmostEqual(qualified.energy_soh_pct, 80.0)
        self.assertAlmostEqual(qualified.soh_pct, 80.0)

    def test_health_soh_is_separate_from_soc_and_grade_is_gated(self):
        engine = BatteryHealthEngine()
        provisional = engine.evaluate(HealthEvidence(
            measured_capacity_ah=8.0,
            reference_capacity_ah=10.0,
            qualified_cycle=False,
            measurement_quality=MeasurementQuality.SIMULATED,
            temperature_c=25.0,
            c_rate=0.2,
            history_cycles=1,
        ))
        self.assertAlmostEqual(provisional.capacity_soh_pct, 80.0)
        self.assertEqual(provisional.health_grade, "UNAVAILABLE")
        qualified = engine.evaluate(HealthEvidence(
            measured_capacity_ah=8.0,
            reference_capacity_ah=10.0,
            measured_discharge_energy_wh=160.0,
            reference_energy_wh=200.0,
            qualified_cycle=True,
            measurement_quality=MeasurementQuality.VERIFIED,
            temperature_c=25.0,
            c_rate=0.2,
            history_cycles=1,
        ))
        self.assertEqual(qualified.health_grade, "B")

    def test_efficiency_requires_complete_cycle(self):
        accounting = CycleAccounting()
        gauge = FuelGaugeEngine("BAT-1", None, config=EstimatorConfig(rest_stability_window_s=1))
        for t, current in enumerate((-2, -2, 0, 0, 1.35, 1.35, 0, 0)):
            voltage = 42 if current < 0 else 40
            accounting.update_from_snapshot(gauge.ingest(sample(t, current, voltage)))
        provisional = accounting.snapshot()
        self.assertTrue(provisional.provisional)
        self.assertIsNone(provisional.energy_efficiency_pct)
        complete = accounting.close_cycle(comparable_endpoints=True)
        self.assertAlmostEqual(complete.coulombic_efficiency_pct, 90.0)
        self.assertAlmostEqual(complete.energy_efficiency_pct, 72.0 / 84.0 * 100)

    def test_losses_are_not_labelled_as_heat(self):
        accounting = CycleAccounting()
        accounting.set_path_losses(charge_wh=3.0, discharge_wh=2.0)
        result = accounting.close_cycle(comparable_endpoints=False)
        self.assertEqual(result.charge_path_loss_wh, 3.0)
        self.assertEqual(result.discharge_path_loss_wh, 2.0)
        self.assertTrue(result.provisional)


class TestTelemetryPersistence(unittest.TestCase):
    def test_storage_withholds_unqualified_soh(self):
        import db.database as dbm
        from db.migrations import migrate

        tmp = tempfile.mkdtemp()
        old_path = dbm.DB_PATH
        dbm.DB_PATH = os.path.join(tmp, "soh.db")
        try:
            dbm.init_db()
            migrate()
            battery_id, _ = dbm.create_battery(
                source_type="fleet", model="soh-test", chemistry="NMC",
                nominal_voltage=36.0, max_charge_voltage=42.0,
                cutoff_voltage=30.0, capacity_rated_ah=10.0,
                energy_rated_wh=None, safety_status="OK")
            test_id = dbm.start_test(battery_id)
            dbm.end_test(test_id, 8.0, 160.0, 3600.0, 25.0, 100.0,
                         80, "B", "unqualified")
            self.assertIsNone(dbm.get_tests_for_battery(battery_id)[0]["soh_percent"])

            dbm.update_battery(
                battery_id,
                capacity_reference_ah=10.0,
                energy_reference_wh=200.0,
                capacity_reference_source="qualified discharge",
            )
            qualified_id = dbm.start_test(battery_id)
            dbm.end_test(qualified_id, 8.0, 160.0, 3600.0, 25.0, 80.0,
                         80, "B", "qualified")
            self.assertEqual(
                dbm.get_tests_for_battery(battery_id)[0]["soh_percent"], 80.0,
            )
        finally:
            dbm.DB_PATH = old_path
            shutil.rmtree(tmp, ignore_errors=True)

    def test_raw_and_derived_provenance_are_nullable_and_persisted(self):
        import db.database as dbm
        from db.migrations import migrate

        tmp = tempfile.mkdtemp()
        old_path = dbm.DB_PATH
        dbm.DB_PATH = os.path.join(tmp, "telemetry.db")
        try:
            dbm.init_db()
            migrate()
            battery_id, _ = dbm.create_battery(
                source_type="fleet", model="test", chemistry="NMC",
                nominal_voltage=36.0, max_charge_voltage=42.0,
                cutoff_voltage=30.0, capacity_rated_ah=10.0)
            test_id = dbm.start_test(battery_id)
            gauge = FuelGaugeEngine("OSB-000001", 10.0, initial_soc_pct=50.0,
                                    initial_soc_source="BMS")
            snap = gauge.ingest(sample(0.0, 0.0, battery_id="OSB-000001"))
            dbm.insert_reading(
                test_id, 0, 40000, 0, 0, 250,
                sequence=7, protocol_version=1, crc_valid=True, flags=0,
                source_quality=snap.soc_quality.value, source_valid=True,
                snapshot=snap)
            row = dbm.get_readings(test_id)[0]
            self.assertEqual(row["sequence"], 7)
            self.assertEqual(row["protocol_version"], 1)
            self.assertEqual(row["crc_valid"], 1)
            self.assertEqual(row["source_quality"], "ESTIMATED")
            self.assertAlmostEqual(row["soc_pct"], 50.0)
            self.assertIsNone(row["time_to_empty_s"])
        finally:
            dbm.DB_PATH = old_path
            shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
