// The scanner tester's page: asks the server for the state and draws the checklist and the step in hand.
const $ = (id) => document.getElementById(id);
let state = null, shown = null, drawn = "", seen = null, problem = "", asking = false;

function el(tag, props = {}, ...children) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(props)) {
    if (key === "class") node.className = value;
    else if (key.startsWith("on")) node.addEventListener(key.slice(2), value);
    else if (key in node) node[key] = value;
    else node.setAttribute(key, value);
  }
  node.append(...children.filter((c) => c !== null && c !== undefined));
  return node;
}
const button = (text, act, main = false) => el("button", { type: "button", class: main ? "main" : "", onclick: act }, text);
const size = (bytes) => bytes >= 1e9 ? `${(bytes / 1e9).toFixed(1)} GB` : `${Math.round(bytes / 1e6)} MB`;
const result = (id) => state.results[id] || {};
const windows = () => state.system === "windows";
const settled = (id) => ["done", "skipped"].includes(result(id).status);

async function ask(path, body) {
  const response = await fetch(`/api/${path}`, body === undefined ? {} :
    { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
  const value = await response.json();
  if (!response.ok) throw new Error(value.error || "The tester did not answer.");
  return value;
}

async function act(path, body = {}, then = null) {
  if (asking) return;
  asking = true;
  problem = "";
  try {
    state = await ask(path, body);
    if (then) then();
  } catch (e) { problem = e.message; }
  asking = false;
  draw(true);
}

const nextOpen = () => (state.steps.find((s) => !settled(s.id)) || state.steps.at(-1)).id;
const goNext = () => { shown = nextOpen(); };
function show(id) { shown = id; problem = ""; draw(true); $("card").focus?.(); }

async function look() {
  problem = "";
  try { seen = await ask("look"); } catch (e) { problem = e.message; }
  draw(true);
}

function list() {
  $("model").textContent = state.scanner ? state.scanner.name : "No scanner yet";
  $("steps").replaceChildren(...state.steps.map((s, i) => {
    const status = result(s.id).status || "open";
    const mark = status === "done" ? "✓" : status === "skipped" ? "–" : status === "empty" || status === "check" ? "!" : i + 1;
    const said = { done: "done", skipped: "skipped", empty: "nothing recorded", check: "needs an answer", open: "not done" }[status];
    const b = el("button", { type: "button", class: status, disabled: !!state.busy || (!state.scanner && i > 0) || (!state.program && i > 1), onclick: () => show(s.id) },
      el("span", { class: "mark", "aria-hidden": "true" }, String(mark)), el("span", {}, s.title));
    b.setAttribute("aria-label", `${s.title}, ${said}`);
    if (s.id === shown) b.setAttribute("aria-current", "step");
    return el("li", {}, b);
  }));
}

const todo = (step) => step.todo.length ? el("ol", { class: "todo" }, ...step.todo.map((t) => el("li", {}, t))) : null;

function modelTable() {
  const text = (m) => m.names.length ? `${m.name} (${m.names.map((n) => n.split(" ").at(-1)).join(", ")})` : m.name;
  return el("details", { id: "models" }, el("summary", {}, "Which scanners can be tested, and what is known of them"),
    el("table", {}, el("tbody", {}, ...seen.models.map((m) => el("tr", {}, el("td", {}, el("b", {}, text(m)), m.wanted ? el("span", { class: "tag" }, "Most wanted") : null,
      el("br"), el("small", { class: "dim" }, m.known)), el("td", {}, m.level, el("br"), el("small", { class: "dim" }, m.chip || "chip not known")))))));
}

function scannerStep() {
  if (!seen) return [el("p", {}, "Looking for the scanner…")];
  const again = el("div", { class: "row" }, button("Look again", look, !seen.devices.length));
  if (!seen.devices.length) return [el("p", {}, "No Plustek scanner is connected. Connect its USB cable, switch it on and look again."), again, modelTable()];
  return [el("div", { class: "choices" }, ...seen.devices.map((d) => el("button", { type: "button", class: "choice", disabled: d.paper, onclick: () => act("scanner", { product: d.product }, goNext) },
    el("span", {}, el("b", {}, d.name), d.wanted ? el("span", { class: "tag" }, "Most wanted") : null, el("br"), el("small", {}, d.paper ? "A paper scanner: this test is for film scanners" : d.known)),
    el("small", {}, `07b3:${d.product.toString(16).padStart(4, "0")}`)))), again, modelTable()];
}

function recorderStep(step) {
  if (state.ready) return [el("p", {}, "USBPcap is installed."), el("p", { class: "dim" }, "USBPcap listens to every device on the scanner's USB controller, which can include a keyboard. The tester keeps only what the scanner sent and received and deletes the rest before anything is packed."),
    el("div", { class: "row" }, button("Go on", () => act("recorder", {}, goNext), true))];
  return [todo(step), el("div", { class: "row" }, button("Open the download page", () => act("recorder"), true))];
}

function checksStep() {
  if (!state.program) return [el("p", {}, "Choose the scanning program first.")];
  const box = (c) => el("label", {}, el("input", { type: "checkbox", class: "check-box", value: c.id, checked: c.on }),
    el("span", {}, c.title, c.usual ? el("span", { class: "tag" }, "Needed") : null, el("br"), el("small", { class: "dim" }, c.why)));
  const label = el("input", { type: "text", id: "label", value: state.label, maxLength: 100, placeholder: state.names[0] || state.scanner.name });
  if (state.names.length) label.setAttribute("list", "names");
  return [el("label", { class: "name" }, "Name written on the scanner", label), el("datalist", { id: "names" }, ...state.names.map((n) => el("option", { value: n }))),
    state.names.length ? el("p", { class: "dim" }, `${state.names.join(" and ")} look the same over USB, so please write which one you have.`) : null,
    el("div", { class: "checks" }, ...state.checks.map(box)),
    el("div", { class: "row" }, button("Save and go on", () => act("checks", { checks: [...document.querySelectorAll(".check-box:checked")].map((c) => c.value), label: $("label").value }, goNext), true))];
}

function programStep() {
  if (!seen) return [el("p", {}, "Looking for scanning programs…")];
  const again = button("Look again", look, !seen.programs.length);
  const noSilverFast = el("p", { class: "dim" }, "SilverFast cannot be used for the test, because the test may upset its licence. Please do not open it during the test.");
  if (!seen.programs.length) return [el("p", {}, "No QuickScan Plus or VueScan was found. Install the one you use with this scanner, check that it scans, and look again."), noSilverFast, el("div", { class: "row" }, again)];
  return [el("p", {}, windows() ? "Choose the one you normally scan with." : "Choose the one you normally scan with. The tester records a copy of it. The installed program itself is not changed, but the copy may share its settings and licence."),
    el("div", { class: "choices" }, ...seen.programs.map((p) => el("button", { type: "button", class: "choice", onclick: () => act("program", { path: p.path }, goNext) },
      el("b", {}, p.name), el("small", {}, p.version)))), noSilverFast, el("div", { class: "row" }, again)];
}

function cycleStep(step) {
  if (state.busy === "cycle") {
    const stop = el("div", { class: "row" }, button("Cancel", () => act("stop")));
    if (state.phase === "wait") return [el("div", { class: "live" }, el("b", {}, "The scanner is off. Wait."), el("b", { class: "count", id: "left" }, String(state.left))), stop];
    const on = state.phase === "on";
    return [el("div", { class: "live" }, el("b", {}, on ? "Switch the scanner on now" : "Switch the scanner off now"),
      on ? "Leave the film holder out." : "The tester notices by itself when it is off."), stop];
  }
  const done = result(step.id).status === "done";
  return [done ? el("p", {}, "The scanner has started afresh. Go on with the next step.") : todo(step),
    el("div", { class: "row" }, done ? button("Next step", () => show(nextOpen()), true) : button("Start", () => act("cycle"), true),
      done ? button("Do it again", () => act("cycle")) : button("Skip", () => act("skip", { step: step.id }, goNext)))];
}

function measures(m) {
  const rows = [["Commands", m.commands.toLocaleString("en")], ["Image data", size(m.image_bytes)], ["Button signals", m.signals],
    ["USB errors", m.errors], ["Length", `${Math.floor(m.seconds / 60)} min ${Math.round(m.seconds % 60)} s`]];
  return el("table", {}, el("tbody", {}, ...rows.map(([a, b]) => el("tr", {}, el("td", {}, a), el("td", {}, String(b))))));
}

function recordStep(step) {
  if (state.busy === "prepare") return [el("div", { class: "live" }, el("b", {}, windows() ? "Starting the recorder…" : "Getting the program ready…"),
    windows() ? "Answer Yes when Windows asks whether the tester may make changes." : "This takes up to a minute the first time.")];
  if (state.busy === "record") return [el("div", { class: "live" }, el("b", {}, "Recording"), el("span", { id: "recorded" }, `${size(state.recorded)} so far`)), todo(step),
    el("p", { class: "dim" }, windows() ? "If the scanner grinds or knocks, switch it off." : "If the scanner grinds or knocks, switch it off. If the program hangs, end the recording here."),
    el("div", { class: "row" }, button(windows() ? "Finish the recording" : "End the recording", () => act("stop"), windows()))];
  if (state.busy === "read") return [el("div", { class: "live" }, el("b", {}, "Checking the recording…"))];
  const r = result(step.id), start = (text, main) => button(text, () => act("record", { step: step.id }), main);
  const skip = button("Skip", () => act("skip", { step: step.id }, goNext));
  if (r.status === "empty") return [el("p", {}, step.needs_image ? windows() ? "No scan was recorded. The recording may have been finished before the scan." : "No scan was recorded. The program may have been closed before the scan, or macOS kept the recorder out." : "Too little was recorded. Keep the program open while you press the buttons."),
    measures(r.measured), todo(step), el("div", { class: "row" }, start("Record again", true), skip)];
  if (r.measured && r.status !== "skipped") {
    const note = el("textarea", { id: "note", value: r.note || "", maxLength: 2000 });
    const radio = (value, text) => el("label", {}, el("input", { type: "radio", name: "odd", value, checked: r.odd === (value === "yes") }), text);
    return [el("p", {}, "The recording is good."), measures(r.measured),
      el("fieldset", {}, el("legend", {}, "Did the scanner sound and behave as usual?"), radio("no", "Yes, as usual"), radio("yes", "No, something was odd")),
      el("label", {}, step.id === "buttons" ? "Names of the buttons, in the order you pressed them" : "Anything to add? (optional)", note),
      el("div", { class: "row" }, button("Save and go on", () => {
        const odd = document.querySelector("input[name=odd]:checked");
        if (!odd) { problem = "Answer whether the scanner behaved as usual."; return draw(); }
        act("answer", { step: step.id, odd: odd.value === "yes", note: note.value }, goNext);
      }, true), start("Record again", false))];
  }
  return [todo(step), el("div", { class: "row" }, start("Start recording", true), skip)];
}

function packStep() {
  if (state.busy === "pack") return [el("div", { class: "live" }, el("b", {}, "Making the file…"), el("progress", { id: "progress", max: 1, value: state.progress, "aria-label": "Progress" }))];
  if (state.archive) return [el("p", {}, el("b", {}, state.archive.name), ` is on your Desktop (${size(state.archive.bytes)}). Thank you!`),
    el("ol", { class: "todo" }, el("li", {}, "Put the file into a cloud folder you use: Google Drive, OneDrive, iCloud Drive, Dropbox."), el("li", {}, "Make a link to it that others can open."),
      el("li", {}, "Post the link on GitHub, or send it to the person who asked you.")),
    el("div", { class: "row" }, button("Show the file", () => act("reveal"), true), button("Open GitHub", () => act("tell"))),
    el("p", { class: "dim" }, windows() ? "After sending it you can delete the folder “OptiScan Scanner Tester” in your user folder. USBPcap can be uninstalled in Windows Settings." : "After sending it you can move the folder “OptiScan Scanner Tester” in your home folder to the Trash.")];
  const recorded = state.steps.filter((s) => result(s.id).measured);
  if (!recorded.length) return [el("p", {}, "Nothing has been recorded yet. Go back to a scan in the list.")];
  const open = state.steps.filter((s) => s.kind === "record" && !settled(s.id));
  const pictures = state.pictures.length ? el("div", { class: "files" }, ...state.pictures.map((p) => el("label", {},
    el("input", { type: "checkbox", class: "picture", value: p.id }), `${p.name} (${size(p.bytes)})`))) : null;
  return [open.length ? el("p", {}, `Not finished: ${open.map((s) => s.title).join(", ")}. You can make the file without them.`) : null,
    el("p", {}, `The file holds the recordings, your answers, ${windows() ? "the processor and the version of Windows" : "the model of this Mac and the version of macOS"}. The recordings contain the film you scanned, so anyone with the file can see those pictures.`),
    el("p", {}, "The pictures your program saved are useful for comparison. Look for them and tick the ones to include." + (windows() ? "" : " macOS may ask for access to your folders.")),
    pictures, el("div", { class: "row" }, button("Make the file", () => act("pack", { pictures: [...document.querySelectorAll(".picture:checked")].map((c) => Number(c.value)) }), true),
      button("Look for saved pictures", () => act("pictures", {}, () => { if (!state.pictures.length) throw new Error("No pictures saved since this test began were found."); })))];
}

function draw(force = false) {
  if (!state) return;
  if (!shown || !state.steps.some((s) => s.id === shown)) shown = nextOpen();
  const said = problem || state.error;
  $("error").hidden = !said;
  $("error").textContent = said;
  // redrawn only when something other than a running number changed: a half-written note must stay
  const now = JSON.stringify([shown, state.busy, state.phase, state.results, state.scanner, state.program, state.archive, state.pictures, state.label, state.checks, state.ready, seen]);
  if (!force && now === drawn) {
    if ($("left")) $("left").textContent = state.left;
    if ($("recorded")) $("recorded").textContent = `${size(state.recorded)} so far`;
    if ($("progress")) $("progress").value = state.progress;
    return;
  }
  drawn = now;
  list();
  const step = state.steps.find((s) => s.id === shown);
  const body = { scanner: scannerStep, program: programStep, recorder: recorderStep, checks: checksStep, cycle: cycleStep, record: recordStep, pack: packStep }[step.kind](step);
  $("card").replaceChildren(el("h2", {}, step.title), el("p", { class: "why" }, step.why), ...body.filter(Boolean));
}

window.stillBusy = () => { problem = "The tester is still working. Finish or end this step before you close the window."; draw(); };

async function tick() {
  if (!asking) {
    try {
      const fresh = await ask("state");
      if (!asking) { state = fresh; draw(); }
    } catch { problem = "The tester has stopped. Close this window and open it again."; draw(); }
  }
  setTimeout(tick, state?.busy ? 400 : 1500);
}
tick();
look();
