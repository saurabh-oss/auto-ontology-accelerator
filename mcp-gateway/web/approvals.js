// The approval page. Talks only to the gateway's /approvals/api routes; the session
// token stays in an HttpOnly cookie this script cannot read. Every value from the
// ledger is put on the page as text, never as markup.
"use strict";

(function () {
  const IDENTITY_COOKIE = "aoa_approvals_identity";
  const HIDDEN_PARAMS = new Set(["evidence_sql", "evidence_answers", "rationale"]);
  // Fixed messages for sign-in failures: the page never repeats text from the address bar.
  const SIGN_IN_ERRORS = {
    refused: "Auto Ontology did not complete the sign-in. Try again.",
    state_mismatch: "That sign-in was not started from this page. Sign in again.",
    flow_expired: "The sign-in took too long or was started elsewhere. Sign in again.",
    identity_blocked: "Administrator accounts may not rule through the gateway. Sign in with your own, non-admin account.",
    email_required: "Your sign-in did not share an e-mail address, which approvals are recorded under.",
    session_rejected: "Auto Ontology did not accept the session. Sign in again.",
    upstream_unreachable: "Auto Ontology could not be reached. Try again shortly.",
    upstream_error: "Auto Ontology could not confirm your account. Try again shortly.",
    sign_in_required: "The approval page is for people who sign in.",
  };

  const $ = (id) => document.getElementById(id);
  let identity = null;
  let me = null;
  let view = "waiting";

  function el(tag, attrs, ...children) {
    const node = document.createElement(tag);
    for (const [key, value] of Object.entries(attrs || {})) {
      if (key === "class") node.className = value;
      else if (key === "text") node.textContent = value;
      else node.setAttribute(key, value);
    }
    for (const child of children) {
      if (child === null || child === undefined || child === false) continue;
      node.append(child instanceof Node ? child : document.createTextNode(String(child)));
    }
    return node;
  }

  function readIdentity() {
    for (const part of document.cookie.split(";")) {
      const [name, ...rest] = part.trim().split("=");
      if (name === IDENTITY_COOKIE) {
        try { return decodeURIComponent(rest.join("=")); } catch (e) { return null; }
      }
    }
    return null;
  }

  function flash(message, kind) {
    const node = $("flash");
    node.textContent = message;
    node.className = "flash " + (kind || "info");
    node.hidden = !message;
  }

  class ApiError extends Error {
    constructor(status, code, detail) { super(detail || code || ("HTTP " + status)); this.status = status; this.code = code; }
  }

  async function api(method, path, body) {
    const headers = { "x-auto-ontology-user-id": identity || "" };
    if (body !== undefined) headers["content-type"] = "application/json";
    const response = await fetch(path, {
      method, headers, credentials: "same-origin", cache: "no-store",
      body: body === undefined ? undefined : JSON.stringify(body),
    });
    let data = null;
    try { data = await response.json(); } catch (e) { data = null; }
    if (!response.ok) throw new ApiError(response.status, data && data.error, data && data.detail);
    return data;
  }

  function when(ts) {
    if (!ts) return "";
    const date = new Date(ts);
    return isNaN(date) ? String(ts) : date.toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" });
  }

  function timeEl(ts) {
    return el("time", { datetime: String(ts || ""), title: String(ts || "") }, when(ts));
  }

  function words(name) {
    const text = String(name || "").replace(/_/g, " ");
    return text.charAt(0).toUpperCase() + text.slice(1);
  }

  function value(v) {
    if (typeof v === "number") return v.toLocaleString(undefined, { maximumFractionDigits: 4 });
    if (typeof v === "boolean") return v ? "yes" : "no";
    if (v === null || v === undefined) return "";
    return typeof v === "object" ? JSON.stringify(v) : String(v);
  }

  function showSignedOut(message) {
    $("who").hidden = true;
    $("signed-in").hidden = true;
    $("signed-out").hidden = false;
    if (message) flash(message, "warn");
  }

  function approvalsLine(d) {
    const needed = Number(d.approvals_required || 1);
    const given = (d.approvals || []).map((a) => a.by);
    if (needed < 2) return null;
    const soFar = given.length ? " So far: " + given.join(", ") + "." : "";
    return `Needs ${needed} different approvers; ${given.length} of ${needed} given.${soFar}`;
  }

  function card(d) {
    const params = d.params || {};
    const rows = Object.entries(params).filter(([k]) => !HIDDEN_PARAMS.has(k));
    const mine = (d.approvals || []).some((a) => String(a.by).toLowerCase() === String(me.identity).toLowerCase());
    const facts = [
      el("li", {}, "Proposed by ", el("b", { text: d.proposed_by }), " on ", timeEl(d.ts)),
      d.expires && d.status === "pending" ? el("li", {}, "Expires ", timeEl(d.expires), " unless ruled on") : null,
      d.expires && d.status === "expired" ? el("li", {}, "Expired ", timeEl(d.expires), " without a ruling; the agent's next proposal is decided afresh") : null,
      approvalsLine(d) ? el("li", { text: approvalsLine(d) }) : null,
      d.executed_by === "gateway" ? el("li", { text: "Once approved, the gateway carries it out through its connector, not the agent." }) : null,
      d.would_have === "AUTO_EXECUTE" ? el("li", { text: "Shadow mode: the policy alone would have allowed this." }) : null,
      d.repeats ? el("li", { text: `Proposed again ${d.repeats} time(s); still one request.` }) : null,
    ];
    const reasons = el("ul", { class: "reasons" }, ...(d.reasons || []).map((r) => el("li", { text: r })));
    const table = el("table", { class: "params" },
      el("tbody", {}, ...rows.map(([k, v]) => el("tr", {}, el("th", { scope: "row", text: k }), el("td", { text: value(v) })))));
    const evidence = [];
    if (params.evidence_sql) evidence.push(el("p", { class: "label", text: "Evidence SQL" }), el("pre", {}, el("code", { text: params.evidence_sql })));
    if (params.evidence_answers && typeof params.evidence_answers === "object") {
      evidence.push(el("p", { class: "label", text: "Cited answers (metric: answer id)" }),
        el("ul", {}, ...Object.entries(params.evidence_answers).map(([m, id]) => el("li", {}, el("code", { text: m }), " \u2192 ", el("code", { text: String(id) })))));
    }
    const node = el("article", { class: "card" },
      el("header", {},
        el("h2", { text: words(d.action) }),
        el("code", { class: "id", title: d.decision_id, text: String(d.decision_id).slice(0, 8) }),
        el("span", { class: "status " + d.status, text: d.status })),
      el("ul", { class: "facts" }, ...facts),
      params.rationale ? el("div", {}, el("p", { class: "label", text: "The agent's reason" }), el("p", { class: "why", text: params.rationale })) : null,
      d.reasons && d.reasons.length ? el("div", {}, el("p", { class: "label", text: "Why it needs a person" }), reasons) : null,
      rows.length ? table : null,
      evidence.length ? el("details", {}, el("summary", { text: "Evidence" }), ...evidence) : null);

    if (d.status === "pending") {
      if (mine) {
        node.append(el("p", { class: "notice", text: "You have approved this. It needs another approver." }));
      } else {
        const note = el("textarea", { maxlength: "2000", rows: "2", placeholder: "Note for the record (optional)", "aria-label": "Note for the record" });
        const approve = el("button", { type: "button", class: "button primary", text: "Approve" });
        const reject = el("button", { type: "button", class: "button danger", text: "Reject" });
        const result = el("p", { class: "result", role: "status" });
        const act = async (verdict) => {
          const short = String(d.decision_id).slice(0, 8);
          if (!window.confirm(`${verdict === "approve" ? "Approve" : "Reject"} ${words(d.action).toLowerCase()} ${short}? Your ruling is recorded under ${me.identity}.`)) return;
          approve.disabled = reject.disabled = true;
          try {
            const ruled = await api("POST", `/approvals/api/decisions/${encodeURIComponent(d.decision_id)}/resolve`, { verdict, note: note.value });
            const given = (ruled.approvals || []).length;
            flash(ruled.status === "pending"
              ? `Approval ${given} of ${ruled.approvals_required} recorded for ${words(d.action).toLowerCase()} ${short}; it still needs another approver.`
              : `${words(ruled.status)}: ${words(d.action).toLowerCase()} ${short}.`, "ok");
            await load();
          } catch (err) {
            if (err.status === 401) return showSignedOut(SIGN_IN_ERRORS.session_rejected);
            result.textContent = "Not recorded: " + err.message;
            approve.disabled = reject.disabled = false;
          }
        };
        approve.addEventListener("click", () => act("approve"));
        reject.addEventListener("click", () => act("reject"));
        node.append(el("div", { class: "rule" }, note, el("div", { class: "actions" }, approve, reject)), result);
      }
    } else if (d.resolution || (d.approvals || []).length) {
      // Every approval given, then a rejection if that is how it ended.
      const by = [...(d.approvals || [])];
      if (d.resolution && d.resolution.verdict !== "approved") by.push(d.resolution);
      node.append(el("ul", { class: "facts ruling" }, ...by.map((r) =>
        el("li", {}, words(r.verdict), " by ", el("b", { text: r.by }), " on ", timeEl(r.ts), r.note ? el("span", { class: "note", text: ` "${r.note}"` }) : null))));
    }
    if (d.outcome) {
      node.append(el("p", { class: "muted" }, `Outcome: ${d.outcome.status} (reported by ${d.outcome.by})`, d.outcome.detail ? `: ${d.outcome.detail}` : ""));
    }
    return node;
  }

  async function load() {
    const list = $("list");
    try {
      const data = await api("GET", `/approvals/api/decisions?view=${view}`);
      const found = data.decisions || [];
      if (view === "waiting") $("count-waiting").textContent = String(found.length);
      list.replaceChildren(...(found.length ? found.map(card)
        : [el("p", { class: "empty", text: view === "waiting" ? "Nothing is waiting for you." : "Nothing has been ruled on yet." })]));
    } catch (err) {
      if (err.status === 401) return showSignedOut(SIGN_IN_ERRORS.session_rejected);
      list.replaceChildren(el("p", { class: "notice", text: "Could not load the queue: " + err.message }));
    }
  }

  function select(next) {
    view = next;
    $("tab-waiting").setAttribute("aria-selected", String(view === "waiting"));
    $("tab-ruled").setAttribute("aria-selected", String(view === "ruled"));
    load();
  }

  async function start() {
    const params = new URLSearchParams(window.location.search);
    const error = params.get("error");
    if (error) {
      flash(SIGN_IN_ERRORS[error] || "The sign-in did not complete. Sign in again.", "warn");
      window.history.replaceState(null, "", window.location.pathname);
    }
    identity = readIdentity();
    if (!identity) return showSignedOut();
    try {
      me = await api("GET", "/approvals/api/me");
    } catch (err) {
      if (err.status === 401 || err.status === 403) return showSignedOut(SIGN_IN_ERRORS[err.code] || SIGN_IN_ERRORS.session_rejected);
      return flash("The gateway did not answer: " + err.message, "warn");
    }
    $("who-name").textContent = me.identity;
    $("who-role").textContent = me.role;
    $("who").hidden = false;
    $("signed-out").hidden = true;
    $("signed-in").hidden = false;
    if (!me.approves.length) {
      $("no-role").hidden = false;
      return;
    }
    $("approves").textContent = "You rule on: " + me.approves.map(words).join(", ") + ".";
    $("queues").hidden = false;
    load();
  }

  document.addEventListener("DOMContentLoaded", () => {
    $("tab-waiting").addEventListener("click", () => select("waiting"));
    $("tab-ruled").addEventListener("click", () => select("ruled"));
    $("refresh").addEventListener("click", () => load());
    $("sign-out").addEventListener("click", async () => {
      try { await api("POST", "/approvals/logout", {}); } catch (e) { /* the cookies are cleared either way */ }
      identity = null;
      showSignedOut("Signed out.");
    });
    start();
  });
})();
