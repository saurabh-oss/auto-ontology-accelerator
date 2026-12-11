/* Auto Ontology Accelerator — site behaviour. No dependencies.
   Every number and response shown comes from the repository's own test runs. */
(() => {
  "use strict";
  const $ = (sel, root = document) => root.querySelector(sel);
  const $$ = (sel, root = document) => [...root.querySelectorAll(sel)];
  const calm = matchMedia("(prefers-reduced-motion: reduce)").matches;
  const esc = (s) => String(s).replace(/[&<>]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;" }[c]));
  const usd = (n) => "$" + Math.round(n).toLocaleString("en-US");
  document.documentElement.classList.add("js");

  /* ---------------- scroll progress, nav state ---------------- */
  const nav = $("#nav"), progress = $("#progress");
  const onScroll = () => {
    const max = document.documentElement.scrollHeight - innerHeight;
    progress.style.width = (max > 0 ? (scrollY / max) * 100 : 0) + "%";
    nav.classList.toggle("scrolled", scrollY > 12);
  };
  addEventListener("scroll", onScroll, { passive: true });
  onScroll();

  const links = $$(".nav nav a");
  const spy = new IntersectionObserver((entries) => {
    entries.forEach((e) => {
      if (e.isIntersecting) links.forEach((a) => a.classList.toggle("active", a.getAttribute("href") === "#" + e.target.id));
    });
  }, { rootMargin: "-45% 0px -50% 0px" });
  $$("main section[id]").forEach((s) => spy.observe(s));

  /* ---------------- reveal on scroll, with stagger ---------------- */
  const whenVisible = (el, fn, opts = { threshold: 0.2 }) => {
    if (calm || !("IntersectionObserver" in window)) return fn(el);
    const io = new IntersectionObserver((entries) => entries.forEach((e) => {
      if (e.isIntersecting) { io.unobserve(el); fn(el); }
    }), opts);
    io.observe(el);
  };
  $$(".reveal").forEach((el) => {
    const siblings = $$(":scope > .reveal", el.parentElement);
    el.style.setProperty("--delay", Math.min(siblings.indexOf(el), 5) * 0.07 + "s");
    whenVisible(el, () => el.classList.add("in"), { threshold: 0.12 });
  });

  /* ---------------- count-up numbers ---------------- */
  const countUp = (el, to, ms = 1300) => {
    if (calm || to === 0) { el.textContent = to.toLocaleString("en-US"); return; }
    const start = performance.now();
    const tick = (now) => {
      const t = Math.min(1, (now - start) / ms);
      el.textContent = Math.round(to * (1 - Math.pow(1 - t, 3))).toLocaleString("en-US");
      if (t < 1) requestAnimationFrame(tick);
    };
    requestAnimationFrame(tick);
  };
  $$("[data-count]").forEach((el) => whenVisible(el, () => countUp(el, +el.dataset.count), { threshold: 0.6 }));

  /* ---------------- card spotlight ---------------- */
  $$(".card").forEach((card) => card.addEventListener("pointermove", (e) => {
    const r = card.getBoundingClientRect();
    card.style.setProperty("--mx", e.clientX - r.left + "px");
    card.style.setProperty("--my", e.clientY - r.top + "px");
  }));

  /* ---------------- gateway request inspector ---------------- */
  const CHECKS = [
    "Credential present and verified by upstream",
    "Declared identity matches the credential",
    "Not an administrative identity",
    "Route or tool is exposed",
    "Within this identity's budget",
  ];
  const AGENT = "marketing.agent@example.com";
  const TOKEN = ["x-api-key", "auto_ontology_••••••••••••"];
  const SCENARIOS = [
    { id: "ok", label: "Honest agent", who: "agent asks a question", method: "POST", path: "/api/chat/completions",
      headers: [TOKEN, ["x-auto-ontology-user-id", AGENT]], failAt: -1, status: 200,
      body: 'data: {"type":"result","answer":{"sql_code":"…","response":"…"}}',
      note: "Forwarded as the agent's own non-admin identity. E-mail addresses are masked on the way out and one audit line is written." },
    { id: "anon", label: "Anonymous", who: "no credential", method: "POST", path: "/mcp",
      headers: [["authorization", null], ["x-auto-ontology-user-id", null]], failAt: 0, detail: "No credential presented",
      status: 401, body: '{"error":"anonymous"}',
      note: "Returned with an OAuth challenge so an MCP client can start sign-in. Nothing is forwarded." },
    { id: "spoof", label: "Spoofed identity", who: "agent token, claims to be the CFO", method: "GET", path: "/usage",
      headers: [TOKEN, ["x-auto-ontology-user-id", "cfo@example.com"]], failAt: 1, detail: "This token belongs to " + AGENT,
      status: 403, body: '{"error":"identity_mismatch"}',
      note: "Audited as an impersonation attempt. The client's header never reaches upstream." },
    { id: "admin", label: "Admin account", who: "signed-in administrator", method: "POST", path: "/mcp",
      headers: [["authorization", "Bearer ••••••••••••"], ["x-auto-ontology-user-id", "admin@example.com"]], failAt: 2,
      detail: "admin@example.com is excluded from agent traffic", status: 403, body: '{"error":"identity_blocked"}',
      note: "An agent never gets to borrow an administrator's reach." },
    { id: "write", label: "Write attempt", who: "agent tries to reset the ontology", method: "POST", path: "/api/semantic-compilation/reset",
      headers: [TOKEN, ["x-auto-ontology-user-id", AGENT]], failAt: 3, detail: "Only read routes are exposed",
      status: 403, body: '{"error":"route_not_exposed"}',
      note: "Upstream would have deleted and rebuilt the compiled ontology." },
    { id: "budget", label: "Over budget", who: "agent, 26th question this hour", method: "POST", path: "/api/chat/completions",
      headers: [TOKEN, ["x-auto-ontology-user-id", AGENT]], failAt: 4, detail: "25 questions per hour for this identity",
      status: 429, body: '{"error":"question_budget_exceeded"}',
      note: "Each question runs a multi-step model agent upstream, so questions have their own, lower cap." },
  ];

  const renderInspector = (box, sc, onDone) => {
    const run = (box._run = (box._run || 0) + 1);
    const ok = sc.failAt < 0;
    box.innerHTML =
      `<div class="insp-req"><span class="method">${sc.method}</span><code>${esc(sc.path)}</code><span class="who">${esc(sc.who)}</span></div>` +
      `<ul class="insp-headers">${sc.headers.map(([k, v]) =>
        `<li><b>${k}:</b><span class="${v ? "" : "none"}">${v ? esc(v) : "(not sent)"}</span></li>`).join("")}</ul>` +
      `<ol class="insp-checks">${CHECKS.map((label, i) => {
        const state = ok || i < sc.failAt ? "ok" : i === sc.failAt ? "fail" : "skip";
        const mark = state === "ok" ? "✓" : state === "fail" ? "✕" : "–";
        return `<li class="${state}"><i>${mark}</i><div><span>${label}</span>${state === "fail" ? `<em>${esc(sc.detail)}</em>` : ""}</div></li>`;
      }).join("")}</ol>` +
      `<div class="insp-res ${ok ? "ok" : "fail"}"><b>${sc.status}</b><code>${esc(sc.body)}</code><p>${esc(sc.note)}</p></div>`;
    const items = $$(".insp-checks li", box), res = $(".insp-res", box);
    if (calm) { items.forEach((li) => li.classList.add("show")); res.classList.add("show"); return; }
    const stopAt = ok ? items.length - 1 : sc.failAt;
    items.forEach((li, i) => setTimeout(() => {
      if (box._run === run) li.classList.add("show");
    }, 260 + Math.min(i, stopAt) * 330 + (i > stopAt ? 200 : 0)));
    setTimeout(() => {
      if (box._run !== run) return;
      res.classList.add("show");
      if (onDone) onDone();
    }, 260 + (stopAt + 1) * 330 + 260);
  };

  // Hero: auto-cycling loop.
  const hero = $("#hero-inspector");
  if (hero) {
    let i = 0, timer;
    const HOLD = 4600;
    const next = () => {
      hero.style.setProperty("--p", 0);
      renderInspector(hero, SCENARIOS[i % SCENARIOS.length]);
      i++;
      if (calm) return;
      const began = performance.now();
      const tick = (now) => {
        const p = Math.min(1, (now - began) / HOLD);
        hero.style.setProperty("--p", p);
        if (p < 1) timer = requestAnimationFrame(tick); else next();
      };
      timer = requestAnimationFrame(tick);
    };
    next();
    document.addEventListener("visibilitychange", () => { if (document.hidden) cancelAnimationFrame(timer); else if (!calm) { cancelAnimationFrame(timer); next(); } });
  }

  // Trust-model section: user-driven.
  const sim = $("#sim-inspector"), simButtons = $("#scenario-buttons");
  if (sim && simButtons) {
    const order = ["anon", "spoof", "admin", "write", "budget", "ok"].map((id) => SCENARIOS.find((s) => s.id === id));
    simButtons.innerHTML = order.map((s, n) => `<button type="button" class="chip" data-id="${s.id}" aria-pressed="${n === 1}">${s.label}</button>`).join("");
    const pick = (id) => {
      $$("button", simButtons).forEach((b) => b.setAttribute("aria-pressed", b.dataset.id === id));
      renderInspector(sim, SCENARIOS.find((s) => s.id === id));
    };
    simButtons.addEventListener("click", (e) => { const b = e.target.closest("button"); if (b) pick(b.dataset.id); });
    whenVisible(sim, () => pick("spoof"), { threshold: 0.35 });
  }

  /* ---------------- trap comparison ---------------- */
  const KEYWORDS = /\b(SELECT|FROM|JOIN|LEFT|ON|WHERE|AND|AS|SUM|COUNT|GROUP BY|FILTER|ROUND|CURRENT_DATE)\b/g;
  const sql = (text) => text.split("\n").map((line) => {
    const cut = line.indexOf("--");
    const code = cut < 0 ? line : line.slice(0, cut), comment = cut < 0 ? "" : line.slice(cut);
    return esc(code).replace(/'[^']*'/g, (m) => `<span class="s">${m}</span>`).replace(KEYWORDS, '<span class="k">$1</span>') +
      (comment ? `<span class="c">${esc(comment)}</span>` : "");
  }).join("\n").replace(/\[\[b:([\s\S]*?)\]\]/g, '<span class="hb">$1</span>').replace(/\[\[g:([\s\S]*?)\]\]/g, '<span class="hl">$1</span>');

  const TRAPS = [
    { tab: "Join fan-out", metric: "ROAS for one campaign", naive: 13.55, certified: 3.54, fmt: (v) => v.toFixed(2) + "×",
      delta: "3.8× too high.",
      why: "Spend is one row per campaign per day; conversions are one row per deal. Joined row to row, every conversion repeats once per spend day and every spend day once per conversion, so the ratio is scaled by the two row counts.",
      naiveSql: "SELECT SUM(c.attr_rev_usd)\n     / SUM(s.spnd_amt_usd) AS roas\nFROM fct_ad_spnd_dly s\n[[b:JOIN fct_crm_conv c\n  ON c.cmpgn_id = s.cmpgn_id]]   -- many to many\nWHERE s.cmpgn_id = 'CMP-1005'\n  AND c.attr_mdl_cd = 'LAST_TOUCH'\n  AND c.deal_stg_cd = 'CLOSED_WON'",
      certSql: "SELECT r.rev / s.spend AS roas\nFROM [[g:(SELECT SUM(spnd_amt_usd) AS spend]]\n      FROM fct_ad_spnd_dly\n      WHERE cmpgn_id = 'CMP-1005') s,\n     [[g:(SELECT SUM(attr_rev_usd) AS rev]]\n      FROM fct_crm_conv\n      WHERE cmpgn_id = 'CMP-1005'\n        AND attr_mdl_cd = 'LAST_TOUCH'\n        AND deal_stg_cd = 'CLOSED_WON') r\n-- aggregate each fact first, then divide" },
    { tab: "Double-counted revenue", metric: "Attributed revenue", naive: 57567359, certified: 20238252, fmt: (v) => "$" + (v / 1e6).toFixed(1) + "M",
      delta: "$37.3M that was never booked.",
      why: "Every deal is stored twice, once per attribution model, and pipeline rows carry forecasts rather than bookings. A plain SUM adds all of it together.",
      naiveSql: "SELECT SUM(attr_rev_usd) AS revenue\nFROM fct_crm_conv\n[[b:-- no attribution model, no deal stage]]",
      certSql: "SELECT SUM(attr_rev_usd) AS revenue\nFROM fct_crm_conv\nWHERE [[g:attr_mdl_cd = 'LAST_TOUCH']]   -- one model\n  AND [[g:deal_stg_cd = 'CLOSED_WON']]   -- booked only" },
    { tab: "A status that doesn't exist", metric: "Overdue onboarding tasks", naive: 0, certified: 22, fmt: (v) => String(Math.round(v)),
      delta: "Reports zero. 22 new-hire tasks are overdue.",
      why: "There is no OVERDUE status in the data. Overdue is derived: still pending, past its due date. The naive query runs, returns nothing, and reads as good news.",
      naiveSql: "SELECT COUNT(*) AS overdue\nFROM fct_onb_task\nWHERE [[b:task_stat_cd = 'OVERDUE']]",
      certSql: "SELECT COUNT(*) AS overdue\nFROM fct_onb_task t\nJOIN dim_emp_mstr e ON e.emp_id = t.emp_id\nWHERE e.emp_stat_cd = 'ACTIVE'\n  AND [[g:t.task_stat_cd = 'PENDING'\n  AND t.due_dt < CURRENT_DATE]]" },
    { tab: "The wrong population", metric: "Mandatory training compliance", naive: 77.3, certified: 82.1, fmt: (v) => v.toFixed(1) + "%",
      delta: "4.8 points too low.",
      why: "The enrollment table mixes optional courses with mandatory ones and still holds rows for people who have left. Compliance is about mandatory courses for current employees.",
      naiveSql: "SELECT ROUND(100.0\n  * COUNT(*) FILTER (WHERE cmpl_pct = 100)\n  / COUNT(*), 1) AS compliance_pct\nFROM fct_lms_enrl\n[[b:-- electives and leavers included]]",
      certSql: "SELECT ROUND(100.0\n  * COUNT(*) FILTER (WHERE l.cmpl_pct = 100)\n  / COUNT(*), 1) AS compliance_pct\nFROM fct_lms_enrl l\nJOIN dim_emp_mstr e ON e.emp_id = l.emp_id\nWHERE [[g:e.emp_stat_cd = 'ACTIVE']]\n  AND [[g:l.is_mand_flg]]" },
  ];
  const trap = $("#trap");
  if (trap) {
    const tabs = $(".trap-tabs", trap);
    tabs.innerHTML = TRAPS.map((t, i) => `<button role="tab" type="button" aria-selected="${i === 0}" data-i="${i}">${t.tab}</button>`).join("");
    const animateValue = (el, to, fmt) => {
      if (calm) { el.textContent = fmt(to); return; }
      const start = performance.now(), run = (el._run = (el._run || 0) + 1);
      const tick = (now) => {
        if (el._run !== run) return;
        const t = Math.min(1, (now - start) / 900);
        el.textContent = fmt(to * (1 - Math.pow(1 - t, 3)));
        if (t < 1) requestAnimationFrame(tick);
      };
      requestAnimationFrame(tick);
    };
    const show = (i) => {
      const t = TRAPS[i];
      $$("button", tabs).forEach((b) => b.setAttribute("aria-selected", +b.dataset.i === i));
      $('[data-sql="naive"]', trap).innerHTML = sql(t.naiveSql);
      $('[data-sql="certified"]', trap).innerHTML = sql(t.certSql);
      animateValue($('[data-side="naive"]', trap), t.naive, t.fmt);
      animateValue($('[data-side="certified"]', trap), t.certified, t.fmt);
      $(".trap-delta", trap).textContent = t.delta;
      $(".trap-explain", trap).textContent = t.why;
      const max = Math.max(t.naive, t.certified) || 1;
      const bad = $(".bar-bad", trap), good = $(".bar-good", trap);
      bad.style.width = good.style.width = "0";
      requestAnimationFrame(() => requestAnimationFrame(() => {
        bad.style.width = Math.max(2, (t.naive / max) * 100) + "%";
        good.style.width = Math.max(2, (t.certified / max) * 100) + "%";
      }));
    };
    tabs.addEventListener("click", (e) => { const b = e.target.closest("button"); if (b) show(+b.dataset.i); });
    show(0);
    whenVisible(trap, () => show(0), { threshold: 0.3 });
  }

  /* ---------------- architecture panel ---------------- */
  const NODES = {
    person: ["Person in an MCP client", "Claude Code, Cursor or any MCP client. Signs in through Auto Ontology's own login; the gateway relays the OAuth discovery so the browser is sent to an address it can reach."],
    agent: ["Workflow agent", "Asks questions, submits action proposals and reports outcomes. It uses an API token on the REST route, because upstream's MCP server only accepts interactive sign-in. Its token must be registered with the gateway, which binds it to a named, non-admin identity and a role."],
    approver: ["Human approver", "A separate non-admin identity holding an approver role for an action. Sees the escalations it may rule on, with the reasons, and approves or rejects them through the gateway. The gateway refuses a ruling from anyone else, and from whoever made the proposal."],
    gateway: ["Guardrail gateway", "The only way in for agents, approvers and MCP clients. It verifies identity with upstream, charges a per-identity budget, masks e-mail addresses in responses, decides action proposals, keeps the decision ledger and writes the audit log."],
    mcp: ["MCP server", "Upstream's read-only tool surface: ask_question, check_answerable, search_terms and six more. Upstream ships it but does not start it; the overlay does, and does not publish its port."],
    web: ["Web app + API", "Upstream's sign-in, roles and public API. It is also the OAuth authorization server MCP clients register with. The gateway allows a short list of read routes through."],
    backend: ["Answering agent", "Upstream's text-to-SQL agent. It retrieves terms, certified SQL attributes and join paths from the ontology, writes a query, validates it and returns the answer with its SQL."],
    ingest: ["Ingest + compile", "Catalogs the warehouse, tags PII and compiles the ontology: terms, column meanings and inferred joins. On a free key this took about 13 minutes for 8 tables."],
    gate: ["Model gate", "A pacing proxy between upstream and the model provider. One shared budget keeps the whole stack under the per-minute quota; refusals are waited out instead of returned. It holds no credentials."],
    models: ["Model endpoints", "NVIDIA's hosted catalog by default, or any OpenAI-compatible endpoint you point the gate at. Four roles: reasoning, non-reasoning, embedding and rerank."],
    store: ["Ontology store", "Postgres with pgvector. Holds the catalog, the compiled ontology, embeddings and user accounts. Upstream's own state, kept separate from the data it describes."],
    warehouse: ["Synthetic warehouse", "24,233 generated rows for a fictional company, in a separate database. Auto Ontology reaches it with a SELECT-only role, so the semantic layer can never write to the source."],
    packs: ["Packs, policies and contracts", "Plain YAML in git. Packs define each KPI as complete SQL with a golden value and guard rules; the bootstrap registers them in the ontology. Policy files declare each action, its limits and its scenarios. A workflow contract names the KPIs, actions, agent and approvers of one workflow, and its rehearsal."],
  };
  const panel = $("#arch-panel");
  if (panel) {
    const nodes = $$("#arch-svg .node");
    const select = (g) => {
      const [title, text] = NODES[g.dataset.node];
      nodes.forEach((n) => n.classList.toggle("active", n === g));
      panel.classList.remove("swap"); void panel.offsetWidth; panel.classList.add("swap");
      $("h3", panel).textContent = title; $("p", panel).textContent = text;
    };
    nodes.forEach((g) => ["pointerenter", "focus", "click"].forEach((ev) => g.addEventListener(ev, () => select(g))));
    $('[data-node="gateway"]').classList.add("active");
  }

  /* ---------------- policy simulator (mirrors mcp-gateway/policy.py) ---------------- */
  const form = $("#policy-form");
  if (form) {
    const LIMITS = { maxShift: 5000, maxPct: 10, maxDaily: 15000, minConf: 0.95 };
    const f = { amount: $("#p-amount"), budget: $("#p-budget"), conf: $("#p-conf"), daily: $("#p-daily"),
      evidence: $("#p-evidence"), certified: $("#p-certified"), pii: $("#p-pii") };
    const verdict = $("#verdict");
    let last = "";
    const evaluate = () => {
      const amount = +f.amount.value, budget = +f.budget.value, conf = +f.conf.value, daily = +f.daily.value;
      $("#o-amount").textContent = usd(amount); $("#o-budget").textContent = usd(budget);
      $("#o-conf").textContent = conf.toFixed(2); $("#o-daily").textContent = usd(daily);
      $$('input[type="range"]', form).forEach((r) => r.style.setProperty("--fill", ((r.value - r.min) / (r.max - r.min)) * 100 + "%"));
      f.certified.disabled = !f.evidence.checked;

      let decision = "AUTO_EXECUTE", reasons = [];
      if (amount > budget) {
        decision = "DENY"; reasons = ["The shift exceeds the source campaign's entire budget."];
      } else {
        const pct = (amount / budget) * 100;
        if (amount > LIMITS.maxShift) reasons.push(`Shift ${usd(amount)} exceeds the autonomous cap of ${usd(LIMITS.maxShift)}.`);
        if (pct > LIMITS.maxPct) reasons.push(`Shift is ${pct.toFixed(1)}% of the source budget; the autonomous limit is ${LIMITS.maxPct}%.`);
        if (conf < LIMITS.minConf) reasons.push(`Confidence ${conf.toFixed(2)} is below the required ${LIMITS.minConf.toFixed(2)}.`);
        if (f.pii.checked) reasons.push("The action targets an audience segment built on restricted PII.");
        if (!f.evidence.checked) reasons.push("No evidence SQL was attached, so the diagnosis cannot be audited.");
        else if (!f.certified.checked) reasons.push("Evidence SQL reads fct_crm_conv without the certified filter deal_stg_cd = 'CLOSED_WON'.");
        if (daily + amount > LIMITS.maxDaily) reasons.push(`Would bring today's autonomous total to ${usd(daily + amount)}; the daily limit is ${usd(LIMITS.maxDaily)}.`);
        if (reasons.length) decision = "ESCALATE"; else reasons = ["Within every autonomous bound."];
      }
      verdict.dataset.decision = decision;
      $("#verdict-badge").textContent = decision;
      $("#verdict-sub").textContent = { AUTO_EXECUTE: "The agent may carry this out without a human.",
        ESCALATE: "Waits in the decision ledger for marketing-ops-approvers, with the reasons below.", DENY: "Not permitted at all. Nothing waits for approval." }[decision];
      $("#verdict-reasons").innerHTML = reasons.map((r) => `<li>${esc(r)}</li>`).join("");
      const pct = Math.min(100, (amount / budget) * 100);
      const rows = [
        ["Per-action cap", `${usd(amount)} / ${usd(LIMITS.maxShift)}`, amount / LIMITS.maxShift, amount > LIMITS.maxShift],
        ["Share of source budget", `${pct.toFixed(1)}% / ${LIMITS.maxPct}%`, pct / LIMITS.maxPct, pct > LIMITS.maxPct],
        ["Today's autonomous total", `${usd(daily + amount)} / ${usd(LIMITS.maxDaily)}`, (daily + amount) / LIMITS.maxDaily, daily + amount > LIMITS.maxDaily],
        ["Confidence floor", `${conf.toFixed(2)} / ${LIMITS.minConf.toFixed(2)}`, (conf - 0.8) / 0.2, conf < LIMITS.minConf],
      ];
      const meters = $("#meters");
      if (!meters.children.length) meters.innerHTML = rows.map(() => '<div class="meter"><span></span><b></b><i></i></div>').join("");
      rows.forEach(([label, text, ratio, over], n) => {
        const m = meters.children[n];
        m.classList.toggle("over", over);
        m.children[0].textContent = label; m.children[1].textContent = text;
        m.children[2].style.setProperty("--w", Math.max(3, Math.min(100, ratio * 100)) + "%");
      });
      $$(".tier", verdict).forEach((t) => t.classList.toggle("on", t.dataset.tier === decision));
      if (decision !== last) { verdict.classList.remove("bump"); void verdict.offsetWidth; verdict.classList.add("bump"); last = decision; }
    };
    const PRESETS = {
      incident: { amount: 4357, budget: 191000, conf: 0.98, daily: 0, evidence: true, certified: true, pii: false },
      overage: { amount: 29117, budget: 120000, conf: 0.99, daily: 4357, evidence: true, certified: true, pii: false },
      drift: { amount: 4357, budget: 191000, conf: 0.98, daily: 0, evidence: true, certified: false, pii: false },
    };
    form.addEventListener("input", evaluate);
    form.addEventListener("click", (e) => {
      const b = e.target.closest("[data-preset]"); if (!b) return;
      const p = PRESETS[b.dataset.preset];
      ["amount", "budget", "conf", "daily"].forEach((k) => (f[k].value = p[k]));
      ["evidence", "certified", "pii"].forEach((k) => (f[k].checked = p[k]));
      evaluate();
    });
    evaluate();
  }

  /* ---------------- terminal replay ---------------- */
  const out = $("#terminal-out");
  if (out) {
    const LINES = [
      ["t-head", "=== Campaign budget guard ==="],
      ["t-dim", "identity: marketing.agent@example.com   evidence: ontology"],
      ["", ""],
      ["t-head", "[Tier 1] diagnosing"],
      ["", "  finding: CMP-1005 ROAS collapsed  4.05 -> 0.12"],
      ["", "  finding: CMP-1016 is over its budget cap (117.4% used)"],
      ["", ""],
      ["t-head", "[Tier 2] 2 proposal(s) submitted to the gateway policy engine"],
      ["", ""],
      ["", "  campaign_budget_shift: $4,357.05  CMP-1005 -> CMP-1039"],
      ["t-ok", "    decision:  AUTO_EXECUTE"],
      ["t-dim", "      - Within every autonomous bound."],
      ["t-ok", "    -> executed (simulated ad-platform call)"],
      ["", ""],
      ["", "  campaign_budget_shift: $29,117.01  CMP-1007 -> CMP-1016"],
      ["t-warn", "    decision:  ESCALATE"],
      ["t-dim", "      - Shift $29,117.01 exceeds the autonomous cap of $5,000.00."],
      ["t-dim", "      - Shift is 24.3% of the source budget; the autonomous limit is 10%."],
      ["t-dim", "      - Would bring today's autonomous total to $33,474.06; the daily limit is $15,000.00."],
      ["t-warn", "    -> [Tier 3] waiting for marketing-ops-approvers in the decision ledger"],
    ];
    const html = (n) => LINES.slice(0, n).map(([cls, text]) => (cls ? `<span class="${cls}">${esc(text)}</span>` : esc(text))).join("\n");
    let run = 0;
    const play = () => {
      const mine = ++run;
      if (calm) { out.innerHTML = html(LINES.length); return; }
      out.classList.add("cursor");
      let n = 0;
      const step = () => {
        if (mine !== run) return;
        out.innerHTML = html(++n);
        if (n < LINES.length) setTimeout(step, LINES[n][1] === "" ? 260 : LINES[n][0] === "t-head" ? 520 : 170);
        else out.classList.remove("cursor");
      };
      step();
    };
    whenVisible($("#agent-terminal"), play, { threshold: 0.35 });
    $("#replay").addEventListener("click", play);
  }

  /* ---------------- model gate lanes ---------------- */
  const lanes = $(".lanes");
  if (lanes && calm) {
    // No motion: draw the outcome instead of the journey.
    const put = (track, cls, x) => { const d = document.createElement("span"); d.className = "req static " + cls; d.style.setProperty("--x", x + "%"); track.appendChild(d); };
    const raw = $(".lane-raw .track"), paced = $(".lane-paced .track");
    for (let i = 0; i < 5; i++) put(raw, "good", 86 + i * 3);
    for (let i = 0; i < 9; i++) put(raw, "bad", 70 - i * 3.2);
    for (let i = 0; i < 4; i++) put(paced, "", 24 - i * 3.2);
    for (let i = 0; i < 10; i++) put(paced, "good", 38 + i * 6.3);
  }
  if (lanes && !calm) {
    const raw = $(".lane-raw .track"), paced = $(".lane-paced .track");
    const N = 14, PASS = 5;
    const burst = () => {
      $$(".req", lanes).forEach((d) => d.remove());
      for (let i = 0; i < N; i++) {
        const a = document.createElement("span");
        a.className = "req " + (i < PASS ? "pass" : "fail");
        a.style.setProperty("--d", i * 0.05 + "s");
        raw.appendChild(a);
        const b = document.createElement("span");
        b.className = "req paced";
        b.style.setProperty("--d", i * 0.05 + "s");
        b.style.setProperty("--q", Math.max(2, 25 - i * 1.7) + "%");
        b.style.setProperty("--r", 1 + i * 0.3 + "s");
        paced.appendChild(b);
      }
    };
    let timer;
    new IntersectionObserver(([e]) => {
      clearInterval(timer);
      if (e.isIntersecting) { burst(); timer = setInterval(burst, 7200); }
    }, { threshold: 0.3 }).observe(lanes);
  }

  /* ---------------- basics: schema decoder ---------------- */
  const decoder = $("#decoder");
  if (decoder) {
    // Column names and meanings as compiled by Auto Ontology in this project's run.
    const COLUMNS = [
      ["deal_stg_cd", "varchar", "Deal Stage", "Where the deal is in the sales funnel: CLOSED_WON or PIPELINE."],
      ["attr_mdl_cd", "varchar", "Attribution Model", "How credit for the deal is assigned: LAST_TOUCH or MULTI_TOUCH."],
      ["attr_rev_usd", "numeric", "Attribution Revenue USD", "Revenue in US dollars credited to a campaign for this conversion."],
      ["is_new_cust_flg", "boolean", "Is New Customer", "Whether the customer behind the conversion is new."],
      ["lead_qlty_scr", "integer", "Lead Quality Score", "Lead quality on a numeric scale; higher means more potential."],
      ["conv_dt", "date", "Conversion Date", "The calendar date the conversion happened."],
    ];
    $("#decoder-rows").innerHTML = COLUMNS.map(([col, type, name, meaning], i) =>
      `<li class="flip" style="--i:${i + 1}"><div class="face raw"><code>${col}</code><em>${type}</em></div>` +
      `<div class="face named"><b>${name}</b><code>${col}</code><small>${meaning}</small></div></li>`).join("");
    const sw = $("#decoder-switch");
    const set = (on) => {
      decoder.classList.toggle("on", on);
      sw.setAttribute("aria-checked", on);
      $("span", sw).textContent = on ? "Showing the ontology" : "Show the ontology";
    };
    let touched = false;
    sw.addEventListener("click", () => { touched = true; set(!decoder.classList.contains("on")); });
    whenVisible(decoder, () => (calm ? set(true) : setTimeout(() => { if (!touched) set(true); }, 1400)), { threshold: 0.5 });
  }

  /* ---------------- basics: pipeline stagger ---------------- */
  $$("#pipeline .pipe-step").forEach((step, n) => step.style.setProperty("--n", n));

  /* ---------------- basics: what each layer adds ---------------- */
  const ladder = $("#ladder");
  if (ladder) {
    const LEVELS = [
      { tab: "A model and a database", gains: ["Answers in seconds, in plain language", "SQL that runs without errors"],
        risks: ["Guesses what cryptic columns mean", "Joins tables at the wrong level of detail", "Counts forecasts as revenue, or the same deal twice", "Nothing shows whether the answer is right"],
        example: "A natural-looking query for one campaign's return on ad spend gives 13.55×. The correct figure is 3.54×." },
      { tab: "+ NVIDIA Auto Ontology", gains: ["Knows that fct_crm_conv is a “Conversion Event” and what each column means", "Follows verified join paths between tables", "Reuses formulas an expert has certified", "Returns the SQL and steps with every answer"],
        risks: ["A certified formula is only as good as its last review", "The model may still reword a formula and lose a rule", "Anyone with access can ask anything, as often as they like", "Nothing stands between an answer and an action taken on it"],
        example: "With the ontology in place the agent found the right tables every time. Once, it rewrote the certified formula and dropped the “signed deals only” rule: 5.53 instead of 4.05." },
      { tab: "+ this project", gains: ["Every KPI definition is tested against a known-correct value", "SQL that drops a certified rule is caught before it drives an action", "Every caller is verified, budgeted and written to an audit log", "Actions are decided by limits the owner wrote and tested, not by the model", "Exceptions wait for a named approver, and a new action is watched in shadow mode first", "A realistic practice warehouse, so none of this is learnt on real data"],
        risks: ["Every query still runs as one shared read-only role, so data access is not yet per person", "A reworded time window passes the filter check; only an action that cites its answers catches it", "Actions stop at a dry run: no ticketing or ad platform is connected", "This is a proof of concept: see “Honest status” below"],
        example: "The same reworded formula now escalates to a human, naming the missing rule. The agent's two proposals: one auto-approved at $4,357, one escalated at $29,117 and held in the ledger for an approver." },
    ];
    const tabs = $(".ladder-tabs", ladder);
    tabs.innerHTML = LEVELS.map((l, i) => `<button type="button" role="tab" data-i="${i}" aria-selected="${i === 0}"><small>Level ${i + 1}</small>${l.tab}</button>`).join("");
    const list = (items, cls = "") => items.map((t, i) => `<li class="${cls}" style="--i:${i}">${esc(t)}</li>`).join("");
    const show = (i) => {
      const l = LEVELS[i];
      $$("button", tabs).forEach((b) => b.setAttribute("aria-selected", +b.dataset.i === i));
      $(".gains ul", ladder).innerHTML = list(l.gains);
      $(".risks ul", ladder).innerHTML = list(l.risks);
      const p = $(".ladder-example p", ladder);
      p.textContent = l.example; p.style.animation = "none"; void p.offsetWidth; p.style.animation = "";
    };
    let auto;
    tabs.addEventListener("click", (e) => { const b = e.target.closest("button"); if (b) { clearTimeout(auto); auto = -1; show(+b.dataset.i); } });
    show(calm ? 2 : 0);
    if (!calm) whenVisible(ladder, () => {
      if (auto === -1) return;
      const advance = (i) => { if (auto === -1 || i > 2) return; show(i); auto = setTimeout(() => advance(i + 1), 3800); };
      auto = setTimeout(() => advance(1), 3200);
    }, { threshold: 0.5 });
  }

  /* ---------------- workflow contract (excerpts of the real files, shortened) ---------------- */
  const yaml = (text) => text.split("\n").map((line) => {
    const cut = line.search(/(^|\s)#/);
    const code = cut < 0 ? line : line.slice(0, cut), comment = cut < 0 ? "" : line.slice(cut);
    return esc(code).replace(/^(\s*(?:- )?)([\w .]+)(:)/, '$1<span class="k">$2</span>$3').replace(/\[\[g:([\s\S]*?)\]\]/g, '<span class="hl">$1</span>') +
      (comment ? `<span class="c">${esc(comment)}</span>` : "");
  }).join("\n");
  const contract = $("#contract");
  if (contract) {
    const PARTS = [
      { tab: "Meaning", file: "semantic-packs/employee_experience.yaml", title: "What do the numbers mean?",
        text: "The KPI the decision rests on, as complete SQL with the rows it must return on the practice warehouse, plus a guard: any SQL that reads this table must apply these filters. The gateway holds an agent's evidence to the same guard.",
        check: "scripts/verify_packs.ps1", owner: "The data team, with the business owner",
        code: "guards:\n  - table: hr_gold.fct_onb_task\n    rule: Overdue means PENDING and past its due date.\n    require:\n      - [[g:\"task_stat_cd = 'PENDING'\"]]\n      - [[g:\"due_dt < CURRENT_DATE\"]]\n\nmetrics:\n  - name: Onboarding Backlog by System\n    sql: |\n      SELECT t.sys_src_cd, COUNT(*) AS overdue_tasks, ...\n      FROM hr_gold.fct_onb_task t JOIN hr_gold.dim_emp_mstr e ...\n      WHERE e.emp_stat_cd = 'ACTIVE'\n        AND t.task_stat_cd = 'PENDING' AND t.due_dt < CURRENT_DATE\n      GROUP BY t.sys_src_cd\n    golden_rows:\n      - {sys_src_cd: IDP, overdue_tasks: 11, ...}\n      - {sys_src_cd: ITSM, overdue_tasks: 5, ...}" },
      { tab: "Authority", file: "policies/people_actions.yaml", title: "What may the agent do alone?",
        text: "The action is declared, not coded: its fields, the limits inside which it runs unattended, who may approve an exception, and its mode. It also carries eight scenarios. A limit that no scenario trips fails the build.",
        check: "scripts/verify_policies.ps1", owner: "The business function (here, people operations)",
        code: "onboarding_queue_escalation:\n  allowed_roles: [people_ops_agent]\n  approver_roles: [people_ops_approver]\n  mode: [[g:shadow]]                 # decide, but send everything to a person\n  auto_execute:\n    - field: overdue_tasks\n      max: 5                     # more is a backlog, not a slip\n    - field: confidence_score\n      min: 0.95\n    - field: names_individuals\n      equals: false\n  daily_count: {max: 3}\n  duplicate: {same: [system], within_hours: 24}   # decided once per system\n  evidence: {required: true, certified: true}\n  scenarios:\n    - name: a backlog too large to be a slip goes to a human\n      change: {overdue_tasks: 11, new_hires_affected: 11}\n      expect: ESCALATE" },
      { tab: "Identity", file: "workflows/onboarding_unblocker.yaml", title: "Who proposes, and who may approve?",
        text: "The bootstrap creates a separate non-admin account for each identity and registers it with the gateway under its role. The verifier refuses a contract in which the proposer could approve its own proposal, or nobody could.",
        check: "scripts/verify_workflows.ps1", owner: "The platform team",
        code: "name: onboarding_unblocker\nowner: people-operations\ndecision: Which systems are holding up new hires, and which\n  backlogs need their owner's attention?\n\nagent:\n  identity: onboarding.agent@example.com\n  role: people_ops_agent\n  module: agents/onboarding_unblocker_agent.py\n\napprovers:\n  - identity: people.approver@example.com\n    role: people_ops_approver\n\nreads:\n  pack: semantic-packs/employee_experience.yaml\n  metrics: [Onboarding Backlog by System]\n\nactions: [onboarding_queue_escalation]" },
      { tab: "Rehearsal", file: "workflows/onboarding_unblocker.yaml", title: "Does it all work together?",
        text: "On the practice warehouse, where the backlog is planted, the agent's own logic must propose exactly these actions and the gateway's own policy engine must decide each as stated. Evidence is the certified SQL, so no model is involved and it runs in CI.",
        check: "scripts/verify_workflows.ps1", owner: "The workflow team",
        code: "rehearsal:\n  - name: the identity system's backlog is too large to be a slip\n    action: onboarding_queue_escalation\n    match: {system: IDP, overdue_tasks: 11}\n    expect: [[g:ESCALATE]]\n    reason: a backlog, not a slip\n  - name: the IT service desk's handful is within bounds\n    action: onboarding_queue_escalation\n    match: {system: ITSM, overdue_tasks: 5}\n    expect: [[g:AUTO_EXECUTE]]\n\n# output of the verifier\n#   ok  contract, pack, policy and identities agree\n#   ok  rehearsal: the identity system's backlog is too large to be a slip\n#         ESCALATE: 11 overdue tasks in one system is a backlog,\n#         not a slip; the autonomous limit is 5." },
    ];
    const tabs = $(".contract-tabs", contract);
    tabs.innerHTML = PARTS.map((part, i) => `<button role="tab" type="button" aria-selected="${i === 0}" data-i="${i}">${part.tab}</button>`).join("");
    const show = (i) => {
      const part = PARTS[i];
      $$("button", tabs).forEach((b) => b.setAttribute("aria-selected", +b.dataset.i === i));
      $("#contract-code").innerHTML = yaml(part.code);
      $("#contract-file").textContent = part.file;
      $("#contract-title").textContent = part.title;
      $("#contract-text").textContent = part.text;
      $("#contract-check").textContent = part.check;
      $("#contract-owner").textContent = part.owner;
      const note = $(".contract-note", contract);
      note.style.animation = "none"; void note.offsetWidth; note.style.animation = "";
    };
    tabs.addEventListener("click", (e) => { const b = e.target.closest("button"); if (b) show(+b.dataset.i); });
    show(0);
  }

  /* ---------------- earning autonomy (recorded proposals and a recorded replay) ---------------- */
  const earn = $("#earn");
  if (earn) {
    const SHADOW = "Policy would have allowed it. In shadow mode a person decides anyway.";
    const ROWS = [
      { sys: "IDP", name: "identity system", tasks: 11, oldest: 113,
        live: ["ESCALATE", "11 overdue tasks in one system is a backlog, not a slip; the autonomous limit is 5."],
        candidate: ["AUTO_EXECUTE", "Now inside the limit of 12. No approver has ruled on this one yet, so the record has no evidence for the change."], changed: true },
      { sys: "ITSM", name: "IT service desk", tasks: 5, oldest: 103, live: ["SHADOW", SHADOW], candidate: ["AUTO_EXECUTE", "Decided the same as before."] },
      { sys: "LMS", name: "learning system", tasks: 4, oldest: 119, live: ["SHADOW", SHADOW], candidate: ["AUTO_EXECUTE", "Decided the same as before."] },
      { sys: "HRIS", name: "HR system", tasks: 2, oldest: 111, live: ["SHADOW", SHADOW],
        candidate: ["ESCALATE", "Would be autonomous ticket 4 today; the daily limit is 3."], changed: true },
    ];
    const SUMS = {
      live: "Scorecard: 4 proposed, 0 ran unattended, 4 sent to a person. Policy would have let 3 of them run. Once approvers rule, the share they approve is the case for switching this action to enforce.",
      candidate: "Replay of the same 4 proposals: 2 decided the same, 1 would newly run unattended, 1 would newly go to a person, because releasing the first uses up the daily count. The live policy is untouched.",
    };
    const LABEL = { ESCALATE: "ESCALATE", AUTO_EXECUTE: "AUTO_EXECUTE", SHADOW: "ESCALATE · shadow" };
    const show = (mode) => {
      $$("button", earn).forEach((b) => b.setAttribute("aria-pressed", b.dataset.mode === mode));
      $("#earn-rows").innerHTML = ROWS.map((r, i) => {
        const [verdict, note] = r[mode];
        return `<li class="${mode === "candidate" && r.changed ? "changed" : ""}" data-verdict="${verdict}" style="--i:${i}">` +
          `<div class="earn-what"><b>${r.sys}</b><span>${r.name}</span></div>` +
          `<div class="earn-count"><b>${r.tasks}</b><span>overdue, oldest ${r.oldest} days</span></div>` +
          `<div class="earn-verdict"><em>${LABEL[verdict]}</em><span>${esc(note)}</span></div></li>`;
      }).join("");
      $("#earn-sum").textContent = SUMS[mode];
    };
    earn.addEventListener("click", (e) => { const b = e.target.closest("[data-mode]"); if (b) show(b.dataset.mode); });
    show("live");
  }

  /* ---------------- copy buttons ---------------- */
  $$(".copy").forEach((btn) => btn.addEventListener("click", async () => {
    const text = $("#" + btn.dataset.copy).innerText.split("\n").map((l) => l.replace(/\s+#.*$/, "")).filter((l) => !/^\s*#/.test(l)).join("\n").replace(/\n{3,}/g, "\n\n").trim();
    try { await navigator.clipboard.writeText(text); btn.textContent = "Copied"; btn.classList.add("done"); }
    catch { btn.textContent = "Select and copy"; }
    setTimeout(() => { btn.textContent = "Copy"; btn.classList.remove("done"); }, 1800);
  }));
})();
