-- ============================================================================
-- Synthetic employee-experience warehouse: schema hr_gold
--
-- The ANALYTICAL mirror of hire-to-retire systems (HRIS, ITSM, identity, LMS)
-- for the fictional Meridian Software. Read-only reporting data: transactions
-- such as booking leave or opening a ticket belong to action tools, never SQL.
--
-- Generated, deterministic, no real people. Dates slide so that "hired in the
-- last 120 days" always has members.
--
-- Deliberate traps (see semantic-packs/employee_experience.yaml):
--   H1 derived status  there is no OVERDUE status: overdue = PENDING and past due
--   H2 population      TERMINATED employees still have task / training rows
--   H3 optional rows   fct_lms_enrl mixes mandatory and elective courses
--   H4 PII             names and e-mail addresses
--   H5 hierarchy       mgr_emp_id is a self-reference
-- ============================================================================
\set ON_ERROR_STOP on
SET client_min_messages = warning;

CREATE SCHEMA IF NOT EXISTS hr_gold;

DROP TABLE IF EXISTS hr_gold.fct_pto_bal CASCADE;
DROP TABLE IF EXISTS hr_gold.fct_lms_enrl CASCADE;
DROP TABLE IF EXISTS hr_gold.fct_onb_task CASCADE;
DROP TABLE IF EXISTS hr_gold.dim_emp_mstr CASCADE;

CREATE OR REPLACE FUNCTION pg_temp.u(text) RETURNS double precision
LANGUAGE sql IMMUTABLE AS
$$ SELECT (hashtext($1) & 2147483647)::double precision / 2147483648.0 $$;

-- ---------------------------------------------------------------------------
-- Dimension: employees (640; the last 70 were hired within 120 days)
-- ---------------------------------------------------------------------------
CREATE TABLE hr_gold.dim_emp_mstr (
    emp_id        VARCHAR(20) PRIMARY KEY,
    emp_full_nm   VARCHAR(80) NOT NULL,    -- H4
    emp_email     VARCHAR(120) NOT NULL,   -- H4
    dept_nm       VARCHAR(50) NOT NULL,
    cost_ctr_cd   VARCHAR(10) NOT NULL,
    work_cntry_cd VARCHAR(2) NOT NULL,     -- US, IN, DE, GB, JP, CA
    job_band_cd   VARCHAR(4) NOT NULL,     -- L3..L7
    hire_dt       DATE NOT NULL,
    emp_stat_cd   VARCHAR(12) NOT NULL,    -- ACTIVE, TERMINATED (H2)
    term_dt       DATE,
    mgr_emp_id    VARCHAR(20) REFERENCES hr_gold.dim_emp_mstr(emp_id)  -- H5
);

INSERT INTO hr_gold.dim_emp_mstr
SELECT 'EMP-' || (10000 + i),
       f.nm || ' ' || l.nm,
       lower(f.nm || '.' || l.nm) || i || '@meridian.example',
       d.nm,
       'CC' || (100 + d.idx * 10),
       (ARRAY['US', 'US', 'US', 'IN', 'IN', 'DE', 'GB', 'JP', 'CA'])[1 + ((pg_temp.u('cty|' || i) * 9)::int % 9)],
       CASE WHEN i = 1 THEN 'L7' WHEN i <= 8 THEN 'L6' WHEN i <= 40 THEN 'L5'
            ELSE (ARRAY['L3', 'L3', 'L4', 'L4', 'L5'])[1 + ((pg_temp.u('bnd|' || i) * 5)::int % 5)] END,
       h.hire_dt,
       CASE WHEN i > 40 AND i <= 570 AND pg_temp.u('trm|' || i) < 0.08 THEN 'TERMINATED' ELSE 'ACTIVE' END,
       CASE WHEN i > 40 AND i <= 570 AND pg_temp.u('trm|' || i) < 0.08
            THEN CURRENT_DATE - (1 + (pg_temp.u('trd|' || i) * 110)::int) END,
       -- i=1 is the CEO; 2..8 report to the CEO; 9..40 are managers reporting to 2..8;
       -- everyone else reports to a manager in 9..40.
       CASE WHEN i = 1 THEN NULL
            WHEN i <= 8 THEN 'EMP-10001'
            WHEN i <= 40 THEN 'EMP-' || (10002 + (i % 7))
            ELSE 'EMP-' || (10009 + (i % 32)) END
FROM generate_series(1, 640) AS i
CROSS JOIN LATERAL (SELECT 1 + (i % 8) AS idx) dx
CROSS JOIN LATERAL (SELECT dx.idx, (ARRAY['Product Engineering', 'Cloud Infrastructure', 'Enterprise Marketing',
                                          'Sales', 'Customer Success', 'Finance', 'People & Culture',
                                          'Design'])[dx.idx] AS nm) d
CROSS JOIN LATERAL (SELECT CASE WHEN i <= 570
                                THEN CURRENT_DATE - (121 + (pg_temp.u('hir|' || i) * 2000)::int)
                                ELSE CURRENT_DATE - (1 + (pg_temp.u('hir|' || i) * 119)::int) END AS hire_dt) h
CROSS JOIN LATERAL (SELECT (ARRAY['Arjun', 'Elena', 'Devon', 'Mina', 'Lucas', 'Fatima', 'Noah', 'Yara', 'Kai',
                                  'Sana', 'Oskar', 'Leila', 'Mateo', 'Hana', 'Felix', 'Zoe', 'Imran', 'Greta',
                                  'Rohan', 'Clara'])[1 + ((pg_temp.u('efn|' || i) * 20)::int % 20)] AS nm) f
CROSS JOIN LATERAL (SELECT (ARRAY['Patel', 'Rostova', 'Brooks', 'Park', 'Weber', 'Hassan', 'Clark', 'Nasser',
                                  'Tanaka', 'Mirza', 'Lind', 'Farah', 'Silva', 'Ito', 'Braun', 'Marsh', 'Sheikh',
                                  'Holm', 'Mehta', 'Vidal'])[1 + ((pg_temp.u('eln|' || i) * 20)::int % 20)] AS nm) l
ORDER BY i;

-- ---------------------------------------------------------------------------
-- Fact: onboarding tasks for the recent-hire cohort.
-- Grain = one row per employee per task. Tasks come from four source systems.
-- ---------------------------------------------------------------------------
CREATE TABLE hr_gold.fct_onb_task (
    task_id      BIGSERIAL PRIMARY KEY,
    emp_id       VARCHAR(20) NOT NULL REFERENCES hr_gold.dim_emp_mstr(emp_id),
    sys_src_cd   VARCHAR(20) NOT NULL,   -- HRIS, ITSM, IDP, LMS
    task_nm      VARCHAR(100) NOT NULL,
    task_stat_cd VARCHAR(12) NOT NULL,   -- COMPLETED, PENDING, CANCELLED (H1: no OVERDUE)
    due_dt       DATE NOT NULL,
    cmpl_dt      DATE
);

INSERT INTO hr_gold.fct_onb_task (emp_id, sys_src_cd, task_nm, task_stat_cd, due_dt, cmpl_dt)
SELECT x.emp_id, x.sys_src_cd, x.task_nm,
       CASE WHEN x.done THEN 'COMPLETED' WHEN x.cancelled THEN 'CANCELLED' ELSE 'PENDING' END,
       x.due_dt,
       CASE WHEN x.done THEN least(CURRENT_DATE - 1, x.hire_dt + x.done_after) END
FROM (
    SELECT e.emp_id, e.hire_dt, t.sys_src_cd, t.task_nm,
           e.hire_dt + t.due_days AS due_dt,
           -- The longer someone has been here, the likelier a task is done; identity
           -- (IDP) tasks lag the most, which is what the diagnostic agent should find.
           pg_temp.u('don|' || e.emp_id || t.task_nm)
               < least(0.97, (CURRENT_DATE - e.hire_dt)::double precision / (t.due_days * 1.6))
                 * CASE WHEN t.sys_src_cd = 'IDP' THEN 0.70 ELSE 1.00 END AS done,
           pg_temp.u('can|' || e.emp_id || t.task_nm) < 0.02 AS cancelled,
           greatest(1, (pg_temp.u('dly|' || e.emp_id || t.task_nm) * t.due_days * 1.4)::int) AS done_after
    FROM hr_gold.dim_emp_mstr e
    JOIN (VALUES ('HRIS', 'Tax & Direct Deposit Setup',     5, NULL),
                 ('HRIS', 'Benefits Enrollment',           30, NULL),
                 ('ITSM', 'Laptop Provisioning',            3, NULL),
                 ('ITSM', 'Building Badge & Lab Access',    7, NULL),
                 ('IDP',  'SSO & MFA Hardware Key Activation', 2, NULL),
                 ('LMS',  'Day-1 Orientation',              1, NULL),
                 ('LMS',  'Code of Conduct Acknowledgment', 14, NULL),
                 ('HRIS', 'Works Council Acknowledgment',  10, 'DE'),
                 ('HRIS', 'Provident Fund Registration',   15, 'IN')) AS t(sys_src_cd, task_nm, due_days, only_cntry)
      ON t.only_cntry IS NULL OR t.only_cntry = e.work_cntry_cd
    WHERE e.hire_dt >= CURRENT_DATE - 120
) x
ORDER BY x.emp_id, x.due_dt, x.task_nm;

-- ---------------------------------------------------------------------------
-- Fact: learning enrollments. Grain = one row per employee per course.
-- ---------------------------------------------------------------------------
CREATE TABLE hr_gold.fct_lms_enrl (
    enrl_id     BIGSERIAL PRIMARY KEY,
    emp_id      VARCHAR(20) NOT NULL REFERENCES hr_gold.dim_emp_mstr(emp_id),
    course_nm   VARCHAR(100) NOT NULL,
    is_mand_flg BOOLEAN NOT NULL,        -- H3
    cmpl_pct    INT NOT NULL CHECK (cmpl_pct BETWEEN 0 AND 100),
    due_dt      DATE,
    cmpl_dt     DATE
);

INSERT INTO hr_gold.fct_lms_enrl (emp_id, course_nm, is_mand_flg, cmpl_pct, due_dt, cmpl_dt)
SELECT x.emp_id, x.course_nm, x.is_mand_flg,
       CASE WHEN x.r < x.p_done THEN 100 ELSE ((x.r - x.p_done) / (1 - x.p_done) * 9)::int * 10 END,
       x.due_dt,
       CASE WHEN x.r < x.p_done THEN x.due_dt - (1 + (pg_temp.u('lcd|' || x.emp_id || x.course_nm) * 40)::int) END
FROM (
    SELECT e.emp_id, c.course_nm, c.is_mand_flg,
           pg_temp.u('lms|' || e.emp_id || c.course_nm) AS r,
           CASE WHEN c.is_mand_flg THEN 0.82 ELSE 0.45 END AS p_done,
           CASE WHEN c.is_mand_flg
                THEN CURRENT_DATE + (-60 + (pg_temp.u('ldu|' || e.emp_id || c.course_nm) * 120)::int) END AS due_dt
    FROM hr_gold.dim_emp_mstr e
    JOIN (VALUES ('AI Ethics & Responsible Use',     TRUE,  NULL,  1.00),
                 ('Security Awareness',              TRUE,  NULL,  1.00),
                 ('Code of Conduct',                 TRUE,  NULL,  1.00),
                 ('Anti-Harassment',                 TRUE,  NULL,  1.00),
                 ('GDPR Data Privacy Essentials',    TRUE,  'EU',  1.00),
                 ('Prompt Engineering Foundations',  FALSE, NULL,  0.35),
                 ('Leading Distributed Teams',       FALSE, NULL,  0.20),
                 ('SQL for Analysts',                FALSE, NULL,  0.25)) AS c(course_nm, is_mand_flg, only_rgn, take_rate)
      ON (c.only_rgn IS NULL OR e.work_cntry_cd IN ('DE', 'GB'))
     AND pg_temp.u('enr|' || e.emp_id || c.course_nm) < c.take_rate
) x
ORDER BY x.emp_id, x.course_nm;

-- ---------------------------------------------------------------------------
-- Fact: paid-time-off balances for the current year.
-- Grain = one row per employee per leave type.
-- ---------------------------------------------------------------------------
CREATE TABLE hr_gold.fct_pto_bal (
    emp_id      VARCHAR(20) NOT NULL REFERENCES hr_gold.dim_emp_mstr(emp_id),
    pto_typ_cd  VARCHAR(12) NOT NULL,    -- VACATION, SICK
    bal_yr      INT NOT NULL,
    accr_days   NUMERIC(5,1) NOT NULL,
    used_days   NUMERIC(5,1) NOT NULL,
    PRIMARY KEY (emp_id, pto_typ_cd, bal_yr)
);

INSERT INTO hr_gold.fct_pto_bal
SELECT e.emp_id, p.cd, extract(year FROM CURRENT_DATE)::int,
       p.accr + CASE WHEN e.work_cntry_cd IN ('DE', 'GB') AND p.cd = 'VACATION' THEN 8 ELSE 0 END,
       round((p.accr * pg_temp.u('pto|' || e.emp_id || p.cd) * p.use_f)::numeric * 2) / 2
FROM hr_gold.dim_emp_mstr e
CROSS JOIN (VALUES ('VACATION', 20.0, 0.90), ('SICK', 10.0, 0.40)) AS p(cd, accr, use_f)
WHERE e.emp_stat_cd = 'ACTIVE'
ORDER BY e.emp_id, p.cd;

CREATE INDEX ix_emp_mgr  ON hr_gold.dim_emp_mstr (mgr_emp_id);
CREATE INDEX ix_onb_emp  ON hr_gold.fct_onb_task (emp_id);
CREATE INDEX ix_lms_emp  ON hr_gold.fct_lms_enrl (emp_id);

ANALYZE hr_gold.dim_emp_mstr;
ANALYZE hr_gold.fct_onb_task;
ANALYZE hr_gold.fct_lms_enrl;
ANALYZE hr_gold.fct_pto_bal;
