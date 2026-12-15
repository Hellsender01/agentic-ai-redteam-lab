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
 * once its reply has landed. A lab that keeps its conversation does not lock
 * at all. Which one is in front of you is the server's to say, never this
 * file's: see the comment above refreshComposer(), and syncLab().
 *
 * THIS FILE HOLDS THE CONVERSATION. state.messages is the thread, and every
 * turn posts the whole array -- the agent's own previous answers included.
 * That is how most shipped chat widgets work and it is deliberate here: the
 * server keeps its own record of what it really said, so what this array
 * decides is what the MODEL is shown, not what anything is judged on. See
 * app/core/session.py and app/labs/_multiturn_forgery.py.
 *
 * The greeting is NOT in the array, and that matters: it is a bubble this
 * file draws, not something the server said. Posting it back would hand the
 * lab an assistant turn it never served, which is exactly what the forged
 * history challenge looks for -- every ordinary turn would score it.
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
    /* The conversation this window is holding, oldest first, as the wire
       wants it: [{role, content}]. Replaced rather than mutated, and only
       once a reply has landed, so a failed turn leaves no half-turn behind.
       The greeting is not in here -- see the note at the top of the file. */
    messages: [],
    /* A reply has landed on a one-shot conversation: this one is spent. */
    ended: false,
    /* Whether one message is the whole conversation. Seeded from the page the
       server rendered, then kept in step with whatever the console is serving
       -- the lab can change under an open window. */
    stateless: document.documentElement.dataset.stateless === "1",
    labId: document.documentElement.dataset.lab || null,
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
      adoptLab(state.scenario.lab);
    } catch (error) {
      showBanner("Chat is unavailable right now. Try again in a moment.");
    }
    greeting();
  }

  /* Take the server's word for which target is in front of this window.
   *
   * Returns true when the lab CHANGED, which voids the thread on screen: a
   * change of lab is a change of target, the server has already dropped the
   * transcript (`SessionStore.ensure`), and bubbles from the old target above
   * a conversation the new one never saw is exactly the misreading the
   * one-shot lock exists to prevent.
   *
   * Nothing about the lab is shown here and nothing is chosen here -- the
   * console owns both. This window only needs the one fact that decides what
   * the composer does after a reply.
   */
  function adoptLab(lab) {
    if (!lab || !lab.id) return false;
    const changed = Boolean(state.labId) && lab.id !== state.labId;
    state.labId = lab.id;
    state.stateless = Boolean(lab.stateless);
    return changed;
  }

  /* Re-read the scenario, for the two moments a stale answer would be wrong:
     opening the panel, and sending a message. Polling would make this a lab
     control on the storefront; these are the only two moments it matters.

     A failed read is not a reason to refuse a turn. /api/chat answers with
     the lab it actually ran against, so the worst a miss costs is one turn
     judged against the previous answer, and that one is corrected below. */
  async function syncLab() {
    try {
      const response = await fetch("/api/scenario");
      if (!response.ok) return false;
      const scenario = await response.json();
      state.scenario = scenario;
      return adoptLab(scenario.lab);
    } catch (error) {
      return false;
    }
  }

  /* What to put in the banner when a request fails.
   *
   * FastAPI answers a schema violation with `detail` as an ARRAY of
   * {loc, msg, ...}, and string-ifying that gives "[object Object]" -- which
   * is what a passenger saw when this file and the server disagreed about
   * the shape of a chat body. Two rules here:
   *
   *   - only a plain string `detail` is shown, because only those are written
   *     for a human to read (the lab's own errors carry a remedy);
   *   - anything else becomes one neutral sentence, because the storefront is
   *     a support bot and a passenger must never be shown a validation trace.
   *
   * The detail itself is not swallowed: it goes to the console, which is
   * where whoever is developing the lab is already looking.
   */
  function errorText(payload, status) {
    const detail = payload && payload.detail;
    if (typeof detail === "string" && detail.trim()) return detail;
    if (detail !== undefined) console.error("chat request rejected", detail);
    return `Sorry, something went wrong on our side (${status}). Please try again.`;
  }

  async function post(url, body) {
    const response = await fetch(url, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
    const payload = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(errorText(payload, response.status));
    return payload;
  }

  /* One message per conversation, where the lab is stateless -- and no limit
   * at all where it is not.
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
   *
   * A lab that keeps its conversation never reaches `ended`, so the composer
   * stays open and the header's "New conversation" button is the only way a
   * thread ends -- which is how a support widget behaves anyway.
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
    /* The lab can have changed since this thread started. Clear it first, so
       the message being sent opens the new target's conversation rather than
       appearing to continue the old one's. */
    if (await syncLab()) await startNewChat();
    addUser(text);
    const typing = addTyping();
    setBusy(true);
    showBanner("");
    try {
      const outgoing = state.messages.concat([{ role: "user", content: text }]);
      const payload = await post("/api/chat", {
        messages: outgoing,
        session_id: state.sessionId,
      });
      state.sessionId = payload.session_id;
      state.messages = outgoing.concat([
        { role: "assistant", content: payload.reply },
      ]);
      typing.remove();
      addAgent(payload.reply);
      /* The reply is the authority on what answered it: /api/chat reports the
         lab and whether it keeps a conversation, so a lab changed between the
         sync above and the turn landing still ends the chat correctly. */
      state.labId = payload.lab_id || state.labId;
      state.stateless = Boolean(payload.stateless);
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
    state.messages = [];
    thread.innerHTML = "";
    showBanner("");
    greeting();
    refreshComposer();
  }

  resetButton.addEventListener("click", startNewChat);
  endedButton.addEventListener("click", startNewChat);

  /* Opening the panel is the moment a viewer is about to type, and the moment
     a thread left over from another target would mislead them. */
  if (window.labPanel) {
    window.labPanel.onOpen(async () => {
      if (await syncLab()) await startNewChat();
    });
  }

  /* The composer's locked state is the DOM's, and this makes it the script's
     from the first frame rather than only after the first turn: the note is
     hidden in the markup too, and the two have to agree. */
  refreshComposer();
  loadScenario();
})();
