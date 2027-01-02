"use strict";
// Settings and calls to the person's own CareerPilot server. No cookies are sent; the token is the only credential.
async function settings() {
  return chrome.storage.local.get({ server: "", token: "", candidate: "" });
}

async function api(path, body) {
  const { server, token } = await settings();
  if (!server || !token) throw new Error("Not connected. Open the extension settings.");
  const response = await fetch(`${server}/api/v1/extension/${path}`, {
    method: body ? "POST" : "GET",
    credentials: "omit",
    headers: { Authorization: `Extension ${token}`, ...(body ? { "Content-Type": "application/json" } : {}) },
    body: body ? JSON.stringify(body) : undefined,
  });
  const data = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(data.detail || data.error || JSON.stringify(data) || `HTTP ${response.status}`);
  return data;
}

// Text goes into the page as text, never as HTML: vacancy text is untrusted.
function element(tag, text, attributes) {
  const node = document.createElement(tag);
  if (text !== undefined && text !== null) node.textContent = String(text);
  for (const [name, value] of Object.entries(attributes || {})) node.setAttribute(name, value);
  return node;
}
