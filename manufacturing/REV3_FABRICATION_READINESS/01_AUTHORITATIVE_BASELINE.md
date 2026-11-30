# Authoritative baseline and source lineage

## Controlled integration baseline

| Item | Value |
|---|---|
| Worktree | `/workspace/OSBAMS/.worktrees/fabrication-readiness` |
| Branch | `codex/rev3-fabrication-readiness` |
| Parent branch | `codex/rev3-parallel-integration` |
| Parent commit | `5c9a0a4df0c289e106895be563f6a6f6e2ed5e22` |
| Actuation | Disabled |
| Release state | FAIL / UNRELEASED |

The continuous live dashboard, telemetry validation, battery reset behavior,
SQLite persistence, firmware host tests, and existing regression suite remain
the software baseline.  This package does not rewrite or replace them.

## Accepted source categories

| Source | Custody | Use |
|---|---|---|
| `Hardware/Rev2_Controller/OSBAMS_Rev2_RELEASE_CANDIDATE_1/` | Present and hash-recorded by the machine audit | Reference architecture and reusable native KiCad source only |
| `legacy/reference/rev1_kicad/` | Present | Historical reference only |
| `docs/rev3/contracts/` | Present and hash-recorded | Coordination constraints; not hardware approval |
| `Hardware/Rev3*` | No complete project found | Gate A blocker |
| `/workspace/rev3-hardware-safety`, `e1d8a878...` | Not present / object unavailable | Cannot be adopted or reviewed |
| J13 fitv5f/fitv5g exact packages | Not present | Source blocker |
| E005 L021 owner commit | Not present in this Git object store | Source blocker; recovered files cannot establish ownership |

The machine-readable file records SHA-256 values for the source files inspected
by the audit.  Rev.2 is never treated as a Rev.3 implementation merely because
its project is editable or its historical reports show clean checks.
