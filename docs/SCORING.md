# Scoring

Eligibility checks role, location, company type and experience before scoring. Clearly incompatible remote restrictions are excluded. Incomplete experience and remote eligibility remain visible. City matching recognizes Bangalore as Bengaluru.

| Component | Points | Evidence |
|---|---:|---|
| Technology | 35 | Distinct skills, aliases and required or preferred wording |
| Role | 25 | Target titles and related software engineering roles |
| Experience | 20 | Overlap with the candidate and preferred experience range |
| Location | 15 | Target city or India-compatible remote policy |
| Company domain | 5 | Employer classification against preferences |

Unknown components receive neutral midpoint credit. Repetition adds no points. Adjacent knowledge is reported separately and gives limited credit. The score represents deterministic candidate relevance. Freshness is tracked independently.

Score bands are **High Priority** at 90–100, **Priority** at 80–89, and **Listed** below 80. The sheet and Telegram counts include every eligible new job. Role, experience, skill and geography recognition use heuristics, so consult the posting for hiring requirements.

Freshness never contributes score points. An original timestamp up to and including 24 hours old is Fresh, and one older than 24 hours through 48 hours is Recent. Older jobs are excluded from new insertion. Unknown or ambiguous publication evidence is included by default. The configuration keys are `freshness.job_lookback_hours`, `freshness.fresh_job_hours`, and `freshness.include_unknown_posted_date`. No update time or feed publication date substitutes for the original timestamp.
