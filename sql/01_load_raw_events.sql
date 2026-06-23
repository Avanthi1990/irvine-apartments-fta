-- =============================================================================
-- 01_load_raw_events.sql
-- Loads data/events.csv into the irvine_fta database, split into two tables:
--
--   raw.events              -> the genuine event fields a real clickstream
--                              tracker would emit. This is what our dbt models
--                              will build on.
--   raw.events_ground_truth -> the pre-computed "answer key" columns bundled in
--                              the CSV (journey_id + attribution flags). Used
--                              ONLY at the end to validate our rebuild. Keeping
--                              these out of raw.events avoids "grading our own
--                              homework with the answer key attached."
--
-- Run against irvine_fta, e.g.:
--   psql -h localhost -p 5432 -d irvine_fta -f sql/01_load_raw_events.sql
-- =============================================================================

CREATE SCHEMA IF NOT EXISTS raw;

-- -----------------------------------------------------------------------------
-- Step 1: load the full CSV (all 25 columns) into a temporary staging table.
--         \copy reads every column in file order, so we land them all here
--         first, then fan out into the two clean tables below.
-- -----------------------------------------------------------------------------
DROP TABLE IF EXISTS raw._events_load;

CREATE TABLE raw._events_load (
    event_id               text,
    user_id                text,
    journey_id             text,      -- ground truth (90-day-reset grouping)
    session_id             text,
    event_ts               timestamp,
    event_date             date,
    event_type             text,
    channel                text,
    channel_group          text,
    is_paid                smallint,
    campaign               text,
    community_id           text,
    community_name         text,
    region                 text,
    bedrooms               text,
    device                 text,
    utm_source             text,
    utm_medium             text,
    utm_campaign           text,
    is_first_touch         smallint,  -- ground truth (computed)
    fta_channel            text,      -- ground truth (computed)
    fta_channel_group      text,      -- ground truth (computed)
    days_since_first_touch integer,   -- ground truth (computed)
    within_lead_window     smallint,  -- ground truth (computed)
    within_tour_window     smallint   -- ground truth (computed)
);

\copy raw._events_load FROM 'data/events.csv' WITH (FORMAT csv, HEADER true);

-- -----------------------------------------------------------------------------
-- Step 2: raw.events -> only what a real tracker would actually record.
-- -----------------------------------------------------------------------------
DROP TABLE IF EXISTS raw.events;

CREATE TABLE raw.events AS
SELECT
    event_id,
    user_id,
    session_id,
    event_ts,
    event_date,
    event_type,
    channel,
    channel_group,
    is_paid,
    campaign,
    community_id,
    community_name,
    region,
    bedrooms,
    device,
    utm_source,
    utm_medium,
    utm_campaign
FROM raw._events_load;

-- -----------------------------------------------------------------------------
-- Step 3: raw.events_ground_truth -> the answer key, joinable by event_id.
-- -----------------------------------------------------------------------------
DROP TABLE IF EXISTS raw.events_ground_truth;

CREATE TABLE raw.events_ground_truth AS
SELECT
    event_id,
    journey_id,
    is_first_touch,
    fta_channel,
    fta_channel_group,
    days_since_first_touch,
    within_lead_window,
    within_tour_window
FROM raw._events_load;

-- -----------------------------------------------------------------------------
-- Step 4: drop the staging table; we don't keep the mixed copy around.
-- -----------------------------------------------------------------------------
DROP TABLE raw._events_load;

-- -----------------------------------------------------------------------------
-- Sanity checks
-- -----------------------------------------------------------------------------
SELECT 'raw.events'              AS table_name, count(*) AS row_count FROM raw.events
UNION ALL
SELECT 'raw.events_ground_truth' AS table_name, count(*) AS row_count FROM raw.events_ground_truth;
