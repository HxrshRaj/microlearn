"""Upload the SIMULATED event log to an Amplitude project (Batch Event Upload API).

Dry run by default: prints what it would send and sends nothing.

    python -m analysis.send_to_amplitude                 # dry run
    AMPLITUDE_API_KEY=... python -m analysis.send_to_amplitude --send

Use a separate Amplitude project for this (e.g. "MicroLearn - SIMULATED"), never
the production one. Every event carries data_source="simulated" as an event
property and user property, and every user id starts with sim_user_.
insert_id makes re-runs safe: Amplitude de-duplicates on it (within 7 days).
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
CSV_PATH = HERE / "data" / "simulated_events.csv"
ENDPOINTS = {"US": "https://api2.amplitude.com/batch", "EU": "https://api.eu.amplitude.com/batch"}
BATCH_SIZE = 1000

# CSV columns that are identity/meta, not event properties.
META = {"insert_id", "user_id", "device_id", "session_id", "event_type", "event_time", "event_time_ms",
        "signup_week", "exp_xp_rule", "sim_difficulty_variant"}
INT_COLS = {"lesson_id", "lesson_xp_reward", "question_count", "questions_answered", "seconds_in_lesson",
            "question_id", "question_position", "time_to_answer_ms", "score", "xp_earned", "questions_correct",
            "questions_total", "attempt_number", "streak_length", "previous_streak_length", "days_inactive",
            "entries_shown", "viewer_rank"}
BOOL_COLS = {"is_retry", "correct", "answered", "is_first_completion", "is_new_record", "viewer_on_board"}


def _value(col: str, raw: str):
    if col in INT_COLS:
        return int(raw)
    if col in BOOL_COLS:
        return raw == "true"
    return raw


def to_amplitude(row: dict) -> dict:
    props = {c: _value(c, v) for c, v in row.items() if c not in META and v != ""}
    event = {
        "user_id": row["user_id"],
        "device_id": row["device_id"],
        "session_id": int(row["session_id"]),
        "event_type": row["event_type"],
        "time": int(row["event_time_ms"]),
        "insert_id": row["insert_id"],
        "platform": "Web",
        "event_properties": props,
        "user_properties": {"$set": {
            "data_source": "simulated",
            "signup_week": row["signup_week"],
            "exp_xp_rule": row["exp_xp_rule"],
            "sim_difficulty_variant": row["sim_difficulty_variant"],
        }},
    }
    if row["event_type"] == "Signed Up":
        event["user_properties"]["$set"]["signup_date"] = row["event_time"][:10]
    return event


def load_events(path: Path = CSV_PATH) -> list[dict]:
    with path.open(encoding="utf-8") as f:
        return [to_amplitude(r) for r in csv.DictReader(f)]


def post(endpoint: str, api_key: str, events: list[dict], retries: int = 5) -> int:
    body = json.dumps({"api_key": api_key, "events": events}).encode()
    for attempt in range(retries):
        req = urllib.request.Request(endpoint, data=body, method="POST",
                                     headers={"Content-Type": "application/json", "Accept": "*/*"})
        try:
            with urllib.request.urlopen(req, timeout=60) as res:
                return res.status
        except urllib.error.HTTPError as e:
            if e.code in (429, 500, 502, 503, 504) and attempt < retries - 1:
                time.sleep(2 ** attempt * 2)
                continue
            detail = e.read().decode(errors="replace")[:500]
            raise SystemExit(f"Amplitude rejected a batch: HTTP {e.code} {detail}")
    raise SystemExit("Amplitude kept throttling; try again later.")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--send", action="store_true", help="actually send (default: dry run)")
    ap.add_argument("--zone", default=os.environ.get("AMPLITUDE_SERVER_ZONE", "US").upper(), choices=list(ENDPOINTS))
    args = ap.parse_args(argv)

    events = load_events()
    users = {e["user_id"] for e in events}
    print(f"SIMULATED data: {len(events)} events from {len(users)} synthetic users "
          f"({min(e['time'] for e in events)}..{max(e['time'] for e in events)} ms)")
    if not args.send:
        print("Dry run: nothing sent. Example event:\n" + json.dumps(events[0], indent=2))
        return 0
    api_key = os.environ.get("AMPLITUDE_API_KEY")
    if not api_key:
        print("Set AMPLITUDE_API_KEY (env var, never commit it).", file=sys.stderr)
        return 2
    endpoint = ENDPOINTS[args.zone]
    sent = 0
    for i in range(0, len(events), BATCH_SIZE):
        batch = events[i:i + BATCH_SIZE]
        post(endpoint, api_key, batch)
        sent += len(batch)
        print(f"  sent {sent}/{len(events)}")
        time.sleep(1.0)
    print(f"Done: {sent} SIMULATED events accepted by Amplitude ({args.zone}).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
