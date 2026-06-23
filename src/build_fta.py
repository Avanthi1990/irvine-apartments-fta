"""
Build First Touch Attribution (FTA) from data/events.csv.

This is the REFERENCE IMPLEMENTATION of the logic the dataset is designed to test:

  1. RESET (sessionize): order each user's events by time. Whenever the gap from the
     previous event exceeds 90 days, start a NEW journey -> the first touch resets.
  2. FIRST TOUCH: the channel of the first event in each journey is the credited channel.
  3. CONVERSION CREDIT (different windows per event):
        - a lead is credited to the first touch only if it occurs <= 30 days after first touch
        - a tour is credited to the first touch only if it occurs <= 60 days after first touch
     => a tour on day 60-89 is the SAME journey (no reset) but does NOT count as a
        first-touch-credited tour. That gap is the whole point.

Outputs:
    data/fta_journeys.csv      one row per derived journey (first touch + credited conversions)
    data/fta_channel_report.csv first-touch channel performance (leads/tours within window)

Run:  python3 build_fta.py
"""

import csv
import os
from collections import defaultdict
from datetime import datetime

RESET_DAYS = 90
LEAD_WINDOW_DAYS = 30
TOUR_WINDOW_DAYS = 60

LEAD_EVENTS = {"lead_submitted"}
TOUR_EVENTS = {"tour_scheduled", "tour_completed"}


def parse(ts):
    return datetime.strptime(ts, "%Y-%m-%d %H:%M:%S")


# ---- load ----
with open(os.path.join("data", "events.csv")) as f:
    events = list(csv.DictReader(f))

by_user = defaultdict(list)
for e in events:
    by_user[e["user_id"]].append(e)

journeys = []  # derived

for user_id, evs in by_user.items():
    evs.sort(key=lambda e: e["event_ts"])

    cur = None
    prev_dt = None
    for e in evs:
        dt = parse(e["event_ts"])

        # RESET: new journey if first event, or inactivity gap > 90 days
        if cur is None or (dt - prev_dt).days > RESET_DAYS:
            if cur is not None:
                journeys.append(cur)
            cur = {
                "user_id": user_id,
                "derived_journey_id": f"{user_id}_DJ{len([j for j in journeys if j['user_id']==user_id]) + 1}",
                "first_touch_ts": e["event_ts"],
                "fta_channel": e["channel"],
                "fta_channel_group": e["channel_group"],
                "fta_is_paid": e["is_paid"],
                "fta_campaign": e["campaign"],
                "community_id": e["community_id"],
                "community_name": e["community_name"],
                "region": e["region"],
                "first_touch_dt": dt,
                "n_events": 0,
                "n_sessions": set(),
                "lead_credited": 0,
                "tour_credited": 0,
                "lead_any": 0,
                "tour_any": 0,
                "tour_outside_window": 0,
                "lease_signed": 0,
            }

        days = (dt - cur["first_touch_dt"]).days
        cur["n_events"] += 1
        cur["n_sessions"].add(e["session_id"])

        if e["event_type"] in LEAD_EVENTS:
            cur["lead_any"] = 1
            if days <= LEAD_WINDOW_DAYS:
                cur["lead_credited"] = 1
        if e["event_type"] in TOUR_EVENTS:
            cur["tour_any"] = 1
            if days <= TOUR_WINDOW_DAYS:
                cur["tour_credited"] = 1
            elif days <= RESET_DAYS:
                cur["tour_outside_window"] = 1   # same journey, outside tour window
        if e["event_type"] == "lease_signed":
            cur["lease_signed"] = 1

        prev_dt = dt

    if cur is not None:
        journeys.append(cur)

# ---- write journey table ----
os.makedirs("data", exist_ok=True)
jfields = ["user_id", "derived_journey_id", "first_touch_ts", "fta_channel",
           "fta_channel_group", "fta_is_paid", "fta_campaign", "community_id",
           "community_name", "region", "n_events", "n_sessions",
           "lead_any", "lead_credited", "tour_any", "tour_credited",
           "tour_outside_window", "lease_signed"]
with open(os.path.join("data", "fta_journeys.csv"), "w", newline="") as f:
    w = csv.DictWriter(f, fieldnames=jfields)
    w.writeheader()
    for j in journeys:
        row = {k: j[k] for k in jfields if k != "n_sessions"}
        row["n_sessions"] = len(j["n_sessions"])
        w.writerow(row)

# ---- channel report (first-touch credited) ----
report = defaultdict(lambda: defaultdict(int))
for j in journeys:
    g = j["fta_channel_group"]
    report[g]["journeys"] += 1
    report[g]["leads_credited"] += j["lead_credited"]
    report[g]["tours_credited"] += j["tour_credited"]
    report[g]["leases"] += j["lease_signed"]

with open(os.path.join("data", "fta_channel_report.csv"), "w", newline="") as f:
    w = csv.writer(f)
    w.writerow(["fta_channel_group", "journeys", "leads_credited", "tours_credited",
                "leases", "lead_rate", "tour_rate"])
    for g, m in sorted(report.items(), key=lambda kv: -kv[1]["journeys"]):
        jc = m["journeys"]
        w.writerow([g, jc, m["leads_credited"], m["tours_credited"], m["leases"],
                    round(m["leads_credited"] / jc, 3), round(m["tours_credited"] / jc, 3)])

# ---- console summary ----
total_j = len(journeys)
multi = len([u for u in by_user if len([j for j in journeys if j["user_id"] == u]) > 1])
late_tours = sum(j["tour_outside_window"] for j in journeys)
print(f"users:                 {len(by_user)}")
print(f"derived journeys:      {total_j}  (FTA reset @ {RESET_DAYS}d inactivity)")
print(f"users w/ >1 journey:   {multi}  (these are the 90-day resets)")
print(f"journeys w/ credited lead (<= {LEAD_WINDOW_DAYS}d): {sum(j['lead_credited'] for j in journeys)}")
print(f"journeys w/ credited tour (<= {TOUR_WINDOW_DAYS}d): {sum(j['tour_credited'] for j in journeys)}")
print(f"tours OUTSIDE tour window but inside journey (60-89d): {late_tours}  <-- reset != conversion logic")
print("wrote data/fta_journeys.csv and data/fta_channel_report.csv")
