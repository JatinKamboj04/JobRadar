"""Google Sheets storage. All data writes use explicit cell types."""

import json
import random
import time
from itertools import groupby

JOBS = "Job Opportunities"
COMPANIES = "Company Registry"
CONFIG = "Configuration"
LOGS = "Execution Logs"
QUEUE = "Notification Queue"
STATE = "Monitoring State"
EMAIL_STATE = "Gmail Checkpoints"
EMAIL_LEADS = "Email Alert Leads"

HEADERS = {
    JOBS: "Job ID|Company|Job Title|Location|Work Mode|Remote Eligibility|Experience Required|Job Posted Date|Job First Detected|Job Added Date|Company Added Date|Match Score|Priority|Matching Skills|Missing Skills|Match Explanation|Official Apply Link|Source URL|ATS Platform|Job Status|Last Verified|Application Status|Applied Date|Referral Status|Notes|Freshness",
    COMPANIES: "Company ID|Company Name|Official Website|Career Page|ATS Platform|ATS Endpoint|Company Type|Discovery Source|Discovery Confidence|Company Added Date|Last Scanned|Next Scan|Active Jobs|Consecutive Failures|Monitoring Status|Last Error|Last Closure Verification|Geography|Classification Confidence|Monitoring Tier|Discovery Evidence|Classification Review|Detail Cursor|Last Resolution Attempt|India Engineering Locations|Employer Verification|India Remote Evidence",
    CONFIG: "Key|JSON Value",
    LOGS: "Execution ID|Started|Finished|Duration Seconds|Companies Discovered|Companies Scanned|Jobs Fetched|Eligible Jobs|New Jobs|Duplicates|Errors|Notification Status|Coverage Metrics",
    QUEUE: "Batch ID|Job IDs|Created|Status|Attempts|Last Attempt|Telegram Message ID|Message",
    EMAIL_STATE: "Message Key|Status|Attempts|Last Processed",
    EMAIL_LEADS: "Lead Key|Provider|Alert URL|Status|Title|Company|Location|Experience|Reported Date|First Detected",
    STATE: "Job ID|Company ID|Identity Keys|Successful Misses|Description|Employment Type|Source Updated|Minimum Experience|Maximum Experience",
}
HEADERS = {name: labels.split("|") for name, labels in HEADERS.items()}
MANUAL = {"Application Status", "Applied Date", "Referral Status", "Notes"}
SCOPE = "https://www.googleapis.com/auth/spreadsheets"


class SheetsError(RuntimeError):
    """A storage failure with a safe diagnostic."""


LINK_COLUMNS = {"Official Apply Link", "Source URL", "Alert URL"}


def cell(value, clickable=False):
    if value is None or value == "":
        return {}
    if isinstance(value, bool):
        return {"userEnteredValue": {"boolValue": value}}
    if isinstance(value, (float, int)):
        return {"userEnteredValue": {"numberValue": value}}
    result = {"userEnteredValue": {"stringValue": str(value)}}
    if clickable:
        from jobradar.http import SourceError, public_url

        try:
            public_url(value)
        except SourceError:
            pass
        else:
            result["textFormatRuns"] = [{"startIndex": 0, "format": {"link": {"uri": value}}}]
    return result


class Sheets:
    def __init__(self, sheet_id, transport):
        self.url = f"https://sheets.googleapis.com/v4/spreadsheets/{sheet_id}"
        self.transport = transport
        self.ids = {}
        self.columns = {}
        self.rows = {}

    @classmethod
    def connect(cls, credentials):
        from google.auth.transport.requests import AuthorizedSession
        from google.oauth2.service_account import Credentials

        try:
            info = json.loads(credentials.service_account_json)
            info["token_uri"] = "https://oauth2.googleapis.com/token"
            info.pop("universe_domain", None)
            account = Credentials.from_service_account_info(info, scopes=[SCOPE])
        except (ValueError, TypeError, KeyError):
            raise SheetsError("Invalid Google service account configuration.") from None
        return cls(credentials.sheet_id, AuthorizedSession(account))

    def request(self, method, suffix="", **kwargs):
        for attempt in range(3):
            wait = 2 ** attempt + random.random()
            try:
                response = self.transport.request(method, self.url + suffix, timeout=25,
                                                  allow_redirects=False, **kwargs)
            except Exception:
                if method != "GET" or attempt == 2:
                    raise SheetsError("Sheets request failed. Check access and network connectivity.") from None
            else:
                status = response.status_code
                if 200 <= status < 300:
                    try:
                        return response.json()
                    except ValueError:
                        raise SheetsError("Sheets returned malformed JSON.") from None
                retry = status == 429 or method == "GET" and status in {500, 502, 503, 504}
                if retry:
                    hint = getattr(response, "headers", {}).get("Retry-After", "")
                    if isinstance(hint, str) and hint.isdecimal():
                        if int(hint) > 30:
                            raise SheetsError("Sheets quota retry is deferred to a future execution.")
                        wait = max(wait, int(hint))
                if not retry or attempt == 2:
                    raise SheetsError(f"Sheets API returned HTTP {status}.")
            time.sleep(wait)
        raise AssertionError("unreachable")

    def batch(self, requests):
        if requests:
            self.request("POST", ":batchUpdate", json={"requests": requests})

    def load(self, initialize=False):
        metadata = self.request("GET", params={"fields": "sheets(properties,basicFilter,conditionalFormats)"})
        properties = {item["properties"]["title"]: item for item in metadata.get("sheets", [])}
        missing = [name for name in HEADERS if name not in properties]
        if initialize and missing:
            batch = self.request("POST", ":batchUpdate", json={"requests": [
                {"addSheet": {"properties": {"title": name, "gridProperties": {"frozenRowCount": 1}}}}
                for name in missing
            ]})
            for reply in batch["replies"]:
                item = reply["addSheet"]
                properties[item["properties"]["title"]] = item
        self.ids = {name: properties[name]["properties"]["sheetId"] for name in HEADERS if name in properties}
        ranges = [f"'{name}'" for name in self.ids]
        data = self.request("GET", "/values:batchGet", params={
            "ranges": ranges, "valueRenderOption": "UNFORMATTED_VALUE",
        }) if ranges else {}
        changes = []
        self.rows = {name: [] for name in HEADERS}
        self.columns = {}
        for name, grid in zip(self.ids, data.get("valueRanges", []), strict=True):
            values = grid.get("values", [])
            labels = list(values[0]) if values else []
            if any(labels.count(label) > 1 for label in HEADERS[name]):
                raise SheetsError(f"Duplicate required headers in {name}.")
            missing_labels = [label for label in HEADERS[name] if label not in labels]
            if initialize and missing_labels:
                if values and not any(label in HEADERS[name] for label in labels):
                    raise SheetsError(f"Unrecognized headers in {name}; existing rows require manual migration.")
                sheet_id = self.ids[name]
                width = len(labels) + len(missing_labels)
                grid_properties = properties[name]["properties"].get("gridProperties", {})
                current_width = grid_properties.get("columnCount", 26)
                if width > current_width:
                    changes.append({"appendDimension": {
                        "sheetId": sheet_id, "dimension": "COLUMNS", "length": width - current_width,
                    }})
                changes.append(self.update_cells(sheet_id, 0, len(labels), missing_labels))
                labels.extend(missing_labels)
            self.columns[name] = labels
            self.rows[name] = [
                (index, dict(zip(labels, row))) for index, row in enumerate(values[1:], 1)
                if any(value != "" for value in row)
            ]
            if initialize and labels and (missing_labels or not properties[name].get("basicFilter")):
                sheet_id = self.ids[name]
                changes.extend([
                    {"updateSheetProperties": {"properties": {"sheetId": sheet_id, "gridProperties": {
                        "frozenRowCount": 1,
                    }}, "fields": "gridProperties.frozenRowCount"}},
                    {"repeatCell": {"range": {"sheetId": sheet_id, "startRowIndex": 0, "endRowIndex": 1},
                                    "cell": {"userEnteredFormat": {"textFormat": {"bold": True}}},
                                    "fields": "userEnteredFormat.textFormat.bold"}},
                ])
                if not properties[name].get("basicFilter"):
                    changes.append({"setBasicFilter": {"filter": {"range": {
                        "sheetId": sheet_id, "startRowIndex": 0,
                    }}}})
                if name == JOBS and not properties[name].get("conditionalFormats"):
                    priority = labels.index("Priority")
                    for index, (label, color) in enumerate([
                        ("High Priority", {"red": .72, "green": .91, "blue": .74}),
                        ("Priority", {"red": 1, "green": .91, "blue": .62}),
                    ]):
                        changes.append({"addConditionalFormatRule": {"index": index, "rule": {
                            "ranges": [{"sheetId": sheet_id, "startRowIndex": 1,
                                        "startColumnIndex": priority, "endColumnIndex": priority + 1}],
                            "booleanRule": {"condition": {"type": "TEXT_EQ", "values": [
                                {"userEnteredValue": label},
                            ]}, "format": {"backgroundColor": color}},
                        }}})
        self.batch(changes)

    def refresh_queue(self):
        if QUEUE not in self.ids:
            return
        data = self.request("GET", "/values:batchGet", params={
            "ranges": [f"'{QUEUE}'"], "valueRenderOption": "UNFORMATTED_VALUE",
        })
        values = data["valueRanges"][0].get("values", [])
        if not values or values[0] != self.columns[QUEUE]:
            raise SheetsError("Notification Queue headers changed during the run.")
        labels = values[0]
        self.rows[QUEUE] = [
            (index, dict(zip(labels, row))) for index, row in enumerate(values[1:], 1)
            if any(value != "" for value in row)
        ]

    @staticmethod
    def update_cells(sheet_id, row, column, values, columns=()):
        return {"updateCells": {
            "start": {"sheetId": sheet_id, "rowIndex": row, "columnIndex": column},
            "rows": [{"values": [cell(value, bool(columns) and columns[index] in LINK_COLUMNS)
                                 for index, value in enumerate(values)]}],
            "fields": "userEnteredValue,textFormatRuns" if columns else "userEnteredValue",
        }}

    def append(self, name, rows):
        return {"appendCells": {
            "sheetId": self.ids[name], "fields": "userEnteredValue,textFormatRuns",
            "rows": [{"values": [cell(row.get(col), col in LINK_COLUMNS) for col in self.columns[name]]} for row in rows],
        }}

    def update(self, name, index, values):
        columns = self.columns[name]
        positions = [
            (i, values[col]) for i, col in enumerate(columns)
            if col in values and (name != JOBS or col not in MANUAL)
        ]
        for _, group in groupby(enumerate(positions), lambda item: item[1][0] - item[0]):
            chunk = [pair for _, pair in group]
            yield self.update_cells(self.ids[name], index, chunk[0][0], [value for _, value in chunk],
                                    [columns[position] for position, _ in chunk])
