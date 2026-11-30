# Authenticated source manifest

Generated for the local integration branch on 2026-11-29.

| Item | Value |
|---|---|
| Repository | `https://github.com/hle12345/OSBAMS` |
| Baseline branch | `main` |
| Baseline commit | `ad32a708d03b0f4f4768f638f0927112d7143d9a` |
| Working branch | `codex/rev3-parallel-integration` |
| Implementation commit (followed by manifest-only commit) | `61d2dca` |
| Requested restart commit | NOT FOUND: `f0c2bbbd374e235a9e170ff5851bfe568c9c006a` |
| Requested dashboard commit | NOT FOUND: `00372a88c87246da5dc0159624266c171c25e455` |

## SHA-256 file records

```text
4ee80c5220e5415764d2f6c4c5479129db013a70148aaa2638b4d469b72a2370  desktop/services/battery_intelligence.py
ed9f78835a4f4a6d5d501de1d889612dc757e39136a19bc75906e05c3b3a7b63  desktop/gui/tabs/dashboard_tab.py
ccf027925ab6a89e1d443cefdc4c447adc0d5996ef905a391ec7616e90a0a001  desktop/db/database.py
58c82e663c458d312dcae85e37deb65d318cd4ce148e0923932107a0900e6303  desktop/db/migrations.py
ee60614a662312f5e34ffeebf085dac985edd922a4773d0b468dfc6d58573ae4  tests/test_battery_intelligence.py
9172ac9d00d85480f1f0d13f5a2c1e17a2537e0ebc7e38c356593159f9382c6f  tests/test_rev2_orchestrator.py
de4591d4df474025779a79ff8311b944752838571207d34fc6eaa2c96028888d  tests/test_analysis_telemetry.py
6bc7de72d869ff429fc6bced8f8ad9913cf801c763c54f6f98a95482046a8fda  AGENTS.md
```

The manifest records the source actually available to this task. It does not
assert that the absent Rev.3 commits are equivalent to the current baseline.
