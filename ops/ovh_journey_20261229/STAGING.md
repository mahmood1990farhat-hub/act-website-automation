# Isolated OVH staging evidence, 29–30 December 2026

Owner-supplied terminal summaries, with private paths and identifiers omitted. The helper commits are distinct from the pinned application commits in README.md.

| Run | Helper revision | Result |
| --- | --- | --- |
| V3 | d0acf6033bc995b371bd587af5f747c54ca0dbe2 | All 14 source checks passed. Website dependency copy and Node version passed. URL tests, simulated tracking effects and fresh Next build passed. Python runtime unavailable. |
| V4 and V5 | 3c5b260 and 9755082 | Diagnosed missing numerical library links and PostGIS control link inside the staging root. |
| V6 | 2583bb866fd16e550d2979adc883d4154b0874e8 | All 12 backend files verified. Private loopback, GIS, Python, temporary PostgreSQL, PostGIS probe, Django checks, trips model check, baseline through 0009, migration plan and 0010 passed. 44 focused tests passed, temporary server stopped and staging completed. |

A duplicate pasted delimiter produced a shell warning after completion. Only one run appears in the supplied output. These results do not establish browser acceptance, real notifications, APK compatibility or production deployment.

## 30 December 2026 — compatibility rehearsal passed

The operator reported COMPATIBILITY_REHEARSAL_PASSED and STAGING_ONLY_COMPLETE from helper 5db3b1d970a4a1d37054c0a3fd925f19129997a7. The 12 backend files were verified and the isolated cluster stopped successfully.

- The previous schema was populated with a synthetic completed trip and ledger before trips.0010. The upgrade preserved the checked times, fare, assignment and net amount.
- The candidate driver list and detail returned net earnings only for the fixture. The passenger and admin serializer contexts kept the fare. These contexts do not test authenticated passenger or admin pages. Staff refresh rotation and reuse rejection passed.
- The previous ORM read the upgraded schema and performed an update inside a rolled-back transaction. The candidate then read the original values and the held approach record. No live service switch, database restore, down migration or production traffic was exercised.

## Release checks still open

- Compare the installed driver build with act-driver-app #24. The base 6b75817 reads cost on lists and offers. The candidate 7d6cac5 reads driver_earnings. Pair deployment and client testing to avoid a missing amount. Do not restore the passenger fare to driver responses for compatibility.
- Validate authenticated website and mobile-browser behaviour, service routing, effective overrides, recovery and the release switch before live approval. Keep verified proximity off and external sends held. Leave the independent booking map branch out.
- A service rollback must protect driver privacy. Keep driver traffic isolated if the prior version can expose fares. Do not automatically reverse 0010 or restore an older database.
