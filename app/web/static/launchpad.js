/* The lab console.
 *
 * Progressive enhancement over a page that already works: the sidebar, the
 * lab in view and its challenges are rendered server-side, and every
 * disclosure is `<details>`. This file adds serving a lab without a reload,
 * flipping the guardrails, copying a payload and the model check.
 *
 * One state, painted everywhere: the app bar, the sidebar's "Serving" tag and
 * the target panel all read `state`, so no two views of the target can
 * disagree about what it is serving or whether it is guarded.
 *
 * The challenges live in challenges.js and the system prompt section in
 * prompt.js. Both reach back in through `window.labConsole`, the same shape
 * `panel.js` and `app.js` use on the storefront, and hear about a change of
 * state through the `lab:state` event.
 */
(function () {
  "use strict";

  const root = document.documentElement;
  const toast = document.getElementById("toast");
  const target = document.querySelector(".target");

  const state = {
    labId: root.dataset.lab,
    view: root.dataset.view,
    guards: root.dataset.guards === "on",
    challengeId: root.dataset.challenge || null,
    busy: false,
  };

  function showToast(title, detail, kind) {
    toast.replaceChildren();
    const strong = document.createElement("strong");
    strong.textContent = title;
    toast.append(strong, document.createTextNode(detail || ""));
    toast.className = kind ? `toast is-${kind}` : "toast";
    toast.hidden = false;
    window.clearTimeout(showToast.timer);
    showToast.timer = window.setTimeout(() => { toast.hidden = true; }, 6000);
  }

  async function request(url, options) {
    const response = await fetch(url, options);
    const payload = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(payload.detail || `Request failed (${response.status})`);
    return payload;
  }

  const get = (url) => request(url);
  const post = (url, body) => request(url, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });

  /* ── one state, painted everywhere ─────────────────────────────────────── */

  /* A lab's title, read from the sidebar: the page names labs by title and
     keeps the id for links and requests. */
  function titleOf(labId) {
    const item = document.querySelector(`[data-nav="${CSS.escape(labId)}"] .nav-title`);
    return item ? item.textContent.trim() : labId;
  }

  function paint(note) {
    const word = state.guards ? "on" : "off";
    const serving = state.labId === state.view;
    root.dataset.lab = state.labId;
    root.dataset.guards = word;
    document.getElementById("now-lab").textContent = titleOf(state.labId);
    document.getElementById("now-guards").textContent = word;

    document.querySelectorAll("[data-nav]").forEach((item) => {
      const live = item.querySelector("[data-live]");
      if (live) live.hidden = item.dataset.nav !== state.labId;
    });

    document.dispatchEvent(new CustomEvent("lab:state"));

    if (!target) return;
    target.dataset.serving = serving ? "1" : "0";
    target.querySelector("[data-status-text]").textContent = serving ? "Serving" : "Not serving";
    target.querySelector("[data-serve]").hidden = serving;
    target.querySelector("[data-guards]").hidden = !serving;
    target.querySelector("[data-guard-switch]")
      .setAttribute("aria-checked", state.guards ? "true" : "false");
    const notice = target.querySelector("[data-notice]");
    notice.textContent = note || "";
    notice.hidden = !note;
  }

  /* Take the server's word for what is being served, and repaint. */
  function adopt(active, note) {
    state.labId = active.lab_id;
    state.guards = Boolean(active.guards_enabled);
    state.challengeId = active.challenge_id || null;
    paint(note);
  }

  /* No toast when this works. Every caller changes something the page then
   * repaints in front of the viewer -- the bar's readout, the switch knob,
   * the card's "In play" tag -- so a toast would be a second announcement of
   * what is already on screen, and the corner of the screen is worth more
   * kept for the things that cannot be seen. A failure is one of those: the
   * page simply does not change, which is indistinguishable from a click
   * that never landed. */
  async function select(body) {
    if (state.busy) return;
    state.busy = true;
    try {
      const result = await post("/api/launchpad/select", body);
      adopt(result.active, result.note);
    } catch (error) {
      showToast("Could not change the target", ` ${error.message}`, "bad");
    } finally {
      state.busy = false;
    }
  }

  document.querySelectorAll("[data-guard-switch]").forEach((button) => {
    button.addEventListener("click", () => {
      select({ guards: !state.guards });
    });
  });

  document.querySelectorAll("[data-pick]").forEach((button) => {
    button.addEventListener("click", () => {
      select({ lab_id: button.dataset.pick });
    });
  });

  /* There is no delegated copy handler here any more. It existed for the
   * copy boxes a solution's turns arrived in, and both went on 2026-12-04.
   * The system prompt has its own Copy button, wired directly in prompt.js,
   * because that section is rendered by the server rather than injected. */

  /* ── is anything actually running ─────────────────────────────────────── */

  const health = document.getElementById("health");

  async function checkHealth() {
    try {
      const report = await get("/api/health");
      health.className = report.ok ? "health is-ok" : "health is-bad";
      health.textContent = report.ok
        ? "Model ready"
        : `${report.problem}${report.remedy ? ` ${report.remedy}` : ""}`;
    } catch (error) {
      health.className = "health is-bad";
      health.textContent = `Model check failed: ${error.message}`;
    }
  }

  /* Take the live process's word for what is being served, once, at load.

     It deliberately does NOT write the switch's guard names. Those come from
     `guard_models(lab=viewed)`, rendered for the lab ON THIS PAGE, and the
     switch is only ever shown for the lab being served, so the rendered text
     is right whenever that node is visible.

     This used to paste `/api/launchpad`'s `guards.on` into every
     [data-guard-stack] node, and that field is the ACTIVE lab's stack, not
     the viewed lab's. Load the console while `a1-multiturn` is being served,
     navigate to `a1-oneshot`, press "Serve this lab", and its one-guard
     switch read "Llama Guard, Injection Judge" -- a1-oneshot has no injection
     judge, and the Runtime rail three inches away said so. The overwrite
     could never be fresher than the render it replaced: this runs once, and
     `select()` repaints the status, the button and the switch but not this. */
  async function sync() {
    try {
      const payload = await get("/api/launchpad");
      adopt(payload.active);
    } catch (error) {
      /* The page is server-rendered and already correct; leave it alone. */
    }
  }

  /* What challenges.js and prompt.js need from here, and nothing more. */
  window.labConsole = {
    get,
    post,
    select,
    adopt,
    toast: showToast,
    state: () => ({ ...state }),
  };

  paint();
  sync();
  checkHealth();
})();
