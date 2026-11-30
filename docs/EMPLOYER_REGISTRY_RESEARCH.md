# Verified employer registry research

Research batch reviewed on 2026-11-30. The curated manifest contains **305 unique employers**, an increase of **278** from the previous 27. Fifteen employers have evidence for both Pune and Bengaluru. The 300-employer minimum is met. The optional 500 target remains open because the additional employer leads reviewed in this pass lacked enough current first-party evidence, duplicated an existing hiring entity, were outside the target locations, or fell into excluded business categories.

Each new record has the official corporate site, employer or employer-controlled ATS careers page, engineering location, classification, evidence URL, review date, and separate presence and retrieval statuses. Provider and board identity are recorded where evidence establishes them. Unknown values are explicit. The original 27 records and their evidence were preserved. Their dates are null because the original review dates were unavailable. A dated evidence review can use a published job posting or a description of an engineering center. A posting used as evidence may close.

## How records were admitted

Employer careers pages, employer announcements, and employer-controlled ATS postings supplied the final evidence. Investor and public directories helped broaden the search. Portfolio membership, company headquarters, an event in the city, a sales office, and aggregator-only listings were insufficient on their own. Research sources included [Y Combinator's India directory](https://www.ycombinator.com/companies/location/india), [Accel's portfolio job board](https://jobs.accel.com/jobs), [Blume's Pune portfolio](https://blume.vc/startups/location%3Apune), [Elevation Capital's portfolio](https://www.elevationcapital.com/portfolio) and [STPI's GCC report](https://stpi.in/sites/default/files/publication_files/STPI_GCC_Report_2025.pdf). They were consulted as public research aids. This task adds no automated directory extraction.

The manifest has unique normalized corporate domains, career URLs and observed ATS identifiers. Product brands sharing a corporate hiring identity were consolidated, including Actimize under NICE and Concur under SAP. Subsidiaries operating separate hiring portals and engineering organizations can remain separate employer records, such as LinkedIn and Microsoft. Staffing, outsourcing, and IT-services providers were excluded. The bootstrap continues to use existing domain reconciliation and dynamic discovery. No production Sheet was modified in this task.

## Coverage

| Engineering location | Employers |
| --- | ---: |
| Pune | 105 |
| Bengaluru | 215 |
| Both | 15 |

| Classification | Employers |
| --- | ---: |
| saas | 67 |
| product | 64 |
| gcc | 64 |
| enterprise software | 42 |
| fintech | 34 |
| cybersecurity | 20 |
| ecommerce | 10 |
| startup | 4 |

| ATS observed on the researched source | Employers |
| --- | ---: |
| Unidentified | 130 |
| workday | 62 |
| greenhouse | 43 |
| ashby | 24 |
| lever | 22 |
| oracle | 9 |
| smartrecruiters | 7 |
| trakstar | 2 |
| icims | 2 |
| kula | 1 |
| freshteam | 1 |
| sense | 1 |
| rippling | 1 |

| Inventory retrieval status | Employers |
| --- | ---: |
| Adapter available and live inventory unverified in this pass | 89 |
| Adapter implemented with prior provider policy rejection | 7 |
| Known provider with unsupported inventory retrieval | 79 |
| Unresolved provider or retrieval route | 130 |

The supplied live registry had 898 employers and 25 active resolved employers before the expansion. Those are production counts from the supplied run. The counts above describe the 305-row curated manifest. **Zero newly researched employers were confirmed actively retrievable in this pass.** The existence of a public vacancy page or identifiable ATS tenant does not validate the automated inventory endpoint. Workday, Oracle Recruiting, iCIMS and other unsupported inventory paths remain valid leads.

## Import and source revalidation

The next explicitly requested production `bootstrap` run imports newly curated records and reconciles existing companies through the existing registry flow. It also attempts one bounded inventory resolution batch. The full curated count will not immediately appear as active resolved employers. Use the existing manual **JobRadar integration** workflow with `bootstrap_backfill` enabled and opportunity writes disabled when ready to update the production registry.

For a separate read-only check, dispatch **Verify curated employer sources**. Use offset `27` to begin with the first new employer and continue at the emitted `next_offset`. The default batch is 15 employers, with a maximum of 20. The check uses the existing robots-aware HTTP client and reports public source reachability, redirects rejected by policy, HTTP errors, DNS failures, and deferrals as JSON Lines. It does not access Sheets, Telegram, or repository secrets. Reaching a page does not verify text or inventory, so an employer review remains necessary when evidence changes. The workflow is manual and uses a standard runner.

A local Barclays reachability attempt returned DNS failures for both public URLs. Public employer documents were reviewed through web research. The GitHub Actions reachability workflow has not yet run. Inventory and live production counts were not recalculated.

## Newly added employer records

The table lists every addition. The [manifest](../jobradar/data/india_employers.json) is authoritative and includes official websites, date, and board identifiers.

| Employer | Engineering locations | Classification | Official evidence | Careers |
| --- | --- | --- | --- | --- |
| ABB | Bengaluru | gcc | [Evidence](https://careers.abb/global/en/job/JR00031488/Software-Engineer) | [Careers](https://careers.abb/global/en/r-d-careers-india) |
| Adobe | Bengaluru | product | [Evidence](https://news.adobe.com/en/apac/news/downloads/pdfs/files/in/adobe-expands-operations-in-india-with-new-office-tower-in-bengaluru.pdf) | [Careers](https://careers.adobe.com/us/en) |
| Adyen | Bengaluru | fintech | [Evidence](https://job-boards.greenhouse.io/adyen/jobs/8041307) | [Careers](https://job-boards.greenhouse.io/adyen) |
| Aera Technology | Pune | saas | [Evidence](https://jobs.lever.co/aeratechnology/ed500f84-2f28-436e-99b9-323eeb6908db) | [Careers](https://jobs.lever.co/aeratechnology) |
| Aerospike | Bengaluru | enterprise software | [Evidence](https://aerospike.com/blog/aerospike-standup-volume-1/) | [Careers](https://aerospike.com/careers/) |
| AGCO | Pune | gcc | [Evidence](https://careers.agcocorp.com/job/Pune-Sr-Developer%2C-AI-MH/1448863700/) | [Careers](https://careers.agcocorp.com/go/View-All-Jobs/9335900/) |
| AiPrise | Bengaluru | saas | [Evidence](https://jobs.ashbyhq.com/aiprise/3763c791-a387-4078-9ca4-00cbfbf9b1a6) | [Careers](https://jobs.ashbyhq.com/aiprise) |
| Akamai | Bengaluru | cybersecurity | [Evidence](https://jobs.akamai.com/en/sites/CX_1/job/4658/) | [Careers](https://jobs.akamai.com/en/sites/CX_1/jobs?keyword=software+engineer&location=Bengaluru) |
| Alcon | Bengaluru | gcc | [Evidence](https://alcon.wd5.myworkdayjobs.com/en-US/careers_alcon/job/Bangalore-India/Principal-II--Software-Engineering_R-2026-50806-1) | [Careers](https://alcon.wd5.myworkdayjobs.com/en-US/careers_alcon) |
| Amadeus | Bengaluru | enterprise software | [Evidence](https://amadeus.wd502.myworkdayjobs.com/jobs/job/Bangalore/Software-Development-Engineer-2_R37949-2) | [Careers](https://amadeus.wd502.myworkdayjobs.com/jobs) |
| Amazon | Bengaluru | ecommerce | [Evidence](https://www.amazon.jobs/en/location/bangalore-india?category=software-development) | [Careers](https://www.amazon.jobs/en/location/bangalore-india) |
| AMD | Bengaluru | product | [Evidence](https://careers.amd.com/careers-home/jobs/96407/job) | [Careers](https://careers.amd.com/careers-home/jobs/) |
| Amdocs | Pune | enterprise software | [Evidence](https://www.amdocs.com/careers/you-without-limits/india) | [Careers](https://www.amdocs.com/careers/you-without-limits/india) |
| American Express | Bengaluru | fintech | [Evidence](https://egug.fa.us2.oraclecloud.com/hcmUI/CandidateExperience/en/sites/CX_1/job/26015469) | [Careers](https://egug.fa.us2.oraclecloud.com/hcmUI/CandidateExperience/en/sites/CX_1/jobs) |
| Analog Devices | Bengaluru | product | [Evidence](https://analogdevices.wd1.myworkdayjobs.com/en-US/External/job/India-Bangalore-Nova/Software-Engineer_R266038) | [Careers](https://analogdevices.wd1.myworkdayjobs.com/en-US/External) |
| ANZ | Bengaluru | gcc | [Evidence](https://www.anz.com.au/careers/our-teams/group-capability-centre/bengaluru/) | [Careers](https://careers.anz.com/go/ANZ-Jobs-List/4739210/?location=Bengaluru) |
| Apple | Bengaluru | product | [Evidence](https://jobs.apple.com/en-us/details/200677836-0321/software-engineer-java-spring-boot-and-microservices) | [Careers](https://jobs.apple.com/en-in/search?location=bengaluru-BGS) |
| Applied Materials | Bengaluru | product | [Evidence](https://jobs.appliedmaterials.com/job/bengaluru/software-technical-engineering-manager/95/103720949552) | [Careers](https://jobs.appliedmaterials.com) |
| Aptiv | Bengaluru | product | [Evidence](https://aptiv.wd5.myworkdayjobs.com/APTIV_CAREERS/job/Bangalore-India/Senior-Engineer---Software_J000706499) | [Careers](https://aptiv.wd5.myworkdayjobs.com/APTIV_CAREERS) |
| Arista Networks | Pune | product | [Evidence](https://www.arista.com/en/careers/india/current-openings-ind) | [Careers](https://www.arista.com/en/careers/india/current-openings-ind) |
| Arm | Bengaluru | product | [Evidence](https://careers.arm.com/job/bengaluru/senior-staff-software-engineer-ai-platforms/33099/102927049088) | [Careers](https://careers.arm.com/bengaluru-office) |
| AT&T | Bengaluru | gcc | [Evidence](https://www.att.jobs/en/job/bengaluru/specialist-software-engineering-service-now-developer/117/97172068816) | [Careers](https://www.att.jobs/en) |
| athenahealth | Bengaluru | saas | [Evidence](https://careers.athenahealth.com/us/en/job/R15595/nO8q0hYV-6wpm97uy) | [Careers](https://careers.athenahealth.com/us/en/c/product-engineering-data-science-jobs?s=1) |
| Ather Energy | Bengaluru | product | [Evidence](https://careers.atherenergy.com/job/a6a69932b28d1d) | [Careers](https://careers.atherenergy.com/jobs) |
| Atomicwork | Bengaluru | saas | [Evidence](https://www.atomicwork.com/careers/kv4wdejbibca) | [Careers](https://job-boards.greenhouse.io/Atomicwork) |
| Autodesk | Pune | enterprise software | [Evidence](https://autodesk.wd1.myworkdayjobs.com/Ext/job/APAC---India---Pune---ABIL-Boulevard/Software-Engineer--C----CAD-CAM-_26WD99923-1) | [Careers](https://autodesk.wd1.myworkdayjobs.com/Ext) |
| Automation Anywhere | Bengaluru | saas | [Evidence](https://automationanywhere.wd5.myworkdayjobs.com/AutomationAnywhereJobs/job/Bengaluru-India/Associate-Engineer_JR1412) | [Careers](https://automationanywhere.wd5.myworkdayjobs.com/AutomationAnywhereJobs) |
| Avalara | Pune | saas | [Evidence](https://careers.avalara.com/india/jobs) | [Careers](https://careers.avalara.com/india/jobs) |
| Avaya | Pune | enterprise software | [Evidence](https://careers.avaya.com/job/Pune-Software-Consulting-Engineer/1458340633/) | [Careers](https://careers.avaya.com/go/Engineering-Jobs/1038101/) |
| Barclays | Pune | gcc | [Evidence](https://search.jobs.barclays/en/job/pune/software-engineer/13015/92717889344) | [Careers](https://barclays.wd3.myworkdayjobs.com/en-US/External_Career_Site_Barclays) |
| Baxter | Bengaluru | gcc | [Evidence](https://jobs.baxter.com/en/job/bengaluru/engineer-software/152/102625361136) | [Careers](https://jobs.baxter.com/en) |
| Bentley Systems | Pune | enterprise software | [Evidence](https://bentleysystems.wd5.myworkdayjobs.com/bentley/job/Pune-Maharashtra-India/Senior-Software-Engineer_RC89) | [Careers](https://bentleysystems.wd5.myworkdayjobs.com/bentley) |
| BigBasket | Bengaluru | ecommerce | [Evidence](https://www.bigbasket.com/fp/web/careers/) | [Careers](https://www.bigbasket.com/fp/web/careers/) |
| Blackhawk Network | Bengaluru | fintech | [Evidence](https://apac-blackhawknetwork.icims.com/jobs/26545/software-engineer/job) | [Careers](https://apac-blackhawknetwork.icims.com/jobs/search) |
| BlackLine | Bengaluru | saas | [Evidence](https://blackline.wd108.myworkdayjobs.com/BlackLineCareers/job/Bengaluru/Staff-II-Software-Engineer---C----Python_001729) | [Careers](https://blackline.wd108.myworkdayjobs.com/BlackLineCareers) |
| BlackRock | Bengaluru | gcc | [Evidence](https://blackrock.wd1.myworkdayjobs.com/en-US/blackrock_professional/job/Bengaluru-India/Associate--Application-Engineer_R264572) | [Careers](https://blackrock.wd1.myworkdayjobs.com/en-US/BlackRock_Professional) |
| BMC Software | Pune | enterprise software | [Evidence](https://jobs.bmc.com/Careers/JobDetail/Sr-DevOps-Engineer-India/46394) | [Careers](https://www.bmc.com/careers/careers-locations.html) |
| BNY | Pune | gcc | [Evidence](https://www.bny.com/corporate/global/en/about-us/locations/asia-pacific/india.html) | [Careers](https://www.bny.com/corporate/in/en) |
| Boeing | Bengaluru | gcc | [Evidence](https://boeing.wd1.myworkdayjobs.com/external_subsidiary/job/IND---Bangalore-India/Associate-Software-Engineer---Analytics_JR2026530756) | [Careers](https://boeing.wd1.myworkdayjobs.com/external_subsidiary) |
| Boomi | Bengaluru | saas | [Evidence](https://boomi.com/resources/resources-library/boomi-opens-bangaluru-office/) | [Careers](https://boomi.com/company/careers/) |
| Bosch | Pune | product | [Evidence](https://jobs.smartrecruiters.com/BoschGroup/744000155451389) | [Careers](https://careers.smartrecruiters.com/BoschGroup) |
| Britive | Bengaluru | cybersecurity | [Evidence](https://job-boards.greenhouse.io/britive) | [Careers](https://job-boards.greenhouse.io/britive) |
| Broadcom | Bengaluru | product | [Evidence](https://broadcom.wd1.myworkdayjobs.com/en-US/External_Career/job/IND-Bangalore-Electronic-City---S1/Staff-Software-Engineer_R027014) | [Careers](https://broadcom.wd1.myworkdayjobs.com/en-US/External_Career) |
| Cadence | Pune, Bengaluru | enterprise software | [Evidence](https://cadence.wd1.myworkdayjobs.com/en-US/External_Careers/job/BANGALORE/Software-Engineer-II_R54792-1) | [Careers](https://cadence.wd1.myworkdayjobs.com/en-US/External_Careers) |
| Cashfree Payments | Bengaluru | fintech | [Evidence](https://www.cashfree.com/careers/) | [Careers](https://www.cashfree.com/careers/) |
| Caterpillar | Bengaluru | gcc | [Evidence](https://careers.caterpillar.com/en/jobs/r0000367107/senior-software-engineer/) | [Careers](https://careers.caterpillar.com/en) |
| Celonis | Bengaluru | saas | [Evidence](https://job-boards.greenhouse.io/celonis/jobs/7791303003) | [Careers](https://job-boards.greenhouse.io/celonis) |
| CertifyOS | Bengaluru | saas | [Evidence](https://jobs.ashbyhq.com/certifyos/dc312473-7dd8-449c-b707-a8c3231bca56/) | [Careers](https://jobs.ashbyhq.com/certifyos) |
| Cin7 | Pune | saas | [Evidence](https://jobs.lever.co/cin7/f670df86-54a9-4fd5-9997-87926b3547b0) | [Careers](https://jobs.lever.co/cin7) |
| Cisco | Bengaluru | product | [Evidence](https://talentbridge.cisco.com/en/job/software-engineer-57911) | [Careers](https://careers.cisco.com/global/en/india) |
| Citi | Pune | gcc | [Evidence](https://jobs.citi.com/job/pune/java-full-stack-software-engineer-assistant-vice-president/287/102756321840) | [Careers](https://jobs.citi.com/location/pune/27866/1269750-1264418-1259229/4/3) |
| CLO Virtual Fashion | Bengaluru | product | [Evidence](https://jobs.lever.co/clovirtualfashion/3ea38dd9-ced9-4631-962c-bb9b5dd2cb99) | [Careers](https://jobs.lever.co/clovirtualfashion) |
| Cloudera | Bengaluru | enterprise software | [Evidence](https://www.cloudera.com/about/news-and-blogs/press-releases/2022-04-21-cloudera-unveils-newly-expanded-center-of-excellence-in-bengalur.html) | [Careers](https://www.cloudera.com/careers.html) |
| Cockroach Labs | Bengaluru | enterprise software | [Evidence](https://www.cockroachlabs.com/careers/) | [Careers](https://www.cockroachlabs.com/careers/jobs/) |
| Cohesity | Pune | cybersecurity | [Evidence](https://www.cohesity.com/newsroom/press/cohesity-announces-significant-expansion-in-pune-with-long-term-commitment-to-the-indian-market/) | [Careers](https://www.cohesity.com/careers/open-positions/) |
| Commonwealth Bank | Bengaluru | gcc | [Evidence](https://cba.wd3.myworkdayjobs.com/en-US/CommBank_Careers/job/Bangalore---Manyata-Tech-Park-Road/Senior-Software-Engineer_REQ269044) | [Careers](https://cba.wd3.myworkdayjobs.com/en-US/CommBank_Careers) |
| Commure | Bengaluru | saas | [Evidence](https://jobs.ashbyhq.com/commure/b7f99d0b-e511-41ba-a585-ce636f454e99) | [Careers](https://jobs.ashbyhq.com/commure) |
| Commvault | Pune, Bengaluru | cybersecurity | [Evidence](https://job-boards.greenhouse.io/commvault) | [Careers](https://job-boards.greenhouse.io/commvault) |
| Comscore | Pune | product | [Evidence](https://comscore.wd5.myworkdayjobs.com/external/job/IND---Pune-India/DevOps-Engineer_REQ1757-1) | [Careers](https://comscore.wd5.myworkdayjobs.com/external) |
| Condé Nast | Bengaluru | gcc | [Evidence](https://condenast.wd115.myworkdayjobs.com/en-US/CondeCareers/job/MARKSQUARE-Bengaluru-IN/Software-Engineer-II_R-25421-1) | [Careers](https://condenast.wd115.myworkdayjobs.com/en-US/CondeCareers) |
| ConnectWise | Pune | enterprise software | [Evidence](https://job-boards.greenhouse.io/connectwise) | [Careers](https://job-boards.greenhouse.io/connectwise) |
| Contentstack | Bengaluru | saas | [Evidence](https://www.contentstack.com/company/press/contentstack-expands-in-india-with-new-bangalore-office-doubling-down-on-innovation-and-talent) | [Careers](https://www.contentstack.com/company/careers) |
| Couchbase | Bengaluru | enterprise software | [Evidence](https://www.couchbase.com/press-releases/couchbase-deepens-investments-in-india-with-strategic-move-to-new-state-of-the-art-office/) | [Careers](https://job-boards.greenhouse.io/couchbaseinc) |
| Coupa | Pune | saas | [Evidence](https://jobs.lever.co/coupa/?location=Pune%2C+India) | [Careers](https://jobs.lever.co/coupa) |
| Coupang | Bengaluru | ecommerce | [Evidence](https://www.coupang.jobs/en/jobs/8275808/senior-software-engineer/) | [Careers](https://www.coupang.jobs/en/locations/bengaluru/) |
| Coursera | Pune | product | [Evidence](https://job-boards.greenhouse.io/coursera/jobs/6212857004) | [Careers](https://job-boards.greenhouse.io/coursera) |
| CRED | Bengaluru | fintech | [Evidence](https://jobs.lever.co/cred/?location=bengaluru) | [Careers](https://jobs.lever.co/cred/) |
| CrowdStrike | Pune | cybersecurity | [Evidence](https://crowdstrike.wd5.myworkdayjobs.com/crowdstrikecareers/job/India-Pune/Engineer-II---SIEM-Integrations_R28246) | [Careers](https://crowdstrike.wd5.myworkdayjobs.com/crowdstrikecareers) |
| CUBE | Bengaluru | saas | [Evidence](https://jobs.ashbyhq.com/CUBE/e2d3fa95-2e57-4696-8a0f-5e6739a0b0eb/) | [Careers](https://jobs.ashbyhq.com/CUBE) |
| Cummins | Pune | gcc | [Evidence](https://fa-espx-saasfaprod1.fa.ocs.oraclecloud.com/hcmUI/CandidateExperience/en/sites/CX_1/job/2440748) | [Careers](https://fa-espx-saasfaprod1.fa.ocs.oraclecloud.com/hcmUI/CandidateExperience/en/sites/CX_1/jobs) |
| Dassault Systèmes | Pune | enterprise software | [Evidence](https://www.3ds.com/careers/jobs/software-engineer-java-pune-548157) | [Careers](https://www.3ds.com/careers) |
| Databricks | Bengaluru | enterprise software | [Evidence](https://www.databricks.com/company/careers/engineering---pipeline/sr-software-engineer--databricks-ai-8924868002?gh_jid=8924868002) | [Careers](https://www.databricks.com/company/careers/open-positions) |
| Dell Technologies | Bengaluru | product | [Evidence](https://enterpriseplatform.dell.com/hcmUI/CandidateExperience/en/sites/careers/job/301744) | [Careers](https://jobs.dell.com) |
| Disney | Bengaluru | gcc | [Evidence](https://www.disneycareers.com/en/job/bengaluru/software-engineer-ii/391/103196886944) | [Careers](https://www.disneycareers.com/en) |
| Docusign | Bengaluru | saas | [Evidence](https://careers.docusign.com/careers-home/jobs/30369?lang=en-us) | [Careers](https://careers.docusign.com/careers-home/jobs) |
| Druva | Pune | cybersecurity | [Evidence](https://www.druva.com/why-druva/about/press-releases/druva-expands-rd-footprint-in-india-with-presence-in-hyderabad) | [Careers](https://www.druva.com/why-druva/explore/careers) |
| Dynatrace | Bengaluru | saas | [Evidence](https://www.dynatrace.com/careers/locations/bengaluru/) | [Careers](https://www.dynatrace.com/careers/locations/bengaluru/) |
| EarnIn | Bengaluru | fintech | [Evidence](https://job-boards.greenhouse.io/earnin/jobs/8348302) | [Careers](https://job-boards.greenhouse.io/earnin) |
| Eaton | Pune | gcc | [Evidence](https://www.eaton.com/in/en-us/company/careers/experienced-professionals/emobility.html) | [Careers](https://www.eaton.com/in/en-us/company/careers.html) |
| eBay | Bengaluru | ecommerce | [Evidence](https://jobs.ebayinc.com/us/en/bengaluru) | [Careers](https://jobs.ebayinc.com/us/en/bengaluru) |
| Elsevier | Bengaluru | enterprise software | [Evidence](https://relx.wd3.myworkdayjobs.com/en-US/ElsevierJobs/job/Bengaluru/Senior-Software-Engineer-I_R114491) | [Careers](https://relx.wd3.myworkdayjobs.com/en-US/ElsevierJobs) |
| Ema | Bengaluru | saas | [Evidence](https://jobs.ashbyhq.com/ema/6d5f59a2-68c0-49ea-b575-478f0ae3b75c) | [Careers](https://jobs.ashbyhq.com/ema) |
| Emerson | Pune | gcc | [Evidence](https://hdjq.fa.us2.oraclecloud.com/hcmUI/CandidateExperience/en/sites/CX_1/job/26012037) | [Careers](https://hdjq.fa.us2.oraclecloud.com/hcmUI/CandidateExperience/en/sites/CX_1/jobs) |
| Enterpret | Bengaluru | saas | [Evidence](https://job-boards.greenhouse.io/enterpret) | [Careers](https://job-boards.greenhouse.io/enterpret) |
| Entrata | Pune | saas | [Evidence](https://jobs.lever.co/entrata?location=Pune%2C+India) | [Careers](https://jobs.lever.co/entrata) |
| Equifax | Pune | gcc | [Evidence](https://careers.equifax.com/en/jobs/j00179994/software-engineer-ii/) | [Careers](https://careers.equifax.com/en/locations/pune/) |
| Ericsson | Bengaluru | product | [Evidence](https://jobs.ericsson.com/careers/job/563121777121454?domain=ericsson.com) | [Careers](https://jobs.ericsson.com/) |
| Ethernovia | Pune | product | [Evidence](https://job-boards.greenhouse.io/Ethernovia) | [Careers](https://job-boards.greenhouse.io/ethernovia) |
| Eurofins | Bengaluru | gcc | [Evidence](https://jobs.smartrecruiters.com/Eurofins/744000152589419-software-engineer) | [Careers](https://careers.smartrecruiters.com/Eurofins) |
| Evolent | Pune | gcc | [Evidence](https://evolent.wd1.myworkdayjobs.com/en-US/External/job/Pune/Platform-Engineer_JR-916392) | [Careers](https://evolent.wd1.myworkdayjobs.com/en-US/External) |
| Expedia Group | Bengaluru | ecommerce | [Evidence](https://careers.expediagroup.com/job/senior-software-development-engineer/bangalore-bangalore/R-111146/) | [Careers](https://careers.expediagroup.com/locations/bangalore-india/) |
| Experity | Bengaluru | saas | [Evidence](https://experity.wd108.myworkdayjobs.com/experity_careers/job/Bengaluru-Office/Software-Engineer-II_JR100356) | [Careers](https://experity.wd108.myworkdayjobs.com/experity_careers) |
| Extreme Networks | Pune | product | [Evidence](https://jobs.lever.co/extremenetworks?location=Pune%2C+India) | [Careers](https://jobs.lever.co/extremenetworks) |
| FalconX | Bengaluru | fintech | [Evidence](https://job-boards.greenhouse.io/falconx/jobs/4719876005) | [Careers](https://job-boards.greenhouse.io/falconx) |
| Fictiv | Pune | product | [Evidence](https://www.fictiv.com/articles/fictiv-strengthens-global-presence-and-technology-talent-with-opening-of-new-office-in-pune-india) | [Careers](https://www.fictiv.com/careers) |
| Fidelity Investments | Bengaluru | gcc | [Evidence](https://jobs.fidelity.com/in/jobs/2134762/associate-systems-engineer/) | [Careers](https://jobs.fidelity.com/in/job-categories/technology/) |
| Finastra | Pune, Bengaluru | fintech | [Evidence](https://finastra.wd3.myworkdayjobs.com/FINC/job/Bengaluru/Platform-Engineer_REQ0126_0036128) | [Careers](https://finastra.wd3.myworkdayjobs.com/FINC) |
| First Citizens Bank | Bengaluru | gcc | [Evidence](https://svb.wd5.myworkdayjobs.com/firstcitizensindia/job/Bangalore-India/Software-Engineer-II_23903-2) | [Careers](https://svb.wd5.myworkdayjobs.com/firstcitizensindia) |
| FIS | Pune | fintech | [Evidence](https://fis.wd5.myworkdayjobs.com/en-US/SearchJobs/job/Engineer-II--Software_JR0307626) | [Careers](https://fis.wd5.myworkdayjobs.com/en-US/SearchJobs) |
| Fiserv | Pune | fintech | [Evidence](https://careers.fiserv.com/us/en/job/FFFYJUSR10401215EXTERNALENUS/Advisor-Software-Development-Engineering) | [Careers](https://careers.fiserv.com/us/en) |
| Fivetran | Bengaluru | saas | [Evidence](https://www.fivetran.com/careers) | [Careers](https://www.fivetran.com/careers) |
| Flipkart | Bengaluru | ecommerce | [Evidence](https://www.flipkartcareers.com/jobslist) | [Careers](https://www.flipkartcareers.com/jobslist) |
| FloQast | Pune | saas | [Evidence](https://jobs.lever.co/floqast/?location=Pune) | [Careers](https://jobs.lever.co/floqast) |
| FORVIA | Pune | gcc | [Evidence](https://jobs.faurecia.com/careers/%2A/pune_fce_r_d_in_mh_india?domain=faurecia.com) | [Careers](https://jobs.faurecia.com/careers/%2A/pune_fce_r_d_in_mh_india?domain=faurecia.com) |
| Freshworks | Bengaluru | saas | [Evidence](https://careers.smartrecruiters.com/Freshworks) | [Careers](https://careers.smartrecruiters.com/Freshworks) |
| G2 | Bengaluru | product | [Evidence](https://jobs.ashbyhq.com/G2/c40ad14e-1f6e-4d90-9cb5-598335c54244) | [Careers](https://jobs.ashbyhq.com/G2) |
| Gainsight | Bengaluru | saas | [Evidence](https://jobs.ashbyhq.com/gainsight/d6215748-758c-455a-b8b4-d55b51bc7cca) | [Careers](https://jobs.ashbyhq.com/gainsight) |
| Gameberry Labs | Bengaluru | product | [Evidence](https://gameberrylabs.sensehq.com/careers/jobs/5140) | [Careers](https://gameberrylabs.sensehq.com/careers) |
| GE HealthCare | Bengaluru | gcc | [Evidence](https://careers.gehealthcare.com/global/en/job/GEVGHLGLOBALR4048735EXTERNALENGLOBAL/Software-Engineering-Specialist) | [Careers](https://careers.gehealthcare.com/global/en/) |
| GE Vernova | Bengaluru | gcc | [Evidence](https://gevernova.wd5.myworkdayjobs.com/en-US/Vernova_ExternalSite/job/Bengaluru/Staff--Software-Engineer_R5059640-2) | [Careers](https://gevernova.wd5.myworkdayjobs.com/en-US/Vernova_ExternalSite) |
| Glance | Bengaluru | product | [Evidence](https://glance.com/careers/7213752) | [Careers](https://glance.com/careers) |
| Goldman Sachs | Bengaluru | gcc | [Evidence](https://www.goldmansachs.com/worldwide/india/engineering-careers) | [Careers](https://www.goldmansachs.com/careers) |
| Google | Pune, Bengaluru | product | [Evidence](https://www.google.com/about/careers/applications/jobs/results/123778327126123206-software-engineer-ii-ai-security?location=Pune%2C+India) | [Careers](https://www.google.com/about/careers/applications/jobs/results/) |
| Groww | Bengaluru | fintech | [Evidence](https://job-boards.eu.greenhouse.io/growwreferrals/jobs/4999264101) | [Careers](https://job-boards.eu.greenhouse.io/growwreferrals) |
| HackerOne | Pune | cybersecurity | [Evidence](https://jobs.ashbyhq.com/hackerone/f5f1f2a7-46ee-4f3c-92f6-b82d1df9f888) | [Careers](https://jobs.ashbyhq.com/hackerone) |
| HackerRank | Bengaluru | saas | [Evidence](https://job-boards.greenhouse.io/hackerrank) | [Careers](https://job-boards.greenhouse.io/hackerrank) |
| Haleon | Bengaluru | gcc | [Evidence](https://gsknch.wd3.myworkdayjobs.com/GSKCareers/job/Bengaluru-Campus-31/Senior-Platform-Engineer_547464) | [Careers](https://gsknch.wd3.myworkdayjobs.com/GSKCareers) |
| Harness | Bengaluru | saas | [Evidence](https://www.harness.io/jp/blog/building-the-next-phase-of-harnesss-ai-engineering-organization-in-india) | [Careers](https://www.harness.io/company/careers) |
| HealthEdge | Bengaluru | saas | [Evidence](https://careers.healthedge.com/jobs/6648?lang=en-us) | [Careers](https://careers.healthedge.com/jobs) |
| Hewlett Packard Enterprise | Bengaluru | enterprise software | [Evidence](https://hpe.wd5.myworkdayjobs.com/en-US/ACJobSite/job/Bengaluru-Karntaka-India/Software-Engineer-II_1217744) | [Careers](https://hpe.wd5.myworkdayjobs.com/en-US/ACJobSite) |
| Hitachi Vantara | Bengaluru | enterprise software | [Evidence](https://hitachi.wd1.myworkdayjobs.com/en-us/hitachi/job/deai-hv-in-bengaluru---residency-road/software-engineer-expert_r0132295) | [Careers](https://hitachi.wd1.myworkdayjobs.com/en-us/hitachi) |
| Honeywell | Bengaluru | gcc | [Evidence](https://careers.honeywell.com/en/sites/Honeywell/job/162787/) | [Careers](https://careers.honeywell.com/en/sites/Honeywell/jobs) |
| HSBC | Pune | gcc | [Evidence](https://www.hsbc.com/careers/where-we-hire/india/technology) | [Careers](https://www.hsbc.com/careers/where-we-hire/india/technology) |
| Icertis | Pune | saas | [Evidence](https://iaaviz.fa.ocs.oraclecloud.com/hcmUI/CandidateExperience/en/sites/Jobs-at-Icertis/job/7615) | [Careers](https://iaaviz.fa.ocs.oraclecloud.com/hcmUI/CandidateExperience/en/sites/Jobs-at-Icertis/jobs) |
| IKEA (Ingka Group) | Bengaluru | gcc | [Evidence](https://jobs.ikea.com/en/location/bangalur-jobs/22908/1269750-1267701-1277333/4/1) | [Careers](https://jobs.ikea.com/en/location/bangalur-jobs/22908/1269750-1267701-1277333/4/1) |
| Infineon Technologies | Bengaluru | product | [Evidence](https://www.infineon.com/careers/our-locations/bangalore) | [Careers](https://www.infineon.com/careers/our-locations/bangalore) |
| Informatica | Bengaluru | enterprise software | [Evidence](https://www.informatica.com/about-us/news/news-releases/2024/09/20240924-informatica-marks-20-years-of-excellence-with-ilabs-in-india-enabling-transformative-innovation-in-ai-powered-data-management-solutions.html.html.html.html) | [Careers](https://www.informatica.com/about-us/careers.html) |
| InMobi | Bengaluru | product | [Evidence](https://job-boards.greenhouse.io/inmobi?offices%5B%5D=4955) | [Careers](https://job-boards.greenhouse.io/inmobi) |
| Intuit | Bengaluru | fintech | [Evidence](https://jobs.intuit.com/employment/bengaluru-karnataka-india-software-engineering-jobs/27595/68357/1269750-1267701-1277331-1277333/4) | [Careers](https://jobs.intuit.com) |
| Ivanti | Bengaluru | cybersecurity | [Evidence](https://job-boards.greenhouse.io/a3c41b8b71eff8c4/jobs/7774452003) | [Careers](https://job-boards.greenhouse.io/a3c41b8b71eff8c4) |
| John Deere | Pune | gcc | [Evidence](https://www.deere.co.in/en-in/technology-center-india) | [Careers](https://www.deere.co.in/en-in/technology-center-india) |
| Johnson Controls | Pune | gcc | [Evidence](https://jobs.johnsoncontrols.com/job/WD30280278) | [Careers](https://jobs.johnsoncontrols.com/job-search) |
| JPMorgan Chase | Bengaluru | gcc | [Evidence](https://jpmc.fa.oraclecloud.com/hcmUI/CandidateExperience/en/sites/CX_1001/job/210804303) | [Careers](https://jpmc.fa.oraclecloud.com/hcmUI/CandidateExperience/en/sites/CX_1001/jobs) |
| Juspay | Bengaluru | fintech | [Evidence](https://joinus.juspay.in/?jobId=DEV-BE01) | [Careers](https://joinus.juspay.in) |
| kAIgentic | Bengaluru | startup | [Evidence](https://jobs.ashbyhq.com/kaigentic/dd4ba3f5-b837-4fdf-b70f-2a5314d24375) | [Careers](https://jobs.ashbyhq.com/kaigentic) |
| KRAFTON India | Bengaluru | product | [Evidence](https://job-boards.greenhouse.io/kraftonindia/jobs/8514450002) | [Careers](https://job-boards.greenhouse.io/kraftonindia) |
| Lam Research | Bengaluru | product | [Evidence](https://investor.lamresearch.com/2022-09-15-Lam-Research-Opens-New-State-of-the-Art-Center-for-Engineering-in-Bengaluru%2C-India?asPDF=1) | [Careers](https://careers.lamresearch.com/careers?filter_rmk_country=india&sort_by=timestamp&start=0) |
| Level AI | Bengaluru | saas | [Evidence](https://jobs.lever.co/levelai?location=Bengaluru) | [Careers](https://jobs.lever.co/levelai) |
| Light & Wonder | Pune | product | [Evidence](https://lnw.wd5.myworkdayjobs.com/LightWonderExternalCareers/job/Pune-India/Associate-Back-End-Software-Engineer_R322697) | [Careers](https://lnw.wd5.myworkdayjobs.com/LightWonderExternalCareers) |
| LinkedIn | Bengaluru | product | [Evidence](https://in.linkedin.com/jobs/view/software-engineer-applications-at-linkedin-4494645438) | [Careers](https://careers.linkedin.com/Locations/Bangalore) |
| Litmus | Pune | enterprise software | [Evidence](https://jobs.ashbyhq.com/litmus/1c4a3763-8ac8-4373-b5d0-9c9cbb8c7632) | [Careers](https://jobs.ashbyhq.com/litmus) |
| Locus | Bengaluru | saas | [Evidence](https://locus.freshteam.com/jobs/KKotc237lVRs/svp-engineering) | [Careers](https://locus.freshteam.com/jobs) |
| Lowe's | Bengaluru | gcc | [Evidence](https://talent.lowes.com/in/en/job/JR-02675264/Software-Engineer) | [Careers](https://talent.lowes.com/in/en) |
| LSEG | Bengaluru | gcc | [Evidence](https://www.lseg.com/en/careers/where-we-work/bengaluru-india) | [Careers](https://www.lseg.com/en/careers/where-we-work/bengaluru-india) |
| Madison Logic | Pune | saas | [Evidence](https://job-boards.greenhouse.io/madisonlogicinc/jobs/4205392009) | [Careers](https://job-boards.greenhouse.io/madisonlogicinc) |
| Maersk | Bengaluru | gcc | [Evidence](https://maersk.wd3.myworkdayjobs.com/en-US/Maersk_Careers/job/India-Bengaluru-560064/Software-Engineer_R193468) | [Careers](https://maersk.wd3.myworkdayjobs.com/en-US/Maersk_Careers) |
| MakeMyTrip | Bengaluru | ecommerce | [Evidence](https://careers.makemytrip.com/prod/opportunity/a6113bfa69c7d9/data-engineer) | [Careers](https://careers.makemytrip.com) |
| Marsh | Pune | gcc | [Evidence](https://careers.marsh.com/global/en/job/MAMCGLOBALR370433EXTERNALENGLOBAL/Director-Product-Management) | [Careers](https://careers.marsh.com/global/en) |
| Marvell | Bengaluru | product | [Evidence](https://marvell.wd1.myworkdayjobs.com/en-US/MarvellCareers/job/Senior-Staff-Software-Development-Engineer--C-C----Network-Drivers--Data-plane--Crypto--Compiler-_2602005) | [Careers](https://marvell.wd1.myworkdayjobs.com/en-US/MarvellCareers) |
| MathWorks | Bengaluru | enterprise software | [Evidence](https://in.mathworks.com/company/jobs/opportunities/search?location%5B%5D=IN&page=0) | [Careers](https://in.mathworks.com/company/jobs/opportunities/search?location%5B%5D=IN&page=0) |
| Meesho | Bengaluru | ecommerce | [Evidence](https://www.meesho.io/jobs/open-recruitment) | [Careers](https://www.meesho.io/jobs) |
| Metaforms | Bengaluru | startup | [Evidence](https://www.metaforms.ai/careers) | [Careers](https://jobs.ashbyhq.com/metaforms) |
| Michelin | Pune | gcc | [Evidence](https://michelinhr.wd3.myworkdayjobs.com/michelin/job/Pune/Software-Engineer_R-2026037798-1) | [Careers](https://michelinhr.wd3.myworkdayjobs.com/michelin) |
| Microchip Technology | Bengaluru | product | [Evidence](https://wd5.myworkdaysite.com/recruiting/microchiphr/External/job/India---Bengaluru/Engineer-II-Software-Development_R4560-26-6) | [Careers](https://microchiphr.wd5.myworkdayjobs.com/en-US/External) |
| Micron | Bengaluru | product | [Evidence](https://careers.micron.com/careers/%2A/bengaluru_karnataka_india?domain=micron.com) | [Careers](https://careers.micron.com/careers/%2A/bengaluru_karnataka_india?domain=micron.com) |
| Mindbody | Pune | saas | [Evidence](https://www.mindbodyonline.com/company/press/mindbody-opens-new-office-in-pune) | [Careers](https://www.playlist.com/careers) |
| MiQ | Bengaluru | product | [Evidence](https://miqdigital.wd3.myworkdayjobs.com/en-US/MiQ_Careers/job/Bengaluru/Software-Engineer-II_JR100400) | [Careers](https://miqdigital.wd3.myworkdayjobs.com/en-US/MiQ_Careers) |
| MoEngage | Bengaluru | saas | [Evidence](https://moengage.hire.trakstar.com/jobs) | [Careers](https://moengage.hire.trakstar.com/jobs) |
| MongoDB | Bengaluru | enterprise software | [Evidence](https://www.mongodb.com/careers/jobs/8178900) | [Careers](https://www.mongodb.com/company/careers/see-jobs) |
| Moody's | Bengaluru | gcc | [Evidence](https://careers.moodys.com/en/job/bengaluru/senior-software-engineer/49841/103367556640) | [Careers](https://careers.moodys.com/en/location/bengaluru-karnataka-india-jobs/49841/1269750-1267701-1277333/4) |
| Morgan Stanley | Bengaluru | gcc | [Evidence](https://ms.wd5.myworkdayjobs.com/External/job/Bengaluru-India/Backend-Developer---Associate--Software-Engineering_PT-JR035169) | [Careers](https://ms.wd5.myworkdayjobs.com/en-US/External) |
| Motive | Bengaluru | saas | [Evidence](https://job-boards.greenhouse.io/gomotive/jobs/8905066002) | [Careers](https://job-boards.greenhouse.io/gomotive) |
| MSCI | Pune | fintech | [Evidence](https://careers.msci.com/job/technology/pune/ai-engineer/2026-5929) | [Careers](https://careers.msci.com) |
| Nasdaq | Bengaluru | gcc | [Evidence](https://nasdaq.wd1.myworkdayjobs.com/en-US/Global_External_Site/job/Software-Developer-Specialist----Java-Backend_R0026142) | [Careers](https://nasdaq.wd1.myworkdayjobs.com/en-US/Global_External_Site) |
| NatWest Group | Bengaluru | gcc | [Evidence](https://jobs.natwestgroup.com/pages/bengaluru?userlocation=in) | [Careers](https://jobs.natwestgroup.com/pages/bengaluru) |
| NetApp | Bengaluru | enterprise software | [Evidence](https://careers.netapp.com/en/job/bengaluru/software-engineer/27600/103547520896) | [Careers](https://careers.netapp.com/) |
| Netradyne | Bengaluru | product | [Evidence](https://www.netradyne.com/in/company/careers) | [Careers](https://www.netradyne.com/in/company/careers) |
| New Relic | Bengaluru | saas | [Evidence](https://newrelic.com/careers) | [Careers](https://newrelic.com/careers) |
| Nightfall AI | Bengaluru | cybersecurity | [Evidence](https://jobs.ashbyhq.com/nightfall-ai/e52933cf-a0e5-4158-95e2-6d8f2b32ae8f) | [Careers](https://jobs.ashbyhq.com/nightfall-ai) |
| Nokia | Bengaluru | product | [Evidence](https://www.nokia.com/bell-labs/about/locations/bengaluru-india/) | [Careers](https://www.nokia.com/about-us/careers/) |
| NXP Semiconductors | Bengaluru | product | [Evidence](https://www.nxp.com/company/about-nxp/worldwide-locations/india%3AINDIA) | [Careers](https://www.nxp.com/company/about-nxp/careers-at-nxp:CAREERS) |
| Observe.AI | Bengaluru | saas | [Evidence](https://www.observe.ai/careers) | [Careers](https://www.observe.ai/careers) |
| Okta | Bengaluru | cybersecurity | [Evidence](https://www.okta.com/en-in/company/bengaluru-office/) | [Careers](https://www.okta.com/company/careers/job-listing/?location=5997) |
| Omnissa | Bengaluru | enterprise software | [Evidence](https://omnissa.wd501.myworkdayjobs.com/en-US/Omnissa_External_Career_Site/job/Bengaluru-India/Software-Engineer--Backend-Engineer-_R-101340) | [Careers](https://omnissa.wd501.myworkdayjobs.com/en-US/Omnissa_External_Career_Site) |
| Onit | Pune | saas | [Evidence](https://jobs.lever.co/onit/?location=Pune%2C+Maharashtra) | [Careers](https://jobs.lever.co/onit) |
| Ontic | Pune | saas | [Evidence](https://jobs.ashbyhq.com/Ontic/0426253f-e03c-4d57-be4c-ea02fdab7097) | [Careers](https://jobs.ashbyhq.com/Ontic) |
| OpenFX | Bengaluru | fintech | [Evidence](https://job-boards.greenhouse.io/openfx) | [Careers](https://job-boards.greenhouse.io/openfx) |
| OpenGov | Pune | saas | [Evidence](https://opengov.com/careers/) | [Careers](https://jobs.ashbyhq.com/opengov) |
| OpenText | Bengaluru | enterprise software | [Evidence](https://careers.opentext.com/us/en/job/51968/Software-Engineer) | [Careers](https://careers.opentext.com/us/en/) |
| Oracle | Bengaluru | enterprise software | [Evidence](https://eeho.fa.us2.oraclecloud.com/hcmUI/CandidateExperience/en/sites/CX_45001/job/348295) | [Careers](https://eeho.fa.us2.oraclecloud.com/hcmUI/CandidateExperience/en/sites/CX_45001/jobs) |
| Palo Alto Networks | Bengaluru | cybersecurity | [Evidence](https://jobs.paloaltonetworks.com/en/location/bengaluru-jobs/47263/1269750-1267701-1277333/4) | [Careers](https://jobs.paloaltonetworks.com/en/india/) |
| Parspec | Bengaluru | saas | [Evidence](https://jobs.ashbyhq.com/parspec/33854703-7d89-4bf1-9a08-9555f22cd21b) | [Careers](https://jobs.ashbyhq.com/parspec) |
| Paylocity | Bengaluru | saas | [Evidence](https://www.paylocity.com/company/careers/international/india/) | [Careers](https://www.paylocity.com/company/careers/international/india/) |
| PayPal | Bengaluru | fintech | [Evidence](https://careers.pypl.com/locations/india/) | [Careers](https://careers.pypl.com/locations/india/) |
| Paytm | Bengaluru | fintech | [Evidence](https://jobs.lever.co/paytm?location=Bengaluru%2C+Karnataka) | [Careers](https://jobs.lever.co/paytm) |
| PayU | Bengaluru | fintech | [Evidence](https://careers.payu.in/PayU/job/Bengaluru-Software-Engineer/53362180/) | [Careers](https://careers.payu.in) |
| Perforce | Pune | enterprise software | [Evidence](https://jobs.lever.co/perforce?location=Pune%2C+Maharashtra) | [Careers](https://jobs.lever.co/perforce) |
| Philips | Bengaluru | gcc | [Evidence](https://philips.wd3.myworkdayjobs.com/jobs-and-careers/job/Bangalore/Software-Engineer-II_585843) | [Careers](https://philips.wd3.myworkdayjobs.com/jobs-and-careers) |
| Ping Identity | Bengaluru | cybersecurity | [Evidence](https://www.pingidentity.com/en/company/careers/careers-listings.html) | [Careers](https://job-boards.greenhouse.io/pingidentity) |
| Postman | Bengaluru | saas | [Evidence](https://job-boards.greenhouse.io/postman/?pm_job_position=4275131003) | [Careers](https://job-boards.greenhouse.io/postman/) |
| Progress Software | Bengaluru | enterprise software | [Evidence](https://investors.progress.com/news-releases/news-release-details/progress-software-expands-ai-and-workforce-operations-india-new) | [Careers](https://www.progress.com/company/careers?category=Software+Engineering&location=IND) |
| Proofpoint | Bengaluru | cybersecurity | [Evidence](https://proofpoint.wd5.myworkdayjobs.com/ProofpointCareers/job/Bengaluru-India---Remote/QA-Engineer_R14261) | [Careers](https://proofpoint.wd5.myworkdayjobs.com/ProofpointCareers) |
| PTC | Pune | enterprise software | [Evidence](https://ptc.wd1.myworkdayjobs.com/PTC/job/Pune-India/Software-Specialist_JR113046) | [Careers](https://ptc.wd1.myworkdayjobs.com/PTC) |
| Qualys | Pune | cybersecurity | [Evidence](https://qualys.wd5.myworkdayjobs.com/en-US/Careers/job/Pune/Software-Engineer_R0005062) | [Careers](https://qualys.wd5.myworkdayjobs.com/en-US/Careers) |
| Rambus | Bengaluru | product | [Evidence](https://careers-rambus.icims.com/jobs/22924/mts-logic-design/job) | [Careers](https://careers-rambus.icims.com/jobs/search) |
| Rapid7 | Pune | cybersecurity | [Evidence](https://careers.rapid7.com/jobs/senior-software-engineer-devops-sre-pune-india) | [Careers](https://careers.rapid7.com/rapid7-pune) |
| Razorpay | Bengaluru | fintech | [Evidence](https://job-boards.greenhouse.io/razorpaysoftwareprivatelimited?query=Bengaluru) | [Careers](https://job-boards.greenhouse.io/razorpaysoftwareprivatelimited) |
| Red Hat | Pune | enterprise software | [Evidence](https://redhat.wd5.myworkdayjobs.com/en-US/Jobs/job/Pune/Senior-Software-Engineer_R-057010-1) | [Careers](https://redhat.wd5.myworkdayjobs.com/en-US/Jobs) |
| Renesas | Bengaluru | product | [Evidence](https://jobs.smartrecruiters.com/renesaselectronics/129b32fa-1099-4eaf-a435-89fa3f8e7091) | [Careers](https://careers.smartrecruiters.com/RenesasElectronics) |
| ResMed | Bengaluru | gcc | [Evidence](https://resmed.wd3.myworkdayjobs.com/en-US/resmed_external_careers/job/Bangalore-India/Data-Engineering-Manager_JR_056016) | [Careers](https://resmed.wd3.myworkdayjobs.com/en-US/resmed_external_careers) |
| RingCentral | Bengaluru | saas | [Evidence](https://ringcentral.wd1.myworkdayjobs.com/en-US/RingCentral_Careers/job/Bangalore-India/Senior-IT-Infrastructure---Systems-Engineering---AWS_R078700) | [Careers](https://ringcentral.wd1.myworkdayjobs.com/en-US/RingCentral_Careers) |
| Rippling | Bengaluru | saas | [Evidence](https://ats.rippling.com/rippling/jobs/c42ff09d-bc37-48c9-995b-1685d8d61f46) | [Careers](https://www.rippling.com/en-IN/careers/open-roles) |
| Rocket Software | Pune | enterprise software | [Evidence](https://rocket.wd5.myworkdayjobs.com/en-US/rocket_careers/job/Pune-India/Principal-Software-Engineer_R2026-6613) | [Careers](https://rocket.wd5.myworkdayjobs.com/en-US/rocket_careers) |
| Rockwell Automation | Pune | gcc | [Evidence](https://rockwellautomation.wd1.myworkdayjobs.com/en-US/External_Rockwell_Automation/job/Software-Engineer---DevOps_R26-5214) | [Careers](https://rockwellautomation.wd1.myworkdayjobs.com/en-US/External_Rockwell_Automation) |
| Rubrik | Bengaluru | cybersecurity | [Evidence](https://www.rubrik.com/company/careers/departments/engineering) | [Careers](https://www.rubrik.com/company/careers) |
| Sabre | Bengaluru | enterprise software | [Evidence](https://sabre.wd1.myworkdayjobs.com/SabreJobs/job/Bengaluru-Karnataka-India/Senior-Software-Engineer_JR108684) | [Careers](https://sabre.wd1.myworkdayjobs.com/SabreJobs) |
| SailPoint | Pune | cybersecurity | [Evidence](https://sailpoint.wd1.myworkdayjobs.com/en-US/SailPoint/job/Pune-India/Sr-Staff-Software-Engineer_R014300) | [Careers](https://sailpoint.wd1.myworkdayjobs.com/en-US/SailPoint) |
| Samsara | Bengaluru | saas | [Evidence](https://www.samsara.com/company/careers/roles/7266287) | [Careers](https://www.samsara.com/company/careers/roles?locations=Bengaluru%2C+India) |
| Sandisk | Bengaluru | product | [Evidence](https://jobs.smartrecruiters.com/Sandisk/744000117569487-senior-engineer-software-development-engineering-apps-) | [Careers](https://careers.smartrecruiters.com/Sandisk) |
| SAP | Pune, Bengaluru | enterprise software | [Evidence](https://www.sap.com/india/about/labs-india.html) | [Careers](https://jobs.sap.com/en/) |
| Sardine | Pune, Bengaluru | fintech | [Evidence](https://jobs.ashbyhq.com/sardine/122f0715-0d0a-42b3-94f5-0a59d4169d69/) | [Careers](https://jobs.ashbyhq.com/sardine) |
| Sarvam AI | Bengaluru | product | [Evidence](https://www.sarvam.ai/careers) | [Careers](https://jobs.ashbyhq.com/sarvam) |
| SAS | Pune | enterprise software | [Evidence](https://www.sas.com/en_in/careers.html) | [Careers](https://www.sas.com/en_in/careers.html) |
| Schaeffler | Pune | gcc | [Evidence](https://jobs.schaeffler.com/job/Pune-Fullstack-Developer-412106/1460503033/) | [Careers](https://jobs.schaeffler.com/go/Engineering/4425701/) |
| Schneider Electric | Bengaluru | gcc | [Evidence](https://careers.se.com/jobs/138257?lang=en-us) | [Careers](https://careers.se.com/jobs) |
| Scopely | Bengaluru | product | [Evidence](https://job-boards.greenhouse.io/scopely/jobs/5347395008) | [Careers](https://job-boards.greenhouse.io/scopely) |
| Sensata Technologies | Pune | gcc | [Evidence](https://sensata.wd1.myworkdayjobs.com/it-IT/sensata-careers/job/Pune-India/Senior-Firmware-Engineer_IRC97916) | [Careers](https://sensata.wd1.myworkdayjobs.com/it-IT/sensata-careers) |
| SentiLink | Bengaluru | fintech | [Evidence](https://jobs.ashbyhq.com/sentilink/b4d3c23a-0b75-4749-ad5d-ef243d38a298) | [Careers](https://jobs.ashbyhq.com/sentilink) |
| SentinelOne | Bengaluru | cybersecurity | [Evidence](https://www.sentinelone.com/jobs/) | [Careers](https://www.sentinelone.com/jobs/) |
| ServiceNow | Bengaluru | saas | [Evidence](https://careers.servicenow.com/locations/apj/india/) | [Careers](https://careers.servicenow.com/jobs/?location=Bangalore) |
| Showpad | Pune | saas | [Evidence](https://www.showpad.com/careers) | [Careers](https://job-boards.greenhouse.io/showpad) |
| Siemens Digital Industries Software | Pune | enterprise software | [Evidence](https://jobs.sw.siemens.com/pune-ind/software-engineer-teamcenter-simulation-data-management/1498F2B474F442B6BFBA6719B318C442/job/) | [Careers](https://jobs.sw.siemens.com) |
| Siemens Healthineers | Bengaluru | gcc | [Evidence](https://careers.siemens-healthineers.com/global/en/job/P-100197/Software-Developer-C-Net-Angular) | [Careers](https://careers.siemens-healthineers.com/global/en/search-results) |
| SiteMinder | Pune | saas | [Evidence](https://jobs.ashbyhq.com/siteminder/d6180d64-c6a6-48b4-8956-87939b5c33a5/) | [Careers](https://jobs.ashbyhq.com/siteminder) |
| Skillz | Bengaluru | product | [Evidence](https://job-boards.greenhouse.io/skillzinc/jobs/8382212) | [Careers](https://job-boards.greenhouse.io/skillzinc) |
| Slice | Bengaluru | fintech | [Evidence](https://careers.kula.ai/slice/50595-sde-2-data-platform?jobs=true) | [Careers](https://careers.kula.ai/slice?jobs=true) |
| Smallest.ai | Bengaluru | startup | [Evidence](https://jobs.ashbyhq.com/smallest/41abc8aa-1f14-4bf2-93b5-9cd55d220886) | [Careers](https://jobs.ashbyhq.com/smallest) |
| Smarsh | Bengaluru | saas | [Evidence](https://jobs.lever.co/smarsh?location=India+-+Bengaluru) | [Careers](https://jobs.lever.co/smarsh) |
| Snowflake | Pune | enterprise software | [Evidence](https://careers.snowflake.com/us/en/pune) | [Careers](https://careers.snowflake.com/us/en/pune) |
| Société Générale | Bengaluru | gcc | [Evidence](https://careers.societegenerale.com/en/job-offers/software-engineer-java-26000GWM-en) | [Careers](https://careers.societegenerale.com/en) |
| SonicWall | Pune | cybersecurity | [Evidence](https://job-boards.greenhouse.io/sonicwall?offices%5B%5D=27189) | [Careers](https://job-boards.greenhouse.io/sonicwall) |
| SPAN | Bengaluru | product | [Evidence](https://jobs.ashbyhq.com/span/67453505-6717-4eb4-aad7-791470a01198) | [Careers](https://jobs.ashbyhq.com/span) |
| SpotDraft | Bengaluru | saas | [Evidence](https://www.spotdraft.com/careers) | [Careers](https://jobs.ashbyhq.com/spotdraft) |
| Sprinto | Bengaluru | saas | [Evidence](https://jobs.lever.co/Sprinto/?location=Bengaluru) | [Careers](https://jobs.lever.co/Sprinto) |
| State Street | Bengaluru | gcc | [Evidence](https://statestreet.wd1.myworkdayjobs.com/en-US/Global/job/Full-Stack-Engineer---Senior-Associate_R-795635) | [Careers](https://statestreet.wd1.myworkdayjobs.com/en-US/Global) |
| Stryker | Bengaluru | gcc | [Evidence](https://stryker.wd1.myworkdayjobs.com/StrykerCareers/job/Bengaluru-India/Staff-Engineer---Full-Stack_R573447) | [Careers](https://stryker.wd1.myworkdayjobs.com/StrykerCareers) |
| SuperGaming | Pune | startup | [Evidence](https://www.supergaming.com/careers) | [Careers](https://www.supergaming.com/careers) |
| SurveyMonkey | Bengaluru | saas | [Evidence](https://www.surveymonkey.com/careers/office/bengaluru/) | [Careers](https://jobs.ashbyhq.com/surveymonkey) |
| Swiggy | Bengaluru | ecommerce | [Evidence](https://careers.swiggy.in/explore-jobs) | [Careers](https://careers.swiggy.in/explore-jobs) |
| Synopsys | Bengaluru | enterprise software | [Evidence](https://careers.synopsys.com/job/bengaluru/software-engineering-engineer/44408/103430050048) | [Careers](https://careers.synopsys.com/india) |
| Target | Bengaluru | gcc | [Evidence](https://corporate.target.com/jobs/w65/65/lead-engineer-target-india) | [Careers](https://indiajobs.target.com/location/bengaluru-jobs/1118/1269750-1267701-1277333/4/4) |
| Telstra | Bengaluru | gcc | [Evidence](https://telstra.wd3.myworkdayjobs.com/tls-careers/job/Bengaluru-Karnataka/Software-Engineer-II---Full-Stack---Java--React_JR-10175025-1) | [Careers](https://telstra.wd3.myworkdayjobs.com/tls-careers) |
| Teradata | Pune, Bengaluru | enterprise software | [Evidence](https://careers.teradata.com/jobs/220605/staff-software-engineer) | [Careers](https://careers.teradata.com/) |
| Tesco | Bengaluru | gcc | [Evidence](https://www.tesco.com/careers/en-IN/india/meet-the-team) | [Careers](https://www.tesco.com/careers/en-IN/india/meet-the-team) |
| Thomson Reuters | Bengaluru | product | [Evidence](https://thomsonreuters.wd5.myworkdayjobs.com/en-US/External_Career_Site/job/India-Bengaluru-Karnataka/Software-Engineer_JREQ204702) | [Careers](https://thomsonreuters.wd5.myworkdayjobs.com/en-US/External_Career_Site) |
| TomTom | Pune | product | [Evidence](https://www.tomtom.com/newsroom/press-releases/general/234694914/tomtom-unveils-a-new-world-class-office-space-in-pune//) | [Careers](https://www.tomtom.com/careers/offices/pune/) |
| Tracxn | Bengaluru | saas | [Evidence](https://w.tracxn.com/careers) | [Careers](https://w.tracxn.com/careers) |
| TransUnion | Pune | gcc | [Evidence](https://transunion.wd5.myworkdayjobs.com/en-GB/TransUnion/job/Pune/Senior-Software-Developer_19040915) | [Careers](https://transunion.wd5.myworkdayjobs.com/en-GB/TransUnion) |
| TSYS | Pune | fintech | [Evidence](https://tsys.wd1.myworkdayjobs.com/tsys/job/PUNE--INDIA/Sr-Associate-Software-Engineer_R0077582) | [Careers](https://tsys.wd1.myworkdayjobs.com/tsys) |
| Twilio | Bengaluru | saas | [Evidence](https://www.twilio.com/en-us/blog/company/inside-twilio/research-and-development-in-bengaluru) | [Careers](https://www.twilio.com/en-us/careers) |
| Uber | Bengaluru | product | [Evidence](https://jobs.uber.com/en/jobs/304920/) | [Careers](https://jobs.uber.com/en/locations/bengaluru/) |
| Ubisoft | Pune | product | [Evidence](https://www.ubisoft.com/en-us/company/careers/locations/pune) | [Careers](https://www.ubisoft.com/en-us/company/careers/locations/pune) |
| UBS | Pune | gcc | [Evidence](https://jobs.ubs.com/TGnewUI/Search/home/HomeWithPreLoad?LinkID=14983&PageType=searchResults&SearchType=linkquery&partnerid=25008&siteid=5012) | [Careers](https://www.ubs.com/global/en/careers/about-us/locations/india.html) |
| UKG | Pune | enterprise software | [Evidence](https://www.ukg.com/company/careers/featured-locations/india) | [Careers](https://apply.ukg.com/careers?location=India) |
| Valeo | Pune | gcc | [Evidence](https://valeo.wd3.myworkdayjobs.com/en-US/valeo_jobs/job/Pune/Junior-System-Engineer--Engineer---M-F-D_REQ2026071856) | [Careers](https://valeo.wd3.myworkdayjobs.com/en-US/valeo_jobs) |
| Vanderlande | Pune | enterprise software | [Evidence](https://careers.vanderlande.com/all-jobs/software-engineer-jr38056/) | [Careers](https://careers.vanderlande.com) |
| Veeam | Pune | cybersecurity | [Evidence](https://careers.veeam.com/en/job/pune/senior-software-engineer/22681/103373100448) | [Careers](https://careers.veeam.com/pune) |
| Vendavo | Bengaluru | enterprise software | [Evidence](https://jobs.lever.co/vendavo?location=Bengaluru%2C+IN) | [Careers](https://jobs.lever.co/vendavo) |
| Verantos | Pune | saas | [Evidence](https://job-boards.greenhouse.io/verantos/jobs/6132688004) | [Careers](https://job-boards.greenhouse.io/verantos) |
| Verifone | Bengaluru | fintech | [Evidence](https://job-boards.greenhouse.io/verifone/jobs/7615010003) | [Careers](https://job-boards.greenhouse.io/verifone) |
| Visa | Bengaluru | fintech | [Evidence](https://visa.wd5.myworkdayjobs.com/Visa/job/IN---Bengaluru-India/Software-Engineer_REF083462W) | [Careers](https://visa.wd5.myworkdayjobs.com/Visa) |
| Vodafone (VOIS) | Pune | gcc | [Evidence](https://jobs.vodafone.com/careers/apply?pid=563018698416582) | [Careers](https://jobs.vodafone.com/careers?domain=vodafone.com&filter_include_remote=1&location=india&sort_by=timestamp&start=0) |
| Vonage | Bengaluru | saas | [Evidence](https://job-boards.greenhouse.io/vonage?offices%5B%5D=4044004002) | [Careers](https://job-boards.greenhouse.io/vonage) |
| Walmart Global Tech | Bengaluru | gcc | [Evidence](https://walmart.wd504.myworkdayjobs.com/en-US/WalmartExternal/job/DISTINGUISHED--SOFTWARE-ENGINEER_R-2657165-1) | [Careers](https://walmart.wd504.myworkdayjobs.com/en-US/WalmartExternal) |
| Wayfair | Bengaluru | ecommerce | [Evidence](https://www.wayfair.com/careers/job/software-engineer-ii--platforms/2-21717) | [Careers](https://www.wayfair.com/careers) |
| Wells Fargo | Bengaluru | gcc | [Evidence](https://wf.wd1.myworkdayjobs.com/WellsFargoJobs/job/Bengaluru-India/Software-Engineer---ETL-Developer_R-568061-1) | [Careers](https://wf.wd1.myworkdayjobs.com/WellsFargoJobs) |
| Western Digital | Bengaluru | product | [Evidence](https://jobs.smartrecruiters.com/WesternDigital/744000163989839) | [Careers](https://careers.smartrecruiters.com/WesternDigital) |
| Whatfix | Bengaluru | saas | [Evidence](https://whatfix101.hire.trakstar.com/jobs/fk0xpne/) | [Careers](https://whatfix101.hire.trakstar.com/) |
| Workday | Pune | enterprise software | [Evidence](https://workday.wd5.myworkdayjobs.com/Workday/job/INDPune/Sr-Manager--Software-Development-Engineering--Workday-Community_JR-0109125) | [Careers](https://workday.wd5.myworkdayjobs.com/Workday) |
| Worldpay | Pune | fintech | [Evidence](https://worldpay.wd5.myworkdayjobs.com/en-US/Worldpay_External_Careers_Site/job/Java-Backend-Developer-Java-Spring-Boot--SQL---4-6-Years---Pune_JR0610439) | [Careers](https://worldpay.wd5.myworkdayjobs.com/en-US/Worldpay_External_Careers_Site) |
| Yugabyte | Bengaluru, Pune | enterprise software | [Evidence](https://www.yugabyte.com/careers/) | [Careers](https://www.yugabyte.com/careers/) |
| Zebra Technologies | Bengaluru | product | [Evidence](https://zebra.wd501.myworkdayjobs.com/Zebra_careers/job/Bengaluru-India/Software-Engineer-I_JR101990) | [Careers](https://zebra.wd501.myworkdayjobs.com/Zebra_careers) |
| Zeta | Bengaluru | fintech | [Evidence](https://jobs.lever.co/zeta?location=Bangalore+-+DD) | [Careers](https://jobs.lever.co/zeta) |
| Zeta Global | Bengaluru | saas | [Evidence](https://job-boards.greenhouse.io/zetaglobal) | [Careers](https://job-boards.greenhouse.io/zetaglobal) |
| ZF Group | Pune, Bengaluru | gcc | [Evidence](https://jobs.zf.com/job/Pune-Senior-Data-Platform-%26-Analytics-Engineer-MH-410501/1455912633/) | [Careers](https://jobs.zf.com) |
| Zocdoc | Pune | product | [Evidence](https://www.zocdoc.com/about/careers-list/) | [Careers](https://job-boards.greenhouse.io/zocdoc) |
| Zoom | Bengaluru | saas | [Evidence](https://www.careers.zoom.us/job-details/principal-security-engineer-in-cyber-security-risk-jobs-1794619) | [Careers](https://careers.zoom.us/jobs/search) |
| Zynga | Bengaluru | product | [Evidence](https://job-boards.greenhouse.io/zyngacareers?offices%5B%5D=4003580004) | [Careers](https://job-boards.greenhouse.io/zyngacareers) |
