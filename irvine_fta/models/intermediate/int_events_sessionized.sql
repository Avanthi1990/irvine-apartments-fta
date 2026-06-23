-- int_events_sessionized: assign each event to a JOURNEY.
--
-- A journey = a run of a user's events with no >90-day inactivity gap between
-- consecutive events. The moment the gap from the previous event exceeds the
-- reset window, a new journey begins (and the first touch will reset).
--
-- Technique: "gaps and islands"
--   1) look back to the previous event (lag) and measure the gap
--   2) mark a 1 every time a new journey should start
--   3) running-sum those 1s -> a per-user journey counter
--
-- We floor the gap to whole days to match the reference implementation exactly
-- (Python's timedelta.days truncates), so our journey count ties out to ground truth.

with events as (

    select * from {{ ref('stg_events') }}

),

with_gap as (

    select
        *,
        lag(event_ts) over (
            partition by user_id
            order by event_ts, event_id
        ) as prev_event_ts
    from events

),

flagged as (

    select
        *,
        case
            when prev_event_ts is null then 1   -- first event for the user
            when floor(extract(epoch from (event_ts - prev_event_ts)) / 86400)
                 > {{ var('reset_days') }} then 1   -- inactivity gap > reset window
            else 0
        end as is_new_journey
    from with_gap

),

sequenced as (

    select
        *,
        sum(is_new_journey) over (
            partition by user_id
            order by event_ts, event_id
            rows between unbounded preceding and current row
        ) as journey_seq
    from flagged

)

select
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
    is_new_journey,
    user_id || '_DJ' || journey_seq as journey_id   -- our rebuilt journey id
from sequenced
