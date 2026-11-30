"""Consolidated Telegram delivery with durable queue recovery."""

import json
from datetime import UTC, datetime
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, build_opener, HTTPRedirectHandler

from jobradar.http import SourceError, public_url
from jobradar.models import format_timestamp
from jobradar.sheets import QUEUE


class TelegramError(RuntimeError):
    pass


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def send(token, chat_id, message):
    request = Request(
        f"https://api.telegram.org/bot{token}/sendMessage",
        urlencode({"chat_id": chat_id, "text": message, "disable_web_page_preview": "true"}).encode(),
        method="POST",
    )
    try:
        with build_opener(NoRedirect()).open(request, timeout=20) as response:
            result = json.load(response)
        if result.get("ok") is not True:
            raise TelegramError("Telegram rejected the message.")
        return str(result["result"]["message_id"])
    except HTTPError as error:
        raise TelegramError(f"Telegram returned HTTP {error.code}.") from None
    except (URLError, TimeoutError, OSError, ValueError, KeyError, AttributeError, TypeError):
        raise TelegramError("Telegram delivery failed.") from None


def message_for(rows, companies, timestamp, sheet_id, top_jobs=0, freshness_settings=None):
    lines = [f"JobRadar added {len(rows)} new jobs"]
    if freshness_settings:
        hours = freshness_settings.fresh_job_hours
        lookback = freshness_settings.job_lookback_hours
        lines.append(f"Publication windows · Fresh ≤{hours}h · Recent >{hours}h to {lookback}h")
    for category in ("Fresh", "Recent", "Unknown"):
        lines.append(f"{category} publication · {sum(row.get('Freshness', 'Unknown') == category for row in rows)}")
    for priority in ("High Priority", "Priority", "Listed"):
        lines.append(f"{priority} · {sum(row['Priority'] == priority for row in rows)}")
    for city in ("Pune", "Bengaluru"):
        aliases = (city.casefold(), "bangalore") if city == "Bengaluru" else (city.casefold(),)
        lines.append(f"{city} · {sum(any(alias in row['Location'].casefold() for alias in aliases) for row in rows)}")
    lines.extend([
        f"Remote · {sum(row['Work Mode'] == 'remote' for row in rows)}",
        f"New companies · {companies}",
        f"{format_timestamp(timestamp)} IST",
        f"https://docs.google.com/spreadsheets/d/{sheet_id}/edit",
    ])
    for row in sorted(rows, key=lambda item: -item["Match Score"])[:min(top_jobs, 10)]:
        link = row.get("Official Apply Link")
        try:
            public_url(link)
        except SourceError:
            continue
        line = f"{row['Job Title'][:120]} · {row['Company'][:80]} · {row['Match Score']}\n{link}"
        if sum(len(item.encode("utf-16-le")) // 2 + 1 for item in [*lines, line]) > 4000:
            continue
        lines.append(line)
    return "\n".join(lines)


def drain(store, sender, now=None):
    now = now or datetime.now(UTC)
    delivered = failed = 0
    for index, row in store.rows[QUEUE]:
        if row.get("Status") not in {"Pending", "Failed", "Sending"}:
            continue
        attempts = int(row.get("Attempts", 0) or 0)
        last_attempt = row.get("Last Attempt")
        if last_attempt:
            elapsed = (now - datetime.fromisoformat(last_attempt)).total_seconds()
            if elapsed < min(3600, 60 * 2 ** min(attempts, 6)):
                continue
        store.batch(list(store.update(QUEUE, index, {
            "Status": "Sending", "Attempts": attempts + 1, "Last Attempt": format_timestamp(now),
        })))
        try:
            message_id = sender(row["Message"])
        except TelegramError:
            store.batch(list(store.update(QUEUE, index, {"Status": "Failed"})))
            failed += 1
        else:
            store.batch(list(store.update(QUEUE, index, {
                "Status": "Delivered", "Telegram Message ID": message_id,
            })))
            delivered += 1
    return delivered, failed
