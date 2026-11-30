select patient_id
from {{ ref('dim_patient_history') }}
group by patient_id
having sum(case when is_current then 1 else 0 end) <> 1
