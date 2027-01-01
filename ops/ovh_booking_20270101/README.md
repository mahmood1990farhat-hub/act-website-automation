# Passenger fare rehearsal for OVHcloud

The application source is pinned to `c32956c239e033d7a4d37246b35557beda87c06a` on draft PR #129. The 15-file overlay uses the running R1 versions of the website and backend as its base. The draft branch as a whole is unsuitable for direct deployment.

## Scope

- Keep the price calculator, driver ledger, commission, database and Stripe charge calculation unchanged. The browser submits the displayed total in integer pence as a check. The server computes the price. A mismatch returns HTTP 409 before it creates a pending payment or calls Stripe. Clients without that field retain the old payment flow.
- Passenger quotes and payment summaries include only the total and permitted extras. The full breakdown remains in the pending payment for fulfilment. Passenger history excludes internal fare components. Preserve the R1 driver projection.
- New customer emails and PDFs show the final charge. Existing PDFs stay untouched. The stage never sends messages, submits bookings or creates payments.
- Preserve route-proof reuse in the quote API. Retain the existing booking map and tracking code. Apply only the fare-specific fields to the booking component and five messages per language. Exclude the homepage copy from the parent branch.

## Offline checks

From this directory, run `python3 -B -m unittest test_stage`. To verify hash-pinned files with no network access, run `python3 -IB stage.py --offline BACKEND WEBSITE CHECKOUT`. Supply trusted R1 source directories and the repository root containing both application subdirectories at the pinned commit.

From the backend root, run `python3 -B -m unittest apps.trips.tests.test_customer_language apps.trips.tests.test_passenger_fare_privacy` and `python3 -B -m apps.trips.tests.check_passenger_fare_pdf`. The latter uses WeasyPrint and pypdf. From the website root run `node tests/check-passenger-fare.cjs` with TypeScript installed.

The reconciled overlay digest is `85aeabdff0e0f26b76ec06e6c03e4dff0a13ca3d9b257a839ffe80635506a007`. Offline checks covered the guest and passenger handlers with stubbed storage, routing and payment providers, seven languages for confirmation email content, English and Arabic booking and cancellation PDF text, and a simulated route proof. Isolated Chromium component checks used English and Arabic, 375 and 1440 px widths, local and airport examples, stubbed maps and payment fields, and simulated payment responses. They did not exercise a real gateway.

## Private rehearsal

The explicit `--stage` mode checks the running service paths and input fingerprints, retrieves only pinned source and helper files, and copies the required inputs into a temporary root. A disposable unit with a private network runs the offline tests and a Next.js build as an unprivileged user. No live credentials or live database are required. The temporary build is discarded. The final marker is `R2_STAGING_PASSED_NO_ACTIVATION`. If a prerequisite fails, investigate the mismatch before proceeding.

## Still required

Confirm the OVH rehearsal, review the release candidate and obtain separate live approval. A full website test should follow a fresh quote through a Stripe TEST payment, booking, email, PDF, admin view, driver assignment, tracking and completion. Confirm that the retained internal breakdown is available to authorised ACT staff, and only the driver's net earnings appear in the driver report. No merge, deployment, commercial rate changes or historical document regeneration are part of this rehearsal.

## Activation preparation

The owner subsequently supplied an OVHcloud receipt confirming the pinned 15-file overlay, 19 backend tests, passenger fare tests and a successful isolated Next.js build. This is staging evidence only.

`activate.py --activate` is intended exclusively for a separately approved live switch. It uses the reviewed R1 service health, database identity, backup and private build helpers. It builds with the existing public settings and checks compiled key parity, creates versioned releases, validates the new cache permissions, and obtains a fresh encrypted backup before it stops services. It adds only the R2 overrides, preserves the R1 overrides and attempts automatic R1 recovery if the switch or health check fails. The existing migrations and trip ledger are checked read-only. It never migrates the database. There is no pricing or payout calculation change. Do not start a journey or payment test during the switch.

Run `python3 -B -m unittest test_activate test_stage` for synthetic override, cache, host and rollback guard checks. The activation code has not yet run on OVHcloud. A live approval is still required, followed by an integrated Stripe TEST booking and journey.
