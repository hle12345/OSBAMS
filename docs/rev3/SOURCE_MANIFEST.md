# Authenticated source manifest

Generated for the local integration branch on 2026-11-30.

| Item | Value |
|---|---|
| Repository | `https://github.com/hle12345/OSBAMS` |
| Baseline branch | `main` |
| Baseline commit | `ad32a708d03b0f4f4768f638f0927112d7143d9a` |
| Working branch | `codex/rev3-parallel-integration` |
| Integration checkpoints | `a536cdb`, `374f3d9`, `bb44f30`, `8dac002`, `e35a547`, `87d6655` |
| Current integration head | `87d665526614272294f870fead558d82a96c242d` |
| Requested restart commit | NOT FOUND: `f0c2bbbd374e235a9e170ff5851bfe568c9c006a` |
| Requested dashboard commit | NOT FOUND: `00372a88c87246da5dc0159624266c171c25e455` |

## SHA-256 file records

```text
8efa15cf44ad4a7df1337b77a723625d25e07a4fc8cde94cad8b44eaf2ac0818  desktop/services/battery_intelligence.py
599ad2913ca7aa96c36d1376b4ddaa6fd86e586815d80d78fca5815dad818046  desktop/gui/tabs/dashboard_tab.py
99b694c1bcb9522d769a02b5c71cb08d1ce4863060bfc609ed6e4308919b396c  desktop/db/database.py
92cbcca486790aafe9dcbbd0f3a4067ccea5721773515e34bb060ffce6754785  desktop/services/capacity_validation.py
3f9b128173cb9a5d3c3bd7835196ab313d5c10278d6df7c0dbc012703b53832a  desktop/services/charge_integration.py
38e97332524e67de15bc069b5a4256f0222a0ec73114b9ededec7c3d5b38df77  desktop/services/telemetry_service.py
1598605a6b805c6f762b1cfc790118c97d3c1ac1b46ef905c92f1c77c7f13172  desktop/gui/main_window.py
8b80be5304c70d6c7f1abdd4f18ef1193ca75e2993cb74af10671b1f2d37299a  desktop/gui/pdf_report.py
58c82e663c458d312dcae85e37deb65d318cd4ce148e0923932107a0900e6303  desktop/db/migrations.py
ee60614a662312f5e34ffeebf085dac985edd922a4773d0b468dfc6d58573ae4  tests/test_battery_intelligence.py
9172ac9d00d85480f1f0d13f5a2c1e17a2537e0ebc7e38c356593159f9382c6f  tests/test_rev2_orchestrator.py
096398240d8fde66122478dab6ee4cf4b91423600d9a74238aa06d1056a54409  tests/test_analysis_telemetry.py
3630a77009d571dbd0c6f9d3cd8174ae8729b181ac237ab5b60f38079d218886  tests/test_protocol_v2_and_data.py
d6291cf77d9978202a5d5c1703d00c299a1a862bc7d40b6ec465a7b8d9b05ea8  tests/test_telemetry_service.py
037e9c25c70871f0c5d3ffccdd434c4119de85f8198ec78919b066935a7563ed  tests/test_integration_wiring.py
e591cfcb5733820ae14c800f72801683518c8153dfee03e7f98defdb47ae73cb  tests/test_settings_tab.py
35f75c10bcb3d365549a55a9b0dd01961a490e948cb142db075edf70d83f8e  tests/test_validation_layer.py
6bc7de72d869ff429fc6bced8f8ad9913cf801c763c54f6f98a95482046a8fda  AGENTS.md
```

The manifest records the source actually available to this task. It does not
assert that the absent Rev.3 commits are equivalent to the current baseline.
