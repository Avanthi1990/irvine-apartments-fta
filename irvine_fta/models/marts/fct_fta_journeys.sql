-- fct_fta_journeys: ONE ROW PER JOURNEY (journey grain).
-- Collapses the attributed events into a single row per journey, carrying the
-- first touch and which conversions the journey earned within their windows.

with events as (

    select * from {{ ref('int_events_attributed') }}

),

journeys as (

    select
        journey_id,
        user_id,

        -- first-touch attributes: these are identical for every event in a
        -- journey (we stamped them with first_value), so min() just returns
        -- that single constant value.
        min(first_touch_ts)        as first_touch_ts,
        min(fta_channel)           as fta_channel,
        min(fta_channel_group)     as fta_channel_group,
        bool_or(fta_is_paid)       as fta_is_paid,
        min(fta_campaign)          as fta_campaign,
        min(fta_region)            as fta_region,

        -- volume
        count(*)                   as n_events,
        count(distinct session_id) as n_sessions,

        -- "did ANY event in this journey qualify?" -> max(0/1) = 1 if any row hits.
        max((event_type = 'lead_submitted')::int)                              as lead_any,
        max((event_type = 'lead_submitted' and within_lead_window)::int)       as lead_credited,

        -- a "tour" is tour_scheduled OR tour_completed
        max((event_type in ('tour_scheduled','tour_completed'))::int)          as tour_any,
        max((event_type in ('tour_scheduled','tour_completed')
             and within_tour_window)::int)                                     as tour_credited,

        -- the headline edge case: a tour still inside the journey (<= reset window)
        -- but PAST the tour credit window -> same journey, uncredited tour.
        max((event_type in ('tour_scheduled','tour_completed')
             and days_since_first_touch >  {{ var('tour_window_days') }}
             and days_since_first_touch <= {{ var('reset_days') }})::int)      as tour_outside_window,

        max((event_type = 'lease_signed')::int)                                as lease_signed

    from events
    group by journey_id, user_id

)

select * from journeys
