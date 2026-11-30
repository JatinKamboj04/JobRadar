# Troubleshooting and recovery

- **Local doctor reports missing credentials.** Action secrets are only available inside the workflow. Use the manual workflow for live checks.
- **Sheets returns 403 or 404.** Check editor sharing, spreadsheet identifier and Sheets API enablement. Rerun initialization after access is corrected. If headers are unrecognized, reconcile them manually before rerunning.
- **Telegram delivery failed.** Confirm the bot can message the destination. Review the queue and rerun with writes enabled after backoff. A batch marked Sending may already have reached Telegram.
- **A board fails validation.** Review the registry error and career link. A new URL must be public and permitted. Correct stale information and adjust Next Scan when the board is ready for retry.
- **No new jobs appeared.** Review due scan times, exclusions, dry-run counts and existing rows. Sources can legitimately return zero eligible new jobs.
- **A run was interrupted.** Rerun against the same spreadsheet. Existing jobs and queue entries are recovered from durable state. Coordinate scheduling so only one process writes.
- **A duplicate appeared.** Compare official URLs and ATS IDs. Two sources with no shared identifier may need manual reconciliation. Preserve application history when editing.

## Official board probe

The manual workflow runs `python -m jobradar probe-sources` after mocked tests, before Sheets or Telegram operations. The probe emits JSON lines. Filter for `board_probe` to find each company, ATS, last request stage and HTTP status. The preceding `http_attempt` events show retries and robots.txt redirects. URLs omit query strings and redact unknown paths. Response bodies, tokens and raw network errors stay out of logs.

An `empty` outcome means the adapter parsed a valid inventory with zero listings. The mandatory gate requires at least one job retrieved and normalized from an official probe board and zero configuration or implementation errors. Policy blocks, transient failures and provider unavailability are reported separately as degraded availability. The probe attempts all boards, then emits an `ats_probe_summary` and a GitHub warning if coverage is degraded. A total of zero retrieved jobs always fails. Production scans continue with other boards and never use failed inventories or partial Greenhouse detail scans for closure.

| Probe | Public contract |
|---|---|
| Linear | Ashby board `linear`, [public endpoint](https://api.ashbyhq.com/posting-api/job-board/linear), [Ashby API reference](https://developers.ashbyhq.com/docs/public-job-posting-api) |
| Cloudflare | Greenhouse board `cloudflare`, [employer posting](https://job-boards.greenhouse.io/cloudflare/jobs/8416739), [Greenhouse API reference](https://docs.greenhouse.io/job-board.html) |
| Zoox | Lever board `zoox`, [public employer board](https://jobs.lever.co/zoox?department=Software), [Lever API reference](https://github.com/lever/postings-api) |
| SmartRecruiters | Board identifier `smartrecruiters` from the vendor's [public Posting API example](https://developers.smartrecruiters.com/docs/endpoints) |

The reported integration run retrieved 246 roles from Zoox. Cloudflare crossed the former 8 MiB response limit and SmartRecruiters denied the endpoint through robots.txt. The diagnostic URL omits query strings, so the Cloudflare log did not show the old adapter’s `content=true` parameter. JobRadar now retrieves the documented minimal Greenhouse inventory, checks its count and probes one job detail on nonempty boards. Provider DNS is unavailable in the local environment, so confirmation of the revised live behavior is pending.

### Response limits and retries

The former default was 8 MiB for every response. The new defaults are 8 MiB for ordinary sources, 16 MiB for the Greenhouse and Ashby API hosts, and 512 KiB for robots.txt. Configure the first two limits via `polling.response_mib` and `polling.ats_response_mib` up to a 24 MiB hard ceiling. Limits apply to wire and decoded bytes. Gzip is streamed with bounded output and validated for completion. Rejecting oversize logs the HTTP status, declared Content-Length if present, the bytes observed or their lower bound, the affected layer and its limit. Deterministic size failures are not retried.

Greenhouse production scans fetch descriptions for eligible inventory candidates, up to 24 detail requests per run by default and eight per company. The durable cursor rotates through candidates that were deferred. Approved existing registry rows with the former `content=true` endpoint are accepted and read through the smaller request. Partial detail scans can insert completed eligible records but do not advance closure checks.

### SmartRecruiters policy

The vendor describes its Posting API as a customer career-site integration. API key and OAuth options do not authorize JobRadar to disregard the observed robots rule. A policy denial is recorded in the registry and the affected company is rechecked after 24 hours. Robots results are cached per host within an HTTP client, with a 24-hour expiry. No alternate endpoint or user-agent impersonation is used. [SmartRecruiters Posting API](https://developers.smartrecruiters.com/docs/posting-api) · [Robots Exclusion Protocol](https://www.rfc-editor.org/rfc/rfc9309.html)

### Ashby access policy

The integration run reported HTTP 401 on Linear's Ashby robots.txt URL. That response prevented the request to the separate public board endpoint. RFC 9309 permits access when robots.txt is unavailable with a 4xx, requires disallow on server or network errors, and requires honoring parseable rules from a downloaded policy. JobRadar applies a narrower policy than the RFC's 4xx permission. [RFC 9309 §2.3.1](https://www.rfc-editor.org/rfc/rfc9309.html#section-2.3.1)

Ashby documents programmatic GET access to published listings with a curl example that supplies no credentials. After a direct 401 from the exact URL `https://api.ashbyhq.com/robots.txt`, JobRadar permits only a query-free GET to `https://api.ashbyhq.com/posting-api/job-board/{board}` with a simple board identifier. It logs the policy decision. Authentication and other status responses from the board endpoint still apply. The exception does not apply to a 401 after a robots redirect or to any other ATS, Ashby route, or query. [Ashby public Job Posting API](https://developers.ashbyhq.com/docs/public-job-posting-api)

| robots.txt result | JobRadar handling |
|---|---|
| HTTP 200 with parseable rules | Apply matching rules. A disallow remains a policy block, including at Ashby and SmartRecruiters. |
| Direct HTTP 401 | Treat the policy as unavailable. Apply the narrow Ashby exception described above. |
| HTTP 403 or another unavailable status outside the specified exceptions | Defer the board without requesting it. |
| HTTP 404 or 410 | Preserve the existing missing-policy behavior and allow the otherwise permitted public request. |
| HTTP 429 or 408 | Defer board access. Honor bounded retry handling and retry delays. |
| HTTP 5xx or network failure | Fail closed for that attempt. Follow bounded retry and monitoring backoff. |
| HTTP 200 with an HTML challenge, JSON error or wholly unparseable document | Flag an invalid policy and defer. Individual malformed lines do not discard usable rules. |

Robots availability and explicit policy rejection have separate exception types. No DNS, HTTP or live adapter validation was available locally for the revised Ashby flow. The next manual workflow will show whether the public board itself returns readable job data.
