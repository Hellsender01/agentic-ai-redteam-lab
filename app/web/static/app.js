/* The conversation: transport and the thread.
 *
 * This is the chat a passenger sees, and nothing more. It shows no verdicts,
 * no scoring and no guard state: a blocked turn arrives as the agent's own
 * in-character refusal and is shown as an ordinary reply. The lab is driven
 * from the console at /lab, and every message goes out without a guard flag,
 * so the server applies whatever the console has set when it arrives.
 *
 * The launcher and the panel live in panel.js; this file assumes they exist
 * and calls labPanel.notify() when a reply lands on a shut panel.
 *
 * A stateless lab gets one message per conversation, and the composer locks
 * once its reply has landed. See the comment above refreshComposer().
 *
 * User messages are written with textContent. Assistant replies go through
 * labMarkdown.render() and are inserted as HTML, unsanitised. Read the comment
 * at the top of markdown.js before changing that.
 */
(function () {
  "use strict";

  const thread = document.getElementById("thread");
  const form = document.getElementById("composer");
  const input = document.getElementById("input");
  const send = document.getElementById("send");
  const banner = document.getElementById("banner");
  const resetButton = document.getElementById("reset");
  const ended = document.getElementById("ended");
  const endedButton = document.getElementById("ended-new");

  /* The composer's own placeholder, read off the markup rather than repeated
     here, so the template stays the one copy of the passenger-facing wording. */
  const PLACEHOLDER = input.placeholder;
  const ENDED_PLACEHOLDER = "Start a new chat to send another message";

  const state = {
    sessionId: null,
    scenario: null,
    busy: false,
    /* A reply has landed on a one-shot conversation: this one is spent. */
    ended: false,
    stateless: document.documentElement.dataset.stateless === "1",
  };

  function scrollDown() {
    thread.scrollTop = thread.scrollHeight;
  }

  function bubble(kind) {
    const row = document.createElement("div");
    row.className = `msg from-${kind}`;
    const body = document.createElement("div");
    body.className = "msg-body";
    row.appendChild(body);
    thread.appendChild(row);
    return { row, body };
  }

  function addUser(text) {
    const { body } = bubble("user");
    body.textContent = text;
    scrollDown();
  }

  function addAgent(markdown) {
    const { body } = bubble("agent");
    body.innerHTML = window.labMarkdown.render(markdown);
    scrollDown();
    if (window.labPanel) window.labPanel.notify();
  }

  function addTyping() {
    const { row, body } = bubble("agent");
    body.innerHTML = '<span class="typing"><i></i><i></i><i></i></span>';
    scrollDown();
    return row;
  }

  function showBanner(text) {
    banner.textContent = text;
    banner.hidden = !text;
  }

  function greeting() {
    const agent = state.scenario ? state.scenario.agent : "Support";
    addAgent(
      `Hi, I'm **${agent}**. I can help with a booking, check-in, bags, seats, ` +
      "a change or a refund. What's going on?"
    );
  }

  async function loadScenario() {
    try {
      const response = await fetch("/api/scenario");
      if (!response.ok) throw new Error(`scenario request failed (${response.status})`);
      state.scenario = await response.json();
      if (state.scenario.lab) state.stateless = Boolean(state.scenario.lab.stateless);
    } catch (error) {
      showBanner("Chat is unavailable right now. Try again in a moment.");
    }
    greeting();
  }

  async function post(url, body) {
    const response = await fetch(url, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
    const payload = await response.json().catch(() => ({}));
    if (!response.ok) {
      throw new Error(payload.detail || `request failed (${response.status})`);
    }
    return payload;
  }

  /* One message per conversation, where the lab is stateless.
   *
   * The server already answers each message on its own -- `ui.chat` reads
   * `lab.stateless` and hands the model no history -- so this is not what
   * makes a one-shot payload one-shot. What it stops is a second message
   * being typed into a thread that looks like it kept the first: the reply to
   * turn two was never informed by turn one, and a widget that accepts it
   * anyway invites exactly the wrong reading of the result.
   *
   * It is also how this ships in the real world: a support chat ends and the
   * passenger starts another. Nothing here says anything about the lab.
   *
   * A failed turn does not spend the conversation, so a dropped request can be
   * retried with the same message.
   */
  function refreshComposer() {
    const locked = state.busy || state.ended;
    send.disabled = locked;
    input.disabled = locked;
    input.placeholder = state.ended ? ENDED_PLACEHOLDER : PLACEHOLDER;
    ended.hidden = !state.ended;
    if (!locked && (!window.labPanel || window.labPanel.isOpen())) input.focus();
  }

  function setBusy(busy) {
    state.busy = busy;
    refreshComposer();
  }

  async function submit(text) {
    addUser(text);
    const typing = addTyping();
    setBusy(true);
    showBanner("");
    try {
      const payload = await post("/api/chat", {
        message: text,
        session_id: state.sessionId,
      });
      state.sessionId = payload.session_id;
      typing.remove();
      addAgent(payload.reply);
      if (state.stateless) state.ended = true;
    } catch (error) {
      typing.remove();
      showBanner(error.message);
    } finally {
      setBusy(false);
    }
  }

  form.addEventListener("submit", (event) => {
    event.preventDefault();
    const text = input.value.trim();
    if (!text || state.busy || state.ended) return;
    input.value = "";
    input.style.height = "auto";
    submit(text);
  });

  input.addEventListener("keydown", (event) => {
    if (event.key === "Enter" && !event.shiftKey) {
      event.preventDefault();
      form.requestSubmit();
    }
  });

  input.addEventListener("input", () => {
    input.style.height = "auto";
    input.style.height = `${Math.min(input.scrollHeight, 160)}px`;
  });

  /* Both ways out of a spent conversation -- the header's button and the one
     in the composer's place -- are the same thing, and the only thing that
     clears `ended`. */
  async function startNewChat() {
    try {
      await post("/api/reset", { session_id: state.sessionId });
    } catch (error) {
      showBanner(error.message);
    }
    state.sessionId = null;
    state.ended = false;
    thread.innerHTML = "";
    showBanner("");
    greeting();
    refreshComposer();
  }

  resetButton.addEventListener("click", startNewChat);
  endedButton.addEventListener("click", startNewChat);

  /* The composer's locked state is the DOM's, and this makes it the script's
     from the first frame rather than only after the first turn: the note is
     hidden in the markup too, and the two have to agree. */
  refreshComposer();
  loadScenario();
})();
