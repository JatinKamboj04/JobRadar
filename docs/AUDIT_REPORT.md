# Independent audit

Scope spans the CLI and configuration, collection and extraction, matching, Sheets, Telegram, scheduling, GitHub Actions and operational documentation. Code review and offline regressions provide evidence about implementation paths. Provider docs and public pages establish some source contracts. Live JobRadar access and authenticated deployment remain unverified.

## Critical

No confirmed critical defect or committed credential was found in the reviewed workspace. This is a source review, not a penetration test or dependency vulnerability scan.

## High

| Finding | Disposition and consequence |
|---|---|
| Publication time was reduced to a date. No original-publication lookback existed. | Fixed. Preserve original offset-aware instants, distinguish local calendar dates from instants, reject future timestamp evidence and enforce rolling insertion eligibility. Historical rows can still reopen. |
| Publication and release semantics differed by provider. | Fixed where verified. Greenhouse uses explicit first publication. Ashby last publication, SmartRecruiters release on repost, feed publication and update timestamps do not qualify. Date-only records near the window are Unknown. Other adapters can still produce many Unknown jobs. |
| Shared links could merge distinct native requisitions and overwrite row associations. | Fixed for different native identities on the same ATS. Exact native and recognized detail identities take precedence. Ambiguous link-only identity is kept conservative. |
| Large inventories and retries could use the entire execution. Notification recovery ran after collection. | Improved. Run-wide public request and time budgets, deferred work, per-company intervals and early queue recovery. A very large board requiring many detail calls can still need an adapter-specific continuation cursor. |
| Same-machine CLI writers could overlap. Public workflow actions used mutable refs. | Fixed for cooperating POSIX CLI processes and GitHub workflows in this repository. Actions use verified SHAs, a trusted main ref and limited step secrets. An independent machine, repository or concurrent structural sheet edit remains outside those locks. |
| Country hints and shorter specialist experience could override explicit requirements. | Improved. Explicit geographic restrictions and general experience receive precedence. New fixtures cover contradictory restrictions, preferred-only requirements and multi-location jobs. Matching remains heuristic. |
| India employer and GCC coverage depended on remote-heavy sources and a small bootstrap. | Improved with Pune and Bengaluru Wikidata discovery and Elevation Capital portfolio discovery. GCC-specific enumeration and major ATS coverage remain gaps. |
| Authenticated end-to-end behavior was unverified. | Open. The manual workflow covers schema migration, Telegram test notification, public ATS probes and dry run. An explicit write run must confirm real insertion, deduplication and notification. |

## Medium

| Finding | Disposition and consequence |
|---|---|
| Completeness varies by ATS. | Check Greenhouse reported totals when present, reject repeated identities and retain Lever and SmartRecruiters pagination guards. Teamtailor RSS and employer JSON-LD cannot establish complete inventory, so they do not close jobs by absence. Unverified providers are flagged without guessing endpoints. |
| Cached snapshots, source call limits and stale retries can hide failures or repeated work. | Remotive skips previews and uses a durable six-hour minimum; Himalayas lead collection observes a two-hour minimum. HTTP and Sheets back off or defer on quota indications. Cache is in-process. |
| Full tab reads and whole-sheet quota will eventually limit scale. | Queue refresh reads the queue alone. Company and HTTP budgets cap active work. Large job histories still require a future compact index, targeted reads or archival policy. Sheets has no unique key, atomic compare-and-set or distributed writer lease. |
| Company categorization lacked evidence and overclaimed some business types. | Registry now distinguishes low-confidence or Unknown types from verified company identity, records evidence URLs and tracks known geography. Portfolio membership is funding evidence, not proof of product employment or current hiring. |
| Rules treated every unlisted technology as equally mandatory and could match unrelated engineering roles. | Preferred and required skill gaps now have different weight. Common test, support and embedded roles are excluded where title evidence permits. No labeled applicant–job dataset exists to measure precision or recall. |
| SSRF, robots and formula behavior needed defense-in-depth checks. | Public HTTPS URL validation, private DNS rejection, vetted destination IP pinning with TLS hostname verification, per-redirect checks, normalized robots path rules and typed Sheets cells are covered by regression tests. Source hosts can still lie about public listing data. |
| Dependency resolution can drift. | Runtime and test dependencies have supported-version ranges and pinned workflow actions. A hash-locked wheel set and vulnerability scan were not verified in the current network-restricted environment. |

## Low

- Coverage metrics show registry composition, due work, source outcomes, exclusions and sampled detection age; they cannot measure market recall.
- Calendar-only publication evidence has broad uncertainty when country-specific posting zones are missing.
- Telegram delivery remains at least once in ambiguous post-send failures. Bulk inserts may generate one summary per atomic write group.
- Current public source contracts can change. The local dependency install and live probes were blocked or could not establish responses, so fixture success is insufficient for release.

## Release gates

1. Run the manual workflow on main with live insertion disabled. Check the sheet migration, Telegram test message, official ATS probe and dry-run metrics. Enable the optional India probe to validate new source access.
2. Dispatch with live insertion explicitly enabled. Confirm the real rows, IST metadata, and Telegram summary. After the next due scans, confirm no duplicate rows or overwrites of manual application columns.
3. Review actual India coverage and source error metrics. Consider a recurring trigger only after manual validation and separate owner approval.
