# Gmail job alerts

JobRadar uses Gmail read-only OAuth for one dedicated label. Gmail grants read access at the mailbox level, so the label and sender restrictions are enforced by JobRadar. Use a separate mailbox for job alerts if you want mailbox-level isolation from personal email. The program lists only the configured user label, confirms label membership and the sender before downloading a body, checks the label again on the body response, and ignores attachments and forwarded message attachments. A sender check limits accidental ingestion. It does not authenticate the contents of an email, so only independently verified official links can create job rows. [Gmail scopes](https://developers.google.com/workspace/gmail/api/auth/scopes) · [Label filtering](https://developers.google.com/workspace/gmail/api/reference/rest/v1/users.messages/list)

## One-time Google setup

1. In Google Cloud Console create or select a project for your own use. Enable only the Gmail API for this feature. Use Standard Tier and leave paid billing or quota upgrades disabled.
2. In Google Auth Platform configure the OAuth audience. Use Personal mode when available for the mailbox owner, or Internal if you already use an eligible Workspace organization and its administrator permits it. For a personal External deployment, confirm Google's personal or limited-audience exemption applies and use **In production** before issuing the token. External **Testing** is suitable for a short trial. Gmail-scoped refresh tokens issued in External Testing expire after seven days, so reauthorize after moving out of Testing. If access requires restricted-scope verification or a paid assessment for your deployment, leave Gmail ingestion disabled until you have a permitted zero-cost configuration. [Google verification exceptions](https://support.google.com/cloud/answer/13464323?hl=en) · [Refresh token expiration](https://developers.google.com/identity/protocols/oauth2#expiration)
3. Configure the consent screen to request only `https://www.googleapis.com/auth/gmail.readonly`. Create an OAuth client of type **Desktop app** and download its client JSON outside the repository. Desktop OAuth uses a local loopback redirect. The browser consent runs once on your computer. [Desktop OAuth flow](https://developers.google.com/identity/protocols/oauth2/native-app)
4. With JobRadar installed in a local virtual environment, install the free setup helper and run the script. Use actual local paths and a new private output file.

   ```sh
   python -m pip install -e .
   python -m pip install 'google-auth-oauthlib>=1.2,<2'
   mkdir -p "$HOME/.config/jobradar"
   chmod 700 "$HOME/.config/jobradar"
   python scripts/gmail_oauth_setup.py "$HOME/Downloads/jobradar-desktop-client.json" "$HOME/.config/jobradar/gmail-oauth.json"
   ```

5. Set these GitHub repository secrets under **Settings → Secrets and variables → Actions**. Keep the OAuth JSON outside the repository. With GitHub CLI authenticated, it can be uploaded directly from the private file.

   ```sh
   gh secret set GMAIL_OAUTH_JSON < "$HOME/.config/jobradar/gmail-oauth.json"
   gh secret set GMAIL_ALERT_LABEL --body 'JobRadar Alerts'
   ```

   The label name is case-sensitive. Optionally set `GMAIL_ALERT_SENDERS` to a comma-separated list of additional exact sender addresses or domains. Use addresses copied from subscribed employer alerts. The workflow also uses the existing Google Sheets credentials and, for write-enabled runs, the existing Telegram credentials.

6. In Gmail create the **JobRadar Alerts** user label. Create sender and subject filters for the job alerts you chose to receive, and apply only this label to matching alerts. For the first test, label several recent alerts manually, including one official employer alert with a direct vacancy URL if available. JobRadar's built-in sender domains cover LinkedIn, Naukri, Indeed and common Workday senders. Add an actual employer sender to the optional allowlist when it uses another domain. Google can revoke refresh tokens after account changes, inactivity, explicit revocation, or policy changes. If the workflow reports OAuth HTTP 400 or 401, check the consent project and regenerate and replace the secret. [OAuth refresh lifecycle](https://developers.google.com/identity/protocols/oauth2#expiration)

Google announced changes to Gmail API tier quotas and billing on April 1, 2027. Keep the project on Standard Tier, confirm its applicable quota before changing polling frequency, and let rate-limited batches defer. Each invocation bounds message count and Gmail result pages. It does not require a paid service. [Current Gmail API quotas](https://developers.google.com/workspace/gmail/api/guides/quotas)

## Manual validation and storage

After reviewing and pushing the changes, dispatch **Actions → Validate Gmail alert acquisition → Run workflow** with **write_opportunities** off. This refreshes OAuth, looks up the label, reads the production registry, parses eligible messages, and validates allowed official vacancy links. It leaves Sheets and Telegram untouched. Look at `Coverage Metrics.gmail` for message counts, submitted links, independently verified vacancies, duplicates, unresolved links, and alerts missing a reported date. Standard coverage includes eligibility and unknown employer publication dates. Successful OAuth and an empty batch can establish connectivity only. Actual acquisition requires a run that reports verified vacancies. Actual insertion requires an explicitly write-enabled run.

A write-enabled run initializes missing Gmail worksheets, then writes jobs through the existing opportunity and notification queue. **Email Alert Leads** stores the provider, normalized vacancy link and limited sanitized alert fields. **Gmail Checkpoints** stores hashes and outcomes, without message bodies, subject lines, or sender addresses. Keep the spreadsheet private. Job rows and their pending notifications are committed before advancing email checkpoints. An interrupted run can reread an alert and retry without inserting the same job or lead twice. Transient official-link failures are retried up to three processing attempts. Budget deferrals remain pending. The scanner searches the latest 30 days, up to 20 listing pages, 30 messages, and 150 accepted links per invocation. Dense labels can require successive manual runs and older alerts can fall outside the scan window.

HTML links and plaintext job URLs are parsed without rendering scripts, fetching images or opening tracking links. Field extraction uses recognizable titles and explicit fields when available. JobRadar keeps provider-specific links for LinkedIn, Naukri and Indeed as unresolved leads. Workday links remain leads and do not trigger CXS requests. Registered employer links may be independently verified by Greenhouse or Lever detail endpoints or a permitted structured official page. Observed alert metadata is separate from the official vacancy record. Actual employer publication dates retain their existing handling, and the email date never counts as publication evidence.

## Curated activation and Baxter

The existing manual **Activate curated Indian employers** workflow runs resumable batches over the 305 records. A first supported-board attempt is required before automated registry growth resumes. Budget deferrals do not complete that first attempt. Gmail itself does not add employers. Baxter's verified public employer careers site is `https://jobs.baxter.com/en`. The next explicit activation can repair an existing malformed inactive Baxter Workday row to that careers site through exact corporate-domain reconciliation. It does not create a second Baxter company, mark the route validated, or query CXS. [Baxter careers evidence](https://jobs.baxter.com/en/search-jobs/bangalore/152/1/1)
