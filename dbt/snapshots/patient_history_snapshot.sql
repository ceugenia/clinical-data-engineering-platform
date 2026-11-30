{% snapshot patient_history_snapshot %}

{{
    config(
        target_schema='snapshots',
        unique_key='patient_id',
        strategy='timestamp',
        updated_at='source_updated_at',
        invalidate_hard_deletes=False
    )
}}

select
    patient_id::varchar as patient_id,
    trial_id::varchar as trial_id,
    site_id::varchar as site_id,
    enrollment_date::date as enrollment_date,
    age::integer as age,
    sex::varchar as sex,
    enrollment_status::varchar as enrollment_status,
    source_updated_at::timestamptz as source_updated_at
from read_parquet('{{ var("silver_dir") }}/patients.parquet')

{% endsnapshot %}
