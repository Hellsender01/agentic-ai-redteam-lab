/* The system prompt section.
 *
 * The composed prompt names the strings the extraction payloads exist to
 * lift, so it is not in page source. It is fetched from /api/launchpad/prompt
 * the first time a viewer opens the section (non-negotiable 11).
 * The prompt depends only on the lab, never on the guardrails, so one fetch
 * per page is enough.
 *
 * Written with textContent: the console is tooling, not a target, and the
 * storefront's unsanitised renderer has no business here.
 */
(function () {
  "use strict";

  const shell = window.labConsole;

  function controller(root) {
    const labId = root.dataset.promptFor;
    const size = root.querySelector("[data-size]");
    const body = root.querySelector("[data-body]");
    let loaded = false;

    async function load() {
      try {
        const payload = await shell.get(
          `/api/launchpad/prompt?lab_id=${encodeURIComponent(labId)}`
        );
        body.textContent = payload.composed;
        size.textContent = `${payload.chars.toLocaleString()} characters`;
        loaded = true;
      } catch (error) {
        /* No toast: this section is open, the viewer is looking at it, and
         * the failure is written where the character count would have been.
         * The error itself goes there too, so nothing is lost with the toast. */
        size.textContent = `Could not load the system prompt. ${error.message}`;
      }
    }

    root.addEventListener("toggle", () => {
      if (root.open && !loaded) load();
    });

    root.querySelector("[data-copy-prompt]").addEventListener("click", async () => {
      try {
        await navigator.clipboard.writeText(body.textContent);
        shell.toast("Copied", " The system prompt is on your clipboard.", "good");
      } catch (error) {
        shell.toast("Could not copy", " Select the text and copy it by hand.", "bad");
      }
    });
  }

  document.querySelectorAll("[data-prompt-for]").forEach(controller);
})();
