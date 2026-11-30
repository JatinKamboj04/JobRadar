# Troubleshooting and recovery

- **Local doctor reports missing credentials.** Action secrets are only available inside the workflow. Use the manual workflow for live checks.
- **Sheets returns 403 or 404.** Check editor sharing, spreadsheet identifier and Sheets API enablement. Rerun initialization after access is corrected. If headers are unrecognized, reconcile them manually before rerunning.
- **Telegram delivery failed.** Confirm the bot can message the destination. Review the queue and rerun with writes enabled after backoff. A batch marked Sending may already have reached Telegram.
- **A board fails validation.** Review the registry error and career link. A new URL must be public and permitted. Correct stale information and adjust Next Scan when the board is ready for retry.
- **No new jobs appeared.** Review due scan times, exclusions, dry-run counts and existing rows. Sources can legitimately return zero eligible new jobs.
- **A run was interrupted.** Rerun against the same spreadsheet. Existing jobs and queue entries are recovered from durable state. Coordinate scheduling so only one process writes.
- **A duplicate appeared.** Compare official URLs and ATS IDs. Two sources with no shared identifier may need manual reconciliation. Preserve application history when editing.
