-- stg_events: typed, lightly-cleaned passthrough of raw.events.
-- Grain: one row per event (event_id is the primary key).
-- Does NO business logic (no journeys, no attribution) - that lives downstream.

with source as (

    select * from {{ source('raw', 'events') }}

),

cleaned as (

    select
        -- identifiers
        event_id,
        user_id,
        session_id,

        -- when it happened
        event_ts::timestamp                  as event_ts,
        event_date::date                     as event_date,

        -- what happened
        event_type,

        -- the marketing touch on THIS event (return visits differ from first touch)
        channel,
        channel_group,
        (is_paid = 1)                        as is_paid,   -- 0/1 -> boolean
        nullif(trim(campaign), '')           as campaign,
        nullif(trim(utm_source), '')         as utm_source,
        nullif(trim(utm_medium), '')         as utm_medium,
        nullif(trim(utm_campaign), '')       as utm_campaign,

        -- property / context
        community_id,
        community_name,
        region,
        bedrooms,
        device

    from source

)

select * from cleaned
