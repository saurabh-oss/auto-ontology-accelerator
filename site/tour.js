/* Auto Ontology Accelerator — the hero network, the word band, the screenshots, "Why an
   accelerator", and the two use-case tours. No dependencies.
   The tours replay window.AOA_TOUR (tour-data.js), which tools/site_tour_data.py copies line for
   line from real captures. Every figure in the notes below comes from those same captures. */
(() => {
  "use strict";
  const $ = (sel, root = document) => root.querySelector(sel);
  const $$ = (sel, root = document) => [...root.querySelectorAll(sel)];
  const calm = matchMedia("(prefers-reduced-motion: reduce)").matches;
  const esc = (s) => String(s).replace(/[&<>]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;" }[c]));
  const el = (tag, cls, html) => { const e = document.createElement(tag); if (cls) e.className = cls; if (html != null) e.innerHTML = html; return e; };
  const DATA = window.AOA_TOUR || {};

  /* run fn(true|false) as an element enters and leaves the viewport */
  const watch = (node, fn, threshold = 0.25) => {
    if (!("IntersectionObserver" in window)) return fn(true);
    new IntersectionObserver((entries) => entries.forEach((e) => fn(e.isIntersecting)), { threshold }).observe(node);
  };

  /* ---------------- headings arrive word by word ---------------- */
  $$(".section-head.reveal h2").forEach((h) => {
    if (h.children.length) return;
    h.innerHTML = h.textContent.trim().split(/\s+/).map((w, i) => `<span class="w" style="--i:${i}">${esc(w)}</span>`).join(" ");
  });

  /* ---------------- hero: a drifting network of nodes ---------------- */
  (() => {
    const canvas = $("#hero-net");
    if (!canvas || !canvas.getContext) return;
    const ctx = canvas.getContext("2d");
    const hero = canvas.parentElement;
    let w = 0, h = 0, nodes = [], raf = 0, live = false;
    const pointer = { x: -9999, y: -9999 };
    const COLORS = ["11,143,99", "79,70,229", "16,165,160"];
    // with motion reduced the one frame drawn is always the same, so the README screenshot does not change between runs
    let seed = 11;
    const rnd = calm ? () => (seed = (seed * 16807) % 2147483647) / 2147483647 : Math.random;
    const size = () => {
      seed = 11;
      const dpr = Math.min(devicePixelRatio || 1, 2);
      w = hero.clientWidth; h = hero.clientHeight;
      canvas.width = w * dpr; canvas.height = h * dpr;
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      const n = Math.max(22, Math.min(64, Math.round((w * h) / 24000)));
      nodes = Array.from({ length: n }, (_, i) => ({
        x: rnd() * w, y: rnd() * h,
        vx: (rnd() - 0.5) * 0.28, vy: (rnd() - 0.5) * 0.28,
        r: 1.6 + rnd() * 2.2, c: COLORS[i % COLORS.length],
      }));
    };
    const draw = () => {
      ctx.clearRect(0, 0, w, h);
      for (const a of nodes) {
        a.x += a.vx; a.y += a.vy;
        if (a.x < -20) a.x = w + 20; else if (a.x > w + 20) a.x = -20;
        if (a.y < -20) a.y = h + 20; else if (a.y > h + 20) a.y = -20;
        const dx = pointer.x - a.x, dy = pointer.y - a.y, d = Math.hypot(dx, dy);
        if (d < 190 && d > 1) { a.x += (dx / d) * 0.35; a.y += (dy / d) * 0.35; }
      }
      for (let i = 0; i < nodes.length; i++) {
        const a = nodes[i];
        for (let j = i + 1; j < nodes.length; j++) {
          const b = nodes[j], d = Math.hypot(a.x - b.x, a.y - b.y);
          if (d < 150) {
            ctx.strokeStyle = `rgba(${a.c},${(1 - d / 150) * 0.22})`;
            ctx.lineWidth = 1; ctx.beginPath(); ctx.moveTo(a.x, a.y); ctx.lineTo(b.x, b.y); ctx.stroke();
          }
        }
        const dp = Math.hypot(a.x - pointer.x, a.y - pointer.y);
        if (dp < 190) {
          ctx.strokeStyle = `rgba(${a.c},${(1 - dp / 190) * 0.45})`;
          ctx.beginPath(); ctx.moveTo(a.x, a.y); ctx.lineTo(pointer.x, pointer.y); ctx.stroke();
        }
        ctx.fillStyle = `rgba(${a.c},.38)`;
        ctx.beginPath(); ctx.arc(a.x, a.y, a.r, 0, 6.2832); ctx.fill();
      }
      if (live) raf = requestAnimationFrame(draw);
    };
    size();
    if (calm) { draw(); return; }
    addEventListener("resize", size);
    hero.addEventListener("pointermove", (e) => { const r = hero.getBoundingClientRect(); pointer.x = e.clientX - r.left; pointer.y = e.clientY - r.top; });
    hero.addEventListener("pointerleave", () => { pointer.x = pointer.y = -9999; });
    watch(hero, (on) => {
      if (on && !live) { live = true; raf = requestAnimationFrame(draw); }
      else if (!on) { live = false; cancelAnimationFrame(raf); }
    }, 0.02);
  })();

  /* ---------------- word band: names as the database has them, and as the ontology named them ---------------- */
  (() => {
    const band = $("#wordband");
    if (!band) return;
    // Pairs as they appear in this project's run: the catalog's name, and the name Auto Ontology generated.
    const PAIRS = [
      ["fct_crm_conv", "Conversion Event"], ["cmpgn_id", "Campaign ID"], ["bdgt_cap_usd", "Budget Cap USD"],
      ["chnl_cd", "Channel Code"], ["dim_cmpgn_mstr", "Campaign"], ["rgn_cd", "Region Code"],
      ["prod_ln_cd", "Product Line Code"], ["cmpgn_nm", "Campaign Name"], ["strt_dt", "Start Date"],
      ["cmpgn_stat_cd", "Campaign Status Code"], ["end_dt", "End Date"],
    ];
    const rows = $$(".wordband-row", band);
    rows.forEach((row, r) => {
      const list = r ? [...PAIRS].reverse() : PAIRS;
      const once = list.map(([raw, biz]) => `<span class="wb${calm ? " on" : ""}"><i class="raw">${esc(raw)}</i><i class="biz">${esc(biz)}</i></span>`).join("");
      row.innerHTML = calm ? once : once + once;
    });
    if (calm) return;
    const chips = $$(".wb", band);
    let timer = 0;
    watch(band, (on) => {
      clearInterval(timer);
      if (on) timer = setInterval(() => {
        const chip = chips[Math.floor(Math.random() * chips.length)];
        chip.classList.toggle("on");
      }, 420);
    }, 0.1);
  })();

  /* ---------------- tilt on browser frames ---------------- */
  const tilt = (node) => {
    if (calm) return;
    node.addEventListener("pointermove", (e) => {
      const r = node.getBoundingClientRect();
      node.style.setProperty("--ry", ((e.clientX - r.left) / r.width - 0.5) * 3.2 + "deg");
      node.style.setProperty("--rx", (0.5 - (e.clientY - r.top) / r.height) * 2.4 + "deg");
    });
    node.addEventListener("pointerleave", () => { node.style.setProperty("--rx", "0deg"); node.style.setProperty("--ry", "0deg"); });
  };

  /* ---------------- screenshots of NVIDIA Auto Ontology ---------------- */
  (() => {
    const root = $("#shots");
    if (!root) return;
    const SHOTS = [
      { tab: "The table it reads", img: "ao-table", alt: "The data catalog showing table dim_cmpgn_mstr with ten abbreviated column names such as cmpgn_id, cmpgn_nm, prod_ln_cd and chnl_cd",
        note: "<b>All the database says.</b> One of eight tables: ten columns named in abbreviations, and a type for each. This is what an agent has to work from when there is no ontology." },
      { tab: "The glossary it drafts", img: "ao-glossary", alt: "The Business Glossary listing drafted terms: Account Master, Campaign, Conversion Event, Daily Ad Spend, each marked Pending Approval",
        note: "<b>Eight business terms, drafted.</b> Each has a description, its attributes and its related terms, and each says <i>Pending Approval</i>: a draft waits for an expert." },
      { tab: "A term, explained", img: "ao-term", alt: "The term Campaign with a generated description, its source table, three related terms, and a plain-language meaning for each column",
        note: "<b>Every column gets a meaning.</b> <code>bdgt_cap_usd</code> becomes <i>Budget Cap USD: the maximum budget allocation in US dollars for a marketing campaign</i>." },
      { tab: "How things connect", img: "ao-graph", alt: "A graph of the eight terms in two clusters: Employee Master with three linked terms, and Campaign linked to Account Master, Conversion Event and Daily Ad Spend",
        note: "<b>Seven joins, inferred.</b> Two clusters appear on their own: people data on the left, marketing data on the right." },
      { tab: "A question, with its SQL", img: "ao-chat-answer", alt: "A chat question about the highest ROAS and budget caps, answered with an explanation and the SQL that produced it",
        note: "<b>Ask in plain words, get the query back.</b> The answer took 86 seconds and shows its SQL, so a person can check it. <a href=\"#uc-semantic\">Use case 2</a> looks at what this answer got right and what it missed." },
    ];
    const tabs = $(".shots-tabs", root), view = $("#shots-view"), note = $("#shots-note"), timer = $(".browser-timer", root);
    const DUR = 6500;
    let at = 0, auto = !calm, clock = 0, visible = false;
    const imgs = SHOTS.map((s, i) => {
      const im = new Image();
      im.src = `assets/${s.img}.webp`; im.alt = s.alt; im.width = 1600; im.height = 900; im.loading = i ? "lazy" : "eager"; im.decoding = "async";
      view.append(im); return im;
    });
    const buttons = SHOTS.map((s, i) => {
      const b = el("button", "chip", esc(s.tab));
      b.type = "button"; b.setAttribute("role", "tab");
      b.addEventListener("click", () => { auto = false; show(i); });
      tabs.append(b); return b;
    });
    const arm = () => {
      clearTimeout(clock); timer.classList.remove("run");
      if (!auto || !visible) return;
      timer.style.setProperty("--dur", DUR + "ms");
      void timer.offsetWidth; timer.classList.add("run");
      clock = setTimeout(() => show((at + 1) % SHOTS.length), DUR);
    };
    function show(i) {
      at = i;
      imgs.forEach((im, k) => im.classList.toggle("on", k === i));
      buttons.forEach((b, k) => { b.setAttribute("aria-pressed", String(k === i)); b.setAttribute("aria-selected", String(k === i)); });
      note.innerHTML = SHOTS[i].note;
      arm();
    }
    show(0);
    tilt($(".browser", root));
    watch(root, (on) => { visible = on; arm(); }, 0.35);
  })();

  /* ---------------- versus: questions that turn into what the project supplies ---------------- */
  (() => {
    const qa = $("#qa");
    if (!qa) return;
    const items = $$("li", qa);
    items.forEach((li) => $("button", li).addEventListener("click", () => li.classList.toggle("on")));
    if (calm) { items.forEach((li) => li.classList.add("on")); return; }
    let done = false;
    watch(qa, (on) => {
      if (!on || done) return;
      done = true;
      items.forEach((li, i) => setTimeout(() => li.classList.add("on"), 900 + i * 520));
    }, 0.45);
  })();

  /* ---------------- the road: a line that fills as you scroll past its stops ---------------- */
  (() => {
    const road = $("#road");
    if (!road) return;
    const stops = $$(".road-stop", road);
    if (calm) { stops.forEach((s) => s.classList.add("on")); road.style.setProperty("--fill", 1); return; }
    let queued = false;
    const update = () => {
      queued = false;
      const r = road.getBoundingClientRect(), line = innerHeight * 0.62;
      road.style.setProperty("--fill", Math.max(0, Math.min(1, (line - r.top - 20) / (r.height - 50))).toFixed(3));
      stops.forEach((s) => s.classList.toggle("on", s.getBoundingClientRect().top + 30 < line));
    };
    addEventListener("scroll", () => { if (!queued) { queued = true; requestAnimationFrame(update); } }, { passive: true });
    addEventListener("resize", update);
    update();
  })();

  /* ---------------- the two use-case tours ---------------- */
  const pair = (label, bad, good) => `<div class="pair"><small>${label}</small><span><i class="bad">${bad}</i><i class="good">${good}</i></span></div>`;
  const plain = (html) => `<div class="plain">${html}</div>`;
  const warn = (html) => `<div class="warn">${html}</div>`;

  const TOURS = {
    employee: {
      flow: "#flow-employee",
      steps: [
        { title: "Define the word once, and test it", hot: ["pack", "dw", "ao", "select"],
          text: "This warehouse has no \"overdue\" status. Overdue means a task still pending and past its due date. The pack holds the certified query, the answer it must give, and the wrong queries people really write.",
          stage: [{ run: "packs" }],
          notice: pair("A status that does not exist", "0 overdue", "22 certified") + pair("Every pending task counted", "HR system: 17", "Identity: 11") },
        { title: "The owner writes the limits", hot: ["policy", "gw"],
          text: "People Operations decides what the agent may do alone. Up to five overdue tasks is a slip. A ticket naming an employee always goes to a person. Three tickets a day, one per system. A new action starts in shadow mode.",
          stage: [{ code: "policy", mark: [/mode: shadow/, /max: 5/, /equals: false/, /max: 3/, /same: \[system\]/] }],
          notice: plain("<b>3 actions, 54 checks.</b> Every limit in the file has a scenario that trips it, or the build fails.") },
        { title: "The agent proposes. The gateway decides.", hot: ["agent", "gw", "ask", "gwao", "ao"],
          text: "Four backlogs found, four tickets proposed, each with the SQL behind it. One is over the limit of five. The other three are inside every limit and wait for a person anyway, because the action is in shadow mode.",
          stage: [{ run: "run" }],
          notice: plain("<b>The agent holds no thresholds.</b> Its whole module is 74 lines; the decision comes from the policy file.") },
        { title: "A person rules", hot: ["approver", "gw", "rule", "carry", "itsm", "agent"],
          text: "The approver is a separate account with a separate role. The gateway refuses a ruling from the agent, or from whoever made the proposal. One request is approved, one rejected. The gateway carries out the approved one, through its own connector; the agent never touches the ticketing system.",
          stage: [{ run: "rule" }],
          notice: warn("<b>Dry run:</b> the gateway records the ticket it would send. No ticketing system is connected.") },
        { title: "Run it again: nothing happens twice", hot: ["agent", "gw", "ask"],
          text: "An agent on a schedule sees the same problem every hour. It keeps no memory; the gateway recognises the repeat from its own ledger. Waiting requests are not raised again, and a rejected or completed one is refused for a day.",
          stage: [{ run: "again" }],
          notice: plain("<b>Decided once.</b> Two requests answered with the one already waiting; two refused, one rejected and one already carried out.") },
        { title: "The record earns the autonomy", hot: ["gw", "policy", "approver"],
          text: "Of the proposals policy would have allowed, how often did a person agree? Before a limit changes, the change is replayed against that history, and nothing live is touched.",
          stage: [{ run: "record" }],
          notice: pair("Agreement so far", "enforce now", "50% of 2 rulings") + plain("Far too little to act on. Over weeks, that line becomes the case for <code>mode: enforce</code>, or the reason not to.") },
      ],
    },
    semantic: {
      flow: "#flow-semantic",
      steps: [
        { title: "Draft meanings for tables nobody has modelled", hot: ["ao", "uc", "gold", "aouc", "ucgold"],
          text: "Ten columns named in abbreviations. Auto Ontology reads the catalog, samples the data, and drafts names, meanings and joins. The draft is marked Pending Approval until an expert certifies it.",
          stage: [{ shots: [["The table as stored", "ao-table", "Table dim_cmpgn_mstr with abbreviated column names"], ["The term it drafted", "ao-term", "The term Campaign with a plain-language meaning for each column"]] }],
          notice: plain("<b>8 terms · 57 column meanings · 7 joins</b> from 8 tables, in about 13 minutes on a free key.") },
        { title: "Definitions that come with tests", hot: ["pack-ao", "pack-gw", "mv"],
          text: "Each certified metric carries its SQL, a golden value it must return, and a trap: a wrong query somebody would really write, with the reason it is wrong. All of it runs on every change, with no model.",
          stage: [{ code: "pack", mark: [/golden:/, /why:/] }, { run: "packs" }],
          notice: pair("Revenue from a plain SUM", "$57.6M", "$20.2M certified") + pair("ROAS from a row-by-row join", "13.55", "3.54 certified") },
        { title: "The tested metric lives in the ontology", hot: ["pack-ao", "ao"],
          text: "The pack's metrics are registered in Auto Ontology, each marked with the file it came from. A question about return on ad spend can retrieve the tested query instead of inventing one.",
          stage: [{ shots: [["Four certified KPIs on the term", "ao-certified", "The term Campaign listing four SQL attributes marked certified: marketing_kpis.yaml"], ["True ROAS, with its SQL", "ao-true-roas", "The SQL attribute True ROAS showing its description and certified SQL"]] }],
          notice: plain("<b>13 of 13 KPIs</b> registered and passing Auto Ontology's own validation.") },
        { title: "Ask a question: fluent, and half right", hot: ["people", "gw", "ao", "gwao"],
          text: "\"Which campaigns have the highest ROAS, and which are over their budget cap?\" The certified filters are in the SQL and the ROAS figures are right. But the budget column is all zeros, and the one campaign over its cap is missing. Fine for a person who reads the SQL. Not for an agent about to move money.",
          stage: [{ shots: [["The answer and its SQL", "ao-chat-answer", "The chat answer with an explanation and SQL containing the certified filters"], ["The result table", "ao-chat-results", "The result table: ten campaigns, budget_util_pct zero on every row"]],
                    card: "<b>Checked against the warehouse</b><p><strong>Top campaign:</strong> shown as 0, actually at 83.4% of its cap.</p><p><strong>CMP-1016:</strong> at 117.4% of its cap, ranked 37th of 48 by ROAS, cut off by <code>LIMIT 10</code>.</p>" }],
          notice: plain("<b>86 seconds</b> for a live answer from a model. It will differ on another run; this is the one that was captured.") },
        { title: "From a definition to an action", hot: ["agents", "gw", "pack-gw"],
          text: "The step that is not in a semantic layer. A $2,000 proposal, inside every limit the marketing owner set, is still sent to a person: its SQL reads the conversions table without the closed-won filter. The gateway names the rule that was dropped.",
          stage: [{ code: "guard", mark: [/CLOSED_WON/, /LAST_TOUCH/] }, { run: "drift" }],
          notice: pair("Before the guard existed", "ROAS 5.53", "4.05 certified") },
        { title: "Where the check stops", hot: ["agents", "gw", "ao", "gwao"],
          text: "The check reads the SQL, not its result: it confirms the filters apply, not that the query computes the metric. Asked live, a model kept every filter and quietly changed the comparison period. The written limits still stopped the $29,117 shift, for three reasons.",
          stage: [{ run: "live" }],
          notice: pair("Earlier ROAS for CMP-1005", "2.26 from the model", "4.05 certified") + warn("<b>Open gap.</b> A reworded time window gets past the guard today. The live run took 5 min 41 s.") },
        { title: "On Databricks: the metric view keeps the formula", hot: ["mv", "uc", "gold", "mvgold", "pack-mv"],
          text: "Unity Catalog keeps governing access and the metric view keeps the definition. The pack calls it and adds what it lacks: a golden value, traps and guards. Still to test: whether Auto Ontology's SQL validation accepts MEASURE(), and whether its Databricks connector lists metric views.",
          stage: [{ code: "view", sketch: true, mark: [/filter:/, /expr: SUM/] }, { code: "entry", sketch: true, mark: [/MEASURE\(/, /require:/] }],
          notice: warn("<b>Sketch. Not run by this project.</b> Written from Databricks' documentation; nothing here has run on a workspace.") },
      ],
    },
  };

  /* colour a line of terminal output without changing a character of it */
  const paintOut = (line) => esc(line)
    .replace(/^(\s*)ok\b/, '$1<span class="t-ok">ok</span>')
    .replace(/^\[Tier \d\][^\n]*/, (m) => `<span class="t-head">${m}</span>`)
    .replace(/\b(AUTO_EXECUTE|approved by|-&gt; executed)\b/g, '<span class="t-ok">$1</span>')
    .replace(/\bESCALATE\b/g, '<span class="t-warn">ESCALATE</span>')
    .replace(/\b(DENY|rejected by)\b/g, '<span class="t-bad">$1</span>')
    .replace(/(-&gt;\s+)(\{[^}]*\})(\s+\(certified: )(\{[^}]*\})/, '$1<span class="t-bad">$2</span>$3<span class="t-ok">$4</span>')
    .replace(/^(\s*)(finding:|rationale:|decision:|why:|Proposal:|Certified:|Evidence:|Decision:)/, '$1<span class="t-dim">$2</span>');
  const paintCode = (line) => {
    const m = /^(.*?)(\s+(?:#|--) .*|(?:#|--) .*)?$/.exec(line);
    const body = esc(m[1])
      .replace(/("[^"]*"|'[^']*')/g, '<span class="t-str">$1</span>')
      .replace(/^(\s*-?\s*)([A-Za-z_][\w]*)(:)/, '$1<span class="t-key">$2</span>$3')
      .replace(/\b(SELECT|FROM|WHERE|AND|GROUP BY ALL|GROUP BY|CREATE OR REPLACE VIEW|WITH METRICS LANGUAGE YAML AS|SUM|MEASURE)\b/g, '<span class="t-head">$1</span>');
    return body + (m[2] ? `<span class="t-dim">${esc(m[2])}</span>` : "");
  };
  const GAP = '<span class="t-dim">   ⋮</span>';

  const buildTerminal = (segments) => {
    const box = el("div", "terminal");
    const title = segments.length > 1 ? `${segments.length} commands, as run` : segments[0].cmd;
    box.innerHTML = `<div class="terminal-bar"><i></i><i></i><i></i><span>${esc(title)}</span><button type="button" class="replay-step">Replay</button></div><pre tabindex="0"><code></code></pre>`;
    const code = $("code", box);
    const rows = [];
    segments.forEach((seg, s) => {
      if (s) rows.push({ html: "&nbsp;" });
      rows.push({ cmd: seg.cmd });
      seg.lines.forEach((line) => rows.push({ html: line == null ? GAP : paintOut(line) || "&nbsp;" }));
    });
    rows.forEach((r) => {
      const ln = el("span", "ln");
      if (r.cmd) { ln.innerHTML = `<span class="t-ps">PS&gt; </span><span class="t-cmd"></span>`; ln.dataset.cmd = r.cmd; $(".t-cmd", ln).textContent = r.cmd; }
      else ln.innerHTML = r.html;
      code.append(ln);
    });
    return box;
  };
  const buildCode = (seg, opts) => {
    const box = el("div", "terminal codeview");
    box.innerHTML = `<div class="terminal-bar"><i></i><i></i><i></i><span>${esc(seg.file)}</span>${opts.sketch ? '<b class="sketch-badge">Sketch · not run</b>' : ""}</div><pre tabindex="0"><code></code></pre>`;
    const code = $("code", box);
    seg.lines.forEach((line) => {
      const ln = el("span", "ln", line == null ? GAP : paintCode(line) || "&nbsp;");
      if (line != null && (opts.mark || []).some((re) => re.test(line))) ln.dataset.mark = "1";
      code.append(ln);
    });
    return box;
  };
  const buildShots = (part) => {
    const box = el("div", "browser stage-shot");
    box.innerHTML = `<div class="browser-bar"><i></i><i></i><i></i><span class="browser-url">localhost · NVIDIA Auto Ontology, as published</span></div><div class="browser-view"></div>`;
    const view = $(".browser-view", box);
    const tabs = el("div", "shot-tabs");
    const imgs = part.shots.map(([label, file, alt]) => {
      const im = new Image(); im.src = `assets/${file}.webp`; im.alt = alt; im.width = 1600; im.height = 900; im.decoding = "async";
      view.append(im);
      const b = el("button", "", esc(label)); b.type = "button"; tabs.append(b);
      return [im, b];
    });
    const show = (i) => imgs.forEach(([im, b], k) => { im.classList.toggle("on", k === i); b.setAttribute("aria-pressed", String(k === i)); });
    imgs.forEach(([, b], i) => b.addEventListener("click", () => { box.dataset.pinned = "1"; show(i); }));
    if (imgs.length > 1) box.append(tabs);
    if (part.card) box.append(el("div", "shot-card", part.card));
    show(0);
    box.flip = () => { if (!box.dataset.pinned && imgs.length > 1) show(1); };
    tilt(box);
    return box;
  };

  $$(".tour[data-tour]").forEach((root) => {
    const key = root.dataset.tour, cfg = TOURS[key], data = DATA[key];
    if (!cfg || !data) return;
    const flow = $(cfg.flow), list = $(".tour-steps", root), stage = $(".tour-stage", root), autoBtn = $(".tour-auto", root);
    let at = -1, auto = !calm, visible = false, clock = 0, run = 0, picked = false;
    const timers = new Set();
    const later = (fn, ms) => { const id = setTimeout(() => { timers.delete(id); fn(); }, ms); timers.add(id); return id; };
    const clear = () => { timers.forEach(clearTimeout); timers.clear(); clearTimeout(clock); };

    const buttons = cfg.steps.map((step, i) => {
      const li = el("li");
      const b = el("button", "tour-step", `<span class="n">${i + 1}</span><span class="t">${esc(step.title)}</span><span class="d"><span>${esc(step.text)}</span></span>`);
      b.type = "button"; b.setAttribute("aria-selected", "false");
      b.addEventListener("click", () => { picked = true; setAuto(false); go(i); });
      li.append(b); list.append(li);
      return b;
    });

    /* play one terminal: type each command, then let its output arrive line by line; returns the time it takes */
    const play = (box, startAt) => {
      const pre = $("pre", box), lines = $$(".ln", box);
      if (calm) return 0;
      box.classList.add("typing");
      // keep the newest line in view; the lines still to come already take up their space
      const follow = (ln) => { const d = ln.getBoundingClientRect().bottom - pre.getBoundingClientRect().bottom + 22; if (d > 0) pre.scrollTop += d; };
      let t = startAt;
      const mine = run;
      lines.forEach((ln) => {
        if (ln.dataset.cmd) {
          const cmd = ln.dataset.cmd, target = $(".t-cmd", ln), per = Math.min(22, 900 / cmd.length);
          target.textContent = "";
          later(() => { if (mine !== run) return; ln.classList.add("in"); follow(ln); target.insertAdjacentHTML("afterend", '<span class="t-caret"></span>'); }, t);
          for (let c = 1; c <= cmd.length; c++) later(() => { if (mine === run) target.textContent = cmd.slice(0, c); }, t + 180 + c * per);
          t += 180 + cmd.length * per + 420;
          later(() => { const caret = $(".t-caret", ln); if (caret) caret.remove(); }, t - 60);
        } else {
          later(() => { if (mine !== run) return; ln.classList.add("in"); follow(ln); }, t);
          t += 80;
        }
      });
      return t - startAt;
    };
    const markCode = (box, delay) => $$(".ln[data-mark]", box).forEach((ln, i) => later(() => ln.classList.add("hl"), calm ? 0 : delay + i * 260));

    const setHot = (names) => {
      if (!flow) return;
      flow.classList.add("focus");
      const has = (node, attr) => (node.dataset[attr] || "").split(" ").some((n) => names.includes(n));
      $$(".fn, .flow-files li", flow).forEach((n) => n.classList.toggle("hot", has(n, "n")));
      $$(".fedges path, .fdots circle", flow).forEach((n) => n.classList.toggle("hot", has(n, "e")));
    };

    const arm = (ms) => {
      clearTimeout(clock);
      root.classList.remove("playing");
      if (!auto || !visible) return;
      root.style.setProperty("--dur", ms + "ms");
      void root.offsetWidth; root.classList.add("playing");
      clock = setTimeout(() => go((at + 1) % cfg.steps.length), ms);
    };

    function go(i) {
      clear(); run++;
      at = i;
      const step = cfg.steps[i];
      buttons.forEach((b, k) => { b.setAttribute("aria-selected", String(k === i)); b.classList.toggle("done", k < i); });
      if (!calm || picked) setHot(step.hot);
      const inner = el("div", "stage-inner");
      inner.append(el("p", "stage-text", esc(step.text)));           // shown on narrow screens, where the step list is a strip
      const li = buttons[i].parentElement;
      list.scrollTo({ left: li.offsetLeft - list.offsetLeft - 2, behavior: calm ? "auto" : "smooth" });
      let t = 350, shots = null;
      step.stage.forEach((part) => {
        if (part.run) {
          const box = buildTerminal(data[part.run]);
          inner.append(box);
          $(".replay-step", box).addEventListener("click", () => { setAuto(false); go(i); });
          t += play(box, t) + 300;
        } else if (part.code) {
          const seg = data[part.code][0], box = buildCode(seg, part);
          inner.append(box);
          markCode(box, t + 500);
          t += 1600;
        } else if (part.shots) {
          shots = buildShots(part);
          inner.append(shots);
          if (!calm) later(() => shots.flip(), 5200);
          t += 8500;
        }
      });
      if (step.notice) inner.append(el("div", "notice", step.notice));
      stage.replaceChildren(inner);
      arm(Math.max(9000, t + 5200));
    }
    function setAuto(on) {
      auto = on && !calm;
      autoBtn.setAttribute("aria-pressed", String(auto));
      $("span", autoBtn).textContent = auto ? "Playing through the steps" : "Paused. Press to play through";
      if (!auto) { clearTimeout(clock); root.classList.remove("playing"); }
    }
    autoBtn.addEventListener("click", () => { setAuto(!auto); if (auto) go((at + 1) % cfg.steps.length); });
    if (calm) { autoBtn.hidden = true; }

    go(0);
    let started = false;
    watch(root, (on) => {
      visible = on;
      if (on && !started) { started = true; go(0); }          // start typing only when it can be seen
      else if (on) arm(6000);
      else { clearTimeout(clock); root.classList.remove("playing"); }
    }, 0.3);
  });

  /* ---------------- screenshots open full size ---------------- */
  (() => {
    let box = null;
    const close = () => { if (!box) return; const b = box; box = null; b.classList.remove("on"); setTimeout(() => b.remove(), calm ? 0 : 260); };
    document.addEventListener("click", (e) => {
      const im = e.target.closest && e.target.closest(".browser-view img.on");
      if (!im) return;
      box = el("div", "zoom", `<button type="button">Close</button>`);
      box.setAttribute("role", "dialog"); box.setAttribute("aria-label", im.alt);
      const big = new Image(); big.src = im.src; big.alt = im.alt;
      box.prepend(big);
      box.addEventListener("click", close);
      document.body.append(box);
      requestAnimationFrame(() => box && box.classList.add("on"));
      $("button", box).focus();
    });
    addEventListener("keydown", (e) => { if (e.key === "Escape") close(); });
  })();

  /* ---------------- side rail: one dot per section ---------------- */
  (() => {
    const sections = $$("main section[id]");
    if (sections.length < 4) return;
    const NAMES = { basics: "Start here", problem: "The problem", why: "Why an accelerator", adds: "The pieces", usecases: "Two use cases", architecture: "Architecture",
                    gateway: "The trust model", policy: "Policy", workflows: "Workflow contracts", "model-gate": "The model gate", quickstart: "Quickstart", status: "Honest status" };
    const rail = el("nav", "rail"); rail.setAttribute("aria-label", "Sections of this page");
    const dots = sections.map((s) => {
      const a = el("a", "", `<span>${esc(NAMES[s.id] || s.id)}</span>`);
      a.href = "#" + s.id; a.setAttribute("aria-label", NAMES[s.id] || s.id);
      rail.append(a); return a;
    });
    document.body.append(rail);
    const io = new IntersectionObserver((entries) => entries.forEach((e) => {
      if (e.isIntersecting) dots.forEach((d, i) => d.classList.toggle("active", sections[i] === e.target));
    }), { rootMargin: "-45% 0px -50% 0px" });
    sections.forEach((s) => io.observe(s));
    const toggle = () => rail.classList.toggle("show", scrollY > innerHeight * 0.6);
    addEventListener("scroll", toggle, { passive: true }); toggle();
  })();
})();
