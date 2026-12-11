async function report(message, active, tabId) {
  await chrome.storage.session.set({ state: { message, active, tabId } });
  await chrome.action.setBadgeText({ text: active ? "REC" : "" });
  if (active) await chrome.action.setBadgeBackgroundColor({ color: "#ae2644" });
}
async function start(msg) {
  const { state } = await chrome.storage.session.get("state");
  if (state?.active) throw Error("A tab is already recording.");
  const contexts = await chrome.runtime.getContexts({
    contextTypes: ["OFFSCREEN_DOCUMENT"],
  });
  if (!contexts.length) {
    await chrome.offscreen.createDocument({
      url: "offscreen.html",
      reasons: ["USER_MEDIA"],
      justification:
        "Capture only the user-selected Google Meet tab after confirmation.",
    });
  }
  const streamId = await chrome.tabCapture.getMediaStreamId({
    targetTabId: msg.tabId,
  });
  const reply = await chrome.runtime.sendMessage({
    ...msg,
    to: "offscreen",
    streamId,
  });
  if (!reply?.ok) throw Error(reply?.error || "Capture could not start.");
}
chrome.runtime.onMessage.addListener((msg, sender, reply) => {
  if (msg.to !== "worker") return;
  const operation =
    msg.type === "start"
      ? start(msg)
      : report(msg.message, msg.active, msg.tabId);
  operation
    .then(() => reply({ ok: true }))
    .catch((e) => reply({ ok: false, error: e.message }));
  return true;
});
async function stopIfActive(tabId) {
  const { state } = await chrome.storage.session.get("state");
  if (state?.active && state.tabId === tabId)
    await chrome.runtime.sendMessage({ to: "offscreen", type: "stop" });
}
chrome.tabs.onRemoved.addListener(stopIfActive);
chrome.tabs.onUpdated.addListener((id, change) => {
  if (change.url || change.status === "loading") stopIfActive(id);
});
