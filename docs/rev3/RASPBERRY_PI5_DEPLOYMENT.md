# Raspberry Pi 5 deployment and operations evidence

Source baseline is `codex/rev3-parallel-integration` at
`bb44f303c14c9a008a40fd44468ecbd43564b3bd`. Keep the battery power path
isolated and charger/load outputs disabled for software and display checks.

## Evidence and outstanding checks

| Area | Evidence at this baseline |
| --- | --- |
| x86_64 software | Python 3.12.14 and PySide6 6.12.0. The offscreen Python suite passed 404 tests with one third-party deprecation warning. Serial lifecycle tests use fake transports and clocks. The no-port launcher reached the Qt event loop on a disposable copy. |
| Raspberry Pi 5 / ARM64 | Unverified. Record the Pi OS image, architecture, Python and package versions, Qt platform, launch result, and writable-path checks on the target. |
| Touchscreen | Unverified. On the installed display, check resolution, scaling, rotation, touch alignment, and access to every needed control, prompt, and file dialog. |
| Physical STM32 link | Unverified. With the power path isolated, record controller/firmware identity, USB adapter identity, frame versions, CRC and sequence evidence, and observed no-port, stale, unplug, and reconnect behavior. |
| Calibration | Unverified. Record the installed sensor/shunt, reference instrument identity and calibration status, measurement points, tolerances, and signed voltage/current and temperature comparisons. The software label `VERIFIED_MEASURED` reflects telemetry qualification in the app. Physical accuracy requires independent measurements. |
| Electrical safety | Unverified. Independent contact separation, interlock, E-stop, safe-state, protection, and brownout/restart evidence is outstanding. See [Safety blockers](SAFETY_BLOCKERS.md). |

## Launcher and ARM64 dependencies

Run from the checkout root under the desktop operator account. For the first
display check, leave the serial port unset and launch from the Pi’s graphical
session with its normal Qt platform.

```sh
env -u OSBAMS_SERIAL_PORT -u QT_QPA_PLATFORM python3 desktop/main.py
```

Tested on x86_64 with the following command. Exit 124 was the deliberate
12-second timeout after the startup banner. Offscreen mode exercises Qt startup
without a physical display.

```sh
env -u OSBAMS_SERIAL_PORT QT_QPA_PLATFORM=offscreen PYTHONDONTWRITEBYTECODE=1 \
  PYTHONUNBUFFERED=1 timeout 12s python3 desktop/main.py
QT_QPA_PLATFORM=offscreen PYTHONDONTWRITEBYTECODE=1 \
  python3 -m pytest -q -p no:cacheprovider tests
```

- [ ] Use a 64-bit Pi OS and ARM64 interpreter. Check `uname -m` for
  `aarch64`, `getconf LONG_BIT` for `64`, and `python3 --version`.
  Python 3.12 is the x86 evidence version. Verify package compatibility and
  imports with the actual Pi interpreter.
- [ ] Use a virtual environment or a consistent distribution package set. The
  launcher requires PySide6, pyserial, pyqtgraph, NumPy, scikit-learn, and
  ReportLab. It also uses Python’s `sqlite3`. Install pytest for the software
  suite and OpenCV only if using the optional intake camera.
- [ ] Check ARM64 package availability for the selected Python version and
  the Pi OS’s glibc. For a pip environment, start with the commands below.
  Verify the Qt Wayland or X11 platform plugin and its native libraries in
  the target graphical session. An import check alone exercises neither
  the platform plugin nor touch input.

```sh
python3 -m venv .venv
. .venv/bin/activate
python3 -m pip install PySide6 pyserial pyqtgraph numpy scikit-learn reportlab
python3 -m pip check
python3 -c 'import PySide6.QtWidgets, serial, pyqtgraph, numpy, sklearn, reportlab, sqlite3'
```

## Serial port and telemetry lifecycle

Use the stable Linux USB serial symlink for the identified controller or
adapter, typically `/dev/serial/by-id/…`. Resolve it with `readlink -f` and
check the target’s ownership and mode with `ls -lL`. If there is no unique
by-ID entry, use a persistent udev alias tied to a unique hardware identity,
or a verified `/dev/serial/by-path/…` entry with the cable kept in the
same physical USB port. Check that unplug/replug resolves the chosen name to
the intended device. Kernel names such as `/dev/ttyUSB0` can change.

The operator needs read and write permission on the target device node so
pyserial can open it. Use the device’s assigned group (often `dialout` on
Raspberry Pi OS) or a narrowly scoped udev rule. After a group change, log out
and back in, then check `id` and run `test -r "$port" && test -w "$port"` as
the operator. Keep other applications off the port and run one OSBAMS instance.
Launch with the actual symlink substituted below.

```sh
port='/dev/serial/by-id/REPLACE_WITH_VERIFIED_DEVICE'
OSBAMS_SERIAL_PORT="$port" python3 desktop/main.py
```

| Condition | Current software behavior |
| --- | --- |
| Port unset, empty, or whitespace | No serial reader starts. The dashboard shows telemetry unavailable, with live fields unavailable and Start Test disabled. No automatic port selection or simulation fallback. |
| Port missing or denied | An open failure publishes an unavailable marker and a diagnostic. The single reader retries the same configured path with interruptible exponential backoff from 0.25 s to a maximum of 5 s. Launch a new app process to change the configured path. |
| Port open with no qualifying data | The service emits one `STALE` marker per stale interval, checked against a 3 s monotonic deadline with a 1 s serial read timeout. Invalid or repeated frames do not refresh the deadline. Stale data breaks integration continuity and clears live readings. A silent open port remains open until a transport error or shutdown. |
| Unplug or read failure | When the read raises an I/O error, the service closes the handle, reports `disconnected` and unavailable telemetry, and retries the configured path. Read silence without an I/O error follows the stale path. Both paths interrupt qualified run telemetry. |
| Reconnect or recovery | A successful reopen resets sequence and device-time tracking. The first otherwise eligible frame across a reconnect or stale recovery is an invalid continuity boundary. Later qualifying frames can repopulate live readings. No integration crosses the gap and an interrupted test does not resume. |

The host opens the port at 115200 baud and requires supported protocol frames
with valid CRC. Discharge current is positive and charge current is negative.
Replay and simulation must retain their own provenance. A valid frame or a
negative current reading supplies telemetry evidence only.

## Writable paths

Paths are relative to the checkout, regardless of the launch directory.
Keep the runtime files on a local writable filesystem. Give the operator
write access to `desktop/db/` and any existing `osbams.db`, `osbams.db-wal`,
and `osbams.db-shm` files. SQLite needs directory access to create and remove
its sidecars, and startup initializes and migrates the database.

Startup creates `desktop/db/photos/`, `desktop/db/backups/`, and
`desktop/exports/{reports,csv,models}/`. The default PDF writer uses
`desktop/db/reports/`, and the model cache uses
`desktop/db/osbams_model.pkl`. Dashboard and Analytics CSV exports use the
path chosen in their save dialogs. Check that the operator can create files
at the selected destinations. Back up photos and needed exports separately
from the database.

## WAL-safe backup and restore

Use SQLite’s backup API to capture a consistent database snapshot, including
committed transactions still in the WAL. Prefer running after stopping any
test and closing OSBAMS. The API also supports a live snapshot. The existing
`backup_db()` helper copies only the main database file, so use the procedure
below for a WAL-safe backup.

From the checkout root, choose a new snapshot filename. Keep a verified copy
on separate storage.

```sh
python3 - desktop/db/osbams.db "desktop/db/backups/osbams-$(date -u +%Y%m%dT%H%M%SZ).db" <<'PY'
import sqlite3
import sys
from contextlib import closing
from pathlib import Path

source, snapshot = (Path(arg).resolve() for arg in sys.argv[1:])
with closing(sqlite3.connect(source.as_uri() + "?mode=ro", uri=True)) as src:
    snapshot.touch(exist_ok=False)
    with closing(sqlite3.connect(snapshot)) as dst:
        src.backup(dst)
        if dst.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
            raise SystemExit("Snapshot integrity check failed")
print(snapshot)
PY
```

1. For restore, close OSBAMS and all other database users, including any
   service that could relaunch it. Verify the selected snapshot on its own
   with `PRAGMA integrity_check` (expect `ok`). Check expected battery and
   test records before replacing the working database.
2. With all clients stopped, stage a copy of the verified snapshot in
   `desktop/db/`. Move the old `osbams.db` and any matching `-wal` and
   `-shm` sidecars into one dated rollback directory. Keep that set together.
   Rename the staged copy to `osbams.db` on the same filesystem. Check
   ownership and directory permissions as the operator. Keep the old
   sidecars away from the restored database.
3. Launch with no serial port while the power path is isolated. Let startup
   initialize/migrate the restored copy and verify expected records and
   writable export paths. If rollback is needed, stop all clients, move the
   restored database and its own sidecars out of the way, and return the
   preserved original set together.

## Interrupted tests and app restart

- During a running Capacity or DCIR test, Stop or loss of qualified telemetry
  requests abort and enters measured load-off handling. The manual 6060B
  workflow prompts the operator. Verify the physical safe state independently.
  After a load-off timeout the dashboard records `LOAD-OFF NOT CONFIRMED`
  and holds Start Test disabled until it sees three consecutive fresh,
  qualifying samples for the same battery and stream at
  `abs(current) <= 0.10 A`. This latch lives only in the running process.
- Closing the window stops the serial reader. Startup initializes and
  migrates the DB and starts a fresh dashboard. It does not resume, close,
  or mark old tests aborted. A test interrupted before finalization can
  leave a row with `tests.ended_at IS NULL`. Restart also loses the
  in-memory run state and load-off latch.
- After a crash, power loss, or window close during a test, establish and
  independently verify load-off and power-path isolation before relying on
  the app. Preserve the database and review open rows on a read-only copy
  with `SELECT test_id, battery_id, started_at, test_type FROM tests WHERE ended_at IS NULL;`.
  Record the interruption with the test ID, retain the row as incomplete,
  and exclude it from completed-run qualification. Once authorized to
  proceed, select the verified battery and acquire fresh qualified real
  telemetry before beginning a new test.

## Pre-energization safety checklist

Keep the battery disconnected, ARM disabled, and charger and load outputs
off until the applicable gates are recorded and independently reviewed.
This deployment procedure covers software and read-only telemetry checks.

- [ ] Record installed relay/contactor, shunt, fuse and holder, wiring,
  connector, and supplies. Verify polarity, continuity, isolation, and
  ratings with the power path de-energized.
- [ ] Obtain independent electrical sign-off on default-off behavior,
  contact separation and feedback, overcurrent protection, and the
  hardwired ARM and E-stop chain. Require recorded safe-state evidence for
  sensor loss, host loss, and brownout/restart. Zero indicated current
  alone leaves contact separation unverified.
- [ ] Record the STM32 build and retain the default-off
  `OSBAMS_ACTUATION_AUTHORIZED=0` setting. Keep UI and simulator actuation
  disabled. Require independent load/charger shutdown and readback
  evidence. The 6060B remote interface remains unqualified.
- [ ] Complete the applicable calibration and thermal checks with
  independent references and signed measurements. Verify pack identity,
  condition, chemistry, limits, and protection before any authorized
  connection. Unknown, damaged, stale, or unqualified packs remain
  ineligible for charging. Keep balance taps off STM32 inputs.
- [ ] Record acceptance evidence and reviewer approval against the
  [Rev.2 bench checklist](../rev2/BENCH_CHECKLIST.md),
  [hardware acceptance record](../rev2/HARDWARE_ACCEPTANCE_RECORD.md),
  and [calibration plan](../rev2/VALIDATION_AND_CALIBRATION_PLAN.md).
  An open gate keeps the battery power path isolated.
