"""
Irvine Company apartment-leasing — synthetic event stream for First Touch Attribution (FTA).

Produces ONE ROW PER EVENT (clickstream-grade) so you can build/validate FTA yourself.

Funnel modeled (leasing):
    page_view -> property_view -> lead_submitted -> tour_scheduled
              -> tour_completed -> application_submitted -> lease_signed

Attribution rules encoded as ground truth (so you can check your own FTA build):
    * FTA RESET WINDOW   = 90 days of INACTIVITY -> starts a brand-new journey,
                           and the first touch resets to the new entry channel.
    * LEAD credit window = 30 days from first touch  (lead must land inside this
                           to be credited to the journey's first touch).
    * TOUR credit window = 60 days from first touch  (tours take longer in leasing,
                           so the window is deliberately different from the lead window
                           AND different from the 90-day reset window).

The interesting edge case the data deliberately creates:
    a tour that happens on day 60-89 of a journey is STILL the same journey
    (no 90-day reset) but is OUTSIDE the tour credit window. That is the case that
    distinguishes "reset logic" from "conversion logic".

Run:  python3 generate_events.py
Out:  data/events.csv  (raw event stream + ground-truth columns)
"""

import csv
import os
import random
from datetime import datetime, timedelta

random.seed(42)                      # reproducible
TODAY = datetime(2026, 6, 18, 9, 0)  # "user tours apartments today"
N_USERS = 80

# ----------------------------------------------------------------------------
# Reference data
# ----------------------------------------------------------------------------

# (channel, channel_group, is_paid, default utm_medium, weight as a FIRST touch)
ENTRY_CHANNELS = [
    ("Paid Search - Brand",      "Paid Search",   1, "cpc",      18),
    ("Paid Search - Non-Brand",  "Paid Search",   1, "cpc",      14),
    ("ILS - Apartments.com",     "ILS",           1, "referral", 13),
    ("ILS - Zillow Rentals",     "ILS",           1, "referral", 11),
    ("ILS - Apartment List",     "ILS",           1, "referral",  6),
    ("Paid Social - Meta",       "Paid Social",   1, "paid_social", 9),
    ("Paid Social - TikTok",     "Paid Social",   1, "paid_social", 4),
    ("Display - Retargeting",    "Display",       1, "display",   4),
    ("Organic Search",           "Organic",       0, "organic",  10),
    ("Direct",                   "Direct",        0, "(none)",    5),
    ("Referral - Resident",      "Referral",      0, "referral",  3),
    ("Email - Nurture",          "Email",         0, "email",     3),
]

# Channels a RETURNING session in the same journey tends to arrive on
RETURN_CHANNELS = [
    ("Direct",                 "Direct",   0, "(none)",   30),
    ("Organic Search",         "Organic",  0, "organic",  18),
    ("Email - Nurture",        "Email",    0, "email",    16),
    ("Paid Search - Brand",    "Paid Search", 1, "cpc",    12),
    ("Display - Retargeting",  "Display",  1, "display",  14),
    ("Paid Social - Meta",     "Paid Social", 1, "paid_social", 10),
]

CAMPAIGNS = {
    "Paid Search":  ["pmax_brand_2026", "nonbrand_2br_socal", "geo_irvine_lease"],
    "ILS":          ["ils_always_on"],
    "Paid Social":  ["meta_lookalike_renters", "tiktok_giveaway_q2"],
    "Display":      ["rtg_30d_abandoners", "rtg_tour_noshow"],
    "Organic":      ["(organic)"],
    "Direct":       ["(direct)"],
    "Referral":     ["resident_referral_500"],
    "Email":        ["nurture_drip_leads", "tour_reminder"],
}

# Irvine Company-style communities by region
COMMUNITIES = [
    ("IRV-LOSOLIVOS",  "Los Olivos at Irvine Spectrum", "Irvine"),
    ("IRV-QUAILHILL",  "The Village at Quail Hill",      "Irvine"),
    ("IRV-WOODBURY",   "Woodbury Court",                 "Irvine"),
    ("IRV-STONECREEK", "Stonecreek",                     "Irvine"),
    ("IRV-PROMENADE",  "Promenade",                      "Irvine"),
    ("IRV-CADENCE",    "Cadence Park",                   "Irvine"),
    ("NB-BAYVIEW",     "Bayview",                        "Newport Beach"),
    ("NB-PROMONTORY",  "Promontory Point",               "Newport Beach"),
    ("NB-SANJOAQUIN",  "San Joaquin",                    "Newport Beach"),
    ("NB-NORTHPARK",   "Newport North",                  "Newport Beach"),
    ("SD-ALDEA",       "Aldea at Torrey Hills",          "San Diego"),
    ("SD-MIRABELLA",   "Mira Bella",                      "San Diego"),
    ("SV-CRESCENT",    "Crescent Village",               "Silicon Valley"),
    ("SV-MIO",         "Mio",                            "Silicon Valley"),
    ("LA-PLAYAVISTA",  "The Villas at Playa Vista",      "West LA"),
]

BEDROOMS = ["Studio", "1BR", "2BR", "3BR"]
DEVICES  = ["mobile", "desktop", "tablet"]

# Conversion windows (days from first touch) — intentionally all different
FTA_RESET_DAYS   = 90
LEAD_WINDOW_DAYS = 30
TOUR_WINDOW_DAYS = 60

# ----------------------------------------------------------------------------
# Helpers
# ----------------------------------------------------------------------------

def weighted(items):
    """items: list of tuples whose LAST element is an int weight."""
    total = sum(it[-1] for it in items)
    r = random.uniform(0, total)
    upto = 0
    for it in items:
        upto += it[-1]
        if r <= upto:
            return it
    return items[-1]


def pick_campaign(group):
    return random.choice(CAMPAIGNS.get(group, ["(not set)"]))


# Funnel: deepest stage a journey reaches. Index into STAGES.
STAGES = [
    "browse_only",          # 0
    "lead_submitted",       # 1
    "tour_scheduled",       # 2
    "tour_completed",       # 3
    "application_submitted",# 4
    "lease_signed",         # 5
]
# realistic-ish leasing funnel drop-off
STAGE_WEIGHTS = [(0, 55), (1, 17), (2, 9), (3, 9), (4, 6), (5, 4)]


def deepest_stage():
    return weighted(STAGE_WEIGHTS)[0]


# ----------------------------------------------------------------------------
# Event generation
# ----------------------------------------------------------------------------

rows = []
event_seq = 0


def add_event(**kw):
    global event_seq
    event_seq += 1
    kw["event_id"] = f"evt_{event_seq:07d}"
    rows.append(kw)


def gen_journey(user_id, journey_idx, start_dt):
    """Generate one attribution journey (bounded by 90-day inactivity)."""
    journey_id = f"{user_id}_J{journey_idx}"

    # First touch
    ft = weighted(ENTRY_CHANNELS)
    ft_channel, ft_group, ft_paid, ft_medium, _ = ft
    fta_channel = ft_channel

    community = random.choice(COMMUNITIES)
    bedrooms = random.choice(BEDROOMS)
    device = random.choice(DEVICES)

    target = deepest_stage()

    # Decide a small share of "walk-in" journeys that tour WITHOUT a lead first.
    skip_lead = (target >= 2 and random.random() < 0.12)

    # Decide a share of tours that land in the 60-89d "no-reset but out-of-window" zone
    late_tour = (target >= 2 and random.random() < 0.18)

    # Build session timeline. Sessions must keep gaps < 90d (else it'd be a reset).
    n_sessions = weighted([(1, 30), (2, 28), (3, 22), (4, 12), (5, 8)])[0]
    n_sessions = max(n_sessions, target)  # need enough touches to reach deep stages

    session_dts = [start_dt]
    cur = start_dt
    for _ in range(n_sessions - 1):
        cur = cur + timedelta(days=random.randint(1, 35),
                              hours=random.randint(0, 12))
        if cur > TODAY:
            break
        session_dts.append(cur)

    # Map funnel events onto sessions (in order), with custom timing for windows
    funnel_plan = []  # (event_type, datetime)

    def days_from_ft(d):
        return (d - start_dt).days

    # lead timing
    lead_dt = None
    if target >= 1 and not skip_lead:
        lead_dt = start_dt + timedelta(days=random.randint(0, LEAD_WINDOW_DAYS - 2),
                                       hours=random.randint(1, 20))

    # tour timing
    tour_sched_dt = None
    if target >= 2:
        if late_tour:
            # same journey (no reset) but OUTSIDE the 60-day tour window
            offset = random.randint(TOUR_WINDOW_DAYS + 1, FTA_RESET_DAYS - 2)
        else:
            base = days_from_ft(lead_dt) if lead_dt else 0
            offset = min(TOUR_WINDOW_DAYS - 2,
                         base + random.randint(2, 18))
        tour_sched_dt = start_dt + timedelta(days=offset, hours=random.randint(1, 10))

    tour_done_dt = None
    if target >= 3 and tour_sched_dt:
        tour_done_dt = tour_sched_dt + timedelta(days=random.randint(2, 9),
                                                 hours=random.randint(1, 6))

    app_dt = None
    if target >= 4 and tour_done_dt:
        app_dt = tour_done_dt + timedelta(days=random.randint(0, 7))

    lease_dt = None
    if target >= 5 and app_dt:
        lease_dt = app_dt + timedelta(days=random.randint(1, 10))

    for et, dt in [
        ("lead_submitted", lead_dt),
        ("tour_scheduled", tour_sched_dt),
        ("tour_completed", tour_done_dt),
        ("application_submitted", app_dt),
        ("lease_signed", lease_dt),
    ]:
        if dt is not None and dt <= TODAY:
            funnel_plan.append((et, dt))

    # Emit browsing events per session + funnel events that fall in that session's window
    first_event_emitted = False
    for i, sdt in enumerate(session_dts):
        if i == 0:
            ch_channel, ch_group, ch_paid, ch_medium, _ = ft
        else:
            ch = weighted(RETURN_CHANNELS)
            ch_channel, ch_group, ch_paid, ch_medium, _ = ch

        session_id = f"{journey_id}_S{i}"
        campaign = pick_campaign(ch_group)

        def emit(event_type, dt, ch_c=ch_channel, ch_g=ch_group, ch_p=ch_paid,
                 ch_m=ch_medium, camp=campaign):
            nonlocal first_event_emitted
            is_ft = not first_event_emitted
            first_event_emitted = True
            d_since = (dt - start_dt).days
            add_event(
                user_id=user_id,
                journey_id=journey_id,
                session_id=session_id,
                event_ts=dt.strftime("%Y-%m-%d %H:%M:%S"),
                event_date=dt.strftime("%Y-%m-%d"),
                event_type=event_type,
                channel=ch_c,
                channel_group=ch_g,
                is_paid=ch_p,
                campaign=camp,
                community_id=community[0],
                community_name=community[1],
                region=community[2],
                bedrooms=bedrooms,
                device=device,
                utm_source=ch_c.split(" - ")[-1].replace(" ", "").lower(),
                utm_medium=ch_m,
                utm_campaign=camp,
                is_first_touch=int(is_ft),
                fta_channel=fta_channel,
                fta_channel_group=ft_group,
                days_since_first_touch=d_since,
                within_lead_window=int(0 <= d_since <= LEAD_WINDOW_DAYS),
                within_tour_window=int(0 <= d_since <= TOUR_WINDOW_DAYS),
            )

        # session entry + a couple of browsing events
        emit("page_view", sdt)
        emit("property_view", sdt + timedelta(minutes=random.randint(1, 8)))
        if random.random() < 0.5:
            emit("property_view", sdt + timedelta(minutes=random.randint(9, 25)))

        # attach any funnel events whose date is closest to this session and >= session start
        next_start = session_dts[i + 1] if i + 1 < len(session_dts) else TODAY + timedelta(days=1)
        for et, edt in funnel_plan:
            if sdt <= edt < next_start:
                emit(et, edt)

    return start_dt, (session_dts[-1] if session_dts else start_dt)


def gen_user(uidx):
    user_id = f"u{uidx:04d}"
    n_journeys = weighted([(1, 64), (2, 28), (3, 8)])[0]

    # earliest journey start
    first_start = TODAY - timedelta(days=random.randint(120, 430),
                                    hours=random.randint(0, 12))
    journey_idx = 1
    start = first_start
    while journey_idx <= n_journeys:
        if start >= TODAY:
            break
        _, last_activity = gen_journey(user_id, journey_idx, start)
        # next journey must begin AFTER a >90-day inactivity gap (the reset)
        gap = random.randint(FTA_RESET_DAYS + 1, FTA_RESET_DAYS + 150)
        start = last_activity + timedelta(days=gap)
        journey_idx += 1


for u in range(1, N_USERS + 1):
    gen_user(u)

# A few users who literally tour TODAY (the "tours apartments today" ask)
for u in range(N_USERS + 1, N_USERS + 6):
    user_id = f"u{u:04d}"
    ft = weighted(ENTRY_CHANNELS)
    community = random.choice(COMMUNITIES)
    journey_id = f"{user_id}_J1"
    start = TODAY - timedelta(days=random.randint(5, 50))
    # first touch session
    add_event(user_id=user_id, journey_id=journey_id, session_id=f"{journey_id}_S0",
              event_ts=start.strftime("%Y-%m-%d %H:%M:%S"), event_date=start.strftime("%Y-%m-%d"),
              event_type="page_view", channel=ft[0], channel_group=ft[1], is_paid=ft[2],
              campaign=pick_campaign(ft[1]), community_id=community[0], community_name=community[1],
              region=community[2], bedrooms=random.choice(BEDROOMS), device=random.choice(DEVICES),
              utm_source=ft[0].split(" - ")[-1].replace(" ", "").lower(), utm_medium=ft[3],
              utm_campaign=pick_campaign(ft[1]), is_first_touch=1, fta_channel=ft[0],
              fta_channel_group=ft[1], days_since_first_touch=0, within_lead_window=1, within_tour_window=1)
    # lead a bit later
    lead_dt = start + timedelta(days=random.randint(1, 6))
    d = (lead_dt - start).days
    add_event(user_id=user_id, journey_id=journey_id, session_id=f"{journey_id}_S1",
              event_ts=lead_dt.strftime("%Y-%m-%d %H:%M:%S"), event_date=lead_dt.strftime("%Y-%m-%d"),
              event_type="lead_submitted", channel="Email - Nurture", channel_group="Email", is_paid=0,
              campaign="nurture_drip_leads", community_id=community[0], community_name=community[1],
              region=community[2], bedrooms=random.choice(BEDROOMS), device=random.choice(DEVICES),
              utm_source="nurture", utm_medium="email", utm_campaign="nurture_drip_leads",
              is_first_touch=0, fta_channel=ft[0], fta_channel_group=ft[1],
              days_since_first_touch=d, within_lead_window=int(d <= LEAD_WINDOW_DAYS),
              within_tour_window=int(d <= TOUR_WINDOW_DAYS))
    # tour TODAY
    d = (TODAY - start).days
    add_event(user_id=user_id, journey_id=journey_id, session_id=f"{journey_id}_S2",
              event_ts=TODAY.strftime("%Y-%m-%d %H:%M:%S"), event_date=TODAY.strftime("%Y-%m-%d"),
              event_type="tour_scheduled", channel="Direct", channel_group="Direct", is_paid=0,
              campaign="(direct)", community_id=community[0], community_name=community[1],
              region=community[2], bedrooms=random.choice(BEDROOMS), device=random.choice(DEVICES),
              utm_source="direct", utm_medium="(none)", utm_campaign="(direct)",
              is_first_touch=0, fta_channel=ft[0], fta_channel_group=ft[1],
              days_since_first_touch=d, within_lead_window=int(d <= LEAD_WINDOW_DAYS),
              within_tour_window=int(d <= TOUR_WINDOW_DAYS))

# ----------------------------------------------------------------------------
# Write CSV (sorted by user, then time)
# ----------------------------------------------------------------------------
rows.sort(key=lambda r: (r["user_id"], r["event_ts"], r["event_id"]))

os.makedirs("data", exist_ok=True)
out = os.path.join("data", "events.csv")
fields = [
    "event_id", "user_id", "journey_id", "session_id", "event_ts", "event_date",
    "event_type", "channel", "channel_group", "is_paid", "campaign",
    "community_id", "community_name", "region", "bedrooms", "device",
    "utm_source", "utm_medium", "utm_campaign",
    "is_first_touch", "fta_channel", "fta_channel_group", "days_since_first_touch",
    "within_lead_window", "within_tour_window",
]
with open(out, "w", newline="") as f:
    w = csv.DictWriter(f, fieldnames=fields)
    w.writeheader()
    for r in rows:
        w.writerow(r)

print(f"Wrote {len(rows):,} events -> {out}")
