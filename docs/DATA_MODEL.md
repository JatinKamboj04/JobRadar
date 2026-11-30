# Data model

| Worksheet | Primary key and content |
|---|---|
| Job Opportunities | Job ID, employer, role, location, India eligibility, experience, dates, relevance, links, status and application tracking |
| Company Registry | Company ID, employer website, career link, ATS endpoint, type, discovery provenance, scan due times and failures |
| Configuration | Key and JSON value, including source timers |
| Execution Logs | Execution ID, times, counts, notification and error totals |
| Notification Queue | Batch ID, job IDs, message, status, attempts, last attempt and Telegram message ID |
| Monitoring State | Job ID, stable aliases, descriptions, numeric experience, source updates and successful absences |

New jobs default to **Not Applied**. Update masks exclude **Application Status**, **Applied Date**, **Referral Status** and **Notes**. Automated strings have explicit text cell types. Existing headers can be reordered. Initialization appends missing columns and leaves unfamiliar schemas for manual migration.

Times are timezone-aware UTC internally and displayed in Asia/Kolkata. Missing employer publication dates stay **Unknown**. Feed publication time and source update time are separate from employer publication. Employer identity, source identifiers and verified URL aliases support deduplication.

## Publication, tier and metrics migration

Initialization appends missing columns and preserves existing header order and values. New fields include **Freshness** on opportunities, geography, evidence, classification confidence, review status and monitoring tier on employers, and **Coverage Metrics** on execution logs. The publication column displays reliable instants in IST. Calendar dates retain date-only precision and can receive Unknown freshness when the time or timezone could change the decision. Job windows are checked on new insertion; historical job lifecycle is independent of age.
