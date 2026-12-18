// 后台服务：统一发请求（避免内容脚本的跨域限制）
chrome.runtime.onMessage.addListener((msg, sender, sendResponse) => {
  if (msg.type === "advice") {
    fetch("http://127.0.0.1:8000/api/advice", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ item: msg.item, max_pages: msg.max_pages || 5 }),
    })
      .then(async (r) => {
        let data = null;
        try {
          data = await r.json();
        } catch (e) {
          data = { ok: false, message: "接口返回不是 JSON（HTTP " + r.status + "）" };
        }
        sendResponse({ ok: true, data });
      })
      .catch((e) => sendResponse({ ok: false, error: String(e) }));
    return true; // 异步响应
  }
});
