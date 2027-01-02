"use strict";
const $ = (id) => document.getElementById(id);
let page = null;
let job = "";
let application = "";

const say = (text) => { $("status").textContent = text; };

async function targetTab() {
  const wanted = new URLSearchParams(location.search).get("tab"); // used when the popup is opened as a page
  if (wanted) return Number(wanted);
  const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
  return tab.id;
}

async function inPage(func, args) {
  const [outcome] = await chrome.scripting.executeScript({ target: { tabId: await targetTab() }, func, args: args || [] });
  return outcome.result;
}

const payload = () => ({
  candidate: $("candidate").value, url: page.url, title: page.title, company: page.company,
  location: page.location, description: page.description, questions: page.questions,
});

function list(title, rows) {
  if (!rows.length) return [];
  const items = element("ul");
  rows.forEach((row) => items.append(element("li", row)));
  return [element("h2", title), items];
}

function show(found) {
  const out = $("result");
  out.replaceChildren(
    element("h2", `${page.title}${page.company ? ` at ${page.company}` : ""}`),
    element("p", `Eligibility: ${found.eligibility} · Match ${found.match}/100`),
    element("p", `Pay: ${found.salary} · Remote: ${found.remote_scope}`),
    element("p", found.resume ? `Best resume: ${found.resume.name} (ATS estimate ${found.resume.ats_estimate})` : "No saved resume yet."),
    ...list("Why not clearly eligible", found.eligibility_reasons),
    ...list("Not shown by your profile", found.missing.map((m) => `${m.term} (${m.level})`)),
    ...list("Suggested answers", found.answers.map((a) => `${a.question} ${a.answer || "(answer this yourself)"}`)),
    ...list("You have applied or started before", found.previous.map((p) => `${p.title} at ${p.company}: ${p.state} (${p.when})`)),
  );
  if (page.captcha) out.prepend(element("p", "This page has a CAPTCHA. Complete it yourself.", { class: "warn" }));
}

function guard(action) {
  return async () => {
    try { say("Working…"); await action(); } catch (error) { say(error.message); }
  };
}

$("analyze").addEventListener("click", guard(async () => {
  page = await inPage(capturePage);
  if (!page.description) throw new Error("No vacancy text was found on this page.");
  const found = await api("analyze/", payload());
  show(found);
  await chrome.storage.local.set({ candidate: $("candidate").value });
  const earlier = found.previous[0];
  if (earlier) { application = earlier.id; $("fill").disabled = false; }
  $("save").disabled = false;
  say("");
}));

$("save").addEventListener("click", guard(async () => {
  const saved = await api("import/", payload());
  job = saved.job;
  $("prepare").disabled = false;
  say(saved.outcome === "duplicate" ? "Already saved." : "Vacancy saved.");
}));

$("prepare").addEventListener("click", guard(async () => {
  const made = await api("prepare/", { candidate: $("candidate").value, job });
  application = made.id;
  $("fill").disabled = !made.documents.length;
  say(`${made.state}: ${made.documents.map((d) => d.filename).join(", ") || made.review_reasons.join("; ")}`);
}));

$("fill").addEventListener("click", guard(async () => {
  const data = await api(`applications/${application}/fill/`);
  const now = await inPage(capturePage);
  if (now.questions.length) {
    const more = await api(`applications/${application}/answer/`, { questions: now.questions });
    data.answers = data.answers.concat(more.answers.filter((a) => a.answer));
  }
  const report = await inPage(fillForm, [data]);
  say(`Filled ${report.filled.length} field(s).${report.left.length ? ` For you: ${report.left.join(", ")}.` : ""} Check everything, then submit on the page.`);
  $("done").hidden = false;
}));

$("submitted").addEventListener("click", guard(async () => {
  const made = await api(`applications/${application}/submitted/`, { reference: $("reference").value });
  say(`Recorded: ${made.state}`);
  $("done").hidden = true;
}));

$("options").addEventListener("click", (event) => { event.preventDefault(); chrome.runtime.openOptionsPage(); });

guard(async () => {
  const me = await api("me/");
  const { candidate } = await settings();
  me.candidates.forEach((c) => $("candidate").append(element("option", c.name, { value: c.id })));
  if (candidate) $("candidate").value = candidate;
  say("");
})();
