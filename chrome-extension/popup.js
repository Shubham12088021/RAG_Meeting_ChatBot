const byId = (id) => document.getElementById(id);
async function refresh() {
  const { state } = await chrome.storage.session.get("state");
  byId("status").textContent =
    state?.message || "Open the meeting in the active tab.";
  byId("stop").disabled = !state?.active;
  byId("start").disabled = !!state?.active;
}
byId("start").onclick = async () => {
  try {
    if (!byId("consent").checked) throw Error("Confirm consent first.");
    const code = byId("code").value.trim();
    const port = Number(code.split(".")[2] || 8000);
    if (!/^[a-f0-9]{32}\.[\w-]{24}(?:\.\d{1,5})?$/.test(code) || port < 1 || port > 65535)
      throw Error("Paste the code from the live meeting page.");
    byId("start").disabled = true;
    const [tab] = await chrome.tabs.query({
      active: true,
      currentWindow: true,
    });
    const url = new URL(tab.url);
    if (
      url.origin !== "https://meet.google.com" ||
      !/^\/[a-z]{3}-[a-z]{4}-[a-z]{3}\/?$/.test(url.pathname)
    )
      throw Error("Select the Google Meet tab for this session.");
    const result = await chrome.runtime.sendMessage({
      to: "worker",
      type: "start",
      tabId: tab.id,
      url: url.origin + url.pathname.replace(/\/$/, ""),
      code,
    });
    if (!result.ok) throw Error(result.error);
    window.close();
  } catch (e) {
    byId("status").textContent = e.message;
    byId("start").disabled = false;
  }
};
byId("stop").onclick = () =>
  chrome.runtime.sendMessage({ to: "offscreen", type: "stop" });
chrome.storage.onChanged.addListener(refresh);
refresh();
