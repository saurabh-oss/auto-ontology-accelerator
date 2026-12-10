-- SKETCH. Not run by this project.
-- Syntax follows Databricks' metric view documentation as read on 10 December 2026.
-- In Databricks: the definition lives here, once.
CREATE OR REPLACE VIEW main.mktg_gold.mv_attributed_revenue
WITH METRICS LANGUAGE YAML AS
$$
  version: 1.1
  comment: "Booked revenue under the certified last-touch model"
  source: main.mktg_gold.fct_crm_conv
  filter: source.attr_mdl_cd = 'LAST_TOUCH' AND source.deal_stg_cd = 'CLOSED_WON'
  fields:
    - name: campaign_id
      expr: source.cmpgn_id
  measures:
    - name: attributed_revenue_usd
      expr: SUM(source.attr_rev_usd)
$$
