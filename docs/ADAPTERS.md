# Adapters and discovery

| Adapter | Supported public interface |
|---|---|
| Greenhouse | Minimal published Job Board inventory and selectively fetched details. [Job Board API](https://docs.greenhouse.io/job-board.html) |
| Lever | Published Postings JSON with skip/limit pagination and US/EU support. [Lever Postings API](https://github.com/lever/postings-api) |
| Ashby | Public job-board JSON. Last publication is distinct from the original posting date. [Ashby API](https://developers.ashbyhq.com/docs/public-job-posting-api) |
| SmartRecruiters | Public paginated postings plus details where robots rules allow access. The current integration probe reported a policy denial. [Posting API](https://developers.smartrecruiters.com/docs/posting-api) |
| Workable | Published account jobs with descriptions enabled. [Workable jobs endpoint](https://help.workable.com/hc/en-us/articles/115012771647-Using-the-Workable-API-to-create-a-careers-page) |
| Recruitee | Careers Site offers where unauthenticated access exists. The provider lists a token requirement starting February 10, 2027. [Authentication](https://docs.recruitee.com/reference/authentication-1) |
| Teamtailor | Public jobs RSS and linked job detail pages. [RSS guide](https://support.teamtailor.com/en/articles/11171756-rss-feed-how-to-guide) |
| Employer JobPosting | JSON-LD on a career page, linked same-site details or a permitted sitemap advertised in robots.txt. [Schema.org](https://schema.org/JobPosting) |

The discovery engine reads Remote In Tech's ISC-licensed company records and adds employer candidates from Himalayas and Remotive. An ATS endpoint derives from an observed supported link and requires response validation. Source-only employers can remain unresolved. [Remote In Tech](https://github.com/remoteintech/remote-jobs) · [Himalayas API](https://himalayas.app/docs/remote-jobs-api) · [Remotive API](https://github.com/remotive-com/remote-jobs-api)

Himalayas is sampled within a recent window for employer discovery only. Its terms require using the supplied apply link and removing expired feed listings, so JobRadar does not add Himalayas listings to the permanent opportunity history. Remotive provides attributed remote listings with their original source URLs. A direct posting link embedded in a Remotive description is used only when it matches the employer’s validated public ATS board. Feed-only jobs and partial page crawls do not contribute absence evidence for closure. Cross-source listings with no shared stable identifier may remain separate.

To add discovery, verify terms and quotas, fetch through the shared HTTP client, emit typed candidates with provenance and test parsing and deduplication. To add an ATS, validate the endpoint contract, implement the adapter fetch interface, derive URLs from observed employer links and test pagination and incomplete inventories.

Workday, Oracle Recruiting, SAP SuccessFactors, iCIMS, Zoho Recruit, Darwinbox and Keka require validated permitted contracts. JavaScript-only sites without a supported feed or parseable structured data remain unresolved. Playwright and accelerator-specific directory adapters are pending.

## India coverage added

- **Wikidata Query Service** pages through companies with an explicit Pune or Bengaluru headquarters statement and an HTTPS official website. Coverage depends on community-maintained statements. It misses many local offices, GCCs and younger startups. [Wikidata data model](https://www.wikidata.org/wiki/Wikidata:WikiProject_Companies/Properties) · [Query Service](https://www.mediawiki.org/wiki/Wikidata_Query_Service/User_Manual)
- **Elevation Capital** rotates through public portfolio profiles and keeps only employer names, evidence URLs and explicit company website links. No city is inferred from the investor headquarters. Robots denial or contract drift disables that fetch. [Portfolio](https://www.elevationcapital.com/portfolio) · [Example official portfolio profile](https://www.elevationcapital.com/portfolio/belong)
- **Blume** publishes a useful city and sector directory, but its listed cards did not establish a reliable official employer-URL contract in this review. **DPIIT** catalog data inspected were aggregate counts. A permission-verified public GCC inventory was not established. [Blume startups](https://blume.vc/startups) · [DPIIT catalog](https://data.gov.in/catalog/startup-recognized-dpiit)

Use the manual workflow's optional India probes for live checks of the new sources. Workday employer-host patterns are recorded as unsupported when observed. Public job-detail pages were visible, but a permission-verified inventory contract with stable pagination was unavailable. Oracle documents its published-jobs REST endpoint as restricted to approved partners. iCIMS requires authorized feed access. SAP SuccessFactors, Darwinbox, Zoho Recruit and Keka still need verified public tenant contracts. No Playwright extraction was enabled. [Workday developer documentation](https://developer.workday.com/documentation/GUID-6c547385-848b-4005-ab2c-632f1d6b5688) · [Oracle access limits](https://docs.oracle.com/en/cloud/saas/human-resources/farws/api-job-site-posted-jobs.html) · [iCIMS feed access](https://developer-community.icims.com/platform/services/standard-xml-feed-job-boards)
