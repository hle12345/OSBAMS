# OSBAMS Rev.3 multi-session bootstrap verification

Verification date: 2026-11-30

## Recorded commits

- Common base: `c169bc5492922ae810159c41f595b1cc392af3fe`
- Integration checkpoint: `04e7203a173e99cae8d6d1bf575b97616788c096`
- Current controlled integration head: `04e7203a173e99cae8d6d1bf575b97616788c096`

## Six branch receipts

| Session | Branch | Worktree | Full HEAD | Clean | Common base ancestor | Integration checkpoint ancestor |
|---|---|---|---|---|---:|---:|
| 1 | `codex/rev3-session-1-main-integration` | `/workspace/OSBAMS/.worktrees/rev3-session-1-main` | `481eee2f6facd9810619b737bb86f06a06548f20` | yes | yes | no |
| 2 | `codex/rev3-session-2-electrical-safety` | `/workspace/OSBAMS/.worktrees/rev3-session-2-electrical-safety` | `481eee2f6facd9810619b737bb86f06a06548f20` | yes | yes | no |
| 3 | `codex/rev3-session-3-kicad-pcb` | `/workspace/OSBAMS/.worktrees/rev3-session-3-kicad-pcb` | `9627ce7cb7e740f631b0d38e7c71468578ee274c` | yes | yes | no |
| 4 | `codex/rev3-session-4-stm32-firmware` | `/workspace/OSBAMS/.worktrees/rev3-session-4-stm32-firmware` | `481eee2f6facd9810619b737bb86f06a06548f20` | yes | yes | no |
| 5 | `codex/rev3-session-5-pi-battery-intelligence` | `/workspace/OSBAMS/.worktrees/rev3-session-5-pi-battery-intelligence` | `481eee2f6facd9810619b737bb86f06a06548f20` | yes | yes | no |
| 6 | `codex/rev3-session-6-independent-verification` | `/workspace/OSBAMS/.worktrees/rev3-session-6-independent-verification` | `9627ce7cb7e740f631b0d38e7c71468578ee274c` | yes | yes | no |

The `no` checkpoint result is intentional. Each branch started from the
approved common base and received only the coordination-file synchronization
commit. No integration branch was blindly merged into a specialist branch.

## Contract visibility

The following files exist in all six worktrees with identical SHA-256 content:

- `docs/rev3/contracts/00_INDEX.md`
- `docs/rev3/WORKSTREAM_OWNERSHIP.md`
- `docs/rev3/SESSION_STARTUP_PROMPTS.md`

The contracts were synchronized by a documentation-only cherry-pick. No
production source, generated artifact, or specialist-owned hardware/firmware/UI
file was changed by that synchronization.

## Inherited software verification

Every specialist branch contains these accepted commits as ancestors:

- `a536cdb` — SOH requires qualified energy evidence.
- `374f3d9` — SOH qualification enforced at service boundaries.
- `e35a547` — live telemetry qualification, accumulator, wrap, replay, restart,
  and reporting hardening.
- `8dac002` — firmware recovery/E-stop and bounded command parsing hardening.

The inherited source includes the nullable SOH calculation and SQLite gate,
battery identity reset, one-owner STM32 telemetry adapter, production PySide6
application, protocol v1/v2 definitions, and the relevant Python/firmware
tests. Session 5 is not based on a pre-SOH-fix revision.

## Codex-session access

The current execution environment can access all six paths on the shared
filesystem. This verifies local worktree access, not that an arbitrary newly
created Codex chat will be attached to the same environment. A new chat must
run:

```sh
cd /workspace/OSBAMS/.worktrees/<assigned-worktree>
git rev-parse --show-toplevel
git branch --show-current
git rev-parse HEAD
git status --short
```

If a chat is isolated from this filesystem, do not push automatically. After
owner authorization, publish only the named branch to a private remote and
provide this checkout sequence:

```sh
git clone https://github.com/hle12345/Private.git OSBAMS
cd OSBAMS
git fetch origin <assigned-branch>
git worktree add ../<assigned-worktree> <assigned-branch>
git -C ../<assigned-worktree> rev-parse HEAD
```

The current branch publication has not been performed.

