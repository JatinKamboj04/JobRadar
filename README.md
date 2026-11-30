# JobRadar

JobRadar discovers software engineering roles, matches them against a configurable backend profile, and records eligible jobs in a private Google Sheet. It sends Telegram summaries as new jobs are added. Applications are handled by the user.

## First integration test

Push the implementation to the repository's default branch. Open **Actions → JobRadar integration → Run workflow** and leave **Append eligible live jobs after validation** unchecked. The workflow runs mocked tests, probes an official ATS, initializes the configured spreadsheet, sends one Telegram test message, and previews a scan. Dispatch it again with the write option selected to append live listings and verify production notifications.

## Local commands

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e '.[test]'
python -m jobradar --help
python -m pytest -m 'not integration'
```

| Command, after `python -m jobradar` | Purpose |
|---|---|
| `doctor` | Check local configuration, dependencies and credential presence |
| `init` | Initialize or migrate worksheets and fill missing configuration |
| `discover` | Discover and validate employers independently |
| `scan` | Scan due official boards and add eligible jobs |
| `run` | Run due discovery, board scans, remote feeds, closure checks and delivery recovery |
| `run --dry-run` | Preview discovery and scoring without Sheets writes or Telegram delivery |
| `verify-jobs` | Verify closure against due official inventories |
| `test-telegram` | Send a Telegram test message |
| `probe-sources` | Verify live access to public job boards |
| `watch` | Poll continuously from a local terminal |

The mocked test suite also runs without external dependencies using `python3 -m unittest discover -s tests`.

[Setup and quotas](docs/SETUP.md) · [Architecture](docs/ARCHITECTURE.md) · [Data model](docs/DATA_MODEL.md) · [Scoring](docs/SCORING.md) · [Adapters](docs/ADAPTERS.md) · [Troubleshooting](docs/TROUBLESHOOTING.md) · [Roadmap](docs/ROADMAP.md)

## Production readiness

The rolling 48-hour window applies to new insertions. Jobs with uncertain original publication dates are included and labeled Unknown by default. Monitoring is adaptive and the recurring workflow template is inactive. The manual workflow has an optional India discovery check.

[Audit report](docs/AUDIT_REPORT.md) · [Cost and quotas](docs/COST_AND_QUOTAS.md)
