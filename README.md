# Irvine Apartments — First-Touch Attribution (dbt · Postgres · Streamlit)

An end-to-end analytics-engineering project that rebuilds **First-Touch Attribution (FTA)**
on a synthetic apartment-leasing clickstream. Raw events land in Postgres, **dbt** models
them through staging → intermediate → marts, and a **Streamlit** dashboard shows which
marketing channel earns the most first-touch credit.

> Modeled on Irvine Company-style communities (Irvine, Newport Beach, San Diego, Silicon
> Valley, West LA). The dataset ships with a held-out "answer key" so the pipeline's output
> can be validated against a reference implementation.

## Pipeline

```
data/events.csv ──load──▶ raw.events ──┐
                                        │  (real event fields only)
              raw.events_ground_truth ◀─┘  (held-out answer key, validation only)
                     │
                     ▼  dbt
   staging        stg_events            typed + tested passthrough (view)
   intermediate   int_events_sessionized  90-day reset → journeys (gaps & islands)
   intermediate   int_events_attributed   first touch + day-math + window flags
   marts          fct_fta_journeys        one row per journey  (108)
   marts          fct_fta_channel_report  one row per channel  (8)  ◀── the report
                     │
                     ▼  Streamlit
   dashboard/app.py  →  KPIs + "which channel gets the most credit?" charts
```

## The three windows (the whole point)

| Rule | Window | Measured from | Meaning |
|------|--------|---------------|---------|
| **FTA reset** | **90 days of inactivity** | the **previous event** | Quiet ≥90 days → next visit starts a **new journey**; first touch resets. |
| **Lead credit** | **30 days** | the **first touch** | A `lead_submitted` is credited only if within 30 days of first touch. |
| **Tour credit** | **60 days** | the **first touch** | A tour is credited only if within 60 days — deliberately *different* from the lead window. |

The subtle case the data exposes: a **tour on day 60–89** is still the *same* journey
(no 90-day reset) but is **outside** the tour-credit window. That's where reset logic and
conversion logic diverge — flagged as `tour_outside_window`. The dataset contains **5**.

## Validation

The pipeline is validated against the reference `src/build_fta.py` and a held-out
ground-truth table. Headline numbers match exactly: **108 journeys, 51 credited leads,
30 credited tours, 5 out-of-window tours, 6 leases**, and a channel report that matches
row-for-row. (851/862 events match the generator's own labels; the 11 that differ trace to
a documented data-generation artifact in one user — see commit history / the model comments.)

---

## Getting started

### Prerequisites
- Python 3.9+
- A local PostgreSQL server (this project was built with [Postgres.app](https://postgresapp.com/) 18)

### 1. Clone + create a virtual environment
```bash
git clone https://github.com/Avanthi1990/irvine-apartments-fta.git
cd irvine-apartments-fta
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

### 2. Create the database and load the raw data
```bash
# create the database (Postgres must be running on localhost:5432)
createdb irvine_fta

# (optional) regenerate the synthetic data — already committed in data/events.csv
python3 src/generate_events.py

# load events.csv, split into raw.events + raw.events_ground_truth
psql -d irvine_fta -f sql/01_load_raw_events.sql
```

### 3. Build the dbt models
```bash
cd irvine_fta
cp profiles.yml.example profiles.yml   # then edit user/host if needed
dbt build --profiles-dir .             # runs all models + tests in dependency order
cd ..
```

### 4. Run the dashboard
```bash
streamlit run dashboard/app.py
```
Open http://localhost:8501. The app reads the live dbt marts from Postgres, and **falls
back to committed CSV snapshots** (`dashboard/data/`) when no database is reachable — which
is how it also runs on Streamlit Community Cloud.

## Project structure
```
irvine-apartments-fta/
├── src/                       # synthetic data generator + reference FTA implementation
├── sql/                       # raw load script (splits events into raw + ground_truth)
├── irvine_fta/                # the dbt project
│   ├── dbt_project.yml        # window vars live here (reset/lead/tour days)
│   ├── profiles.yml.example   # connection template (copy to profiles.yml)
│   └── models/{staging,intermediate,marts}/
├── dashboard/
│   ├── app.py                 # Streamlit dashboard
│   └── data/                  # committed mart snapshots (for cloud deploy)
├── data/                      # source events.csv + reference outputs
└── requirements.txt
```

## Tech stack
**PostgreSQL** (warehouse) · **dbt-core 1.10** (transformations + tests) ·
**Streamlit + Plotly** (dashboard) · **Python** (synthetic data generation).
