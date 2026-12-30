# Cloud gate publication

## Internal continuity with the original UI

The initial internal continuity release keeps all frontend source bytes and the
synchronized research procedure unchanged. Its `cloud-deploy-continuity-<SHA12>`
tag uploads an unpublished version; this is not normal deployment success.
Use the separately reviewed finite host and exact old/new Worker, 3DB and READY.
Preserve roles, subject/session isolation, campaign deadlines and notification
eligibility. Intentional OFF/canary wins. Follow `CLOUD_INTERNAL_CONTINUITY_RELEASE.md`.
Legacy runner tags must stop before upload until their host is updated. Historical
CI and explicit normal maintenance tags keep their existing contracts below.

## Existing normal deployment and recovery

- The dedicated `cloud-deploy-*` tag workflow uses `npm run deploy:guarded`. It checks the latest `research/weak-early-beta` SHA and the prepared source/asset hash before each attempt. Preserve the existing Worker target, authentication, `keep_vars` and release/canonical checks.
- The guard waits programmatically for an explicitly matching official Workers Assets upload incident, up to 40 minutes. Only a failed, unpublished assets-upload-session may receive one additional attempt after provider recovery. Authentication failures, ambiguous publication and script/publication failures never authorize a retry. Do not restart detection, analysis or notifications to recover publication.
- Read `CLOUD_DEPLOY_PHASE_V1`, the job summary and the optional `cloud-publication-checkpoint` artifact when publication stops. Diagnostic summary/artifact storage must not override the required deploy and live-health results. If only artifact retention failed after both succeeded, verify the exact SHA/version and resume unsent notification/receipt stages without redeploying. A timeout is a preserved incomplete stage, not permission to restart the daily runner.
- From this directory run `npm run check` for release checks, offline tests, type checking and production/preview dry-runs. `npm run deploy` and `npm run deploy:guarded` publish; they are not verification commands. The provider guard's offline cases also run from the repository root with `node --test tests/cloud_deploy_recovery.test.mjs`.

## Cloud 2.0 New A pages

- Keep the earlier Cloud navigation and visual style as the reference. Dashboard shows stocks and their current states, Analytics shows past performance, and Settings saves the signed-in user's display choices. Use short labels, charts and state diagrams rather than long page explanations.
- Account settings from the authenticated API are authoritative. Do not import global browser settings into another account. Keep unsaved edits separate; Cancel restores saved choices, and failed or conflicting saves never show success.
- Change New A's source templates and assets under `scripts/new-a-ui-source/`, then regenerate through the existing build. Check desktop/mobile layouts and loading, retry, denied access, save and cancel flows with isolated synthetic data; preserve the existing calculations and access boundaries.
- Production uses `CLOUD_MEMBER_AUDIENCE=tiered` with a verified Discord session. Free members share the dashboard layout, their own display settings, and Help. Detection history uses the same search, sorting, settled results, details, chart links and matching fundamentals for Free and Premium, for the selected operating level. Only verified closed history records and their own original report selector may authorize Free history/fundamental reads. Current watch and holdings and unfinished candidates require the Premium role; locked cards carry no current stock data. Keep raw data behind the existing owner authorization.
- Use the same member pages, settings API, and published aggregates for the owner and other Premium sessions. Redirect legacy owner page URLs to the member pages. Keep raw inputs and operational diagnostics under the existing owner authorization.
- Bound shared data requests through response-body consumption, and keep retry available after a stalled connection. Verify header stalls, body stalls, late responses after retry, and Android/WebView without `AbortSignal.timeout` or abort reasons; do not add separate owner loading logic.
- Member reads select the last fully published member generation, verified against its retained owner READY dataset. Advancing the private owner pointer must not interrupt that generation while the next member projection is staging. Switch only after member activation, keep request-generation checks, and fail closed on missing or invalid primary evidence; never mix dates or relax role checks to recover display.
- Stock cards show their details without disclosures, including the other daily movements. Keep entry-candidate labels cyan in both themes. Hide detector-only MONITOR_RESET records from the member display; WATCH_TERMINAL is the actual watch-end event and remains visible as 監視終了. Apply this presentation to saved references as well as future publications, preserving the underlying events and Free locks.
- Show all visible daily stock cards in one grid, without a separate other-events section. The ラベル順 control groups cards by their actual displayed transition label, then security code. Apply this to retained reference markup too; code/name sorting operates on the full grid.
- On mobile (820px and below), show the daily stock grid as one stock per row. Keep entry-candidate cards even when the evening plan excludes them; show the prospective exclusion and its reason beside the candidate information. Unknown next-open prices and cash consumed by earlier candidates remain conditional, and daily-cap standby is not a confirmed rejection. Preserve the underlying intents, results and Free locks.
- A failed session check must clear protected content. After a transient unavailable response, the next successful visible-session check may reload the page data with fresh authorization. Do not automatically restore content cleared for denied access or a changed session/tier.
- Before enabling member access, test the exact tiered stage Worker with two distinct authenticated nonowner accounts. Verify that both can open the dashboard, appropriate history, analytics, display settings, and Help. The Premium dashboard API must return 200 for the configured role and 403 for the roleless account. Both accounts must receive 403 from the owner-only raw API. Use the same two accounts for production canary verification.

- Detection history contains only virtual holdings with a confirmed exit and profit for the selected operating level. Filter before pagination/search counts, preserve original report selectors, and lazily read only enough source pages. Current holdings show the sum of displayed valuation profit beside the operating-level note; any unconfirmed amount keeps the total unconfirmed. Apply both rules to retained references without changing simulation data.
