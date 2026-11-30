"""
main_window.py — OSBAMS v8  (Lifecycle Platform)

Tabs:
  1. 🔋 Battery Registration
  2. ⚡ Dashboard
  3. 📊 Health Estimation
  4. 📋 Registry
  5. 🏭 Fleet Overview      ← NEW

Window title and status bar now reflect the lifecycle platform framing.
"""

import os

if __package__ == "desktop.gui":
    import importlib
    import sys

    # Only package-qualified MainWindow imports need the historical aliases.
    # Keep this boundary local to that import so normal test/application
    # imports of desktop.services and desktop.db are never globally replaced.
    sys.modules["gui"] = sys.modules[__package__]
    for _name in ("config", "equipment", "services", "db"):
        sys.modules[_name] = importlib.import_module(f"desktop.{_name}")

from PySide6.QtWidgets import QMainWindow, QTabWidget, QStatusBar, QLabel
from PySide6.QtCore import Slot

if __package__ == "desktop.gui":
    from .tabs.intake_tab    import IntakeTab
    from .tabs.dashboard_tab import DashboardTab
    from .tabs.ai_tab        import AITab
    from .tabs.registry_tab  import RegistryTab
    from .tabs.analytics_tab import AnalyticsTab
    from .tabs.settings_tab  import SettingsTab
else:
    from gui.tabs.intake_tab    import IntakeTab
    from gui.tabs.dashboard_tab import DashboardTab
    from gui.tabs.ai_tab        import AITab
    from gui.tabs.registry_tab  import RegistryTab
    from gui.tabs.analytics_tab import AnalyticsTab
    from gui.tabs.settings_tab  import SettingsTab
if __package__ == "desktop.gui":
    from ..db.database import init_db, reconcile_open_tests
    from ..db.migrations import migrate
    from ..config import APP_NAME, APP_FULL, VISION, APP_VERSION
else:
    from db.database import init_db, reconcile_open_tests
    from db.migrations import migrate
    from config import APP_NAME, APP_FULL, VISION, APP_VERSION
if __package__ == "desktop.gui":
    from .serial_reader import SerialReader
    from ..services.telemetry_schema import TelemetryProvenance
else:
    from gui.serial_reader import SerialReader
    from services.telemetry_schema import TelemetryProvenance


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        init_db()
        migrate()
        self.interrupted_test_ids = reconcile_open_tests()

        self.setWindowTitle(
            f"OSBAMS v{APP_VERSION}  —  Open Battery Engineering Platform")
        self.resize(1340, 880)

        self.tabs = QTabWidget()
        self.tabs.setTabPosition(QTabWidget.North)
        self.tabs.setStyleSheet(
            "QTabBar::tab { padding: 8px 18px; font-size:13px; }")
        self.setCentralWidget(self.tabs)

        self.intake_tab  = IntakeTab()
        self.telemetry_reader = None
        self.dash_tab    = DashboardTab()
        self.ai_tab      = AITab()
        self.registry_tab= RegistryTab()
        self.analytics_tab = AnalyticsTab()
        self.settings_tab = SettingsTab()

        self.tabs.addTab(self.intake_tab,   "🔋  Battery Registration")
        self.tabs.addTab(self.dash_tab,     "⚡  Dashboard")
        self.tabs.addTab(self.ai_tab,       "📊  Health Estimation")
        self.tabs.addTab(self.registry_tab, "📋  Registry")
        self.tabs.addTab(self.analytics_tab, "📊  Analytics")
        self.tabs.addTab(self.settings_tab, "⚙  Settings")

        self.intake_tab.battery_saved.connect(self._on_battery_saved)
        self.registry_tab.battery_selected.connect(self._on_battery_selected)

        self.status = QStatusBar()
        self.setStatusBar(self.status)
        self.status.showMessage(
            "OSBAMS — Register a battery asset to begin, or open Analytics to view fleet status.")
        self._start_telemetry_reader()
        if self.interrupted_test_ids:
            self.status.showMessage(
                f"Recovered {len(self.interrupted_test_ids)} incomplete test session(s); "
                "results remain unavailable until a fresh qualified run.")

    def _start_telemetry_reader(self) -> None:
        """Start the sole real STM32 reader when an explicit port is configured."""
        port = os.environ.get("OSBAMS_SERIAL_PORT", "").strip()
        if not port:
            self.status.showMessage(
                "Telemetry unavailable — set OSBAMS_SERIAL_PORT for real STM32 telemetry.")
            return
        self.telemetry_reader = SerialReader(
            port,
            provenance=TelemetryProvenance.REAL,
            battery_id=self.dash_tab.telemetry_battery_id,
        )
        self.telemetry_reader.record_received.connect(self.dash_tab.consume_record)
        self.telemetry_reader.envelope_received.connect(self.dash_tab.consume_telemetry)
        self.telemetry_reader.connection_lost.connect(self._on_telemetry_status)
        self.telemetry_reader.start()
        self.status.showMessage(f"Real STM32 telemetry connecting on {port} …")

    @Slot(str)
    def _on_telemetry_status(self, message: str) -> None:
        self.status.showMessage(f"Telemetry: {message}")

    def closeEvent(self, event):
        if self.telemetry_reader is not None:
            self.telemetry_reader.stop()
            self.telemetry_reader = None
        super().closeEvent(event)

    @Slot(int, str)
    def _on_battery_saved(self, battery_id: int, label: str):
        self.dash_tab.set_battery(battery_id, label)
        self.ai_tab.set_battery(battery_id)
        self.registry_tab.load()
        self.analytics_tab.refresh()
        self.tabs.setCurrentIndex(1)
        self.status.showMessage(
            f"{label} registered ✓  —  verified real telemetry is required before Start Test.")

    @Slot(int, str)
    def _on_battery_selected(self, battery_id: int, label: str):
        self.dash_tab.set_battery(battery_id, label)
        self.ai_tab.set_battery(battery_id)
        self.tabs.setCurrentIndex(1)
        self.status.showMessage(
            f"Loaded {label}  —  verified real telemetry is required before Start Test.")
