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

An `empty` outcome means the adapter parsed a valid inventory with zero listings. A `failed` outcome means retrieval could not be verified. Any failed board or a total of zero listings fails the probe after all boards have been attempted. Production scanning handles a company-level source failure independently and can persist jobs from other boards.

| Probe | Public contract |
|---|---|
| Linear | Ashby board `linear`, [public endpoint](https://api.ashbyhq.com/posting-api/job-board/linear), [Ashby API reference](https://developers.ashbyhq.com/docs/public-job-posting-api) |
| Cloudflare | Greenhouse board `cloudflare`, [employer posting](https://job-boards.greenhouse.io/cloudflare/jobs/8416739), [Greenhouse API reference](https://docs.greenhouse.io/job-board.html) |
| Zoox | Lever board `zoox`, [public employer board](https://jobs.lever.co/zoox?department=Software), [Lever API reference](https://github.com/lever/postings-api) |
| SmartRecruiters | Board identifier `smartrecruiters` from the vendor's [public Posting API example](https://developers.smartrecruiters.com/docs/endpoints) |

The original failure logged neither a transport status nor an exception type, so the original runner failure is unresolved. Browser verification retrieved the Linear Ashby payload and verified the Cloudflare Greenhouse employer slug. JobRadar's local probe cannot reach the provider hosts because local DNS resolution is unavailable. Use the next manual workflow log to distinguish DNS, timeout, TLS, SSRF, robots denial, HTTP status and response parsing.
