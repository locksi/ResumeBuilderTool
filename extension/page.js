"use strict";
// These two functions run in the visited page, only after the person presses a button. Neither clicks or submits.

function capturePage() {
  const clean = (value) => (value || "").replace(/[ \t]+/g, " ").replace(/\n\s*\n+/g, "\n").trim();
  const result = { url: location.href, title: "", company: "", location: "", description: "", questions: [], captcha: false };
  for (const script of document.querySelectorAll('script[type="application/ld+json"]')) {
    let data;
    try { data = JSON.parse(script.textContent); } catch { continue; }
    const items = Array.isArray(data) ? data : data["@graph"] || [data];
    const posting = items.find((item) => item && item["@type"] === "JobPosting");
    if (!posting) continue;
    const holder = document.createElement("template");
    holder.innerHTML = String(posting.description || "").replace(/<\/(p|li|div|h\d)>|<br\s*\/?>/gi, "$&\n");
    result.title = posting.title || "";
    result.company = (posting.hiringOrganization || {}).name || "";
    const address = ([].concat(posting.jobLocation || [])[0] || {}).address || {};
    result.location = [address.addressLocality, address.addressRegion, address.addressCountry].filter(Boolean).join(", ");
    if (posting.jobLocationType === "TELECOMMUTE") result.location = `Remote ${result.location}`.trim();
    result.description = clean(holder.content.textContent);
    break;
  }
  const main = document.querySelector("main, article, [role=main]") || document.body;
  result.title = clean(result.title || (document.querySelector("h1") || {}).textContent || document.title).slice(0, 250);
  result.company = clean(result.company || (document.querySelector('meta[property="og:site_name"]') || {}).content).slice(0, 200);
  result.description = (result.description || clean(main.innerText)).slice(0, 40000);
  for (const field of document.querySelectorAll("textarea, input[type=text], input:not([type]), select")) {
    const label = clean((field.labels && field.labels[0] && field.labels[0].innerText) || field.getAttribute("aria-label"));
    if (label.includes("?")) result.questions.push(label.slice(0, 500));
  }
  result.questions = result.questions.slice(0, 40);
  result.captcha = Boolean(document.querySelector('iframe[src*="recaptcha"], iframe[src*="hcaptcha"], .g-recaptcha, .h-captcha, [data-sitekey]'));
  return result;
}

function fillForm(data) {
  const normal = (value) => (value || "").toLowerCase().replace(/[^a-z0-9]+/g, " ").trim();
  const labelOf = (field) => {
    const parts = [
      field.labels && field.labels[0] && field.labels[0].innerText,
      field.getAttribute("aria-label"),
      field.getAttribute("placeholder"),
      field.name,
      field.id,
    ];
    return parts.map(normal).find(Boolean) || "";
  };
  const rules = [
    [/^(first|given) ?name|first name/, "first_name"],
    [/^(last|family) ?name|last name|surname/, "last_name"],
    [/full ?name|^(your )?name$|applicant name/, "full_name"],
    [/e ?mail/, "email"],
    [/phone|mobile|telephone/, "phone"],
    [/linked ?in/, "linkedin"],
    [/git ?hub/, "github"],
    [/portfolio|website|personal site/, "portfolio"],
    [/^city|town|current city/, "city"],
    [/^country|country of residence/, "country"],
  ];
  // Never answered for the person: protected characteristics and declarations.
  const own = /gender|race|ethnic|disab|veteran|religio|marital|date of birth|sexual|i (agree|certify|consent|declare)|signature/;
  const answers = new Map(data.answers.map((item) => [normal(item.question), item.answer]));
  const filled = [];
  const left = [];
  const set = (field, value, label) => {
    if (field.tagName === "SELECT") {
      const option = [...field.options].find((o) => normal(o.value) === normal(value) || normal(o.text) === normal(value));
      if (!option) return false;
      field.value = option.value;
    } else {
      const prototype = field.tagName === "TEXTAREA" ? HTMLTextAreaElement.prototype : HTMLInputElement.prototype;
      Object.getOwnPropertyDescriptor(prototype, "value").set.call(field, value);
    }
    field.dispatchEvent(new Event("input", { bubbles: true }));
    field.dispatchEvent(new Event("change", { bubbles: true }));
    filled.push(label);
    return true;
  };
  const skip = new Set(["hidden", "password", "submit", "button", "checkbox", "radio", "image", "reset", "search"]);
  for (const field of document.querySelectorAll("input, textarea, select")) {
    if (skip.has(field.type) || field.disabled || field.readOnly) {
      if (field.required && (field.type === "checkbox" || field.type === "radio")) left.push(labelOf(field));
      continue;
    }
    const label = labelOf(field);
    if (field.type === "file") {
      const kind = /cover/.test(label) ? "cover_letter" : /resume|cv|curriculum/.test(label) ? "resume" : "";
      const document_ = data.documents.find((d) => d.kind === kind);
      if (!document_) { if (field.required) left.push(label); continue; }
      const bytes = Uint8Array.from(atob(document_.content), (c) => c.charCodeAt(0));
      const transfer = new DataTransfer();
      transfer.items.add(new File([bytes], document_.filename, { type: "application/pdf" }));
      field.files = transfer.files;
      field.dispatchEvent(new Event("change", { bubbles: true }));
      filled.push(label);
      continue;
    }
    if (field.value && field.tagName !== "SELECT") continue; // what the person typed stays
    if (own.test(label)) { left.push(label); continue; }
    let value = answers.get(label);
    if (!value && field.tagName === "TEXTAREA" && /cover letter|message to|why .*(apply|interested)/.test(label)) {
      value = /cover letter/.test(label) ? data.cover_letter_text : "";
    }
    if (!value) {
      const rule = rules.find(([pattern]) => pattern.test(label));
      value = rule ? data.fields[rule[1]] : "";
    }
    if (!value || !set(field, value, label)) { if (field.required) left.push(label); }
  }
  return { filled, left };
}
