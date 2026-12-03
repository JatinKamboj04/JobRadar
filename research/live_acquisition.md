# Phase 2C live acquisition experiment

Dispatch **JobRadar research acquisition** from the repository’s Actions tab. No provider credentials are needed. Use the standard runner on the public repository and leave at least one hour between dispatches because Himalayas caches responses for an hour or more. A typical run should take roughly 1–3 minutes including checkout and artifact upload. The job has a 20-minute ceiling. These are estimates until the first hosted run.

## Scope and source evidence

| Source | Experiment scope | Basis |
|---|---|---|
| Himalayas | One page of newest software-engineering results with country=IN, including worldwide jobs that match India | [API and conditions](https://himalayas.app/api) |
| Remote OK | One credential-free public JSON response | [Terms](https://remoteok.com/legal) and [public-feed FAQ](https://www.remoteok.com/faq) |
| We Work Remotely | One backend RSS and one full-stack RSS snapshot; overlapping feed entries are expected | [Public RSS and attribution](https://weworkremotely.com/remote-job-rss-feed) |
| Greenhouse | Razorpay and Postman published inventories with descriptions | [Job Board API](https://docs.greenhouse.io/job-board.html) |
| Lever | Hevo Data and Aera Technology, one page of up to 25 per employer | [Postings API](https://github.com/lever/postings-api) |
| Ashby | Parspec, listed public postings only, subject to the experiment's conservative robots policy | [Public Job Postings API](https://developers.ashbyhq.com/docs/public-job-posting-api) |

The five employer identifiers are a read-only sample from the existing `jobradar/data/india_employers.json` evidence. The collector uses fixed HTTPS endpoints, checks robots before the inventory, applies source intervals and supported robots crawl-delay and request-rate hints, and stops requesting a host if it returns HTTP 429. It makes at most 15 source requests including up to 6 robots checks, with no retries, redirects or requests to URLs taken from provider payloads. Each request has a 6-second connection timeout, a 15-second total timeout and a bounded, identity-encoded response. A blocked source does not abort the sample. An all-unusable run fails after writing the diagnostic files. A valid empty payload can establish connectivity and parsing but cannot establish vacancy yield.

Adzuna needs an app ID and key. Jobicy is deferred from this first cohort because its recommended synchronization interval needs coordination across manual runs. Generic employer-owned sites have site-specific permission and extraction requirements, and no additional permitted endpoint was established from the existing sample. Restricted platforms and Workday are outside the live acquisition cohort. Public connectivity and robots results are separate from authorization. See the [previous feasibility matrix](source_feasibility.csv).

## Reading the artifact

- `networking_results.csv` records each request actually made. A successful socket connection or HTTP response is evidence of resolution. Curl exit 6 records a DNS failure, and other failures can leave DNS unconfirmed. A robots rejection is reported in the source results even when it prevents an inventory request.
- `source_acquisition_results.csv` reports retrieved, malformed, matched, withheld and rejected records per route. **Scope** marks finite feeds and one-page samples. A successful empty payload, a parse failure and a valid sample with no matches have distinct outcomes.
- `eligible_vacancies.csv` holds candidates with an original publication timestamp inside the rolling 48-hour window. `undated_vacancies.csv` keeps eligible and potentially eligible leads with no reliable original date. Source timestamps remain separate. Only Greenhouse's `first_published` is used as original publication in this cohort. Himalayas `pubDate` means last update. RSS dates, Remote OK feed dates and Ashby last-published dates stay unverified.
- `rejected_vacancies.csv` includes the reasons observed. The isolated screening rules are heuristic. Skills are JD signals, and their mandatory status needs review. Absence of an excluded language from the extraction does not establish the stack. JD/Apply links are provider-supplied HTTPS links and link availability is unverified unless independently checked. Missing type, dates, experience and compensation are allowed and surfaced.
- `source_overlap.csv` counts shared exact JD URLs across source routes. If both lack a JD URL, the supplied Apply URL can serve as identity. Different links can still represent the same vacancy. Distinct requisitions are never merged on title alone.
- `execution_summary.md` contains actual run counts. Per-source stats count observations, while summary vacancy counts deduplicate. It contains source attribution links. Keep complete artifacts for internal research and avoid re-syndication. Himalayas rows and links are withheld from vacancy exports because a static artifact cannot promptly remove newly expired jobs. Its counts still contribute to experiment totals. The downloadable artifact expires after one day.

Use `manual_benchmark_template.csv` for an independent manual comparison on LinkedIn, Naukri, Indeed and employer sites. Record visible date text literally and note whether it describes original posting, reposting or an unknown event. Record the observation timestamp with an IST offset. Avoid private account details and signed or personalized URLs.

## Offline verification

```sh
python3 -m unittest discover -s research -p 'test_live_acquisition.py'
git diff --check
```

The tests use synthetic records and do not issue network requests. The workflow must run before live DNS, HTTP status, vacancy yield or acquisition latency can be reported.
