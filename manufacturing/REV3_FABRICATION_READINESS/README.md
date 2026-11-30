# OSBAMS Rev.3 fabrication-readiness package

Status: **NO-GO — FAIL / UNRELEASED**

This directory is the controlled readiness package for the isolated branch
`codex/rev3-fabrication-readiness` at the requested software baseline
`5c9a0a4df0c289e106895be563f6a6f6e2ed5e22`.

It is intentionally a gated engineering package, not a fabrication release.
The repository contains a native Rev.2 controller project, but no
authenticated native Rev.3 schematic/PCB.  Rev.2 files are recorded as
reference-only source lineage and are not copied, relabeled, or promoted into
Rev.3.  No Gerbers, drills, pick-and-place files, or purchase authorization are
generated here.

Run the reproducible audit from the repository root:

```sh
python -m tools.rev3.fabrication_readiness \
  --root . \
  --output manufacturing/REV3_FABRICATION_READINESS/REV3_FABRICATION_READINESS.json
```

The audit is fail-closed.  Gate A cannot pass without a complete native Rev.3
project, compatible KiCad validation, electrical evidence, source-authenticated
hardware inputs, and independent review.  Gates B and C remain blocked even if
Gate A later passes.

Contents:

- `00_EXECUTIVE_STATUS.md` — current decision and exact blockers.
- `01_AUTHORITATIVE_BASELINE.md` — source custody and lineage.
- `02_ELECTRICAL_ARCHITECTURE_STATUS.md` — required functions versus evidence.
- `03_VALIDATION_EVIDENCE_INDEX.md` — commands, versions, and results.
- `04_RELEASE_BLOCKER_MATRIX.md` — closure work for each blocker.
- `05_RELEASE_GATES.md` — separate fabrication, commissioning, and energization gates.
- `06_FIRST_ARTICLE_TEST_PLAN.md` — later unpowered/physical test requirements.
- `REV3_FABRICATION_READINESS.json` — machine-readable audit output.

Battery connection, charging, load switching, contactor energization,
procurement, and fabrication remain prohibited without their explicitly
authorized later gates.
