# Authenticated source manifest

Generated for the local integration branch on 2026-11-30.

| Item | Value |
|---|---|
| Repository | `https://github.com/hle12345/OSBAMS` |
| Baseline branch | `main` |
| Baseline commit | `ad32a708d03b0f4f4768f638f0927112d7143d9a` |
| Working branch | `codex/live-battery-intelligence` |
| Requested restart commit | NOT FOUND: `f0c2bbbd374e235a9e170ff5851bfe568c9c006a` |
| Requested dashboard commit | NOT FOUND: `00372a88c87246da5dc0159624266c171c25e455` |

## SHA-256 file records

```text
623c7ad266cc343d540ad239a1f9d058058748d5fabf6da8d0531e4104732f3e  desktop/services/battery_intelligence.py
aa04b212bd3e6328616437bd1d3208795751ea65f582934246f2fc347b5cc531  desktop/gui/tabs/dashboard_tab.py
268d754246425c261169c03fe70a7a3a976d589de70e2c6cb0e6b21c45ed4a85  desktop/db/database.py
0f99793eae31a04772f56c74b032ec4eaa8e1248e18e810f9bc62be02f154487  desktop/db/migrations.py
d2d5331760a2a732ef183c0774ee768d9ca19fe5eafc3a31e0681c8f68d3e823  tests/test_battery_intelligence.py
6bc7de72d869ff429fc6bced8f8ad9913cf801c763c54f6f98a95482046a8fda  AGENTS.md
```

The manifest records the source actually available to this task. It does not
assert that the absent Rev.3 commits are equivalent to the current baseline.
