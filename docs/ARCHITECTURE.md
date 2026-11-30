# Architecture

The CLI loads built-in defaults, spreadsheet configuration and optional TOML overrides. Sheets holds the company registry, job opportunities, monitoring metadata, execution history and delivery state.

Discovery reads an open company directory and extracts employer candidates from remote listings. It normalizes domains and names, records provenance, and activates boards after validating a public response. Unresolved companies remain in the registry with backoff times.

Asynchronous orchestration bounds concurrent HTTPS requests. Per-host pacing, robots rules, timeout and response budgets govern fetching. DNS answers are screened and the connection uses a checked address with TLS verification against the original hostname. Redirects pass the same checks. Conditional requests use an in-process cache.

Eligibility is checked independently of relevance. Rows have durable IDs and available URL aliases. User-managed application data is preserved when jobs update or reopen. Each group of up to 30 new jobs, monitoring rows and one consolidated pending notification commits in a Sheets batch. Ambiguous Sheets write results are reconciled by reading durable state on the next run. Telegram can deliver twice if a process stops after the API accepts a message and before Sheets records the result.

Repeated successful absences from complete official inventories close jobs. The default closure interval is daily per company. Partial sources and network failures do not close jobs. Effective detection latency includes publication delays, registry rotation, polling cadence, backoff and runner availability.

The default execution budget is 300 outbound public requests and a 420-second collection target. Budget exhaustion leaves affected companies due without increasing their failure count. DNS resolution and an in-flight socket can outlast collection budget checks. The outer GitHub job timeout provides a separate limit. Notifications pending from previous runs are retried before discovery. The execution log records registry groups, ATS scan outcomes, exclusion counts and detection age samples for jobs with original instants.
