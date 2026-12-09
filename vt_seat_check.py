#!/usr/bin/env python3
"""One-shot VT seat check, meant to be run on a schedule by GitHub Actions.

Reads settings from environment variables (set as GitHub secrets):
  NTFY_TOPIC  - your ntfy topic name
  CRNS        - comma-separated CRNs, e.g. 12345,23456
  VT_TERM     - term code, e.g. 202701 (Spring 2027)
"""
import os
import re
import sys
import time
import urllib.parse
import urllib.request

TERM = os.environ.get("VT_TERM", "202701")
CRNS = [c.strip() for c in os.environ.get("CRNS", "").split(",") if c.strip()]
TOPIC = os.environ.get("NTFY_TOPIC", "")
URL = "https://apps.es.vt.edu/ssb/HZSKVTSC.P_ProcRequest"


class FollowPostRedirect(urllib.request.HTTPRedirectHandler):
    """Follow 307/308 redirects while keeping the POST form data."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if code in (307, 308):
            print(f"Redirected ({code}) to: {newurl}")
            return urllib.request.Request(
                newurl, data=req.data, method="POST",
                headers={"User-Agent": "Mozilla/5.0 (personal seat checker)"},
            )
        return super().redirect_request(req, fp, code, msg, headers, newurl)


OPENER = urllib.request.build_opener(FollowPostRedirect)


def seat_is_open(crn):
    form = {
        "CAMPUS": "0", "TERMYEAR": TERM, "CORE_CODE": "AR%", "SUBJ_CODE": "%",
        "SCHDTYPE": "%", "CRSE_NUMBER": "", "crn": crn, "open_only": "on",
        "sess_code": "%", "BTN_PRESSED": "FIND class sections", "disp_comments_in": "Y",
    }
    req = urllib.request.Request(
        URL, data=urllib.parse.urlencode(form).encode(),
        headers={"User-Agent": "Mozilla/5.0 (personal seat checker)"},
    )
    with OPENER.open(req, timeout=30) as resp:
        html = resp.read().decode("utf-8", errors="replace")
        print(f"Final page: {resp.geturl()}")
    if "NO SECTIONS FOUND" in html.upper():
        return False
    return re.search(rf"(?<!\d){re.escape(crn)}(?!\d)", html) is not None


def notify(title, message):
    print(f"[ALERT] {title}: {message}")
    req = urllib.request.Request(
        f"https://ntfy.sh/{TOPIC}", data=message.encode(),
        headers={"Title": title, "Priority": "urgent", "Tags": "rotating_light"},
    )
    urllib.request.urlopen(req, timeout=15)


def check_all(alerted):
    """Check every CRN once. Returns the number of failed checks."""
    errors = 0
    for crn in CRNS:
        try:
            if seat_is_open(crn):
                if crn not in alerted:
                    notify("VT seat open!", f"CRN {crn} has an open spot. Register now in Hokie Spa.")
                    alerted.add(crn)
                else:
                    print(f"CRN {crn}: still open (already alerted)")
            else:
                print(f"CRN {crn}: full")
                alerted.discard(crn)  # alert again if it reopens later
        except Exception as e:
            errors += 1
            print(f"CRN {crn}: check failed ({e})")
        time.sleep(2)
    return errors


def main():
    if not CRNS or not TOPIC:
        sys.exit("Missing CRNS or NTFY_TOPIC secret.")
    minutes = float(os.environ.get("LOOP_MINUTES", "0"))      # 0 = check once
    interval = int(os.environ.get("INTERVAL_SECONDS", "60"))
    stop_at = time.time() + minutes * 60
    alerted = set()
    all_failed = True
    while True:
        if check_all(alerted) < len(CRNS):
            all_failed = False
        if time.time() + interval >= stop_at:
            break
        time.sleep(interval)
    if all_failed:
        sys.exit(1)  # every check failed, so GitHub will flag the run


if __name__ == "__main__":
    main()
