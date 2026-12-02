{{ config(tags=['ia'])}}

select 
rr.city,
e.topic,
e.sentiment_label,
count(*) as reviews,
round(avg(e.sentiment_score), 3) as avg_sentiment_score,
round(avg(rr.rating), 2)        as avg_star_rating,
count_if(e.key_issues is not null) as flagged_issues
from {{ source('ai', 'foodisland_enriched_reviews')}} e
inner join {{ ref('foodisland_silv_reviews')}} rr using (review_id)
group by 1, 2, 3
