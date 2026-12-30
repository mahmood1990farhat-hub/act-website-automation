# OVHcloud journey release review, 29 December 2026

Draft only. No deployment, migration, service change or workflow activation is authorised by this document. Recheck PR heads and approvals before use. The archive contains only 12 backend and 2 website files. Keep it private.

## Reproduce offline

Use trusted, stationary copies of these directories from act-website-automation, in argument order.

1. act_backend-main at c1638d38898eff1363c8bdf07783dbbe9264a220
2. act_website-main at 4c69a03b2e38636ed3ea54f6d3f1a8bf0ab1e0e7
3. act_backend-main at b08ad81745ab4646210c906341e0727dadb830cd (#125)
4. act_website-main at 4d0c0b7b50cfcda9dc345ce46244df263484497e (#126)

From this directory with the variables pointing to these copies, use an unprivileged account and a private scratch output directory outside all inputs.

```bash
umask 077
python3 -B test_prepare.py "$B0" "$W0" "$B1" "$W1"
python3 -B prepare.py "$B0" "$W0" "$B1" "$W1" "$SCRATCH/journey.tar"
```

files.json pairs the baseline and proposed SHA-256 for each path. Null requires absence. Use a reviewed copy of this entire tool. It trusts its own manifest. Reference tar SHA-256 from Python 3.12.16 is 174b8eed31b1fc72a31ea7d3fce90f25a5c97c820b3e91ffcc75ff7898f914e4. Stop on any discrepancy. The tests exercise packaging only. The OVH inspection supplied abbreviated Git IDs. Full baseline checks against OVH copies are still required.

## After separate staging approval

- Use isolated copies of the actual OVH backend release and running website build as B0 and W0 for prepare.py. Verify no other trips migration after 0009. Preserve overrides, ownership and dependency versions. Exclude production secrets, sockets, writable links to shared storage, hard links to original files and live environment files. Block outbound delivery and production database, Redis and payment access. Use disposable local fixtures and stub integrations.
- Apply only the verified archive to separate fresh copies under backend and web in a private staging directory. Never extract over an active tree. Verify every resulting file against the second hash and compare the rest against the original copies. Keep booking map changes out. Preserve OVH package.json and lockfile, Next 16.5.2, React and React DOM 19.3.1, TypeScript 5.8.3. Check build-time public variables for isolated endpoints.
- Use the matching Python 3.11 runtime and isolated settings. Run Django checks, makemigrations --check --dry-run and migrate --plan. Expect only trips.0010_pickup_approach creating PickupApproach. Apply to a disposable database only. Test both old and new code against this schema. Leave ACT_VERIFIED_PROXIMITY unset. Verify that external messages stay held.
- In the staged web copy omit the old .next directory. As the website account run the OVH Node executable directly with node_modules/next/dist/bin/next build using the preserved dependency tree. No npm install. Check the fresh build ID, static assets and isolated startup. Test booking through completion, passenger tracking, stale location handling, admin and passenger totals and cancellation regressions.
- After website acceptance test act-driver-app #24 at 7d6cac55473e2df71e32c45b0c7bfd32624317ce. Use synthetic journeys. Check net earnings only on all driver surfaces including API responses, notifications and reports. Check legacy clients expecting cost for blank or misleading amounts. Block rollout on privacy leaks or incompatible clients. Verify timestamps and duration, missing legacy times, one ledger entry per side, notification tap after access expiry, refresh rotation, logout and revocation. Review device token storage. Test acceptance at pickup and arrival from outside, poor GPS and drop-off. Require explicit driver confirmation. Test proximity enforcement separately in isolation.

## Live gate and rollback

Obtain explicit live approval after acceptance. Record a verified current backup, recovery access, active release paths, private copies of effective units and drop-ins, service accounts, runtime paths, build IDs and a tested rollback. Preserve Firebase and IONOS overrides and Stripe TEST. Trace actual proxy routing. Account for full, development and private APIs, confirmation worker, scheduler and both website services. Avoid duplicate workers. Keep unrelated services and timers unchanged. No legacy deployment workflow or historical queue import.

Use fresh versioned directories and a reviewed switch plan for all direct path references. Drain affected work before switching. Check migration plan again, apply the additive migration once if approved, then verify service health, routes, asset delivery, role isolation, ledger counts and worker behaviour before resuming traffic. Keep proximity enforcement off pending separate approval.

On failure stop rollout, isolate affected traffic and pause affected senders. Restore recorded unit paths and overrides, reload systemd if changed and restart only affected units on their previous releases. Keep the additive table if backwards compatibility passed. If rollback would expose fares, keep driver access isolated until fixed. Verify previous build IDs, health and queue state before resuming once. Preserve new bookings and evidence. Never reverse migrations, restore a database or replay notifications automatically.
