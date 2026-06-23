with sessionized as (
    select * from {{ ref('int_events_sessionized') }}
),

first_touch as (
    select
        *,
        min(event_ts) over (partition by journey_id) as first_touch_ts,
        first_value(channel)       over (partition by journey_id order by event_ts, event_id) as fta_channel,
        first_value(channel_group) over (partition by journey_id order by event_ts, event_id) as fta_channel_group,
        first_value(is_paid)       over (partition by journey_id order by event_ts, event_id) as fta_is_paid,
        first_value(campaign)      over (partition by journey_id order by event_ts, event_id) as fta_campaign,
        first_value(region)        over (partition by journey_id order by event_ts, event_id) as fta_region
    from sessionized
),

with_days as (
    select
        *,
        floor(extract(epoch from (event_ts - first_touch_ts)) / 86400)::int as days_since_first_touch
    from first_touch
),

final as (
    select
        *,
        (days_since_first_touch <= {{ var('lead_window_days') }}) as within_lead_window,
        (days_since_first_touch <= {{ var('tour_window_days') }}) as within_tour_window
    from with_days
)

select * from final
