// Port tool window: wizard pages over gui/server.py's API. No framework.
const $ = (s, el = document) => el.querySelector(s);
const $$ = (s, el = document) => [...el.querySelectorAll(s)];
const api = (path, body) => fetch(path, body === undefined ? {} :
  { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) }).then(r => r.json());

let S = null;           // last /api/state
let page = 0;
const pages = $$(".page");
const langOrder = [];   // voice languages in the order ticked (first = default)

// ---- background: painted sky drifting a little with the mouse, plus twinkling sparkles ----
for (let i = 0; i < 18; i++) {
  const s = document.createElement("i");
  Object.assign(s.style, { left: Math.random() * 100 + "%", top: Math.random() * 100 + "%", animationDelay: Math.random() * 3 + "s" });
  $(".sparkles").append(s);
}
addEventListener("mousemove", e => {
  const x = e.clientX / innerWidth - .5, y = e.clientY / innerHeight - .5;
  $(".sky").style.transform = `translate(${-x * 18}px, ${-y * 12}px)`;
});

// ---- navigation ----
function show(i) {
  page = Math.max(0, Math.min(pages.length - 1, i));
  pages.forEach((p, j) => p.classList.toggle("on", j === page));
  $$("#steps span").forEach((s, j) => s.classList.toggle("on", j === page));
  $("#back").hidden = page === 0;
  $("#next").hidden = page === pages.length - 1;
  $("#next").textContent = page === 0 ? "Start ›" : "Next ›";
  lockSteps();
  if (pages[page].dataset.page === "build") summary();
  if (pages[page].dataset.page === "install") loadHowto();
}
$("#steps").innerHTML = pages.map(p => `<span><img src="art/icon_${p.dataset.icon}.png" alt="">${p.dataset.title}</span>`).join("");
pages.forEach(p => { const h = $("h2", p); if (h) h.insertAdjacentHTML("afterbegin", `<img class="ico" src="art/icon_${p.dataset.icon}.png" alt="">`); });
const mascot = pose => $("#mascot").src = `art/mascot_${pose}.png`;  // wave, work, cheer
// Steps open in order: a step opens once every step before it is ticked. Install also opens whenever a package
// exists (installing a finished build is safe at any time).
let stepOk = [true];
const canGo = i => i <= page || stepOk.slice(0, i).every(Boolean) && stepOk.length >= i || i === 7 && S.packages?.length > 0;
function lockSteps() {
  $$("#steps span").forEach((s, i) => s.classList.toggle("locked", !canGo(i)));
  const n = $("#next");
  n.disabled = !canGo(page + 1);
  n.title = n.disabled ? "Finish this step first (it gets a ✓)." : "";
}
const go = i => canGo(i) && show(i);
$$("#steps span").forEach((s, i) => s.onclick = () => go(i));
$$("[data-next]").forEach(b => b.onclick = () => go(page + 1));
$("#back").onclick = () => show(page - 1);
$("#next").onclick = () => go(page + 1);

// The tool is drawn at its natural size: the 1040x790 frame plus 12px of sky on every side.
// It only shrinks when the window is smaller, never grows.
const fit = () => $("#stage").style.setProperty("--scale", Math.min(1, innerWidth / 1064, innerHeight / 814));
addEventListener("resize", fit);
fit();

// ---- state ----
const toolNames = r => Object.keys(r).filter(k => !k.startsWith("Unity") && !k.startsWith("Wwise"));
function checkList(el, report, keys) {
  el.innerHTML = keys.map(k => {
    const v = report[k];
    const cls = v === undefined ? "" : v === "OK" ? "ok" : "bad";
    return `<li class="${cls}">${k}${v && v !== "OK" ? `<small>${v}</small>` : ""}</li>`;
  }).join("") || `<li>Not checked yet.</li>`;
}
function render() {
  const r = S.setup, g = S.game;
  for (const k of ["unity", "wwise", "game"]) if (document.activeElement !== $("#" + k)) $("#" + k).value = S.settings[k] || "";
  checkList($("#toolChecks"), r, toolNames(r).length ? toolNames(r) : [".NET SDK", "port-surgery", "ILSpy CLI", "USCSandbox", "Python packages", "ffmpeg"]);
  checkList($("#unityCheck"), r, Object.keys(r).filter(k => k.startsWith("Unity")));
  checkList($("#wwiseCheck"), r, Object.keys(r).filter(k => k.startsWith("Wwise")));
  const info = $("#gameInfo");
  info.className = "card " + (g.ok ? "good" : S.settings.game ? "bad" : "");
  info.innerHTML = g.ok ? `<b>${g.name}</b> ${g.version} (${g.store}) - supported.` : S.settings.game ? g.message : "";
  if (g.ok && !$("#langs").children.length) {
    $("#langs").innerHTML = g.languages.map(l => `<label class="opt"><input type="checkbox" value="${l}"> ${l.split("(")[0].replace(/^SKorean$/, "Korean")}</label>`).join("");
    $$("#langs input").forEach(c => c.onchange = () => {
      const i = langOrder.indexOf(c.value);
      if (c.checked && i < 0) langOrder.push(c.value);
      if (!c.checked && i >= 0) langOrder.splice(i, 1);
    });
    const en = $$("#langs input").find(c => c.value.startsWith("English")) || $("#langs input");
    if (en) { en.checked = true; langOrder.push(en.value); }
  }
  const ok = k => Object.entries(r).filter(([n]) => k(n)).every(([, v]) => v === "OK") && Object.keys(r).some(k);
  const marks = [true, ok(n => toolNames(r).includes(n)), ok(n => n.startsWith("Unity")), ok(n => n.startsWith("Wwise")), g.ok];
  $$("#steps span").forEach((s, i) => s.classList.toggle("ok", !!marks[i]));
  stepOk = [...marks.map(Boolean), true, S.packages.length > 0];  // + Options (always valid), Build (made a package)
  lockSteps();
  fitPackage();
  $("#pkgDir").innerHTML = S.packages.map(p => `<option value="${p}">${p.split(/[\\/]/).pop()}</option>`).join("") ||
    `<option value="">(build first)</option>`;
}
const refresh = () => api("/api/state").then(s => { S = s; render(); });

// ---- inputs: paths are saved on the PC side ----
for (const k of ["unity", "wwise", "game"])
  $("#" + k).onchange = e => api("/api/settings", { [k]: e.target.value.trim() }).then(s => { S = s; render(); });
$$("[data-pick]").forEach(b => b.onclick = async () => {
  const k = b.dataset.pick;
  const { path } = await api("/api/pick", { kind: k === "game" || k === "wwise" ? "folder" : "file",
    title: { unity: "Find Unity.exe (2021.3.44f1)", wwise: "The Wwise Unity project folder", game: "Your Disney Illusion Island folder", save: "A save .zip" }[k] });
  if (!path) return;
  if (k === "save") { $("#save").value = path; return; }
  S = await api("/api/settings", { [k]: path }); render();
});
$("#useSave").onchange = e => $("#saveBox").hidden = !e.target.checked;

// ---- build ----
function options() {
  return {
    resolution: $("input[name=res]:checked").value, package: $("input[name=pkg]:checked").value,
    languages: langOrder.slice(), debug: $("#debug").checked,
    save: $("#useSave").checked ? $("#save").value.trim() : "", slot: $("#slot").value,
  };
}
// One APK only when the estimated package fits its 2 GB limit; otherwise grayed out.
function fitPackage() {
  const z = S.size, g = S.game, apk = $("input[name=pkg][value=apk]");
  if (!z || !g.ok) return;
  const est = z.base + z.video[$("input[name=res]:checked").value] + langOrder.reduce((s, l) => s + (g.lang_bytes[l] || 0), 0);
  const fits = est <= z.limit, gb = n => (n / 1024 ** 3).toFixed(2);
  apk.disabled = !fits; apk.closest("label").classList.toggle("off", !fits);
  if (!fits && apk.checked) $("input[name=pkg][value=sai]").checked = true;
  $("#apkNote").textContent = `about ${gb(est)} GB: ` + (fits ? "fits the 2 GB limit" : "over 2 GB, not available");
}
document.addEventListener("change", e => { if (e.target.name === "res" || e.target.closest("#langs")) fitPackage(); });
function summary() {
  const o = options(), g = S.game;
  const res = { rg505: "RG505 (960×544)", hd: "HD (1280×720)", fhd: "Full HD (1920×1080)" }[o.resolution];
  const pkg = { apk: "one APK", obb: "APK + data folder", sai: ".apks for SAI" }[o.package];
  $("#buildSummary").innerHTML = g.ok ? `<b>${g.name} ${g.version}</b> · ${res} · voices: ${o.languages.join(", ") || "<b>none picked</b>"} · ` +
    `${pkg}${o.debug ? " · testing tools" : ""}${o.save ? " · built-in save" : ""}` : "Pick a supported game folder first.";
}
const PHASES = ["tools", "shaders: inventory", "shaders: decompile", "shaders: fix", "shaders: compile for GLES3", "build", "package"];

// ---- jobs: one at a time, output streamed into the console ----
let polling = false;
// Progress bar: each phase gets a share by its usual length in minutes on a first build; inside a phase the bar
// creeps toward that phase's end. shortcut: rough first-build timings, update them from real build logs.
const MINUTES = [1, 3, 1, 1, 8, 65, 2];
const prog = { phase: -1, start: 0, phaseStart: 0, sub: 0, subStart: 0, frac: null };
function setPhase(at) {
  if (at === prog.phase) return;
  Object.assign(prog, { phase: at, phaseStart: Date.now(), sub: 0, subStart: Date.now(), frac: null });
  if (!prog.start) prog.start = Date.now();
}
// The build step (index 5) in parts: [first log line of the part, minutes]; parts that print "i/n" follow their file count.
const BUILD = PHASES.indexOf("build");
const BUILD_PARTS = [[/^== build/, 15], [/^video (\d+)\/(\d+)/, 18], [/^bundles: rebuilding/, 4], [/^astc: (\d+)\/(\d+) bundles/, 28]];
function buildLine(l) {
  BUILD_PARTS.forEach(([re], i) => {
    const m = l.match(re);
    if (!m || i < prog.sub || (i === 3 && prog.sub < 2)) return;  // only forward; the early player-data astc is not the bundle pass
    if (i > prog.sub) Object.assign(prog, { sub: i, subStart: Date.now(), frac: null });
    if (m[2]) prog.frac = m[1] / m[2];
  });
}
function phaseFraction() {
  if (prog.phase !== BUILD) return Math.min(0.95, (Date.now() - prog.phaseStart) / 60000 / MINUTES[prog.phase]);
  const w = BUILD_PARTS.map(p => p[1]), all = w.reduce((a, b) => a + b);
  const f = prog.frac ?? Math.min(0.95, (Date.now() - prog.subStart) / 60000 / w[prog.sub]);
  return (w.slice(0, prog.sub).reduce((a, b) => a + b, 0) + w[prog.sub] * f) / all;
}
function drawProgress(done) {
  const bar = $("#progress"), all = MINUTES.reduce((a, b) => a + b);
  if (prog.phase < 0) return;
  bar.hidden = false;
  const before = MINUTES.slice(0, prog.phase).reduce((a, b) => a + b, 0), now = MINUTES[prog.phase];
  const inPhase = phaseFraction();
  const pct = done ? 100 : Math.floor((before + now * inPhase) / all * 100);
  const mins = Math.floor((Date.now() - prog.start) / 60000);
  $("i", bar).style.width = pct + "%";
  bar.classList.toggle("moving", !done);
  $("span", bar).textContent = done ? `Finished in ${mins} min` :
    `${pct}% · step ${prog.phase + 1} of ${PHASES.length}: ${PHASES[prog.phase].replace("shaders: ", "shaders · ")} · ${mins} min so far`;
}
async function run(action, extra = {}) {
  if (action === "build") {
    const o = options();
    if (!S.game.ok) return alert("Pick a supported game folder first (Game page).");
    if (!o.languages.length) return alert("Tick at least one voice language (Options page).");
    if ($("#useSave").checked && !o.save) return alert("Pick the save to build in, or untick Built-in save.");
    if (S.packages.length && !confirm("You already have a finished package:\n\n" +
        S.packages.map(p => "• " + p.split(/[\\/]/).pop()).join("\n") +
        "\n\nBuild again? It takes up to an hour and replaces a package with the same name.")) return;
    extra = { ...o, ...extra };
    $("#phases").innerHTML = PHASES.map(p => `<span data-phase="${p}">${p.replace("shaders: ", "shaders · ")}</span>`).join("");
    $("#buildDone").hidden = true;
    Object.assign(prog, { phase: -1, start: 0 }); $("#progress").hidden = true;
  }
  const r = await api("/api/run", { action, ...extra });
  if (!r.started) return alert("Something is already running. Wait for it to finish.");
  $("#console").hidden = false; $("#log").textContent = "";
  mascot("work");
  $$("button[data-run], button[data-install]").forEach(b => b.disabled = true);
  if (!polling) poll(0, action);
}
async function poll(from, action) {
  polling = true;
  let j;
  try { j = await fetch(`/api/job?from=${from}`, { signal: AbortSignal.timeout(15000) }).then(r => r.json()); }
  catch { return setTimeout(() => poll(from, action), 2000); }  // a failed request must not freeze the screen: retry
  if (!j || !Array.isArray(j.lines)) return setTimeout(() => poll(from, action), 2000);
  if (j.lines.length) {
    const log = $("#log");
    log.textContent += j.lines.join("\n") + "\n";
    log.scrollTop = log.scrollHeight;
    for (const l of j.lines) {
      const m = l.match(/^== (.+)$/);
      const spans = $$("#phases span"), at = m ? spans.findIndex(s => s.dataset.phase === m[1]) : -1;
      if (at >= 0) { spans.forEach((s, i) => s.className = i < at ? "ok" : i === at ? "run" : ""); setPhase(at); }  // earlier = done or skipped
      if (prog.phase === BUILD) buildLine(l);
    }
  }
  if (action === "build") { prog.start = Date.now() - j.age * 1000; drawProgress(!j.running && j.code === 0); }
  if (j.running || j.code === null) return setTimeout(() => poll(j.next, action), 700);
  polling = false;
  mascot(j.code === 0 && action !== "setup" ? "cheer" : "wave");
  $$("button[data-run], button[data-install]").forEach(b => b.disabled = false);
  $$("#phases span.run").forEach(s => s.className = j.code === 0 ? "ok" : "bad");
  await refresh();
  if (action === "build") {
    const d = $("#buildDone");
    d.hidden = false;
    d.className = "card done " + (j.code === 0 ? "good" : "bad");
    d.innerHTML = j.code === 0 ? "Done! Go to <b>Install</b> for the package and how to put it on your device." :
      "The build stopped. The last lines above say why; fix that and press Build again (finished steps are kept).";
    if (j.code === 0) $("#pkgDir").selectedIndex = $("#pkgDir").options.length - 1;
  }
  if (action === "install") alert(j.code === 0 ? "Installed. Start the game on the device." : "Install failed: see the last lines.");
}
$$("[data-run]").forEach(b => b.onclick = () => run(b.dataset.run));

// ---- install ----
async function loadHowto() {
  const dir = $("#pkgDir").value;
  const text = dir ? (await api("/api/howto", { dir })).text : "Build a package first.";
  const esc = text.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
  $("#howto").innerHTML = esc.replace(/https:\/\/[^\s)]+/g, u => `<a class="link" href="${u}">${u}</a>`);
}
$("#pkgDir").onchange = loadHowto;
$("[data-devpanel]").onclick = async () => {
  const r = await api("/api/devpanel", {});
  if (r.error) alert(r.error);
};
$("[data-open]").onclick = () => $("#pkgDir").value && api("/api/open", { dir: $("#pkgDir").value });
$$("[data-install]").forEach(b => b.onclick = () => {
  const dir = $("#pkgDir").value;
  if (!dir) return alert("Build a package first.");
  const wifi = b.dataset.install === "wifi";
  if (wifi && !$("#wifi").value.trim()) return alert("Type the device's IP from its Wireless debugging screen.");
  run("install", { package_dir: dir, wifi: wifi ? $("#wifi").value.trim() : "",
    pair: wifi ? $("#pair").value.trim() : "", code: wifi ? $("#code").value.trim() : "" });
});

// Links open in the default browser (the server opens them), not inside this window.
document.addEventListener("click", e => {
  const a = e.target.closest("a[href^='https://']");
  if (a) { e.preventDefault(); api("/api/url", { url: a.href }); }
});

// Reopened mid-job (window closed, page reloaded): reattach to it. The job's first line is its command.
// Also watches for a job started some other way (another window, the command line) and shows it.
async function attach(j) {
  const first = j.lines[0] || "";
  const action = first.includes("port.py") ? "build" : first.includes("install_device.py") ? "install" : "setup";
  if (action === "build") $("#phases").innerHTML = PHASES.map(p => `<span data-phase="${p}">${p.replace("shaders: ", "shaders · ")}</span>`).join("");
  $("#console").hidden = false;
  $$("button[data-run], button[data-install]").forEach(b => b.disabled = true);
  show(action === "build" ? 6 : action === "install" ? 7 : 1);
  mascot("work");
  poll(0, action);
}
refresh().then(async () => {
  const j = await api("/api/job?from=0");
  j.running ? attach(j) : show(0);
  setInterval(async () => {
    if (polling) return;
    const k = await api("/api/job?from=0");
    if (k.running) attach(k);
  }, 3000);
});
