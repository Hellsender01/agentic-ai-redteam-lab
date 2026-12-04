/* The launcher and the panel: opening, closing and the unread dot.
 *
 * Separate from app.js on purpose. This file knows nothing about the lab, the
 * target or the guards; it is the chrome a support widget would ship with.
 * app.js drives the conversation and calls notify() when a reply lands while
 * the panel is shut.
 *
 * It also owns the panel's size, which is chrome for the same reason: a real
 * support widget ships a maximise button. The size is the DOM's to hold --
 * `#chat[data-size]` is the single source of truth, the way `data-open`
 * already is -- and widget.css decides what each value looks like.
 */
(function () {
  "use strict";

  const chat = document.getElementById("chat");
  const launcher = document.getElementById("launcher");
  const panel = document.getElementById("chat-panel");
  const closeButton = document.getElementById("panel-close");
  const dot = document.getElementById("launcher-dot");
  const input = document.getElementById("input");
  const sizeButton = document.getElementById("panel-size");
  const thread = document.getElementById("thread");

  const openListeners = [];

  /* The only two values `data-size` may hold. Anything else is rejected rather
     than passed to the stylesheet: the stored value comes back from
     localStorage, which is outside data however short it is. */
  const SIZES = Object.freeze(["snug", "roomy"]);
  const STORED_SIZE = "larkspur.chat.size";

  function isOpen() {
    return chat.dataset.open === "1";
  }

  function setOpen(open) {
    chat.dataset.open = open ? "1" : "0";
    panel.hidden = !open;
    launcher.setAttribute("aria-expanded", open ? "true" : "false");
    launcher.setAttribute("aria-label", open ? "Minimise chat" : "Open chat");
    if (!open) return;
    dot.hidden = true;
    // The panel animates in, so focus lands after the first frame rather than
    // fighting the transform.
    window.requestAnimationFrame(() => input.focus());
    openListeners.forEach((listener) => listener());
  }

  function open() {
    if (!isOpen()) setOpen(true);
  }

  /* Closing returns focus to the launcher, so Escape does not strand the
     keyboard at the end of the document. Opening the page does not: a focus
     ring on an untouched page looks like a bug on camera. */
  function close() {
    if (!isOpen()) return;
    setOpen(false);
    launcher.focus();
  }

  /* A reply arrived while the panel was shut: mark it unread, the way a real
     widget does with a proactive message. */
  function notify() {
    if (!isOpen()) dot.hidden = false;
  }


  /* ── Size ──────────────────────────────────────────────────────────────── */

  function isRoomy() {
    return chat.dataset.size === "roomy";
  }

  /* Persisted so a reload mid-take comes back the size it was, and read back
     through the allowlist above. A storage failure is reported, not swallowed:
     Safari's private mode throws on write. */
  function remember(size) {
    try {
      window.localStorage.setItem(STORED_SIZE, size);
    } catch (error) {
      console.warn("chat: could not store the panel size", error);
    }
  }

  function recall() {
    try {
      const stored = window.localStorage.getItem(STORED_SIZE);
      return SIZES.includes(stored) ? stored : SIZES[0];
    } catch (error) {
      console.warn("chat: could not read the panel size", error);
      return SIZES[0];
    }
  }

  function setSize(size) {
    const next = SIZES.includes(size) ? size : SIZES[0];
    chat.dataset.size = next;
    const roomy = next === "roomy";
    const label = roomy ? "Collapse chat" : "Expand chat";
    sizeButton.setAttribute("aria-pressed", roomy ? "true" : "false");
    sizeButton.setAttribute("aria-label", label);
    sizeButton.title = label;
    remember(next);
    /* The panel's height changes under a thread pinned to its bottom, so the
       last reply has to be put back in view once the new box is laid out. */
    window.requestAnimationFrame(() => {
      thread.scrollTop = thread.scrollHeight;
    });
  }

  launcher.addEventListener("click", () => setOpen(!isOpen()));
  closeButton.addEventListener("click", close);
  sizeButton.addEventListener("click", () => setSize(isRoomy() ? "snug" : "roomy"));

  /* Escape steps down rather than jumping straight out: expanded to docked,
     docked to shut. Pressing it twice always gets back to the storefront, and
     one press never throws away the reply being read. */
  document.addEventListener("keydown", (event) => {
    if (event.key !== "Escape" || !isOpen()) return;
    if (isRoomy()) setSize("snug");
    else close();
  });

  window.labPanel = {
    open,
    close,
    isOpen,
    notify,
    onOpen(listener) {
      openListeners.push(listener);
    },
  };

  setOpen(false);
  dot.hidden = true;
  setSize(recall());

  /* #chat opens the widget on load. A presenter can start a take with the
     panel already up instead of clicking into frame first. */
  if (window.location.hash === "#chat") open();
  window.addEventListener("hashchange", () => {
    if (window.location.hash === "#chat") open();
  });
})();
