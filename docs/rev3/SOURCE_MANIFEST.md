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
317950c076ce0cbebcefb5a58ef391df22d075f33eda187d87f38f09d3a54360  desktop/services/battery_intelligence.py
bd56793146ddf55ad1244bad13c6000785bde467404480fdc54d659bb15a84cd  desktop/gui/tabs/dashboard_tab.py
a0528fe980fbd3540934d945118a7ae84f4fc2ef76fd2c31ee810dc094aae785  desktop/db/database.py
58c82e663c458d312dcae85e37deb65d318cd4ce148e0923932107a0900e6303  desktop/db/migrations.py
49a94adaa00f24d3088e25e67de951415ae5392f22d5e80d8c9e912127379811  tests/test_battery_intelligence.py
6bc7de72d869ff429fc6bced8f8ad9913cf801c763c54f6f98a95482046a8fda  AGENTS.md
```

The manifest records the source actually available to this task. It does not
assert that the absent Rev.3 commits are equivalent to the current baseline.
