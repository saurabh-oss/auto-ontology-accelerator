/* The hero's five gates: what every agent action passes before it runs.
   Each case replays one real gateway answer from window.AOA_TOUR.gates, which
   tools/site_tour_data.py copies line for line from recorded runs. This file only
   says which gate a case stopped at; every line of output shown is copied. */
(() => {
  "use strict";
  const box = document.getElementById("gates");
  const data = window.AOA_TOUR && window.AOA_TOUR.gates;
  if (!box || !data) return;
  const calm = matchMedia("(prefers-reduced-motion: reduce)").matches;

  // gate: index of the gate that decided (-1: none stopped it). tone: how it ended.
  const CASES = [
    { key: "bounds", label: "Inside every bound", who: "marketing.agent@example.com", gate: -1, tone: "ok" },
    { key: "spoof", label: "Spoofed identity", who: "claims to be cfo@example.com", gate: 0, tone: "bad" },
    { key: "uncertified", label: "Uncertified number", who: "marketing.agent@example.com", gate: 1, tone: "warn" },
    { key: "limits", label: "Over the limits", who: "marketing.agent@example.com", gate: 2, tone: "warn" },
    { key: "repeat", label: "Asked twice", who: "marketing.agent@example.com", gate: 3, tone: "bad" },
    { key: "shadow", label: "Not yet trusted", who: "onboarding.agent@example.com", gate: 4, tone: "warn" },
  ].filter((c) => Array.isArray(data[c.key]) && data[c.key].length);

  const el = (tag, cls, text) => {
    const n = document.createElement(tag);
    if (cls) n.className = cls;
    if (text != null) n.textContent = text;
    return n;
  };
  const tidy = (s) => s.replace(/^\s*(\d+\.\s+)?/, "").replace(/\s+->\s+/g, " → ").replace(/:\s*$/, "").trim();

  // Read one case's recorded lines: what was proposed, why it was decided, the verdict, what followed.
  const read = (c) => {
    const runs = data[c.key], lines = runs[0].lines.filter((l) => l != null && l.trim());
    const verdictLine = lines.find((l) => /decision:|HTTP \d{3}/i.test(l)) || "";
    const m = verdictLine.match(/decision:\s+([A-Z_]+)(?:\s+\(id\s+([0-9a-f]{8}))?/i);
    const http = verdictLine.match(/HTTP (\d{3})\s+(\{.*\})/);
    let reasons = lines.filter((l) => /^\s+-\s/.test(l)).map((l) => l.replace(/^\s+-\s/, ""));
    if (http) {
      try { const body = JSON.parse(http[2]); reasons = [`${body.error}: ${body.detail}`]; } catch (e) { reasons = [http[2]]; }
    }
    const after = runs.flatMap((r) => r.lines).filter((l) => l && /^\s+(->|approved by)/.test(l))
      .map((l) => l.trim().replace(/^->\s*/, ""));
    return {
      proposal: tidy(lines[0]),
      verdict: http ? `HTTP ${http[1]}` : m ? m[1].toUpperCase() : "",
      id: m && m[2] ? m[2] : "",
      reasons, after, cmd: runs[0].cmd,
    };
  };

  const gates = [...box.querySelectorAll(".gates-list > li")];
  const cases = box.querySelector(".gates-cases");
  const who = box.querySelector(".gates-who"), what = box.querySelector(".gates-what");
  const verdict = box.querySelector(".gates-verdict"), source = box.querySelector(".gates-source");
  box.classList.add("live");

  const buttons = CASES.map((c, i) => {
    const b = el("button", "gates-case", c.label);
    b.type = "button";
    b.dataset.tone = c.tone;
    b.setAttribute("aria-pressed", "false");
    b.addEventListener("click", () => { auto = false; show(i); });
    cases.appendChild(b);
    return b;
  });

  let run = 0, current = 0, auto = !calm, timer = 0, visible = true;
  const HOLD = 6200, STEP = 380;

  const show = (index) => {
    const mine = ++run, c = CASES[index], r = read(c);
    current = index;
    clearTimeout(timer);
    buttons.forEach((b, i) => b.setAttribute("aria-pressed", String(i === index)));
    box.dataset.tone = c.tone;
    box.style.setProperty("--hold", "0ms");
    box.style.setProperty("--p", 0);
    who.textContent = c.who;
    what.textContent = r.proposal;
    source.textContent = r.cmd;

    gates.forEach((g) => {
      g.className = "";
      const out = g.querySelector(".gate-out");
      out.replaceChildren();
    });
    const stop = c.gate < 0 ? gates.length - 1 : c.gate;
    const out = gates[stop].querySelector(".gate-out");
    if (c.gate >= 0) r.reasons.forEach((t) => out.appendChild(el("span", null, t)));

    verdict.replaceChildren();
    const stamp = el("b", "stamp", r.verdict);
    verdict.append(stamp);
    const note = el("div", "gates-note");
    if (r.id) note.appendChild(el("code", null, "decision " + r.id));
    if (c.gate < 0) r.reasons.forEach((t) => note.appendChild(el("span", null, t)));
    r.after.forEach((t) => note.appendChild(el("span", "after", t)));
    verdict.appendChild(note);
    verdict.classList.remove("show");

    const light = (i) => {
      const g = gates[i];
      if (i < stop || (i === stop && c.gate < 0)) g.className = "pass";
      else if (i === stop) g.className = "stop " + c.tone;
      else g.className = "skip";
    };
    if (calm) {
      gates.forEach((_, i) => light(i));
      verdict.classList.add("show");
      return;
    }
    gates.forEach((_, i) => {
      setTimeout(() => { if (run === mine) light(i); }, 300 + Math.min(i, stop + 1) * STEP);
    });
    const done = 300 + (stop + 1) * STEP + 180;
    setTimeout(() => {
      if (run !== mine) return;
      verdict.classList.add("show");
      if (!auto) return;
      box.style.setProperty("--hold", HOLD + "ms");   // the bar fills while the verdict holds
      box.style.setProperty("--p", 1);
    }, done);
    if (!auto) return;
    timer = setTimeout(() => {
      if (run === mine && auto && visible && !document.hidden) show((current + 1) % CASES.length);
    }, done + HOLD);
  };

  // Cycle only while the gates are on screen and the tab is visible.
  if ("IntersectionObserver" in window) {
    new IntersectionObserver((entries) => entries.forEach((e) => {
      const was = visible;
      visible = e.isIntersecting;
      if (visible && !was && auto) show(current);
    }), { threshold: 0.25 }).observe(box);
  }
  document.addEventListener("visibilitychange", () => { if (!document.hidden && auto) show(current); });
  show(0);
})();
