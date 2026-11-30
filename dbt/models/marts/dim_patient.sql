{{ config(materialized='table') }}

select
    patient_id,
    trial_id,
    site_id,
    enrollment_date,
    age,
    sex,
    enrollment_status,
    dbt_valid_from as valid_from,
    dbt_valid_to as valid_to,
    (dbt_valid_to is null) as is_current,
    dbt_scd_id
from {{ ref('patient_history_snapshot') }}
where dbt_valid_to is null
