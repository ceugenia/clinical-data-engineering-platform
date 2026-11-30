select
    current_version.patient_id,
    current_version.dbt_scd_id as version_a,
    next_version.dbt_scd_id as version_b
from {{ ref('dim_patient_history') }} as current_version
inner join {{ ref('dim_patient_history') }} as next_version
    on current_version.patient_id = next_version.patient_id
   and current_version.dbt_scd_id <> next_version.dbt_scd_id
   and current_version.valid_from < coalesce(next_version.valid_to, timestamp '9999-12-31 00:00:00')
   and next_version.valid_from < coalesce(current_version.valid_to, timestamp '9999-12-31 00:00:00')
