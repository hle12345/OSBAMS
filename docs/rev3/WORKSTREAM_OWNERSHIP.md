# Six-workstream ownership and conflict matrix

All six worktrees were created from common base `c169bc5` on 2026-11-30.
Canonical interface contracts are owned by Session 1; specialists propose
changes in their own proposal directories and never edit the canonical
contract in place.

| Session | Branch | Worktree | Owned production/source paths | Owned proposal/evidence paths |
|---|---|---|---|---|
| 1 Main integration | `codex/rev3-session-1-main-integration` | `/workspace/OSBAMS/.worktrees/rev3-session-1-main` | controlled integration only; no unreviewed specialist source edits | `docs/rev3/INTEGRATION_*`, canonical `docs/rev3/contracts/` |
| 2 Electrical/safety | `codex/rev3-session-2-electrical-safety` | `/workspace/OSBAMS/.worktrees/rev3-session-2-electrical-safety` | no shared production code | `docs/rev3/proposals/electrical/**`, `Hardware/Rev3_Electrical_Proposal/**` |
| 3 KiCad/PCB | `codex/rev3-session-3-kicad-pcb` | `/workspace/OSBAMS/.worktrees/rev3-session-3-kicad-pcb` | `Hardware/Rev3_Controller/**` (new unreleased design only) | `docs/rev3/proposals/kicad/**` |
| 4 STM32 firmware | `codex/rev3-session-4-stm32-firmware` | `/workspace/OSBAMS/.worktrees/rev3-session-4-stm32-firmware` | `Firmware/**` | `docs/rev3/proposals/firmware/**` |
| 5 Pi/analysis/UI | `codex/rev3-session-5-pi-battery-intelligence` | `/workspace/OSBAMS/.worktrees/rev3-session-5-pi-battery-intelligence` | `desktop/**` and existing project tests only for its behavior | `docs/rev3/proposals/pi/**` |
| 6 Independent verification | `codex/rev3-session-6-independent-verification` | `/workspace/OSBAMS/.worktrees/rev3-session-6-independent-verification` | no production source | `tests/independent_verification/**`, `docs/rev3/proposals/verification/**` |

## Conflicts and controls

- `docs/rev3/contracts/**` is shared interface state. Session 1 alone updates
  canonical text after affected-session review; specialists put alternatives
  in their proposal path.
- `Firmware/**` and `desktop/**` must not be edited by hardware/PCB sessions.
  Firmware protocol changes require Session 1/4/5/6 review before cherry-pick.
- `Hardware/Rev3_Controller/**` is distinct from the recovered Rev.2 native
  design. Do not overwrite or relabel Rev.2 files.
- Existing `tests/**` are baseline evidence. Session 5 may add behavior tests;
  Session 6 adds only `tests/independent_verification/**` to avoid concurrent
  edits. Session 1 integrates test changes after review.
- Generated build, database, export, cache, Gerber, and model files are not
  source ownership and must not be committed without explicit justification.
- The current integration worktree remains the controlled integrator until a
  later handoff explicitly names Session 1's worktree as authoritative.

