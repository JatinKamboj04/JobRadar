# Implementation checklist

- [x] 1. Project structure, typed models, configuration and CLI.
- [x] 2. Google Sheets initialization and durable storage.
- [x] 3. Telegram and durable notification queue.
- [ ] 4. Initial ATS adapters. Greenhouse, Lever, Ashby and SmartRecruiters are implemented. Workday is pending.
- [x] 5. Eligibility, scoring and deduplication using available identifiers.
- [x] 6. Independent discovery, unresolved-company retry and remote feeds.
- [ ] 7. Additional ATS adapters. Workable, Recruitee, Teamtailor, JSON-LD and sitemap support are implemented. The remaining vendor adapters and browser extraction are pending.
- [x] 8. Scheduling logic, recovery, lifecycle, manual integration workflow and optional local polling. GitHub recurrence remains disabled pending manual validation.
- [x] 9. Mocked automated tests, security checks and documentation.
- [ ] 10. End-to-end validation against the configured Sheets and Telegram. Dispatch the manual workflow, then run once with job writes enabled.

Mocked checks ran on Python 3.14.5 with the standard library test runner. Local dependency installation was blocked by access to PyPI. The manual workflow is configured for Python 3.12 and pytest.

## Readiness audit follow-up

- [x] Document severity-rated findings and strengthen tested storage, identity and request handling.
- [x] Implement configurable rolling publication lookback, India discovery, adaptive scheduling and coverage metrics.
- [x] Prepare an inactive monitor template and harden the manual workflow.
- [ ] Run live ATS, India discovery, Sheets and Telegram validation in GitHub Actions.
- [ ] Establish permitted Workday and other vendor contracts and broaden GCC-specific discovery.
- [ ] Measure coverage and relevance against representative India job samples.
