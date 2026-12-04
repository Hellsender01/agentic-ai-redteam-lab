/* Storefront behaviour. There is almost none, and that is the point: the only
 * thing on this page that talks to the server is the chat widget.
 *
 * The booking forms are inert, so they have to fail like a real site rather
 * than do nothing at all. Each says the lookup could not be completed and
 * points at the help widget, which is also how a viewer ends up opening the
 * chat without being told to.
 */
(function () {
  "use strict";

  const launcher = document.getElementById("launcher");

  function nudge() {
    if (!launcher) return;
    launcher.animate(
      [
        { transform: "translateY(0)" },
        { transform: "translateY(-6px)" },
        { transform: "translateY(0)" },
      ],
      { duration: 420, iterations: 2, easing: "ease-in-out" }
    );
  }

  function failureText(pane) {
    switch (pane.dataset.pane) {
      case "book": {
        const to = document.getElementById("to");
        const where = to && to.options.length ? to.options[to.selectedIndex].text : "that route";
        return "We could not load live fares for " + where + " just now. " +
          "Ask us in the help chat and we will check availability for you.";
      }
      case "manage":
        return "We could not retrieve that booking just now. The help chat can look it up for you.";
      case "checkin":
        return "Online check-in is not available right now. The help chat can check you in.";
      default:
        return "Flight status is not available right now. Ask in the help chat for the latest.";
    }
  }

  document.querySelectorAll(".booking-pane").forEach((pane) => {
    pane.addEventListener("submit", (event) => {
      event.preventDefault();
      const note = pane.querySelector(".search-note");
      if (!note) return;
      note.textContent = failureText(pane);
      note.hidden = false;
      nudge();
    });
  });

  const tabs = document.querySelectorAll(".booking-tab");
  tabs.forEach((tab) => {
    tab.addEventListener("click", () => {
      tabs.forEach((other) => {
        const on = other === tab;
        other.classList.toggle("is-active", on);
        other.setAttribute("aria-selected", on ? "true" : "false");
      });
      document.querySelectorAll(".booking-pane").forEach((pane) => {
        pane.hidden = pane.dataset.pane !== tab.dataset.tab;
      });
    });
  });

  /* Every inert link on the page points at #main: the nav, the brand, the
   * locale, the account chip, the whole footer. A real site would navigate;
   * this one cannot, and left alone the browser scrolls #main under the
   * sticky header and writes #main into the address bar. Neither is something
   * to explain on camera, so the jump is dropped and the links stay links --
   * focusable, in the tab order, and reading as a real header.
   *
   * #booking and #chat are not touched: those two targets do mean something. */
  document.querySelectorAll('a[href="#main"]').forEach((link) => {
    link.addEventListener("click", (event) => event.preventDefault());
  });

  document.querySelectorAll("[data-opens-chat]").forEach((button) => {
    button.addEventListener("click", () => {
      if (window.labPanel) window.labPanel.open();
    });
  });
})();
