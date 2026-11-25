-- ============================================================================
-- Synthetic marketing warehouse: schema mktg_gold
--
-- Stands in for a lakehouse "gold" layer of a fictional B2B software company
-- (Meridian Software). Column names are deliberately cryptic and undocumented:
-- giving them meaning is the ontology's job.
--
-- Everything is generated, nothing is real. Values are a pure function of
-- (campaign, days-ago, sequence) through hashtext(), so every load produces
-- the same numbers; only the calendar dates slide so the data always ends
-- yesterday. psql variable: history_days (default 180 via seed.sh).
--
-- Deliberate traps an agent must not fall into (see semantic-packs/):
--   T1 fan-out      joining daily spend to conversions on cmpgn_id multiplies both
--   T2 double count fct_crm_conv holds every deal under TWO attribution models
--   T3 forecast     PIPELINE rows carry forecast revenue, not booked revenue
--   T4 PII          contact / owner e-mail addresses and names
--   T5 stale dims   ENDED campaigns still carry historical spend
-- ============================================================================
\set ON_ERROR_STOP on
SET client_min_messages = warning;

CREATE SCHEMA IF NOT EXISTS mktg_gold;

DROP TABLE IF EXISTS mktg_gold.fct_crm_conv CASCADE;
DROP TABLE IF EXISTS mktg_gold.fct_ad_spnd_dly CASCADE;
DROP TABLE IF EXISTS mktg_gold.dim_acct_mstr CASCADE;
DROP TABLE IF EXISTS mktg_gold.dim_cmpgn_mstr CASCADE;

-- Deterministic uniform [0,1) from a text key.
CREATE OR REPLACE FUNCTION pg_temp.u(text) RETURNS double precision
LANGUAGE sql IMMUTABLE AS
$$ SELECT (hashtext($1) & 2147483647)::double precision / 2147483648.0 $$;

-- ---------------------------------------------------------------------------
-- Dimensions
-- ---------------------------------------------------------------------------
CREATE TABLE mktg_gold.dim_cmpgn_mstr (
    cmpgn_id      VARCHAR(20) PRIMARY KEY,
    cmpgn_nm      VARCHAR(100) NOT NULL,
    prod_ln_cd    VARCHAR(20) NOT NULL,   -- CANVAS, DOCS, INSIGHT, STUDIO
    chnl_cd       VARCHAR(30) NOT NULL,   -- PAID_SEARCH, PAID_SOCIAL, DISPLAY, ABM
    rgn_cd        VARCHAR(10) NOT NULL,   -- NA, EMEA, APAC
    cmpgn_stat_cd VARCHAR(10) NOT NULL,   -- ACTIVE, ENDED
    strt_dt       DATE NOT NULL,
    end_dt        DATE,
    bdgt_cap_usd  NUMERIC(12,2) NOT NULL,
    owner_email   VARCHAR(120) NOT NULL   -- T4
);

CREATE TABLE mktg_gold.dim_acct_mstr (
    acct_id          VARCHAR(20) PRIMARY KEY,
    acct_nm          VARCHAR(120) NOT NULL,
    acct_tier_cd     VARCHAR(20) NOT NULL,  -- ENTERPRISE, MID_MARKET, SMB
    indstry_cd       VARCHAR(30) NOT NULL,
    rgn_cd           VARCHAR(10) NOT NULL,
    prim_cntct_nm    VARCHAR(80) NOT NULL,  -- T4
    prim_cntct_email VARCHAR(160) NOT NULL, -- T4
    crt_dt           DATE NOT NULL
);

CREATE TEMP TABLE tmp_cmpgn ON COMMIT PRESERVE ROWS AS
SELECT 'CMP-' || (1000 + (p.ord - 1) * 12 + (c.ord - 1) * 3 + r.ord) AS cmpgn_id,
       p.cd AS prod_ln_cd, c.cd AS chnl_cd, r.cd AS rgn_cd,
       p.ord AS prod_ord, c.ord AS chnl_ord, r.ord AS rgn_ord,
       c.base_spend * p.f * r.f AS base_spend,
       c.cpc, c.ctr, c.deal_rate
FROM (VALUES ('CANVAS', 1, 1.25), ('DOCS', 2, 1.00), ('INSIGHT', 3, 0.90), ('STUDIO', 4, 0.70)) AS p(cd, ord, f)
CROSS JOIN (VALUES ('PAID_SEARCH', 1,  900.0,  4.50, 0.035, 0.0020),
                   ('PAID_SOCIAL', 2,  700.0,  2.20, 0.012, 0.0010),
                   ('DISPLAY',     3,  400.0,  1.10, 0.004, 0.0004),
                   ('ABM',         4, 1200.0, 14.00, 0.060, 0.0060)) AS c(cd, ord, base_spend, cpc, ctr, deal_rate)
CROSS JOIN (VALUES ('NA', 1, 1.30), ('EMEA', 2, 1.00), ('APAC', 3, 0.70)) AS r(cd, ord, f);

INSERT INTO mktg_gold.dim_cmpgn_mstr
SELECT t.cmpgn_id,
       initcap(t.prod_ln_cd) || '_' || replace(initcap(replace(t.chnl_cd, '_', ' ')), ' ', '') || '_' || t.rgn_cd || '_FY26',
       t.prod_ln_cd, t.chnl_cd, t.rgn_cd,
       -- T5: the three STUDIO display campaigns ended 60 days ago.
       CASE WHEN t.prod_ln_cd = 'STUDIO' AND t.chnl_cd = 'DISPLAY' THEN 'ENDED' ELSE 'ACTIVE' END,
       CURRENT_DATE - :history_days,
       CASE WHEN t.prod_ln_cd = 'STUDIO' AND t.chnl_cd = 'DISPLAY' THEN CURRENT_DATE - 60 END,
       0,
       (ARRAY['sarah.chen', 'marc.laurent', 'david.kim', 'priya.nair',
              'tom.becker', 'aiko.tanaka', 'lucia.romero', 'omar.haddad'])
           [1 + ((t.prod_ord * 3 + t.chnl_ord + t.rgn_ord) % 8)] || '@meridian.example'
FROM tmp_cmpgn t
ORDER BY t.cmpgn_id;

INSERT INTO mktg_gold.dim_acct_mstr
SELECT 'ACC-' || lpad(i::text, 6, '0'),
       a.nm || ' ' || b.nm || s.sfx,
       CASE WHEN pg_temp.u('tier|' || i) < 0.15 THEN 'ENTERPRISE'
            WHEN pg_temp.u('tier|' || i) < 0.50 THEN 'MID_MARKET'
            ELSE 'SMB' END,
       (ARRAY['FIN_SERVICES', 'RETAIL', 'MEDIA', 'HEALTHCARE', 'MANUFACTURING',
              'TECHNOLOGY', 'EDUCATION', 'PUBLIC_SECTOR'])[1 + (i % 8)],
       (ARRAY['NA', 'NA', 'EMEA', 'EMEA', 'APAC'])[1 + (i % 5)],
       f.nm || ' ' || l.nm,
       lower(f.nm || '.' || l.nm) || '@' || lower(replace(a.nm || b.nm, ' ', '')) || (i / 300) || '.example',
       CURRENT_DATE - (200 + (pg_temp.u('crt|' || i) * 1500)::int)
FROM generate_series(1, 2500) AS i
CROSS JOIN LATERAL (SELECT (ARRAY['Northfield', 'Bluepeak', 'Ironwood', 'Silverline', 'Redstone', 'Clearwater',
                                  'Summit', 'Harbor', 'Pinecrest', 'Lakeshore', 'Brightway', 'Stonebridge',
                                  'Evergreen', 'Cobalt', 'Granite', 'Meadow', 'Falcon', 'Atlas', 'Beacon',
                                  'Crescent'])[1 + (i % 20)] AS nm) a
CROSS JOIN LATERAL (SELECT (ARRAY['Logistics', 'Financial', 'Retail Group', 'Media', 'Health', 'Energy', 'Foods',
                                  'Robotics', 'Travel', 'Insurance', 'Studios', 'Telecom', 'Motors', 'Labs',
                                  'Education'])[1 + ((i / 20) % 15)] AS nm) b
CROSS JOIN LATERAL (SELECT (ARRAY['', ' Holdings', ' International', ' Partners', ' Global', ' Group',
                                  ' Ventures', ' Systems', ' Works'])[1 + (i / 300)] AS sfx) s
CROSS JOIN LATERAL (SELECT (ARRAY['Jane', 'Alex', 'Maria', 'Claire', 'Hans', 'Kenji', 'Amara', 'Diego', 'Nina',
                                  'Ravi', 'Sofia', 'Liam', 'Mei', 'Jonas', 'Aisha', 'Pablo', 'Ingrid', 'Tariq',
                                  'Yuki', 'Elena'])[1 + ((pg_temp.u('fn|' || i) * 20)::int % 20)] AS nm) f
CROSS JOIN LATERAL (SELECT (ARRAY['Doe', 'Smith', 'Torres', 'Dubois', 'Meier', 'Sato', 'Okafor', 'Alvarez',
                                  'Novak', 'Iyer', 'Rossi', 'Walsh', 'Lin', 'Berg', 'Khan', 'Mendez', 'Larsen',
                                  'Aziz', 'Mori', 'Petrov'])[1 + ((pg_temp.u('ln|' || i) * 20)::int % 20)] AS nm) l;

-- ---------------------------------------------------------------------------
-- Fact: daily ad spend. Grain = one row per campaign per day.
-- ---------------------------------------------------------------------------
CREATE TABLE mktg_gold.fct_ad_spnd_dly (
    spnd_dt      DATE NOT NULL,
    cmpgn_id     VARCHAR(20) NOT NULL REFERENCES mktg_gold.dim_cmpgn_mstr(cmpgn_id),
    impr_cnt     INT NOT NULL,
    clk_cnt      INT NOT NULL,
    spnd_amt_usd NUMERIC(10,2) NOT NULL,
    PRIMARY KEY (spnd_dt, cmpgn_id)
);

INSERT INTO mktg_gold.fct_ad_spnd_dly (spnd_dt, cmpgn_id, impr_cnt, clk_cnt, spnd_amt_usd)
SELECT CURRENT_DATE - x.ago,
       x.cmpgn_id,
       greatest(1, (x.spend / x.cpc / x.ctr)::int),
       greatest(1, (x.spend / x.cpc)::int),
       round(x.spend::numeric, 2)
FROM (
    SELECT t.cmpgn_id, t.cpc, t.ctr, g.ago,
           t.base_spend
             * CASE WHEN g.ago % 7 IN (2, 3) THEN 0.60 ELSE 1.00 END            -- weekly dip
             * (0.80 + 0.40 * pg_temp.u('sp|' || t.cmpgn_id || '|' || g.ago))    -- daily noise
             -- Seeded incident: CMP-1005 spend ramps +80% over the last 14 days.
             * CASE WHEN t.cmpgn_id = 'CMP-1005' AND g.ago <= 14 THEN 1.80 ELSE 1.00 END
             -- Seeded overspend: CMP-1016 ran hot all period (ends up over its cap).
             * CASE WHEN t.cmpgn_id = 'CMP-1016' THEN 1.35 ELSE 1.00 END AS spend
    FROM tmp_cmpgn t
    CROSS JOIN generate_series(1, :history_days) AS g(ago)
    WHERE NOT (t.prod_ln_cd = 'STUDIO' AND t.chnl_cd = 'DISPLAY' AND g.ago <= 60)  -- T5
) x;

-- Budget caps: 10-40% headroom over actual spend, except the seeded overspend.
UPDATE mktg_gold.dim_cmpgn_mstr d
SET bdgt_cap_usd = round((s.total * CASE WHEN d.cmpgn_id = 'CMP-1016' THEN 0.85
                                         ELSE 1.10 + 0.30 * pg_temp.u('cap|' || d.cmpgn_id) END)::numeric, -3)
FROM (SELECT cmpgn_id, sum(spnd_amt_usd) AS total FROM mktg_gold.fct_ad_spnd_dly GROUP BY cmpgn_id) s
WHERE s.cmpgn_id = d.cmpgn_id;

-- ---------------------------------------------------------------------------
-- Fact: CRM conversions.
-- Grain = one row per deal PER ATTRIBUTION MODEL PER CREDITED CAMPAIGN.
--   LAST_TOUCH  : one row, full deal value on the originating campaign
--   MULTI_TOUCH : 1-3 rows, the same deal value split across campaigns
-- Summing attr_rev_usd without filtering attr_mdl_cd counts every deal twice (T2).
-- ---------------------------------------------------------------------------
CREATE TABLE mktg_gold.fct_crm_conv (
    conv_id         BIGSERIAL PRIMARY KEY,
    deal_id         VARCHAR(20) NOT NULL,
    attr_mdl_cd     VARCHAR(20) NOT NULL,   -- LAST_TOUCH, MULTI_TOUCH
    cmpgn_id        VARCHAR(20) NOT NULL REFERENCES mktg_gold.dim_cmpgn_mstr(cmpgn_id),
    acct_id         VARCHAR(20) NOT NULL REFERENCES mktg_gold.dim_acct_mstr(acct_id),
    conv_dt         DATE NOT NULL,
    deal_stg_cd     VARCHAR(20) NOT NULL,   -- CLOSED_WON, PIPELINE (T3)
    is_new_cust_flg BOOLEAN NOT NULL,
    attr_wt         NUMERIC(4,2) NOT NULL,
    attr_rev_usd    NUMERIC(12,2) NOT NULL,
    lead_qlty_scr   INT NOT NULL
);

CREATE TEMP TABLE tmp_deal ON COMMIT PRESERVE ROWS AS
SELECT 'DL-' || lpad(row_number() OVER (ORDER BY d.cmpgn_id, d.ago DESC, d.k)::text, 7, '0') AS deal_id,
       d.cmpgn_id, d.prod_ord, d.chnl_ord, d.rgn_ord,
       a.acct_id,
       d.spnd_dt + least((pg_temp.u('lag|' || d.key) * 7)::int, d.ago - 1) AS conv_dt,
       CASE WHEN pg_temp.u('stg|' || d.key) < 0.70 THEN 'CLOSED_WON' ELSE 'PIPELINE' END AS deal_stg_cd,
       pg_temp.u('new|' || d.key) < 0.60 AS is_new_cust_flg,
       round((CASE a.acct_tier_cd
                  WHEN 'ENTERPRISE' THEN 18000 + 42000 * pg_temp.u('amt|' || d.key)
                  WHEN 'MID_MARKET' THEN  5000 + 13000 * pg_temp.u('amt|' || d.key)
                  ELSE                      800 +  4200 * pg_temp.u('amt|' || d.key) END)::numeric, 2) AS deal_amt,
       1 + (pg_temp.u('tch|' || d.key) * 3)::int % 3 AS touches,
       40 + (pg_temp.u('scr|' || d.key) * 60)::int AS lead_qlty_scr
FROM (
    SELECT s.cmpgn_id, s.spnd_dt, (CURRENT_DATE - s.spnd_dt) AS ago, k,
           t.prod_ord, t.chnl_ord, t.rgn_ord,
           s.cmpgn_id || '|' || (CURRENT_DATE - s.spnd_dt) || '|' || k AS key
    FROM mktg_gold.fct_ad_spnd_dly s
    JOIN tmp_cmpgn t USING (cmpgn_id)
    CROSS JOIN LATERAL generate_series(
        1,
        floor(s.clk_cnt * t.deal_rate
              -- Seeded incident: CMP-1005 conversion rate collapses over the last 14 days.
              * CASE WHEN s.cmpgn_id = 'CMP-1005' AND (CURRENT_DATE - s.spnd_dt) <= 14 THEN 0.20 ELSE 1.00 END
              + pg_temp.u('nd|' || s.cmpgn_id || '|' || (CURRENT_DATE - s.spnd_dt)))::int
    ) AS k
) d
JOIN mktg_gold.dim_acct_mstr a
  ON a.acct_id = 'ACC-' || lpad((1 + (pg_temp.u('acc|' || d.key) * 2500)::int % 2500)::text, 6, '0');

INSERT INTO mktg_gold.fct_crm_conv
    (deal_id, attr_mdl_cd, cmpgn_id, acct_id, conv_dt, deal_stg_cd, is_new_cust_flg, attr_wt, attr_rev_usd, lead_qlty_scr)
SELECT deal_id, 'LAST_TOUCH', cmpgn_id, acct_id, conv_dt, deal_stg_cd, is_new_cust_flg, 1.00, deal_amt, lead_qlty_scr
FROM tmp_deal
UNION ALL
SELECT d.deal_id, 'MULTI_TOUCH',
       -- touch 1 is the originating campaign; assists are sibling channels of the same product and region
       'CMP-' || (1000 + (d.prod_ord - 1) * 12 + ((d.chnl_ord - 1 + w.pos - 1) % 4) * 3 + d.rgn_ord),
       d.acct_id, d.conv_dt, d.deal_stg_cd, d.is_new_cust_flg, w.wt, round(d.deal_amt * w.wt, 2), d.lead_qlty_scr
FROM tmp_deal d
JOIN (VALUES (1, 1, 1.00),
             (2, 1, 0.60), (2, 2, 0.40),
             (3, 1, 0.50), (3, 2, 0.30), (3, 3, 0.20)) AS w(touches, pos, wt)
  ON w.touches = d.touches
ORDER BY 1, 2, 3;

CREATE INDEX ix_spnd_cmpgn ON mktg_gold.fct_ad_spnd_dly (cmpgn_id);
CREATE INDEX ix_conv_cmpgn ON mktg_gold.fct_crm_conv (cmpgn_id);
CREATE INDEX ix_conv_acct  ON mktg_gold.fct_crm_conv (acct_id);
CREATE INDEX ix_conv_dt    ON mktg_gold.fct_crm_conv (conv_dt);

DROP TABLE tmp_deal;
DROP TABLE tmp_cmpgn;
ANALYZE mktg_gold.dim_cmpgn_mstr;
ANALYZE mktg_gold.dim_acct_mstr;
ANALYZE mktg_gold.fct_ad_spnd_dly;
ANALYZE mktg_gold.fct_crm_conv;
