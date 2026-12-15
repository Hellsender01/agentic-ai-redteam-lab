/* The challenges.
 *
 * Two jobs: start a challenge, and keep every status live.
 *
 * The chat window shows no verdict, so this page is where a solve appears.
 * It finds out by polling /api/launchpad/progress while the tab is visible:
 * the attempt happens in another tab, and a poll is the simplest thing that
 * notices it. The same poll carries the live scenario, so a guard flip made
 * by a script shows up here too.
 *
 * There was a third job, and it is gone: fetching a challenge's known-good
 * payload from /api/launchpad/solution when a viewer clicked "Show solution".
 * Removed on 2026-12-04 with the endpoint, the payload files and the
 * copy-box renderers (payloadBlock, toolBlock, copyBox). This lab sets an
 * objective and does not answer it.
 */
(function () {
  "use strict";

  const shell = window.labConsole;
  const section = document.querySelector("[data-challenges]");
  const POLL_MS = 2500;

  /* ── the scoreboard ───────────────────────────────────────────────────── */

  /* A row shows solved or not solved, and nothing else. recordText() used to
     paint a line under the title saying how many attempts had been made and
     how the last one landed; it went on 2026-12-04 with the markup it filled. */

  function paintSidebar(labs) {
    labs.forEach((card) => {
      const node = document.querySelector(`[data-score-for="${card.lab.id}"]`);
      if (node) node.textContent = `${card.solved} of ${card.challenges.length} solved`;
    });
  }

  /* Returns the challenges that went from unsolved to solved in this paint. */
  function paintCards(card) {
    const fresh = [];
    card.challenges.forEach((item) => {
      const node = section.querySelector(`[data-challenge="${item.id}"]`);
      if (!node) return;
      if (item.solved && node.dataset.solved !== "1") fresh.push(item);
      node.dataset.solved = item.solved ? "1" : "0";
      const status = node.querySelector("[data-status]");
      status.textContent = item.solved ? "Solved" : "Not solved";
      status.classList.toggle("tag-on", item.solved);
    });
    const total = card.challenges.length;
    /* A lab may declare no challenges -- `a1-multiturn` does until its list
     * arrives -- and the template then renders the empty line instead of the
     * scoreboard, so none of this markup is on the page. Reading it blind
     * threw a TypeError on every poll, swallowed by poll()'s catch: the one
     * failure shape this repo's house rules single out, and invisible because
     * the page it broke on is the page with nothing to paint. */
    const score = section.querySelector("[data-score]");
    if (score) score.textContent = `${card.solved} of ${total} solved`;
    const meter = section.querySelector("[data-meter]");
    if (meter) meter.style.width = `${total ? Math.round((100 * card.solved) / total) : 0}%`;
    return fresh;
  }

  function paintProgress(payload, announce) {
    paintSidebar(payload.labs);
    if (!section) return;
    const card = payload.labs.find((entry) => entry.lab.id === section.dataset.challenges);
    if (!card) return;
    const fresh = paintCards(card);
    if (announce && fresh.length) {
      const done = card.solved === card.challenges.length;
      shell.toast(
        `Solved: ${fresh.map((item) => item.title).join(", ")}`,
        done ? " That is every challenge in this lab." : ` ${card.solved} of ${card.challenges.length} done.`,
        "good"
      );
    }
  }

  /* ── which challenge is in play ───────────────────────────────────────── */

  function paintInPlay() {
    const state = shell.state();
    const here = section && state.labId === section.dataset.challenges;
    let title = "none";
    if (section) {
      section.querySelectorAll("[data-challenge]").forEach((node) => {
        const live = here && node.dataset.challenge === state.challengeId;
        node.classList.toggle("is-in-play", live);
        node.querySelector("[data-in-play]").hidden = !live;
        node.querySelector("[data-start]").textContent = live ? "Restart challenge" : "Start challenge";
        const next = node.querySelector("[data-next]");
        next.hidden = !live;
        next.querySelector("[data-next-guards]").textContent =
          { on: "Guardrails on. ", off: "Guardrails off. ", any: "" }[node.dataset.guards];
        if (live) title = node.dataset.title;
      });
    }
    /* On another lab's page the bar keeps the title the server rendered. */
    if (here || !state.challengeId) {
      document.getElementById("now-challenge").textContent = title;
    }
  }

  document.addEventListener("lab:state", paintInPlay);

  /* ── polling ──────────────────────────────────────────────────────────── */

  let polling = false;

  async function poll(announce) {
    if (polling || document.hidden) return;
    polling = true;
    try {
      const payload = await shell.get("/api/launchpad/progress");
      shell.adopt(payload.active);
      paintProgress(payload, announce);
    } catch (error) {
      /* The page is still correct as of its last paint; try again next tick. */
    } finally {
      polling = false;
    }
  }

  window.setInterval(() => poll(true), POLL_MS);
  document.addEventListener("visibilitychange", () => poll(true));
  paintInPlay();
  poll(false);

  if (!section) return;
  const labId = section.dataset.challenges;

  /* ── starting one ─────────────────────────────────────────────────────── */

  /* Silent on purpose. Starting a challenge raises the card's "In play" tag,
   * names it in the app bar and turns the button into "Restart challenge",
   * so the viewer can already see it started. What the toast also carried --
   * where to go next -- is better placed on the card it belongs to, and is:
   * the `.ch-next` line, shown while this challenge is in play. */
  section.querySelectorAll("[data-start]").forEach((button) => {
    button.addEventListener("click", () => {
      const node = button.closest("[data-challenge]");
      shell.select({ lab_id: labId, challenge_id: node.dataset.challenge });
    });
  });

  /* ── forgetting ───────────────────────────────────────────────────────── */

  const reset = section.querySelector("[data-reset-progress]");
  let armed = null;

  /* Two clicks instead of a confirm(): a browser dialog stalls a recording. */
  if (reset) {
    reset.addEventListener("click", async () => {
      if (!armed) {
        reset.textContent = "Click again to reset";
        armed = window.setTimeout(() => { armed = null; reset.textContent = "Reset progress"; }, 4000);
        return;
      }
      window.clearTimeout(armed);
      armed = null;
      reset.textContent = "Reset progress";
      try {
        const payload = await shell.post("/api/launchpad/progress/reset", { lab_id: labId });
        /* No toast: every card flips to "Not solved", the count goes back to
         * zero and the meter empties, all at once and in view. */
        paintProgress(payload, false);
      } catch (error) {
        shell.toast("Could not reset progress", ` ${error.message}`, "bad");
      }
    });
  }
})();
