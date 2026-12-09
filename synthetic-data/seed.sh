#!/usr/bin/env bash
# Creates the synthetic enterprise warehouse inside the stack's Postgres server.
# Runs as the one-shot `aoa-seed` compose service; connection settings arrive
# as PG* environment variables. Idempotent: an existing warehouse is kept unless
# AOA_DW_FORCE_RELOAD=1.
set -euo pipefail

DB="${AOA_DW_DATABASE:-enterprise_dw}"
READER="${AOA_DW_READER_USER:-aoa_reader}"
DAYS="${AOA_DW_HISTORY_DAYS:-180}"
HERE="$(cd "$(dirname "$0")" && pwd)"

if [ -z "${AOA_DW_READER_PASSWORD:-}" ]; then
  echo "seed: AOA_DW_READER_PASSWORD is empty - run scripts/setup.ps1 to generate .env" >&2
  exit 1
fi

if [ "$(psql -d postgres -tAc "SELECT 1 FROM pg_database WHERE datname = '${DB}'")" != "1" ]; then
  echo "seed: creating database ${DB}"
  psql -d postgres -v ON_ERROR_STOP=1 -qc "CREATE DATABASE \"${DB}\""
fi

loaded="$(psql -d "${DB}" -tAc "SELECT to_regclass('mktg_gold.fct_crm_conv') IS NOT NULL AND to_regclass('hr_gold.fct_pto_bal') IS NOT NULL")"
fresh="f"
if [ "${loaded}" = "t" ]; then
  # The data is generated relative to the day it was loaded ("ends yesterday").
  # KPIs such as "trailing 14 days" or "overdue" drift as the calendar moves on,
  # so a warehouse that no longer ends yesterday is regenerated. Generation is
  # deterministic, so the numbers are identical, just shifted in time.
  fresh="$(psql -d "${DB}" -tAc "SELECT max(spnd_dt) = CURRENT_DATE - 1 FROM mktg_gold.fct_ad_spnd_dly")"
fi
if [ "${loaded}" = "t" ] && [ "${fresh}" = "t" ] && [ "${AOA_DW_FORCE_RELOAD:-0}" != "1" ]; then
  echo "seed: warehouse already loaded and current - keeping it (set AOA_DW_FORCE_RELOAD=1 to regenerate)"
else
  if [ "${loaded}" = "t" ] && [ "${fresh}" != "t" ]; then
    echo "seed: warehouse dates are stale - regenerating so it ends yesterday"
  fi
  echo "seed: generating ${DAYS} days of marketing history (mktg_gold)"
  psql -d "${DB}" -q -v ON_ERROR_STOP=1 -v history_days="${DAYS}" -f "${HERE}/01_marketing_schema.sql"
  echo "seed: generating employee-experience data (hr_gold)"
  psql -d "${DB}" -q -v ON_ERROR_STOP=1 -f "${HERE}/02_employee_hr_schema.sql"
fi

psql -d "${DB}" -q -v ON_ERROR_STOP=1 -v db="${DB}" -v reader="${READER}" \
     -v reader_pw="${AOA_DW_READER_PASSWORD}" -f "${HERE}/99_reader_role.sql"

echo "seed: row counts"
psql -d "${DB}" -At -F ' = ' <<'SQL'
SELECT 'mktg_gold.dim_cmpgn_mstr',  count(*) FROM mktg_gold.dim_cmpgn_mstr  UNION ALL
SELECT 'mktg_gold.dim_acct_mstr',   count(*) FROM mktg_gold.dim_acct_mstr   UNION ALL
SELECT 'mktg_gold.fct_ad_spnd_dly', count(*) FROM mktg_gold.fct_ad_spnd_dly UNION ALL
SELECT 'mktg_gold.fct_crm_conv',    count(*) FROM mktg_gold.fct_crm_conv    UNION ALL
SELECT 'hr_gold.dim_emp_mstr',      count(*) FROM hr_gold.dim_emp_mstr      UNION ALL
SELECT 'hr_gold.fct_onb_task',      count(*) FROM hr_gold.fct_onb_task      UNION ALL
SELECT 'hr_gold.fct_lms_enrl',      count(*) FROM hr_gold.fct_lms_enrl      UNION ALL
SELECT 'hr_gold.fct_pto_bal',       count(*) FROM hr_gold.fct_pto_bal;
SQL
echo "seed: done"
