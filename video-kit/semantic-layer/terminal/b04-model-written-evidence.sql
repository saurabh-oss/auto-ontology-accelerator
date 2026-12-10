WITH spend_recent AS (
  SELECT cmpgn_id,
         SUM(spnd_amt_usd) AS spend_total,
         COUNT(DISTINCT spnd_dt) AS days
  FROM mktg_gold.fct_ad_spnd_dly
  WHERE spnd_dt >= CURRENT_DATE - 14
    AND spnd_dt < CURRENT_DATE
  GROUP BY cmpgn_id
),
spend_prior AS (
  SELECT cmpgn_id,
         SUM(spnd_amt_usd) AS spend_total,
         COUNT(DISTINCT spnd_dt) AS days
  FROM mktg_gold.fct_ad_spnd_dly
  WHERE spnd_dt >= CURRENT_DATE - 28
    AND spnd_dt < CURRENT_DATE - 14
  GROUP BY cmpgn_id
),
rev_recent AS (
  SELECT cmpgn_id,
         SUM(attr_rev_usd) AS rev_total
  FROM mktg_gold.fct_crm_conv
  WHERE deal_stg_cd = 'CLOSED_WON'
    AND attr_mdl_cd = 'LAST_TOUCH'
    AND conv_dt >= CURRENT_DATE - 14
    AND conv_dt < CURRENT_DATE
  GROUP BY cmpgn_id
),
rev_prior AS (
  SELECT cmpgn_id,
         SUM(attr_rev_usd) AS rev_total
  FROM mktg_gold.fct_crm_conv
  WHERE deal_stg_cd = 'CLOSED_WON'
    AND attr_mdl_cd = 'LAST_TOUCH'
    AND conv_dt >= CURRENT_DATE - 28
    AND conv_dt < CURRENT_DATE - 14
  GROUP BY cmpgn_id
)
SELECT s.cmpgn_id,
       CAST(rr.rev_total / NULLIF(s.spend_total,0) AS NUMERIC) AS roas_recent,
       CAST(pr.rev_total / NULLIF(ps.spend_total,0) AS NUMERIC) AS roas_prior,
       CAST(s.spend_total / NULLIF(s.days,0) AS NUMERIC) AS daily_spend_recent_usd,
       CAST(ps.spend_total / NULLIF(ps.days,0) AS NUMERIC) AS daily_spend_prior_usd
FROM spend_recent s
JOIN rev_recent rr USING (cmpgn_id)
JOIN spend_prior ps USING (cmpgn_id)
JOIN rev_prior pr USING (cmpgn_id)
WHERE (CAST(s.spend_total / NULLIF(s.days,0) AS NUMERIC) >= 1.5 * CAST(ps.spend_total / NULLIF(ps.days,0) AS NUMERIC))
  AND (CAST(rr.rev_total / NULLIF(s.spend_total,0) AS NUMERIC) < 0.5 * CAST(pr.rev_total / NULLIF(ps.spend_total,0) AS NUMERIC))
;
WITH budget AS (
  SELECT cmpgn_id, bdgt_cap_usd
  FROM "mktg_gold".dim_cmpgn_mstr
  WHERE cmpgn_stat_cd = 'ACTIVE'
),
total_spend AS (
  SELECT cmpgn_id, SUM(spnd_amt_usd) AS total_spend_usd
  FROM "mktg_gold".fct_ad_spnd_dly
  GROUP BY cmpgn_id
),
revenue AS (
  SELECT cmpgn_id, SUM(attr_rev_usd) AS rev
  FROM "mktg_gold".fct_crm_conv
  WHERE attr_mdl_cd = 'LAST_TOUCH' AND deal_stg_cd = 'CLOSED_WON'
  GROUP BY cmpgn_id
),
recent_spend AS (
  SELECT cmpgn_id,
         SUM(spnd_amt_usd) AS spend_recent,
         COUNT(*) AS days_recent
  FROM "mktg_gold".fct_ad_spnd_dly
  WHERE spnd_dt >= CURRENT_DATE - 14
  GROUP BY cmpgn_id
),
prior_spend AS (
  SELECT cmpgn_id,
         SUM(spnd_amt_usd) AS spend_prior,
         COUNT(*) AS days_prior
  FROM "mktg_gold".fct_ad_spnd_dly
  WHERE spnd_dt < CURRENT_DATE - 14 AND spnd_dt >= CURRENT_DATE - 28
  GROUP BY cmpgn_id
),
avg_recent AS (
  SELECT cmpgn_id,
         CAST(spend_recent AS NUMERIC) / NULLIF(days_recent, 0) AS daily_spend_recent_usd
  FROM recent_spend
),
avg_prior AS (
  SELECT cmpgn_id,
         CAST(spend_prior AS NUMERIC) / NULLIF(days_prior, 0) AS daily_spend_prior_usd
  FROM prior_spend
)
SELECT b.cmpgn_id,
       b.bdgt_cap_usd,
       t.total_spend_usd,
       CAST(r.rev AS NUMERIC) / NULLIF(t.total_spend_usd, 0) AS true_roas,
       ar.daily_spend_recent_usd,
       ap.daily_spend_prior_usd
FROM budget b
JOIN total_spend t ON t.cmpgn_id = b.cmpgn_id
JOIN revenue r ON r.cmpgn_id = b.cmpgn_id
JOIN avg_recent ar ON ar.cmpgn_id = b.cmpgn_id
JOIN avg_prior ap ON ap.cmpgn_id = b.cmpgn_id
