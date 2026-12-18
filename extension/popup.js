const statusEl = document.getElementById("status");
const runBtn = document.getElementById("run");

fetch("http://127.0.0.1:8000/health")
  .then((r) => r.json())
  .then((d) => {
    const llm = d.llm && d.llm.configured ? "LLM 已配置" : "LLM 未配置";
    const ck = d.cookie && d.cookie.set ? "Cookie 已设置" : "Cookie 未设置";
    statusEl.innerHTML =
      '<span class="ok">服务在线</span><br>' +
      `模型 ${d.version || "-"} · ${llm}<br>${ck}`;
    if (!d.cookie || !d.cookie.set) {
      statusEl.innerHTML += "<br><span class='bad'>请先到分析台粘贴 Cookie</span>";
    }
  })
  .catch(() => {
    statusEl.innerHTML = '<span class="bad">本地服务未启动</span><br>请先运行 python 产品/run.py';
    runBtn.disabled = true;
  });

runBtn.addEventListener("click", () => {
  chrome.tabs.query({ active: true, currentWindow: true }, (tabs) => {
    const tab = tabs[0];
    if (!tab) return;
    const url = tab.url || "";
    if (!/taobao\.com|tmall\.com|tmall\.hk/.test(url)) {
      statusEl.innerHTML = '<span class="bad">请在淘宝/天猫商品页使用</span>';
      return;
    }
    chrome.tabs.sendMessage(tab.id, { type: "advice_now" }, () => {
      if (chrome.runtime.lastError) {
        statusEl.innerHTML = '<span class="bad">页面还没加载好，请刷新后再试</span>';
      } else {
        window.close();
      }
    });
  });
});
