# Journey release switch and recovery plan

Draft for review, 30 December 2026. The only executable addition here is a read-only inspection. No deployment, activation or cleanup is authorised.

## Inventory and open questions

The owner reported five backend units with the same working directory and an environment reference to that release, plus two web units with a working directory reference only. None showed a direct ExecStart reference. The origin, edge and private proxy units contained no direct release references in their unit files. Their actual routing still needs verification. The vault job finished with exit 0 on both 29 and 30 December. This confirms recurring job execution only. Verify the encrypted archive, laptop copy and recovery separately. Seven staging directories are retained. Do not reuse their test builds or delete their evidence.

Run routes.py with the expected hostname as its only argument on the VPS. It reads effective systemd properties and matches local listener ports and Unix sockets to unit control groups. Static hints alone cannot resolve included configurations, variables, different listeners on the same port, all nested locations or running configuration drift. Inspect remaining ambiguity privately before selecting services. Never post raw environment, proxy or unit output.

## Before requesting a switch

1. Identify the public TLS, website, API and WebSocket paths. Match them to proxy and application units. Check for direct static aliases, wrappers, startup hooks, automated migrations, environment paths and bind mounts. Map all consumers of the shared schema, including private and development services. Keep unrelated routes isolated.
2. Use fresh versioned candidates from the current OVH trees with the reviewed overlay. Compare the 14 paths and preserve all unrelated changes. Rebuild using the approved public build-time settings and installed dependency versions. Never promote the disconnected staging build. Do not deploy the entire parent branches.
3. Record full file hashes and recovery copies privately. On each selected backend unit plan a dedicated reversible systemd drop-in for WorkingDirectory plus the precise environment key containing the old directory. Preserve all other path segments, quoting and override order. Never copy a complete Environment block or substitute system-wide. On selected web units switch WorkingDirectory only if startup paths and static routing allow. Keep existing IONOS and Firebase drop-ins, proxy configuration, service identities and private document locations unchanged. Review offline with systemd-analyze verify and compare effective values privately before starting.
4. Check the paired driver build for legacy cost-field usage. Keep driver endpoints isolated if the older app could show a blank or incorrect amount. Complete browser checks against a private candidate, including authenticated passenger and admin totals. Keep verified proximity disabled, Stripe in test mode and external alerts held.
5. Obtain separate owner approval for the precise service set, maintenance window, migration and recovery actions. Require a verified current backup and recovery access before applying changes.

## During an approved window

Drain traffic and in-flight tasks. Record timer and worker states. Pause affected scheduling and delivery without discarding queued work. Check the fresh database backup and migration plan, then run only the reviewed additive trips.0010 once. Switch the reviewed units with the reversible overrides, reload service definitions and verify effective paths. Check candidate health, build ID and static assets, API permissions, WebSockets and ledger consistency before reopening traffic. Restore previous worker counts and timer states once. Check for duplicate deliveries. Leave backup, database and cache services running.

## Recovery triggers and sequence

Stop on unexpected migrations, startup or asset failures, privacy leaks, lost authentication, wrong totals, routing drift or duplicate worker activity. Isolate affected traffic and senders. Remove only the newly introduced switch overrides, restore any specifically approved routing change, reload systemd and return affected services to recorded paths and states. Leave the additive table intact. Recheck the old release and protect driver traffic if it would expose fares. Never replay a queue or overwrite bookings with a backup during routine rollback. The staging rehearsal covered ORM compatibility only. Verify service recovery separately.

## Public origin review, 30 December

The operator reported that cf-origin listens on 443. Static hints route the root and two API locations to dev-web. A third API location, admin and WebSockets point to full-api. The migrated website source includes two Next handlers for places and place-details. Verify their location names before relying on this mapping. This does not establish Cloudflare routing or real authenticated requests. The public English homepage rendered, and empty quote submission displayed required-field errors. The independent branding fix in #128 is excluded from this release.

Plan only full-api, full-confirm, schedule and dev-web as the initial coordinated set. The confirmation worker and schedule job share the backend code. Each backend requires WorkingDirectory and a single exact PYTHONPATH segment replacement. Preserve other segments in order. The website requires WorkingDirectory only subject to startup and mount review. Leave cf-origin and the other units unchanged. The 8443 edge includes another file, and private upstreams remain unknown. Check whether either can serve users or write the same data before a live switch. Avoid any old driver-facing route exposing fares.

Run routes.py --plan with the expected hostname to validate the proposed overrides in memory. This is a preview with placeholder destinations. It never creates service files, changes traffic or reloads units. Review all startup helpers and verify the real candidate paths before deployment.

## Override preview and review bundle

The operator's 30 December preview matched both source and compiled places and place-details handlers. The public origin configuration directs both address endpoints and the website root to dev-web, with the API root, admin and WebSockets on full-api. A Python startup step is present on full-api. Inspect its effects privately before activation. The preview detected no environment files, named override conflict or direct launch command reference for the four proposed units.

Use bundle.py with routes.py from the same reviewed commit in a private temporary directory. Supply the expected host and the retained V3 review directory. It compares the pinned overlay against the current baseline, records existing configuration hashes and state, and renders proposed and previous path directives for the four selected services. Only the selected path settings are retained. All output stays under a new private review directory outside the active trees. SHA256SUMS covers the review files. Check the printed index digest before future use.

The syntax checks use synthetic services with /usr/bin/true. They do not test the actual startup script, environment precedence, routing reachability or service recovery. Neither the .before files nor the synthetic services are installable rollback procedures. Restore by withdrawing only the newly introduced matching drop-ins after reviewing state and hashes. Never install the drafts before the named candidates exist and have passed review. A verified backup, operator approval and a reviewed switch window are still required.

## Private package result and HTTP check

The operator reported successful baseline and overlay validation, four draft overrides, synthetic syntax verification and path round trips. No activation took place. The API has a Python startup action. Empty marker matches cannot establish its effects.

Run candidate_check.py with hostname, private bundle path, pinned bundle index digest and retained V3 review path. It verifies the indexed files and recorded service file hashes. The static startup classification records only broad categories, and never executes the startup hook. It mounts the V3 web directory read-only inside a temporary isolated service, checks local HTTP responses and stops the process. No Cloudflare, production domain, provider calls, credentials or live database are needed. A missing place identifier should return 400.

These checks cannot establish browser hydration, language accuracy, authenticated flow, deployed build variables, backup recovery, live service compatibility or device acceptance. Do not promote the V3 disconnected build. Keep the branding draft separate. No deployment permission is implied.

## Isolated HTTP result, 30 December 2026

The operator reported that the package index and the four sets of service files still matched. The retained V3 build ran read-only in a private network. Both locale paths returned 200 with matching language tags, one static asset passed and the missing identifier check returned the expected 400. The temporary website stopped without activation. This covers HTTP responses only. It does not cover browser interaction or an authenticated journey.

The first static scan of the API pre-start script reported a database category and a write category. Those names cover ambiguous calls. Use startup_review.py to distinguish literal SQL, management commands, file modes, console writes and unresolved expressions. This helper only parses the Python source. No raw code, environment values, command arguments or SQL are emitted. Review dynamic behaviour, imports and indirect side effects privately before authorising service changes. Matching call names alone cannot establish safety or prove a mutation.

## Startup review follow-up

The operator's first scan found a separate, absolute pre-start Python script, no literal reference to the current release and no migration keyword. It detected one ambiguous SQL operation, a read from a dynamic location and a possible write under /run. These findings do not establish a database change or safe restart. Keep the current hook unchanged.

Use startup_review.py with hostname and the observed hook digest to distinguish quoted words, statement boundaries, recognised functions and local helper calls. This is a conservative lexical summary. It suppresses identifiers and argument values outside its fixed vocabulary. Unsupported syntax, side effects of functions, imports and dynamically composed queries may require private inspection. Do not treat a SELECT prefix or an empty list of detected keywords as proof of read-only behaviour. Do not run the hook to diagnose it.

## Evidence update, 30 December 2026

The operator's redacted static review showed one SELECT with a table privilege check. INSERT appeared only as a quoted value. The open call is on a get_connection result, consistent with a mail connection. A literal-derived status value goes to a runtime path. The target was absent at inspection. Preserve the original hook. Static analysis did not run the hook or verify indirect effects or runtime permissions.

The operator reported that the scheduled server backup succeeded at 02:15 UTC and the Windows task started at 07:30 with exit code zero and no missed runs. The latest encrypted download matched the corresponding server archive by SHA-256. All checked units were active and the host reported zero failed units. This establishes transfer integrity for that archive. Retention rotation, decrypting that specific copy and full restoration remain unverified. Keep recovery details private. Take a fresh recovery checkpoint for any later approved switch.

## Paired client and website acceptance

The older driver parsers for trips and offers read cost. The backend draft filters that field from driver projections. The paired client draft reads driver_earnings as a string. Do not reintroduce the passenger fare as a fallback. Test missing earnings, an estimated offer and a completed ledger amount separately. Verify older installed versions and restrict incompatible access before switching driver traffic.

Continue website acceptance against the existing public site for unchanged pages. Record the release tested. Keep candidate-only checks separate. Verify address selection, quote progression, payment in test mode, booking, single confirmation and PDF, admin assignment, authenticated passenger tracking, completed trip totals, cancellation, refund and support. Use the same approved test journey for related checks. Check both desktop and mobile browsers. A public baseline cannot establish candidate acceptance. No production switch, workflow activation or real booking is authorised by this record.
