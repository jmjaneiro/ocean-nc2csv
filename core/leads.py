"""
Frictionless B2B lead & mailing-list registration for BlueData Studio by Tysera.
Stores opt-in registrations locally (JSONL in /tmp) and optionally forwards them
to a 0-cost webhook (e.g., Cloudflare Worker / Telegram Bot via LEADS_WEBHOOK_URL).
"""

from datetime import datetime, timezone
import json
import os
import re
import tempfile
import urllib.request

LEADS_PATH = os.path.join(tempfile.gettempdir(), "bluedata_leads.jsonl")
EMAIL_REGEX = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def is_valid_email(email: str) -> bool:
    return bool(email and EMAIL_REGEX.match(email.strip()))


def save_lead(
    email: str,
    organization: str,
    sector: str,
    lang: str,
    gdpr_opt_in: bool,
    tysera_followup: bool,
    source_tab: str,
) -> bool:
    """Persist opt-in lead record locally and optionally dispatch to LEADS_WEBHOOK_URL."""
    record = {
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "email": email.strip().lower(),
        "organization": (organization or "").strip(),
        "sector": sector,
        "lang": lang,
        "gdpr_opt_in": bool(gdpr_opt_in),
        "tysera_followup": bool(tysera_followup),
        "source_tab": source_tab,
    }
    try:
        with open(LEADS_PATH, "a", encoding="utf-8") as f:
            f.write(json.dumps(record, ensure_ascii=False) + "\n")
    except OSError:
        return False

    webhook_url = os.environ.get("LEADS_WEBHOOK_URL", "").strip()
    if webhook_url:
        try:
            req = urllib.request.Request(
                webhook_url,
                data=json.dumps(record).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            urllib.request.urlopen(req, timeout=3)
        except Exception:
            pass
    return True
