-- fct_fta_channel_report: ONE ROW PER FIRST-TOUCH CHANNEL GROUP (channel grain).
-- The final answer: how many journeys each acquisition channel started, how many
-- earned a credited lead / tour, plus simple conversion rates. This is the table
-- a dashboard would chart.

with journeys as (

    select * from {{ ref('fct_fta_journeys') }}

),

channel_report as (

    select
        fta_channel_group,
        count(*)                  as journeys,        -- journeys this channel acquired
        sum(lead_credited)        as leads_credited,   -- credited within 30d
        sum(tour_credited)        as tours_credited,   -- credited within 60d
        sum(lease_signed)         as leases,

        -- conversion rates (cast to numeric so we get decimals, not integer division)
        round(sum(lead_credited)::numeric / count(*), 3) as lead_rate,
        round(sum(tour_credited)::numeric / count(*), 3) as tour_rate

    from journeys
    group by fta_channel_group

)

select * from channel_report
order by journeys desc
