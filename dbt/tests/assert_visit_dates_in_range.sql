
-- Fail when a clinical trial visit date falls outside
-- the expected operational date range.

select
    visit_id,
    patient_id,
    visit_date
from {{ ref('fct_visit') }}
where
    visit_date < DATE '2020-01-01'
    or visit_date > DATE '2035-12-31'
    or visit_date is null
