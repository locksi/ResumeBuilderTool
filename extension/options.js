"use strict";
const status = document.getElementById("status");
const local = (host) => host === "localhost" || host === "127.0.0.1";

document.getElementById("form").addEventListener("submit", async (event) => {
  event.preventDefault();
  try {
    const url = new URL(document.getElementById("server").value);
    if (url.protocol !== "https:" && !local(url.hostname)) throw new Error("The address must use https.");
    // Access is requested for this one server only.
    const granted = await chrome.permissions.request({ origins: [`${url.protocol}//${url.hostname}/*`] });
    if (!granted) throw new Error("Permission to reach the server was not granted.");
    await chrome.storage.local.set({ server: url.origin, token: document.getElementById("token").value.trim() });
    const me = await api("me/");
    status.textContent = `Connected as ${me.user}.`;
  } catch (error) {
    await chrome.storage.local.remove("token");
    status.textContent = error.message;
  }
});

document.getElementById("disconnect").addEventListener("click", async () => {
  await chrome.storage.local.remove(["token", "candidate"]);
  status.textContent = "Disconnected. Revoke the token in CareerPilot as well.";
});

settings().then(({ server }) => { document.getElementById("server").value = server; });
