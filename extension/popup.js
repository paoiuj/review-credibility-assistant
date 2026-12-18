const statusEl = document.getElementById("status");
const runBtn = document.getElementById("run");

fetch("http://127.0.0.1:8000/health")
  .then((r) => r.json())
  .then((d) => {
    statusEl.innerHTML = `<span class="ok">服务在线</span> · 阈值 ${d.tau}`;
  })
  .catch(() => {
    statusEl.innerHTML = '<span class="bad">本地服务未启动</span><br>请先运行 python 产品/服务/api.py';
    runBtn.disabled = true;
  });

runBtn.addEventListener("click", () => {
  chrome.tabs.query({ active: true, currentWindow: true }, (tabs) => {
    if (!tabs[0]) return;
    chrome.tabs.sendMessage(tabs[0].id, { type: "analyze_now" }, () => {
      window.close();
    });
  });
});
