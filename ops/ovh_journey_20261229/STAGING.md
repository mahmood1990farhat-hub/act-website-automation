# Isolated OVH staging evidence, 29 December 2026

Owner-supplied terminal summaries, with private paths and identifiers omitted. The helper commits are distinct from the pinned application commits in README.md.

| Run | Helper revision | Result |
| --- | --- | --- |
| V3 | d0acf6033bc995b371bd587af5f747c54ca0dbe2 | All 14 source checks passed. Website dependency copy and Node version passed. URL tests, simulated tracking effects and fresh Next build passed. Python runtime unavailable. |
| V4 and V5 | 3c5b260 and 9755082 | Diagnosed missing numerical library links and PostGIS control link inside the staging root. |
| V6 | 2583bb866fd16e550d2979adc883d4154b0874e8 | All 12 backend files verified. Private loopback, GIS, Python, temporary PostgreSQL, PostGIS probe, Django checks, trips model check, baseline through 0009, migration plan and 0010 passed. 44 focused tests passed, temporary server stopped and staging completed. |

A duplicate pasted delimiter produced a shell warning after completion. Only one run appears in the supplied output. These results do not establish browser acceptance, real notifications, APK compatibility or production deployment.

## Remaining rehearsal

Use the same staging arguments as backend-only mode with --compatibility instead. No previous review directory is required. The helper uses a fresh private cluster. It creates the schema with the previous code, seeds fictional data with a candidate test fixture before 0010, applies 0010 and checks driver list and detail views, passenger and admin serializer output and staff refresh rotation. It then runs the previous ORM against the upgraded schema, rolls back a test update and checks the candidate can still read the journey and held approach row. No down migration is used. This tests data compatibility only. Old driver responses must remain isolated during any actual rollback.

A separate browser acceptance pass, legacy client review, deployment switch plan and approval remain outstanding. The booking map branch is excluded. Preserve the runtime overrides and leave verified proximity off.
