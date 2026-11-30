# Setup

The **JobRadar integration** workflow runs on manual dispatch using a standard Ubuntu runner and these existing repository secrets.

| Secret | Value |
|---|---|
| `GOOGLE_SHEET_ID` | Identifier from the spreadsheet URL |
| `GOOGLE_SERVICE_ACCOUNT_JSON` | Service account JSON as one secret |
| `TELEGRAM_BOT_TOKEN` | Bot token for @job_radar_jk_bot |
| `TELEGRAM_CHAT_ID` | Destination chat ID |

The service account needs editor access to the private spreadsheet and the Google Sheets API must be enabled for its project. The chat must allow the bot to send messages.

Run the workflow on the default branch with the write input unchecked. Check the initialized tabs, Telegram test message, official source probe count and dry-run summary. On a later dispatch, select the write input to append real jobs. Running again after the relevant scan intervals can verify live deduplication.

After manual validation passes and the repository owner elects to enable recurring operation, a scheduled workflow can run `python -m jobradar run` using the same `jobradar-sheets-writer` concurrency group and standard runner. GitHub may delay or skip runs. For optional local monitoring on macOS, credentials can be loaded by a shell or secret manager before running `python -m jobradar watch`. Use only one writer per spreadsheet. Stop a local writer before dispatching the workflow.

Edit preferences in the **Configuration** worksheet. Use JSON values such as `["Pune","Bengaluru"]`, `10`, or `false`. Keys starting with `system.` are internal. A local TOML override passed with `python -m jobradar --config preferences.toml run --dry-run` takes precedence. Defaults are in `jobradar/config/defaults.toml`. Per-run polling budgets control throughput while the registry retains pending companies.

- Sheets quotas include 60 reads and 60 writes per minute per user per project and 300 of each per minute per project. Google recommends payloads around 2 MB. [Sheets quotas](https://developers.google.com/workspace/sheets/api/limits)
- Standard hosted runners are free for public repositories. Private repositories have plan-based allowances. Disable overages before using a private fork for recurring runs. [GitHub Actions billing](https://docs.github.com/en/billing/concepts/product-billing/github-actions)
- Telegram delivery uses the ordinary Bot API. [Telegram Bot API](https://core.telegram.org/bots/api)
- Remotive advises at most four requests per day and delays public listings by 24 hours. JobRadar uses a six-hour minimum interval. [Remotive public API](https://github.com/remotive-com/remote-jobs-api)
- Himalayas browse responses are cached for up to two hours. The employer discovery interval for this feed is at least two hours. [Himalayas API](https://himalayas.app/docs/remote-jobs-api)

## Readiness configuration

The monitor template is at `.github/templates/monitoring.yml`. GitHub only loads workflows under `.github/workflows`, so the template is inactive. The manual workflow uses the shared writer group and accepts an optional India-source probe. With live insertion unchecked, it runs schema initialization and a test message as explicit integration steps, then previews jobs without inserting them or sending production messages. Remotive is skipped in previews to respect its durable fetch cadence.

The new defaults are 10 minutes for high-priority companies, 30 for regular companies, 30 for discovery, 180 for inactive companies and 1,440 for absence verification. Existing values in the Configuration tab are preserved by migration, so check `polling.company_minutes` if an initialized sheet still has the earlier 60-minute default. Registry Monitoring Tier accepts `auto`, `high`, `regular`, or `inactive`. Automatic tiering favors inventories with a target-city role and slows empty inventories. Source quotas, deadlines and rotation can lengthen all effective intervals.

Use the same machine-and-user writer lock for local commands. GitHub concurrency separately coordinates repository workflows. Keep a single writer across environments, and use filter views instead of sorting or restructuring the writable grid while a scan is running.
