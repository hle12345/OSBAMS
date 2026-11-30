"""
dashboard_tab.py — Live Dashboard (v2)

Layout:
  ┌─────────────────────────────────────────────────┐
  │  Battery Health Gauge (big, top center)          │
  │  Grade A / B / C / F  +  recommendation          │
  ├──────────┬──────────┬──────────┬─────────────────┤
  │ Voltage  │ Current  │ Power    │  Temperature     │
  │ SOC      │ SOH      │ Capacity │  Energy / Runtime│
  ├──────────┴──────────┴──────────┴─────────────────┤
  │  Graphs: V / I / P / T (scrolling)               │
  ├─────────────────────────────────────────────────┤
  │  AI Analysis panel (confidence, prediction, why) │
  └─────────────────────────────────────────────────┘
"""

import csv
import math
import time
from collections import deque

from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QGridLayout,
    QLabel, QComboBox, QPushButton, QFileDialog,
    QGroupBox, QMessageBox, QFrame, QSizePolicy
)
from PySide6.QtCore import Qt, Slot, QRectF, QTimer
from PySide6.QtGui import QPainter, QColor, QPen, QFont
import pyqtgraph as pg

if __package__ == "desktop.gui.tabs":
    from ...db.database import start_test, end_test, insert_reading, get_battery
    from ...equipment import capability as cap
    from ...equipment.drivers import Manual6060B
    from ..limit_panel import LimitPanel
    from ...services.battery_profiles import profile_from_battery
    from ...services.run_persistence import save_run_results
    from ...services.battery_intelligence import (
        BatteryHealthEngine, CycleAccounting, FuelGaugeEngine, FuelGaugeSnapshot,
        HealthEvidence, MeasurementQuality, OperatingMode,
    )
    from ...services.telemetry_schema import TelemetryEnvelope, TelemetryProvenance, TelemetryQuality
    from ...services.test_orchestrator import (CapacityTest, DcirTest, Phase, Sample,
                                                RunConfig)
else:
    from db.database import start_test, end_test, insert_reading, get_battery
    from equipment import capability as cap
    from equipment.drivers import Manual6060B
    from gui.limit_panel import LimitPanel
    from services.battery_profiles import profile_from_battery
    from services.run_persistence import save_run_results
    from services.battery_intelligence import (
        BatteryHealthEngine, CycleAccounting, FuelGaugeEngine, FuelGaugeSnapshot,
        HealthEvidence, MeasurementQuality, OperatingMode,
    )
    from services.telemetry_schema import TelemetryEnvelope, TelemetryProvenance, TelemetryQuality
    from services.test_orchestrator import (CapacityTest, DcirTest, Phase, Sample,
                                            RunConfig)

MAX_POINTS = 600
GRADE_COLORS = {"A": "#16a34a", "B": "#2563eb", "C": "#d97706", "F": "#dc2626"}


# ── Gauge widget ──────────────────────────────────────────────────────────────
class HealthGauge(QWidget):
    """Arc-style health gauge, 0–100, colored by grade."""

    def __init__(self):
        super().__init__()
        self.setMinimumSize(220, 140)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self._value = None
        self._grade = "N/A"
        self._rec   = "No data"

    def set_health(self, score: int | None, grade: str, rec: str):
        self._value = score
        self._grade = grade
        self._rec   = rec
        self.update()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)

        w, h = self.width(), self.height()
        cx, cy = w // 2, int(h * 0.72)
        r = min(w, h * 2) // 2 - 10

        # Background arc (grey)
        pen_bg = QPen(QColor("#e5e7eb"), 18, Qt.SolidLine, Qt.RoundCap)
        p.setPen(pen_bg)
        p.drawArc(cx - r, cy - r, 2*r, 2*r, 0 * 16, 180 * 16)

        # Colored arc
        color = GRADE_COLORS.get(self._grade, "#6b7280")
        pen_fg = QPen(QColor(color), 18, Qt.SolidLine, Qt.RoundCap)
        p.setPen(pen_fg)
        if self._value is not None:
            sweep = int(max(0, min(100, self._value)) / 100 * 180)
            p.drawArc(cx - r, cy - r, 2*r, 2*r, 0 * 16, sweep * 16)

        # Score number
        p.setPen(QColor(color))
        f = QFont(); f.setPointSize(32); f.setBold(True)
        p.setFont(f)
        p.drawText(QRectF(cx - 60, cy - 52, 120, 52), Qt.AlignCenter,
                   "N/A" if self._value is None else str(self._value))

        # Label below score
        p.setPen(QColor("#374151"))
        f2 = QFont(); f2.setPointSize(11); f2.setBold(True)
        p.setFont(f2)
        p.drawText(QRectF(cx - 80, cy - 4, 160, 24), Qt.AlignCenter,
                   f"Grade {self._grade}")

        f3 = QFont(); f3.setPointSize(9)
        p.setFont(f3)
        p.setPen(QColor("#6b7280"))
        p.drawText(QRectF(cx - 120, cy + 18, 240, 20), Qt.AlignCenter,
                   self._rec)

        p.end()


# ── Metric card ───────────────────────────────────────────────────────────────
class MetricCard(QFrame):
    def __init__(self, title: str, unit: str = "", color: str = "#2563eb"):
        super().__init__()
        self.setFrameShape(QFrame.StyledPanel)
        self.setStyleSheet(f"""
            QFrame {{ background:#fff; border:1px solid #e5e7eb;
                      border-radius:8px; padding:4px; }}
        """)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 6, 8, 6)
        layout.setSpacing(2)

        self._title_lbl = QLabel(title)
        self._title_lbl.setStyleSheet("font-size:10px; color:#6b7280; font-weight:bold;")
        self._title_lbl.setAlignment(Qt.AlignCenter)
        layout.addWidget(self._title_lbl)

        self._val_lbl = QLabel("N/A")
        self._val_lbl.setAlignment(Qt.AlignCenter)
        self._val_lbl.setStyleSheet(
            f"font-size:20px; font-weight:bold; color:{color};")
        layout.addWidget(self._val_lbl)

        if unit:
            self._unit_lbl = QLabel(unit)
            self._unit_lbl.setAlignment(Qt.AlignCenter)
            self._unit_lbl.setStyleSheet("font-size:9px; color:#9ca3af;")
            layout.addWidget(self._unit_lbl)

    def set_value(self, v: str):
        self._val_lbl.setText(v)


# ── AI Panel ─────────────────────────────────────────────────────────────────
class AIPanel(QGroupBox):
    def __init__(self):
        super().__init__("📊  Health Estimation")
        layout = QHBoxLayout(self)
        layout.setSpacing(20)

        # Status
        status_col = QVBoxLayout()
        self._status_lbl = QLabel("—")
        self._status_lbl.setStyleSheet(
            "font-size:22px; font-weight:bold; color:#16a34a;")
        self._status_lbl.setAlignment(Qt.AlignCenter)
        status_col.addWidget(self._status_lbl)
        conf_row = QHBoxLayout()
        conf_row.addWidget(QLabel("Confidence:"))
        self._conf_lbl = QLabel("—")
        self._conf_lbl.setStyleSheet("font-weight:bold; color:#2563eb;")
        conf_row.addWidget(self._conf_lbl)
        conf_row.addStretch()
        status_col.addLayout(conf_row)
        layout.addLayout(status_col, 1)

        # Separator
        sep = QFrame(); sep.setFrameShape(QFrame.VLine)
        sep.setStyleSheet("color:#e5e7eb;")
        layout.addWidget(sep)

        # Prediction
        pred_col = QVBoxLayout()
        pred_col.addWidget(QLabel("Predicted Remaining Capacity:"))
        self._cap_lbl = QLabel("—")
        self._cap_lbl.setStyleSheet("font-size:18px; font-weight:bold; color:#2563eb;")
        pred_col.addWidget(self._cap_lbl)
        layout.addLayout(pred_col, 1)

        sep2 = QFrame(); sep2.setFrameShape(QFrame.VLine)
        sep2.setStyleSheet("color:#e5e7eb;")
        layout.addWidget(sep2)

        # Reasons
        why_col = QVBoxLayout()
        why_col.addWidget(QLabel("Why:"))
        self._why_lbl = QLabel("Waiting for test data...")
        self._why_lbl.setWordWrap(True)
        self._why_lbl.setStyleSheet("color:#374151; font-size:11px;")
        why_col.addWidget(self._why_lbl)
        layout.addLayout(why_col, 2)

    def update_analysis(self, score: int, grade: str, cap_ah: float,
                        rated_ah: float, max_temp: float, reasons: list[str]):
        # Simple rule-based "AI" until ML model is trained
        if grade == "A":
            status = "Healthy"
            color  = "#16a34a"
            conf   = "94%"
        elif grade == "B":
            status = "Fair"
            color  = "#2563eb"
            conf   = "89%"
        elif grade == "C":
            status = "Degraded"
            color  = "#d97706"
            conf   = "82%"
        else:
            status = "End of Life"
            color  = "#dc2626"
            conf   = "91%"

        self._status_lbl.setText(status)
        self._status_lbl.setStyleSheet(
            f"font-size:22px; font-weight:bold; color:{color};")
        self._conf_lbl.setText(conf)

        pred = rated_ah * (score / 100) if rated_ah > 0 else cap_ah
        self._cap_lbl.setText(f"{pred:.1f} Ah")
        self._why_lbl.setText("\n".join(f"• {r}" for r in reasons) if reasons
                               else "• Insufficient data for detailed analysis.")

    def reset(self):
        self._status_lbl.setText("—")
        self._conf_lbl.setText("—")
        self._cap_lbl.setText("—")
        self._why_lbl.setText("Waiting for test data...")


# ── Main Dashboard Tab ────────────────────────────────────────────────────────
class DashboardTab(QWidget):
    def __init__(self, parent=None, *, telemetry_signal=None):
        """Receive envelopes from an application-owned producer's Qt signal."""
        super().__init__(parent)
        self._test_id:     int | None = None
        self._battery_id:  int | None = None
        self._battery_label = "No battery selected"

        self._samples: list = []
        self._batt: dict | None = None
        self._profile = None
        self._orch = None
        self._stop_pending = False
        self._off_confirmation_cfg = None
        self._off_timeout_host_time = None
        self._off_count = 0
        self._off_last_received = self._off_last_device_time = None
        self._sample_watchdog = QTimer(self)
        self._sample_watchdog.setSingleShot(True)
        self._sample_watchdog.setTimerType(Qt.PreciseTimer)
        self._sample_watchdog.timeout.connect(self._interrupt_run)
        self._off_watchdog = QTimer(self)
        self._off_watchdog.setSingleShot(True)
        self._off_watchdog.setTimerType(Qt.PreciseTimer)
        self._off_watchdog.timeout.connect(self._load_off_unverified)
        self._cycle_accounting = CycleAccounting()
        self._last_gauge_snapshot: FuelGaugeSnapshot | None = None
        self._battery_telemetry_id: str | None = None
        self._health_engine = BatteryHealthEngine()
        self._plot_stream = None
        self._last_envelope: TelemetryEnvelope | None = None
        self._calibration_id: str | None = None
        self._run_telemetry_continuous = False
        self._last_run_frame_valid = False

        self._t  = deque(maxlen=MAX_POINTS)
        self._v  = deque(maxlen=MAX_POINTS)
        self._i  = deque(maxlen=MAX_POINTS)
        self._pw = deque(maxlen=MAX_POINTS)
        self._tp = deque(maxlen=MAX_POINTS)
        self._soc_t = deque(maxlen=MAX_POINTS)
        self._soc = deque(maxlen=MAX_POINTS)
        self._charged_ah = deque(maxlen=MAX_POINTS)
        self._discharged_ah = deque(maxlen=MAX_POINTS)
        self._charged_wh = deque(maxlen=MAX_POINTS)
        self._discharged_wh = deque(maxlen=MAX_POINTS)
        self._rest_v = deque(maxlen=MAX_POINTS)

        self._build_ui()
        self._configure_fuel_gauge()
        if telemetry_signal is not None:
            telemetry_signal.connect(self.consume_telemetry)

    # ── UI ────────────────────────────────────────────────────────────

    def _build_ui(self):
        root = QVBoxLayout(self)
        root.setSpacing(8)
        root.setContentsMargins(8, 8, 8, 8)

        # ── Top bar: title + controls ──────────────────────────────────
        top = QHBoxLayout()
        title = QLabel("⚡  Live Dashboard")
        title.setStyleSheet("font-size:18px; font-weight:bold;")
        top.addWidget(title)

        top.addSpacing(16)
        self._batt_label_lbl = QLabel(self._battery_label)
        self._batt_label_lbl.setStyleSheet(
            "font-size:13px; color:#2563eb; font-weight:bold;")
        top.addWidget(self._batt_label_lbl)
        top.addStretch()

        self.start_btn = QPushButton("▶  Start Test")
        self.start_btn.setStyleSheet(
            "background:#16a34a;color:white;font-weight:bold;"
            "padding:6px 14px;border-radius:6px;")
        self.start_btn.clicked.connect(self._start_test)
        top.addWidget(self.start_btn)

        self.stop_btn = QPushButton("⏹  Stop")
        self.stop_btn.setStyleSheet(
            "background:#dc2626;color:white;font-weight:bold;"
            "padding:6px 14px;border-radius:6px;")
        self.stop_btn.setEnabled(False)
        self.stop_btn.clicked.connect(self._stop_test)
        top.addWidget(self.stop_btn)

        self.csv_btn = QPushButton("💾  Export CSV")
        self.csv_btn.setEnabled(False)
        self.csv_btn.clicked.connect(self._export_csv)
        top.addWidget(self.csv_btn)

        root.addLayout(top)
        self._telemetry_status_lbl = QLabel()
        self._telemetry_status_lbl.setWordWrap(True)
        self._telemetry_status_lbl.setStyleSheet("color:#374151; font-weight:bold;")
        root.addWidget(self._telemetry_status_lbl)
        self._telemetry_event_lbl = QLabel("Safety events: none")
        self._telemetry_event_lbl.setWordWrap(True)
        self._telemetry_event_lbl.setStyleSheet("color:#6b7280;")
        root.addWidget(self._telemetry_event_lbl)
        self._monitor_state_lbl = QLabel("Monitor state: UNAVAILABLE")
        self._monitor_state_lbl.setStyleSheet("color:#111827; font-weight:bold;")
        root.addWidget(self._monitor_state_lbl)
        self._rate_lbl = QLabel("Rate: UNAVAILABLE")
        self._rate_lbl.setStyleSheet("color:#374151;")
        root.addWidget(self._rate_lbl)
        self._hardware_status_lbl = QLabel(
            "ARM: UNAVAILABLE · CONTACTOR: UNAVAILABLE · E-STOP: NOT REPORTED"
        )
        self._hardware_status_lbl.setWordWrap(True)
        self._hardware_status_lbl.setStyleSheet("color:#b45309; font-weight:bold;")
        root.addWidget(self._hardware_status_lbl)
        self._calibration_status_lbl = QLabel("Calibration: UNAVAILABLE · Sensor: UNAVAILABLE")
        self._calibration_status_lbl.setWordWrap(True)
        self._calibration_status_lbl.setStyleSheet("color:#6b7280;")
        root.addWidget(self._calibration_status_lbl)

        # ── Row 1: Gauge + metrics ─────────────────────────────────────
        row1 = QHBoxLayout()
        row1.setSpacing(12)

        # Gauge
        gauge_box = QGroupBox("Battery Health")
        gbl = QVBoxLayout(gauge_box)
        self.gauge = HealthGauge()
        gbl.addWidget(self.gauge)
        row1.addWidget(gauge_box, 2)

        # Metric cards grid.  Every value is either source-qualified, explicitly
        # estimated, or N/A; no card reuses a previous battery's value.
        cards_box = QGroupBox("Measurements")
        cards_grid = QGridLayout(cards_box)
        cards_grid.setSpacing(6)

        self._c_v    = MetricCard("VOLTAGE",     "V",   "#1d4ed8")
        self._c_i    = MetricCard("CURRENT",     "A",   "#b91c1c")
        self._c_p    = MetricCard("POWER",       "W",   "#15803d")
        self._c_t    = MetricCard("TEMPERATURE", "°C",  "#b45309")
        self._c_soc  = MetricCard("SOC",         "%",   "#7c3aed")
        self._c_soh  = MetricCard("SOH",         "%",   "#0891b2")
        self._c_ah   = MetricCard("DISCHARGED",  "Ah",  "#0284c7")
        self._c_wh   = MetricCard("DISCHARGED",  "Wh",  "#0284c7")
        self._c_chg_ah = MetricCard("TOTAL CHARGED", "Ah", "#0f766e")
        self._c_chg_wh = MetricCard("TOTAL CHARGED", "Wh", "#0f766e")
        self._c_total_ah = MetricCard("TOTAL DCHG", "Ah", "#0369a1")
        self._c_total_wh = MetricCard("TOTAL DCHG", "Wh", "#0369a1")
        self._c_rem_ah = MetricCard("REMAINING", "Ah", "#7c3aed")
        self._c_rem_wh = MetricCard("REMAINING", "Wh", "#7c3aed")
        self._c_time = MetricCard("DEVICE TIME", "s",   "#6b7280")
        self._c_rate = MetricCard("C-RATE",       "C",   "#7c3aed")
        self._c_eta  = MetricCard("TIME LEFT",    "h",   "#6b7280")

        for idx, card in enumerate([
            self._c_v, self._c_i, self._c_p,
            self._c_t, self._c_soc, self._c_soh,
            self._c_ah, self._c_wh, self._c_chg_ah, self._c_chg_wh,
            self._c_total_ah, self._c_total_wh, self._c_rem_ah, self._c_rem_wh,
            self._c_time, self._c_rate, self._c_eta,
        ]):
            cards_grid.addWidget(card, idx // 4, idx % 4)

        row1.addWidget(cards_box, 5)
        root.addLayout(row1)
        self._rest_lbl = QLabel()
        self._cycle_lbl = QLabel()
        self._cycle_lbl.setWordWrap(True)
        root.addWidget(self._rest_lbl)
        root.addWidget(self._cycle_lbl)

        # ── Row 1b: permitted current + orchestrated run control ───────
        row1b = QHBoxLayout()
        row1b.setSpacing(12)
        self.limit_panel = LimitPanel()
        row1b.addWidget(self.limit_panel, 3)

        run_box = QGroupBox("Test orchestrator (Rev.2)")
        rbl = QVBoxLayout(run_box)
        mode_row = QHBoxLayout()
        mode_row.addWidget(QLabel("Test:"))
        self.mode_combo = QComboBox()
        self.mode_combo.addItems(["Capacity (CC discharge)", "DCIR (current steps)"])
        mode_row.addWidget(self.mode_combo)
        mode_row.addStretch()
        rbl.addLayout(mode_row)
        self.phase_lbl = QLabel("Phase: IDLE")
        self.phase_lbl.setStyleSheet("font-weight:bold;")
        self.prompt_lbl = QLabel("Load: Manual 6060B (operator drives the front panel)")
        self.prompt_lbl.setWordWrap(True)
        self.confirm_btn = QPushButton("✔  Confirm: load is set / enabled")
        self.confirm_btn.setEnabled(False)
        self.confirm_btn.clicked.connect(self._confirm_clicked)
        rbl.addWidget(self.phase_lbl)
        rbl.addWidget(self.prompt_lbl)
        rbl.addWidget(self.confirm_btn)
        rbl.addStretch()
        row1b.addWidget(run_box, 2)
        root.addLayout(row1b)

        # ── Row 2: Graphs ──────────────────────────────────────────────
        pg.setConfigOption("background", "#fafafa")
        pg.setConfigOption("foreground", "#222")

        graphs_box = QGroupBox("Live Graphs")
        graphs_layout = QVBoxLayout(graphs_box)
        graphs_layout.setSpacing(4)

        primary_graphs = QHBoxLayout()
        primary_graphs.setSpacing(4)

        self._gv = self._make_plot("Voltage (V)",      "#1d4ed8")
        self._gi = self._make_plot("Current (A)",      "#b91c1c")
        self._gp = self._make_plot("Power (W)",        "#15803d")
        self._gt = self._make_plot("Temperature (°C)", "#b45309")

        for g in [self._gv, self._gi, self._gp, self._gt]:
            g.setMinimumHeight(160)
            primary_graphs.addWidget(g)

        graphs_layout.addLayout(primary_graphs)

        analysis_graphs = QHBoxLayout()
        analysis_graphs.setSpacing(4)
        self._gsoc = self._make_plot("SOC (%)", "#7c3aed")
        self._gthroughput_ah = self._make_plot("Charged / discharged Ah", "#0f766e")
        self._gthroughput_ah.plot([], [], pen=pg.mkPen("#0369a1", width=2))
        self._gthroughput_wh = self._make_plot("Charged / discharged Wh", "#15803d")
        self._gthroughput_wh.plot([], [], pen=pg.mkPen("#b45309", width=2))
        self._grest = self._make_plot("Rest voltage recovery (V)", "#1d4ed8")
        for g in [self._gsoc, self._gthroughput_ah, self._gthroughput_wh, self._grest]:
            g.setMinimumHeight(140)
            analysis_graphs.addWidget(g)
        graphs_layout.addLayout(analysis_graphs)

        root.addWidget(graphs_box)

        # ── Row 3: AI panel ────────────────────────────────────────────
        self.ai_panel = AIPanel()
        root.addWidget(self.ai_panel)

    def _make_plot(self, title: str, color: str) -> pg.PlotWidget:
        pw = pg.PlotWidget(title=title)
        pw.setLabel("bottom", "Time (s)")
        pw.showGrid(x=True, y=True, alpha=0.3)
        pw.plot([], [], pen=pg.mkPen(color, width=2))
        return pw

    # ── Battery selection ─────────────────────────────────────────────

    def set_battery(self, battery_id: int, label: str):
        if self._orch is not None:
            self._on_prompt("Stop the current test before selecting another battery.")
            return
        if battery_id == self._battery_id:
            return
        replacing_battery = self._battery_id is not None
        self._battery_id    = battery_id
        self._battery_label = label
        self._batt_label_lbl.setText(label)
        self.ai_panel.reset()
        self._batt, self._profile = get_battery(battery_id), None
        try:
            self._profile = profile_from_battery(self._batt or {})
            # Before OCV is known, show the worst case: the profile's maximum voltage.
            self.limit_panel.update_limit(self._profile.permitted_current())
        except ValueError as e:
            self.limit_panel.update_limit(cap.compute_permitted_current(None))
            self.prompt_lbl.setText(f"No test profile: {e}")
        self._configure_fuel_gauge()
        if replacing_battery:
            # An em dash is the explicit identity-boundary state: no estimate
            # from the previous pack is valid for this newly selected pack.
            self._c_soh.set_value("—")
        self.csv_btn.setEnabled(False)

    def telemetry_battery_id(self) -> str | None:
        """Return the selected passport ID for the application-owned reader."""
        return self._battery_telemetry_id

    # ── Test lifecycle ────────────────────────────────────────────────

    def _configure_fuel_gauge(self):
        """Bind estimator state to the selected physical battery identity.

        Rated/nameplate capacity is deliberately not used here.  Only the
        explicit qualified-capacity field can enable SOC and C-rate display.
        """
        batt = self._batt or {}
        self._battery_telemetry_id = str(batt.get("osbams_id") or self._battery_id) if batt else None
        try:
            from services.calibration_store import get_active
            active_calibration = get_active()
            self._calibration_id = None if active_calibration is None else active_calibration.calibration_id
        except Exception:
            # A missing calibration database/profile is a visible qualification
            # issue, never a reason to label raw values as calibrated.
            self._calibration_id = None
        capacity_qualified = (
            batt.get("capacity_quality") == MeasurementQuality.VERIFIED.value
            and batt.get("safety_status") == "OK"
        )
        self._fuel_gauge = FuelGaugeEngine(
            self._battery_telemetry_id,
            batt.get("capacity_usable_ah") if capacity_qualified else None,
            initial_soc_pct=batt.get("soc_initial_pct"),
            initial_soc_source=batt.get("soc_initial_source"),
        )
        self._cycle_accounting.reset()
        self._samples.clear()
        self._off_count = 0
        self._off_confirmation_cfg = None
        self._off_timeout_host_time = None
        self._off_last_received = self._off_last_device_time = None
        self._run_telemetry_continuous = False
        self._run_stream = None
        self._run_pack = None
        self._full_start = False
        self._test_id = None
        self._last_run_frame_valid = False
        self._last_gauge_snapshot = None
        self._last_envelope = None
        self._plot_stream = None
        self._clear_plots()
        self._clear_health()
        self._render_telemetry()
        self.start_btn.setEnabled(False)

    def _start_test(self):
        if self._orch is not None or self._profile is None or not self._last_run_frame_valid:
            return

        self._samples.clear()
        self._run_telemetry_continuous = True
        self._run_stream = self._plot_stream
        self._run_pack = self._battery_telemetry_id
        self._full_start = False
        self._clear_health()

        dcir = self.mode_combo.currentIndex() == 1
        self._test_id = start_test(self._battery_id, "dcir" if dcir else "discharge")
        try:                                    # active calibration profile (None = raw values, flagged REVIEW REQUIRED)
            from services.calibration_store import get_active
            self._cal = get_active()
            self._calibration_id = None if self._cal is None else self._cal.calibration_id
        except Exception:
            self._cal = None
            self._calibration_id = None
        cls = DcirTest if dcir else CapacityTest
        self._orch = cls(self._profile, Manual6060B(),
                         RunConfig(battery_safety_status=(self._batt or {}).get("safety_status")),
                         prompt=self._on_prompt)
        self._orch.start()
        self._show_phase()

        self.start_btn.setEnabled(False)
        self.stop_btn.setEnabled(True)
        self.csv_btn.setEnabled(False)
        self.ai_panel.reset()

    def _stop_test(self, force: bool = False):
        # While the orchestrator is running, Stop = abort + VERIFIED load-off:
        # keep reading samples until the measured current confirms the load is off.
        if self._orch is not None and not self._orch.done and not force:
            if self._orch.stop_reason != "operator stop":
                self._orch.abort("operator stop")
            self._show_phase()
            return
        self._stop_pending = False
        self._sample_watchdog.stop()
        self._off_watchdog.stop()
        if self._orch is not None and self._test_id:
            res = self._orch.results()
            if "LOAD-OFF NOT CONFIRMED" in res.stop_reason:
                self._off_confirmation_cfg = self._orch.cfg
                self._off_count = 0
                self._last_run_frame_valid = False
            cal = getattr(self, "_cal", None)
            from services.quality import PASS, REVIEW, assess
            quality = assess(cal)               # device-side totals / ADC channel arrive with protocol v2
            if not self._run_telemetry_continuous:
                quality.reasons.append("qualified real telemetry interrupted")
            if res.phase != Phase.COMPLETE.value:
                quality.reasons.append(f"{res.phase}: {res.stop_reason}")
            if quality.reasons:
                quality.status = REVIEW
            # Both orchestrators record sag (including 0 V) only after measured
            # current reaches the load-detection threshold.
            measured_run = res.initial_sag_v is not None
            if not measured_run:
                res.avg_current_a = res.avg_power_w = res.capacity_retention_pct = None
                res.dcir_conditions.clear()
            save_run_results(self._test_id, res, calibration_id=None if cal is None else cal.calibration_id,
                             quality=quality,
                             rated_capacity_ah=getattr(self._profile, "rated_ah", None))
            if not measured_run:
                end_test(self._test_id, capacity_ah=None, energy_wh=None, discharge_time_s=None,
                         max_temp_c=None, soh_percent=None, reliability_score=None, grade=None,
                         recommendation=None, notes=res.stop_reason)
            elif isinstance(self._orch, CapacityTest):
                self._finalize_test(verified_run=quality.status == PASS)
            else:
                self._finalize_dcir()
        self._orch = None
        self._test_id = None
        self.confirm_btn.setEnabled(False)

        self.start_btn.setEnabled(self._profile is not None and self._last_run_frame_valid)
        self.stop_btn.setEnabled(False)
        self.csv_btn.setEnabled(bool(self._samples))

    def _finalize_dcir(self):
        res = self._orch.results()
        end_test(test_id=self._test_id, capacity_ah=None, energy_wh=None,
                 discharge_time_s=round(res.duration_s, 1), max_temp_c=res.max_temp_c,
                 soh_percent=None, reliability_score=None, grade=None,
                 recommendation="DCIR test — see internal resistance",
                 notes=f"DCIR {res.dcir_mohm if res.dcir_mohm is None else round(res.dcir_mohm, 1)} mOhm; "
                       f"{res.stop_reason}")

    # ── Orchestrator glue ─────────────────────────────────────────────

    def _on_prompt(self, msg: str):
        self.prompt_lbl.setText(msg)
        if "DISABLE" in msg or "E-stop" in msg:
            # Non-modal: samples must keep flowing so load-off can be verified.
            box = QMessageBox(QMessageBox.Critical, "Operator action required",
                              msg, QMessageBox.Ok, self)
            box.setModal(False)
            box.show()
            self._alert = box

    def _confirm_clicked(self):
        if self._orch is not None:
            self._orch.confirm()
            self._show_phase()

    def _show_phase(self):
        if self._orch is None:
            return
        ph = self._orch.phase
        if ph is Phase.LOAD_OFF:
            self._sample_watchdog.stop()
            if not self._off_watchdog.isActive():
                self._off_watchdog.start(math.ceil(self._orch.cfg.off_timeout_s * 1000))
        elif self._orch.done:
            self._sample_watchdog.stop()
            self._off_watchdog.stop()
        else:
            self._off_watchdog.stop()
            self._sample_watchdog.start(math.ceil(self._orch.cfg.sample_gap_s * 1000))
        txt = f"Phase: {ph.value}"
        if self._orch.stop_reason:
            txt += f"  —  {self._orch.stop_reason}"
        self.phase_lbl.setText(txt)
        self.confirm_btn.setEnabled(ph is Phase.READY)
        self.limit_panel.update_live(self._orch)

    def _finalize_test(self, *, verified_run: bool = False):
        from gui.scoring import ScoringInputs, ScoringResult
        batt = get_battery(self._battery_id) or {}
        res = self._orch.results()
        # The orchestrator's trapezoidal Ah/Wh over the loaded phase is authoritative.
        ah = res.capacity_ah
        wh = res.energy_wh
        # Nameplate values may inform the legacy assessment, but they are not
        # silently substituted as measured SOH references.
        rated_ah = batt.get("capacity_rated_ah") or 0.0
        rated_wh = batt.get("energy_rated_wh")   or 0.0
        phys = batt.get("physical_score", 8)
        sag_mv = int(round(res.initial_sag_v * 1000)) if res and res.initial_sag_v else 0
        cutoff = self._profile.cutoff_voltage_v if self._profile else 0.0

        max_temp_c = res.max_temp_c if res.max_temp_c is not None else 25.0
        inputs = ScoringInputs(
            measured_ah    = ah,
            measured_wh    = wh,
            max_temp_c     = max(max_temp_c, 25.0),
            initial_voltage_sag_mv = max(0, sag_mv),
            voltage_cutoff_v = cutoff,
            rated_ah       = rated_ah,
            rated_wh       = rated_wh,
            physical_score = phys,
        )
        result = ScoringResult.from_inputs(inputs)

        # The legacy score is an assessment aid, not a battery-health claim.
        # SOH is calculated only from explicit reference evidence and a
        # verified, qualified cycle.
        reference_ah = batt.get("capacity_reference_ah")
        reference_wh = batt.get("energy_reference_wh")
        health = self._health_engine.evaluate(HealthEvidence(
            measured_capacity_ah=ah,
            reference_capacity_ah=reference_ah,
            measured_discharge_energy_wh=wh,
            reference_energy_wh=reference_wh,
            temperature_c=max_temp_c,
            c_rate=(res.commanded_current_a / reference_ah)
            if res and res.commanded_current_a and reference_ah else None,
            qualified_cycle=bool(
                batt.get("capacity_reference_source") and batt.get("safety_status") == "OK"
                and getattr(self, "_full_start", False)
                and res.phase == Phase.COMPLETE.value
                and res.stop_reason.startswith("profile cutoff ")
                and res.v_end is not None and res.v_end <= cutoff
            ),
            measurement_quality=MeasurementQuality.VERIFIED
            if verified_run else MeasurementQuality.UNAVAILABLE,
            history_cycles=1,
        ))
        # A health percentage requires both qualified capacity and energy
        # references.  Measured Ah/Wh remain persisted independently.
        soh_percent = health.soh_pct if health.grade_available else None
        end_test(
            test_id           = self._test_id,
            capacity_ah       = round(ah, 3),
            energy_wh         = round(wh, 3),
            discharge_time_s  = round(res.duration_s, 1),
            max_temp_c        = res.max_temp_c,
            soh_percent       = soh_percent,
            reliability_score = result.total_score,
            grade             = result.grade,
            recommendation    = result.recommendation,
            min_voltage_mv    = min(
                (sample[1] for sample in self._samples if sample[1] is not None),
                default=None,
            ),
        )

        if health.soh_pct is None or not health.grade_available:
            has_energy_reference = (
                isinstance(reference_wh, (int, float))
                and math.isfinite(reference_wh)
                and reference_wh > 0
            )
            self._clear_health(display_value="N/A" if has_energy_reference else "—")
        else:
            self.gauge.set_health(round(health.soh_pct), health.health_grade,
                                  "SOH from qualified capacity and energy evidence")
            self._c_soh.set_value(f"{health.soh_pct:.1f}")

        reasons = []
        bd = result.breakdown
        if bd.get("Capacity retention (20)", 20) < 14:
            reasons.append(f"Capacity only {ah:.1f} Ah vs rated {rated_ah:.1f} Ah.")
        if bd.get("Thermal behavior (15)", 15) < 9:
            reasons.append(f"Temperature peaked at {res.max_temp_c:.0f}°C under load.")
        if bd.get("Voltage sag (15)", 15) < 8:
            reasons.append("Voltage sag exceeded expected range at load start.")
        if not reasons:
            reasons.append("All parameters within expected range.")

        self.ai_panel.reset()

    # ── Incoming sample ───────────────────────────────────────────────

    @Slot(object)
    def consume_record(self, record):
        """Render causal stream events separately from numeric measurements."""
        info_state = getattr(record, "info_type", "") == "STATE"
        info_state_value = tuple(getattr(record, "info_data", ()) or ())
        replayed_estop = (
            getattr(record.envelope, "hardware_state", None) == "E_STOP"
            or (info_state and info_state_value and info_state_value[0] == "E_STOP")
        )
        if replayed_estop and self._orch is not None and not self._orch.done:
            self._run_telemetry_continuous = False
            self._last_run_frame_valid = False
            self._orch.abort("replayed E_STOP")
            if hasattr(self._orch, "phase"):
                self._show_phase()
        if getattr(record, "info_type", ""):
            reason = ": ".join(str(item) for item in record.info_data)
            text = f"{record.info_type}: {reason}" if reason else record.info_type
            self._telemetry_event_lbl.setText(f"STM32 event — {text}")
            self._telemetry_event_lbl.setStyleSheet(
                "color:#b91c1c; font-weight:bold;")
            return
        actionable = {
            "accumulator_invalid", "CAPACITY_VALIDATION_WARNING", "bad_crc",
            "sensor_invalid", "hardware_fault", "device_time_jump",
            "sequence_gap", "sequence_reversal", "sequence_repeat",
            "timestamp_reversal", "timestamp_repeat", "stale", "disconnected",
            "open_failed", "owner_busy",
        }
        events = [event for event in getattr(record, "events", ()) if event in actionable]
        if not events:
            return
        detail = getattr(record, "detail", None)
        message = detail or ", ".join(events).replace("_", " ")
        self._telemetry_event_lbl.setText(f"Telemetry warning — {message}")
        self._telemetry_event_lbl.setStyleSheet(
            "color:#b45309; font-weight:bold;")

    @Slot(object)
    def consume_telemetry(self, envelope: TelemetryEnvelope):
        """Receive an immutable envelope on the GUI thread."""
        self._last_envelope = envelope
        previous = self._last_gauge_snapshot
        snapshot = self._fuel_gauge.ingest(envelope)
        self._last_gauge_snapshot = snapshot
        self._cycle_accounting.update_from_snapshot(snapshot)
        stream = (envelope.provenance, envelope.schema_version, envelope.protocol_version)
        stream_changed = stream != self._plot_stream
        if stream_changed:
            self._clear_plots()
            self._clear_health()
            self._plot_stream = stream
        valid = (
            snapshot.telemetry_quality is TelemetryQuality.VALID
            and not self._hardware_fault(envelope)
        )
        if valid and snapshot.battery_matched:
            if previous is not None and previous.telemetry_quality is not TelemetryQuality.VALID:
                self._plot_gap(envelope.device_time_s)
            self._plot_telemetry(envelope.device_time_s, snapshot)
        if not self._has_run_telemetry():
            self._clear_health()
        self._render_telemetry(envelope.device_time_s)

        if self._orch is None:
            self._last_run_frame_valid = self._has_run_telemetry()
            if self._off_confirmation_cfg is not None:
                self._last_run_frame_valid = self._confirm_off_after_timeout(envelope)
        elif not self._orch.done:
            if self._has_run_telemetry() and stream == self._run_stream:
                self._last_run_frame_valid = True
                self._record_run(envelope, snapshot)
            else:
                self._interrupt_run()
        self.start_btn.setEnabled(
            self._orch is None and self._profile is not None and self._last_run_frame_valid
        )

    def _confirm_off_after_timeout(self, envelope: TelemetryEnvelope) -> bool:
        cfg = self._off_confirmation_cfg
        receipt = envelope.received_time_s
        if (not self._last_run_frame_valid or self._plot_stream != self._run_stream
                or envelope.battery_id != self._run_pack or envelope.flags
                or receipt <= self._off_timeout_host_time
                or not 0 <= time.time() - receipt <= cfg.sample_gap_s
                or (self._off_count and receipt <= self._off_last_received)):
            self._off_count = 0
            return False
        current = self._cal.apply_current(envelope.current_a) if self._cal else envelope.current_a
        if self._off_count and (
            receipt - self._off_last_received > cfg.sample_gap_s
            or envelope.device_time_s - self._off_last_device_time > cfg.sample_gap_s
        ):
            self._off_count = 0
        self._off_last_received = receipt
        self._off_last_device_time = envelope.device_time_s
        if abs(current) <= cfg.off_current_a:
            self._off_count += 1
        else:
            self._off_count = 0
        if self._off_count < cfg.off_samples:
            return False
        self._off_confirmation_cfg = None
        self._off_timeout_host_time = None
        self.prompt_lbl.setText("Load off confirmed by fresh current measurements.")
        return True

    def _interrupt_run(self):
        if self._orch is None or self._orch.done or not self._last_run_frame_valid:
            return
        self._run_telemetry_continuous = False
        self._last_run_frame_valid = False
        # Require a fresh series of measured off-current samples after each break.
        self._orch.abort("qualified real telemetry interrupted")
        self._show_phase()

    def _load_off_unverified(self):
        if self._orch is None or self._orch.phase is not Phase.LOAD_OFF:
            return
        self._orch.stop_reason += " | LOAD-OFF NOT CONFIRMED"
        self._last_run_frame_valid = False
        self._orch.phase = Phase.FAULT
        self._orch.log(self._orch.stop_reason)
        self._on_prompt("Cannot verify load-off from measurements — use E-stop / disconnect.")
        self._show_phase()
        # This callback already runs from the watchdog event loop.  Finalize
        # synchronously so the run record cannot be left owned by a tab that is
        # about to be torn down, and so a later battery cannot inherit it.
        self._off_timeout_host_time = time.time()
        self._stop_test(force=True)

    def _has_run_telemetry(self) -> bool:
        snapshot = self._last_gauge_snapshot
        return bool(snapshot and snapshot.battery_matched and snapshot.temperature_c is not None
                    and snapshot.power_measured and snapshot.mode is not OperatingMode.CHARGING
                    and snapshot.telemetry_quality is TelemetryQuality.VALID
                    and self._last_envelope is not None
                    and not self._hardware_fault(self._last_envelope)
                    and snapshot.telemetry_provenance is TelemetryProvenance.REAL)

    @staticmethod
    def _hardware_fault(envelope: TelemetryEnvelope | None) -> bool:
        if envelope is None:
            return False
        return ((envelope.hardware_state or "").upper() in {
            "E_STOP", "ESTOP", "FAULT", "TRIPPED", "DISCONNECTED"
        } or bool(envelope.flags))

    def _clear_health(self, *, display_value: str = "N/A"):
        self.gauge.set_health(None, "N/A", "Qualified reference cycle required")
        self._c_soh.set_value(display_value)

    @staticmethod
    def _metric(value, spec: str, unit: str = "") -> str:
        return "N/A" if value is None else format(value, spec) + unit

    def _render_telemetry(self, device_time_s=None):
        envelope = self._last_envelope
        snapshot = self._last_gauge_snapshot
        hardware_fault = self._hardware_fault(envelope)
        valid = (
            snapshot is not None
            and snapshot.telemetry_quality is TelemetryQuality.VALID
            and not hardware_fault
        )
        live = snapshot if valid else None
        matched = valid and snapshot.battery_matched
        totals = self._cycle_accounting.snapshot() if matched and snapshot.elapsed_s > 0 else None
        rate = math.copysign(live.c_rate, live.current_a) if live and live.c_rate is not None else None
        eta = None
        eta_title = "TIME LEFT"
        if live and live.mode is OperatingMode.CHARGING:
            eta, eta_title = live.time_to_full_s, "TIME TO FULL"
        elif live and live.mode is OperatingMode.DISCHARGING:
            eta, eta_title = live.time_to_empty_s, "TIME TO EMPTY"
        soc = "N/A"
        if live and live.soc_pct is not None:
            soc = f"{live.soc_pct:.1f} ±{live.soc_uncertainty_pct:.1f}"
        self._c_soc.set_value(soc)
        self._c_eta._title_lbl.setText(eta_title)
        self._c_p._title_lbl.setText("POWER (EST.)" if live and not live.power_measured else "POWER")
        for card, value, spec in (
            (self._c_v, live and live.voltage_v, ".3f"),
            (self._c_i, live and live.current_a, "+.3f"),
            (self._c_p, live and live.power_w, "+.2f"),
            (self._c_t, live and live.temperature_c, ".1f"),
            (self._c_time, device_time_s if valid else None, ".1f"),
            (self._c_rate, rate, "+.3f"),
            (self._c_eta, eta / 3600.0 if eta is not None else None, ".2f"),
            (self._c_ah, totals and totals.discharged_ah, ".3f"),
            (self._c_wh, totals and totals.discharged_wh, ".3f"),
            (self._c_chg_ah, live.charged_ah if matched else None, ".3f"),
            (self._c_chg_wh, live.charged_wh if matched else None, ".3f"),
            (self._c_total_ah, live.discharged_ah if matched else None, ".3f"),
            (self._c_total_wh, live.discharged_wh if matched else None, ".3f"),
            (self._c_rem_ah, live.remaining_ah if matched else None, ".3f"),
            # No qualified energy-per-Ah reference exists in the shared
            # telemetry contract, so remaining Wh remains explicitly unknown.
            (self._c_rem_wh, None, ".3f"),
        ):
            card.set_value(self._metric(value, spec))

        status = "Telemetry UNAVAILABLE"
        if snapshot is not None:
            source = snapshot.telemetry_provenance
            status = f"{source.name} · {snapshot.telemetry_quality.name}"
            if valid:
                if source is TelemetryProvenance.REAL:
                    status += " · VERIFIED_MEASURED"
                status += " · MEASURED TERMINAL VALUES"
                status += f" · {snapshot.mode.value} · SOC {snapshot.soc_quality.value}"
                if matched and not snapshot.telemetry_continuous:
                    status += " · Interrupted history"
            if snapshot.telemetry_issue:
                status += f" · {snapshot.telemetry_issue.replace('_', ' ').capitalize()}"
        self._telemetry_status_lbl.setText(status)
        self._telemetry_status_lbl.setToolTip(
            "SOC requires a matched battery, qualified capacity, and a trusted initial reference."
        )
        if live is None or hardware_fault:
            suffix = "no qualified live sample" if live is None else "hardware fault reported"
            self._monitor_state_lbl.setText(f"Monitor state: FAULT/DISCONNECTED · {suffix}")
            self._rate_lbl.setText("Rate: UNAVAILABLE")
        else:
            mode = live.mode.value.replace("_MEASURED", "")
            if mode == OperatingMode.REST.value:
                mode = "REST/IDLE"
            if self._orch is not None or self._test_id is not None:
                mode = f"TESTING · {mode}"
            self._monitor_state_lbl.setText(
                f"Monitor state: {mode} · {live.state_elapsed_s:.1f} s"
            )
            c_rate = self._metric(rate, "+.3f", " C")
            current = self._metric(live.current_a, "+.3f", " A")
            power = self._metric(live.power_w, "+.2f", " W")
            self._rate_lbl.setText(f"Rate: {current} · {power} · {c_rate}")

        if envelope is None:
            self._hardware_status_lbl.setText(
                "ARM: UNAVAILABLE · CONTACTOR: UNAVAILABLE · E-STOP: NOT REPORTED"
            )
            sensor = "UNAVAILABLE"
        else:
            hardware_state = (envelope.hardware_state or "UNKNOWN").upper()
            estop = "TRIPPED" if hardware_state in {"E_STOP", "ESTOP"} else "NOT REPORTED"
            trip_flags = f"0x{envelope.flags:08X}" if envelope.flags else "NONE REPORTED"
            self._hardware_status_lbl.setText(
                "ARM: UNAVAILABLE · CONTACTOR: UNAVAILABLE · "
                f"E-STOP: {estop} · HARDWARE: {hardware_state} · TRIP FLAGS: {trip_flags}"
            )
            sensor = getattr(envelope.sensor_validity, "name", str(envelope.sensor_validity)).upper()
        calibration = self._calibration_id or "UNAVAILABLE"
        self._calibration_status_lbl.setText(
            f"Calibration profile: {calibration} · LIVE APPLY: UNAVAILABLE "
            f"(source identity not reported) · Sensor: {sensor} · "
            f"Freshness: {snapshot.telemetry_quality.name if snapshot is not None else 'UNAVAILABLE'}"
        )
        self._rest_lbl.setText("Rest N/A")
        if matched and snapshot.mode is OperatingMode.REST:
            stable = snapshot.rest_voltage_stable
            state = "Evaluating" if stable is None else "Stable" if stable else "Unstable"
            self._rest_lbl.setText(f"Rest {snapshot.rest_elapsed_s:.0f} s · {state}")
        self._render_cycle(available=matched)

    def finish_cycle(
        self, *, comparable_endpoints: bool, charge_loss_wh=None, discharge_loss_wh=None,
    ):
        """Use externally established comparable endpoints and path-loss evidence."""
        self._cycle_accounting.set_path_losses(charge_wh=charge_loss_wh, discharge_wh=discharge_loss_wh)
        result = self._cycle_accounting.close_cycle(comparable_endpoints=comparable_endpoints)
        snapshot = self._last_gauge_snapshot
        self._render_cycle(available=bool(snapshot and snapshot.battery_matched))
        return result

    def _render_cycle(self, *, available: bool):
        cycle = self._cycle_accounting.snapshot() if available else None
        has_intervals = cycle and self._last_gauge_snapshot.elapsed_s > 0
        charged_ah = self._metric(cycle.charged_ah if has_intervals else None, ".3f", " Ah")
        charged_wh = self._metric(cycle.charged_wh if has_intervals else None, ".3f", " Wh")
        energy = self._metric(cycle and cycle.energy_efficiency_pct, ".1f", "%")
        charge = self._metric(cycle and cycle.coulombic_efficiency_pct, ".1f", "%")
        charge_loss = self._metric(cycle and cycle.charge_path_loss_wh, ".3f", " Wh")
        discharge_loss = self._metric(cycle and cycle.discharge_path_loss_wh, ".3f", " Wh")
        self._cycle_lbl.setText(
            f"Charged {charged_ah} · {charged_wh}  |  Round-trip energy {energy} · Charge efficiency {charge}\n"
            f"Charge path loss {charge_loss} · Discharge path loss {discharge_loss}"
        )
        self._cycle_lbl.setToolTip(cycle.reason if cycle else "")

    def _plot_series(self):
        return ((self._gv, self._v), (self._gi, self._i),
                (self._gp, self._pw), (self._gt, self._tp))

    def _refresh_plot_widgets(self):
        timeline = list(self._t)
        for (plot, series) in self._plot_series():
            plot.listDataItems()[0].setData(timeline, list(series), connect="finite")
        analysis_timeline = list(self._soc_t)
        self._gsoc.listDataItems()[0].setData(analysis_timeline, list(self._soc), connect="finite")
        self._gthroughput_ah.listDataItems()[0].setData(
            analysis_timeline, list(self._charged_ah), connect="finite")
        self._gthroughput_ah.listDataItems()[1].setData(
            analysis_timeline, list(self._discharged_ah), connect="finite")
        self._gthroughput_wh.listDataItems()[0].setData(
            analysis_timeline, list(self._charged_wh), connect="finite")
        self._gthroughput_wh.listDataItems()[1].setData(
            analysis_timeline, list(self._discharged_wh), connect="finite")
        self._grest.listDataItems()[0].setData(
            analysis_timeline, list(self._rest_v), connect="finite")

    def _plot_gap(self, timestamp: float):
        """Retain the trace while making an invalid interval non-connectable."""
        self._t.append(timestamp)
        for series in (self._v, self._i, self._pw, self._tp):
            series.append(float("nan"))
        self._soc_t.append(timestamp)
        for series in (
            self._soc, self._charged_ah, self._discharged_ah,
            self._charged_wh, self._discharged_wh, self._rest_v,
        ):
            series.append(float("nan"))
        self._refresh_plot_widgets()

    def _clear_plots(self):
        self._t.clear()
        self._soc_t.clear()
        self._soc.clear()
        self._charged_ah.clear()
        self._discharged_ah.clear()
        self._charged_wh.clear()
        self._discharged_wh.clear()
        self._rest_v.clear()
        for plot, series in self._plot_series():
            series.clear()
            plot.listDataItems()[0].setData([], [])
        for plot in (self._gsoc, self._gthroughput_ah, self._gthroughput_wh, self._grest):
            for item in plot.listDataItems():
                item.setData([], [])

    def _plot_telemetry(self, timestamp: float, snapshot: FuelGaugeSnapshot):
        self._t.append(timestamp)
        values = (snapshot.voltage_v, snapshot.current_a, snapshot.power_w, snapshot.temperature_c)
        for (plot, series), value in zip(self._plot_series(), values):
            series.append(float("nan") if value is None else value)

        # Analysis series are driven by exactly the same valid snapshots as the
        # physical charts.  Invalid/stale envelopes never append a point, and
        # the caller clears the series at a continuity boundary, so plots do
        # not interpolate across an untrusted interval.
        self._soc_t.append(timestamp)
        self._soc.append(float("nan") if snapshot.soc_pct is None else snapshot.soc_pct)
        self._charged_ah.append(snapshot.charged_ah)
        self._discharged_ah.append(snapshot.discharged_ah)
        self._charged_wh.append(snapshot.charged_wh)
        self._discharged_wh.append(snapshot.discharged_wh)
        self._rest_v.append(
            snapshot.voltage_v if snapshot.mode is OperatingMode.REST and snapshot.voltage_v is not None
            else float("nan")
        )
        self._refresh_plot_widgets()

    def _record_run(self, envelope: TelemetryEnvelope, snapshot: FuelGaugeSnapshot):
        t_s = envelope.device_time_s
        v_mv = round(envelope.voltage_v * 1000)
        i_ma = round(envelope.current_a * 1000)
        p_mw = round(envelope.power_w * 1000)
        t_c10 = round(envelope.temperature_c * 10)
        self._samples.append((t_s, v_mv, i_ma, p_mw, t_c10))
        insert_reading(
            self._test_id, round(t_s * 1000), v_mv, i_ma, p_mw, t_c10,
            sequence=envelope.sequence, protocol_version=envelope.protocol_version,
            crc_valid=envelope.crc_valid, flags=envelope.flags,
            source_quality=MeasurementQuality.VERIFIED.value, source_valid=True, snapshot=snapshot,
        )
        from services.protocol import (FLAG_OVERTEMP, FLAG_OVERCURRENT,
                                       FLAG_REVERSE_CURR, FLAG_LOAD_FAULT)
        # Firmware UNDERVOLT is its own protective stop; the orchestrator owns
        # the profile cutoff, so UNDERVOLT is not treated as a sensor fault.
        critical = FLAG_OVERTEMP | FLAG_OVERCURRENT | FLAG_REVERSE_CURR | FLAG_LOAD_FAULT
        fault = bool(envelope.flags & critical)
        cal = getattr(self, "_cal", None)
        v, i = envelope.voltage_v, envelope.current_a
        if cal is not None:
            v, i = cal.apply_voltage(v), cal.apply_current(i)
        phase = self._orch.phase
        self._orch.on_sample(Sample(t_s, v, i, envelope.temperature_c, fault))
        if phase is Phase.OCV and self._orch.phase is Phase.READY:
            # Corroborate the pack's trusted full reference with this run's
            # calibrated, stable open-circuit measurement at the profile maximum.
            self._full_start = (
                snapshot.initialization_source in ("BMS", "KNOWN_ENDPOINT")
                and self._batt.get("soc_initial_pct") == 100 and snapshot.soc_pct == 100
                and abs(self._orch.ocv_v - self._profile.maximum_voltage_v) <= self._orch.cfg.ocv_stable_v
            )
        self._show_phase()
        self._schedule_stop_if_done()

    def _schedule_stop_if_done(self):
        if self._orch.done and not self._stop_pending:
            if "LOAD-OFF NOT CONFIRMED" in self._orch.stop_reason:
                # The producer stamps received_time_s with the host wall clock.
                self._off_timeout_host_time = time.time()
            self._stop_pending = True
            QTimer.singleShot(0, lambda: self._stop_test(force=True))

    def _export_csv(self):
        if not self._samples: return
        path, _ = QFileDialog.getSaveFileName(
            self, "Export CSV",
            f"Battery_{self._battery_id:03d}.csv", "CSV (*.csv)")
        if not path: return
        with open(path, "w", newline="") as f:
            w = csv.writer(f)
            w.writerow(["time_s","voltage_mv","current_ma","power_mw","temp_c10"])
            w.writerows(self._samples)
        QMessageBox.information(self, "Exported", f"Saved: {path}")
