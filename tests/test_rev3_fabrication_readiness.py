import json
from pathlib import Path

from tools.rev3.fabrication_readiness import audit_repository


ROOT = Path(__file__).resolve().parents[1]


def test_current_repository_fails_closed_when_rev3_native_design_is_absent():
    report = audit_repository(ROOT, kicad_version="9.0.2", ngspice_available=False)

    assert report["decision"] == "NO-GO"
    assert report["gates"]["A"]["status"] == "BLOCKED"
    blocker_ids = {item["id"] for item in report["blockers"]}
    assert "REV3-NATIVE-MISSING" in blocker_ids
    assert "KICAD-TOOLCHAIN-INCOMPATIBLE" in blocker_ids
    assert "NGSPICE-UNAVAILABLE" in blocker_ids
    assert report["source_lineage"]["rev2_native"]["status"] == "AVAILABLE_REFERENCE_ONLY"


def test_report_is_json_serializable_and_never_promotes_rev2_to_rev3(tmp_path):
    hardware = tmp_path / "Hardware" / "Rev2_Controller" / "OSBAMS_Rev2_RELEASE_CANDIDATE_1"
    hardware.mkdir(parents=True)
    (hardware / "OSBAMS_Rev2_RC1.kicad_pro").write_text("rev2 project")
    (hardware / "OSBAMS_Rev2_RC1.kicad_sch").write_text("rev2 schematic")
    (hardware / "OSBAMS_Rev2_RC1.kicad_pcb").write_text("rev2 pcb")

    report = audit_repository(tmp_path, kicad_version="10.0.6", ngspice_available=True)

    assert report["source_lineage"]["rev3_native"]["status"] == "MISSING"
    assert report["source_lineage"]["rev2_native"]["status"] == "AVAILABLE_REFERENCE_ONLY"
    assert report["gates"]["A"]["status"] == "BLOCKED"
    json.dumps(report)
