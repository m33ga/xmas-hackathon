-- Re-score stored review results with the current risk formula (contracts/review.py `risk_score`):
-- findings with the same kind and target count once at their highest severity; each adds its weight
-- (high 0.5, medium 0.2, low 0.07, halved without citations) to the risk that is left; capped at 99.
update review
set result = jsonb_set(result, '{risk_score}', to_jsonb(s.score))
from (
    select r.id,
           least(99, floor(100 * (1 - coalesce(exp(sum(ln(1 - w.weight))), 1)) + 0.5))::int as score
    from review r
    left join lateral (
        select max(case f->>'severity' when 'high' then 2 when 'medium' then 1 else 0 end) as severity,
               bool_or(jsonb_array_length(coalesce(f->'citations', '[]'::jsonb)) > 0) as sourced
        from jsonb_array_elements(coalesce(r.result->'findings', '[]'::jsonb)) f
        group by f->>'kind', f->>'target'
    ) g on true
    left join lateral (
        select (case g.severity when 2 then 0.5 when 1 then 0.2 when 0 then 0.07 end)
               * (case when g.sourced then 1 else 0.5 end) as weight
    ) w on true
    where r.result is not null
    group by r.id
) s
where review.id = s.id;
