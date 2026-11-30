"""Fail-closed audit for the OSBAMS Rev.3 fabrication-readiness gates.

This module deliberately does not manufacture a Rev.3 design from the Rev.2
reference.  It records source lineage and refuses Gate A until a native Rev.3
schematic/PCB and compatible validation evidence are present.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import subprocess
from pathlib import Path
from typing import Any, Iterable


REV2_FILES = (
    "Hardware/Rev2_Controller/OSBAMS_Rev2_RELEASE_CANDIDATE_1/OSBAMS_Rev2_RC1.kicad_pro",
    "Hardware/Rev2_Controller/OSBAMS_Rev2_RELEASE_CANDIDATE_1/OSBAMS_Rev2_RC1.kicad_sch",
    "Hardware/Rev2_Controller/OSBAMS_Rev2_RELEASE_CANDIDATE_1/OSBAMS_Rev2_RC1.kicad_pcb",
    "Hardware/Rev2_Controller/OSBAMS_Rev2_RELEASE_CANDIDATE_1/ERC_REPORT.rpt",
    "Hardware/Rev2_Controller/OSBAMS_Rev2_RELEASE_CANDIDATE_1/DRC_REPORT.rpt",
    "Hardware/Rev2_Controller/OSBAMS_Rev2_RELEASE_CANDIDATE_1/NETLIST_CHECK.txt",
)

CONTRACT_FILES = (
    "docs/rev3/contracts/00_INDEX.md",
    "docs/rev3/contracts/01_SYSTEM_REQUIREMENTS.md",
    "docs/rev3/contracts/02_ELECTRICAL_SAFETY_INTERFACES.md",
    "docs/rev3/contracts/03_PCB_PIN_ASSIGNMENTS.md",
    "docs/rev3/contracts/04_STM32_SENSOR_MAPPING.md",
    "docs/rev3/contracts/05_TELEMETRY_SCHEMA.md",
    "docs/rev3/contracts/09_FAULT_COVERAGE_RELEASE_GATES.md",
    "docs/rev3/contracts/10_INTERFACE_HANDOFFS.md",
)


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _files(root: Path, relative_paths: Iterable[str]) -> list[dict[str, Any]]:
    records = []
    for relative in relative_paths:
        path = root / relative
        records.append(
            {
                "path": relative,
                "present": path.is_file(),
                "sha256": _sha256(path) if path.is_file() else None,
                "size_bytes": path.stat().st_size if path.is_file() else None,
            }
        )
    return records


def _native_rev3_projects(root: Path) -> list[dict[str, Any]]:
    """Find complete native projects only in explicitly Rev.3 hardware roots."""
    candidates = []
    for parent in (root / "Hardware" / "Rev3", root / "Hardware" / "Rev3_Controller"):
        if not parent.is_dir():
            continue
        for schematic in sorted(parent.rglob("*.kicad_sch")):
            pcb = schematic.with_suffix(".kicad_pcb")
            project = schematic.with_suffix(".kicad_pro")
            if pcb.is_file() and project.is_file():
                candidates.append(
                    {
                        "directory": str(schematic.parent.relative_to(root)),
                        "schematic": str(schematic.relative_to(root)),
                        "pcb": str(pcb.relative_to(root)),
                        "project": str(project.relative_to(root)),
                        "schematic_sha256": _sha256(schematic),
                        "pcb_sha256": _sha256(pcb),
                        "project_sha256": _sha256(project),
                    }
                )
    return candidates


def _kicad_version(cli: str = "kicad-cli") -> str | None:
    if not shutil.which(cli):
        return None
    try:
        result = subprocess.run(
            [cli, "version"], capture_output=True, text=True, check=False, timeout=10
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    text = (result.stdout + result.stderr).strip()
    for token in text.split():
        if token[:1].isdigit() and "." in token:
            return token.strip(",")
    return None


def _major(version: str | None) -> int | None:
    try:
        return int(version.split(".", 1)[0]) if version else None
    except (AttributeError, ValueError):
        return None


def _blocker(
    blocker_id: str,
    requirement: str,
    implementation: str,
    solution: str,
    validation: str,
    evidence: str,
    reviewer: str = "Main integration (unreviewed)",
) -> dict[str, str]:
    return {
        "id": blocker_id,
        "requirement": requirement,
        "current_implementation": implementation,
        "engineering_solution": solution,
        "source_files": evidence,
        "validation_method": validation,
        "evidence": evidence,
        "status": "BLOCKED",
        "reviewer": reviewer,
    }


def audit_repository(
    root: str | Path,
    *,
    kicad_version: str | None = None,
    ngspice_available: bool | None = None,
    kicad_cli: str = "kicad-cli",
) -> dict[str, Any]:
    """Return a JSON-serializable, fail-closed Gate A/B/C audit report."""
    root = Path(root).resolve()
    if kicad_version is None:
        kicad_version = _kicad_version(kicad_cli)
    if ngspice_available is None:
        ngspice_available = shutil.which("ngspice") is not None

    rev3_projects = _native_rev3_projects(root)
    rev2_records = _files(root, REV2_FILES)
    rev2_complete = all(record["present"] for record in rev2_records[:3])
    contracts = _files(root, CONTRACT_FILES)
    blockers: list[dict[str, str]] = []

    if not rev3_projects:
        blockers.append(
            _blocker(
                "REV3-NATIVE-MISSING",
                "A complete native Rev.3 schematic and PCB must be source-controlled.",
                "No complete project exists beneath Hardware/Rev3 or Hardware/Rev3_Controller.",
                "Recover the authenticated Rev.3 project or complete a reviewed redesign from the frozen requirements; do not copy Rev.2 and relabel it.",
                "Independent source review plus schematic/PCB parity check.",
                "Hardware/Rev3 and Hardware/Rev3_Controller (absent or incomplete)",
            )
        )

    if rev2_complete:
        # This is intentionally a lineage record, not a pass condition.
        rev2_status = "AVAILABLE_REFERENCE_ONLY"
    else:
        rev2_status = "INCOMPLETE"

    if _major(kicad_version) != 10:
        blockers.append(
            _blocker(
                "KICAD-TOOLCHAIN-INCOMPATIBLE",
                "ERC, DRC, export, and parity must run with the design's compatible KiCad 10 toolchain.",
                f"Detected KiCad CLI version {kicad_version or 'unavailable'}; the local CLI cannot validate the committed KiCad 10 source.",
                "Provide the pinned KiCad 10.x toolchain and rerun ERC, DRC, parity, and exports in a clean copy.",
                "Record kicad-cli version and successful command outputs.",
                "Hardware/Rev2_Controller/BUILD_ENVIRONMENT.md and local kicad-cli version",
            )
        )

    if not ngspice_available:
        blockers.append(
            _blocker(
                "NGSPICE-UNAVAILABLE",
                "Electrical safety cases require executable circuit models or an explicit bench-test disposition.",
                "ngspice is not available in the current environment; no fresh Rev.3 circuit simulation can be run.",
                "Install/provide a reviewed simulator and models, or document each unmodellable case with an approved bench-test method.",
                "Run the retained seven cases plus expanded fault cases and check numerical .meas assertions.",
                "Tool discovery and Hardware/Rev2_Controller calculation sources",
            )
        )

    blockers.extend(
        [
            _blocker(
                "SAFETY-HANDOFF-UNVERIFIED",
                "The supplied hardware/safety branch and commit must be available and reviewable before adopting its claims.",
                "The requested /workspace/rev3-hardware-safety and e1d8a878... object are absent in this clone; the local Session 2 checkout is a different branch.",
                "Obtain the exact handoff object/worktree and review it without substituting another branch.",
                "git cat-file, branch, worktree, and clean-status verification.",
                "Requested hardware/safety path and commit (not present)",
            ),
            _blocker(
                "SOURCE-GAPS-J13-E005",
                "Exact J13 fitv5f/fitv5g packages and E005 L021 owner lineage must be source-authenticated.",
                "Those exact packages/owner commit are not present; only earlier native references are available.",
                "Recover the exact packages or obtain an approved replacement design input with provenance.",
                "Independent source-map review and SHA-256 manifest.",
                "docs/rev3 contracts and native-source inventory",
            ),
            _blocker(
                "REV3-HARDWARE-QUALIFICATION",
                "Safety topology, sensors, ratings, calibration, and fault responses require independent electrical evidence.",
                "Two-shunt/HO 50-S/INA238/K1-K2 architecture remains a proposal; no physical qualification is recorded.",
                "Freeze operating requirements, complete the native design, verify ratings and protection, then run reviewed non-energized and physical tests at later gates.",
                "Requirements traceability, simulation, ERC/DRC, first-article tests, and independent safety review.",
                "docs/rev3/contracts/02_ELECTRICAL_SAFETY_INTERFACES.md",
            ),
        ]
    )

    gate_a_ids = [item["id"] for item in blockers]
    return {
        "schema": "osbams.rev3.fabrication-readiness.audit.v1",
        "repository_root": str(root),
        "decision": "NO-GO" if blockers else "GO-PENDING-REVIEW",
        "toolchain": {
            "kicad_cli_version": kicad_version,
            "kicad_major_compatible": _major(kicad_version) == 10,
            "ngspice_available": bool(ngspice_available),
        },
        "source_lineage": {
            "rev3_native": {
                "status": "AVAILABLE" if rev3_projects else "MISSING",
                "projects": rev3_projects,
            },
            "rev2_native": {
                "status": rev2_status,
                "files": rev2_records,
            },
            "rev3_contracts": {
                "status": "AVAILABLE" if all(r["present"] for r in contracts) else "INCOMPLETE",
                "files": contracts,
            },
        },
        "gates": {
            "A": {
                "status": "PASS" if not gate_a_ids else "BLOCKED",
                "blocker_ids": gate_a_ids,
                "scope": "controlled prototype PCB fabrication readiness only",
            },
            "B": {
                "status": "BLOCKED",
                "blocker_ids": ["GATE-A-REQUIRED", "FIRST-ARTICLE-REQUIRED"],
                "scope": "unpowered first-article commissioning",
            },
            "C": {
                "status": "BLOCKED",
                "blocker_ids": ["GATE-B-REQUIRED", "PHYSICAL-SAFETY-QUALIFICATION-REQUIRED"],
                "scope": "energization and final hardware release",
            },
        },
        "blockers": blockers,
        "actuation": "DISABLED",
        "release_state": "FAIL / UNRELEASED",
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path.cwd())
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    report = audit_repository(args.root)
    payload = json.dumps(report, indent=2, sort_keys=True) + "\n"
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(payload)
    else:
        print(payload, end="")
    return 0 if report["decision"] == "GO-PENDING-REVIEW" else 2


if __name__ == "__main__":
    raise SystemExit(main())
