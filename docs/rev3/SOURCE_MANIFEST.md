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
5a3c961399c394e3bdf0277efcea59f89767412e9cda2d425717fe03ad4cd689  desktop/services/battery_intelligence.py
ed9f78835a4f4a6d5d501de1d889612dc757e39136a19bc75906e05c3b3a7b63  desktop/gui/tabs/dashboard_tab.py
a0528fe980fbd3540934d945118a7ae84f4fc2ef76fd2c31ee810dc094aae785  desktop/db/database.py
58c82e663c458d312dcae85e37deb65d318cd4ce148e0923932107a0900e6303  desktop/db/migrations.py
981ba7956e6ab4040bf1a808af8b5f651002a179087a0d5d2bf29f457a18cc6a  tests/test_battery_intelligence.py
9172ac9d00d85480f1f0d13f5a2c1e17a2537e0ebc7e38c356593159f9382c6f  tests/test_rev2_orchestrator.py
f24cffee9f9f808b03b18afc1bf9065e98a2a3946e6c75372d6184b3fe98f6b1  tests/test_analysis_telemetry.py
6bc7de72d869ff429fc6bced8f8ad9913cf801c763c54f6f98a95482046a8fda  AGENTS.md
```

The manifest records the source actually available to this task. It does not
assert that the absent Rev.3 commits are equivalent to the current baseline.
