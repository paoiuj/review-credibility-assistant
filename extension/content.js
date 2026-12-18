// 读取页面评价 ✓ 调用本地模型 ✓ 标注结果
(function () {
  if (window.top !== window) return;

  const PANEL_ID = "rc-panel";
  const textCache = new WeakMap(); // 首次读取的干净文本，之后注入徽章也不会污染
  let lastSig = "";
  let running = false;

  function text(el) {
    return (el.innerText || "").trim();
  }

  // 候选 1：常见的评价类名
  function byKnownClass() {
    const sel = '[class*="comment" i],[class*="review" i],[class*="rate-item" i],[class*="评价" i]';
    const els = [...document.querySelectorAll(sel)].filter((el) => {
      const t = text(el);
      return t.length >= 4 && t.length <= 400;
    });
    // 只保留没有同样命中的子元素（避免父子重复）
    return els.filter((el) => !els.some((o) => o !== el && el.contains(o)));
  }

  // 候选 2：重复兄弟结构（最通用的评价列表形态）
  function byRepeatedSiblings() {
    let best = [];
    for (const el of document.querySelectorAll("div,ul,ol,section,article")) {
      if (el.children.length < 4) continue;
      const kids = [...el.children].filter((c) => {
        const t = text(c);
        return t.length >= 4 && t.length <= 400;
      });
      if (kids.length >= 4 && kids.length / el.children.length >= 0.6 && kids.length > best.length) {
        best = kids;
      }
    }
    return best;
  }

  function collect() {
    let els = byKnownClass();
    if (els.length < 4) els = byRepeatedSiblings();
    // 去重（按文本）
    const seen = new Set();
    const out = [];
    for (const el of els) {
      let t = textCache.get(el);
      if (t === undefined) {
        t = text(el).slice(0, 300);
        textCache.set(el, t);
      }
      if (!t || seen.has(t)) continue;
      seen.add(t);
      out.push({ el, text: t });
    }
    return out.slice(0, 200);
  }

  function badge(label, tier) {
    const s = document.createElement("span");
    s.className = "rc-badge " + (label === "低可信" ? "rc-low" : "rc-trust");
    s.textContent = (label === "低可信" ? "低可信" : "可信") + (tier === "高" ? " ★" : "");
    return s;
  }

  function removeOld() {
    document.querySelectorAll(".rc-badge,.rc-panel,.rc-mark").forEach((n) => n.remove());
  }

  function render(items, data) {
    removeOld();
    if (!items.length) return;
    const sum = data.summary || {};
    const panel = document.createElement("div");
    panel.id = PANEL_ID;
    panel.className = "rc-panel";
    panel.innerHTML =
      `<div class="rc-head">评价可信度 · ${sum.n || items.length} 条
         <span><button class="rc-filter" title="只看低可信">低可信</button>
         <button class="rc-close" title="关闭">×</button></span></div>
       <div class="rc-sum">
         低可信 <b>${sum.low || 0}</b> 条（${Math.round((sum.low_rate || 0) * 100)}%）
         · 高置信 ${sum.high_conf || 0} 条
       </div>
       <div class="rc-list"></div>
       <div class="rc-foot">可信 = 像真人写的 + 有实际帮助；★ 表示高置信</div>`;
    const list = panel.querySelector(".rc-list");
    items.forEach((it, i) => {
      const r = data.results[i] || {};
      const row = document.createElement("div");
      row.className = "rc-row";
      row.dataset.label = r.label || "可信";
      const b = badge(r.label || "可信", r.tier || "低");
      row.appendChild(b);
      const wrap = document.createElement("div");
      wrap.className = "rc-textwrap";
      const span = document.createElement("div");
      span.className = "rc-text";
      span.textContent = it.text.slice(0, 70);
      wrap.appendChild(span);
      const reason = (r.reasons || []).join(" / ");
      if (reason) {
        const rs = document.createElement("div");
        rs.className = "rc-reason";
        rs.textContent = "依据：" + reason;
        wrap.appendChild(rs);
      }
      row.appendChild(wrap);
      list.appendChild(row);

      // 页面内联标注
      it.el.classList.add("rc-mark");
      const inline = document.createElement("span");
      inline.className = "rc-inline";
      inline.appendChild(badge(r.label || "可信", r.tier || "低"));
      it.el.appendChild(inline);
    });
    panel.querySelector(".rc-close").onclick = () => panel.remove();
    panel.querySelector(".rc-filter").onclick = () => {
      panel.classList.toggle("rc-only-low");
    };
    document.body.appendChild(panel);
  }

  function analyze() {
    if (running) return;
    const items = collect();
    if (items.length < 3) return; // 不像评价页，不打扰
    const sig = items.map((x) => x.text.slice(0, 30)).join("|").slice(0, 2000);
    if (sig === lastSig) return;
    lastSig = sig;
    running = true;
    chrome.runtime.sendMessage({ type: "analyze", texts: items.map((x) => x.text) }, (resp) => {
      running = false;
      if (!resp || !resp.ok) {
        console.warn("评价可信度：服务未启动？", resp && resp.error);
        return;
      }
      render(items, resp.data);
    });
  }

  // 首次 + 动态加载（评价常在滚动后才出现）
  setTimeout(analyze, 1200);
  new MutationObserver(() => {
    clearTimeout(window.__rcTimer);
    window.__rcTimer = setTimeout(analyze, 1500);
  }).observe(document.documentElement, { childList: true, subtree: true });

  chrome.runtime.onMessage.addListener((msg, _sender, sendResponse) => {
    if (msg.type === "analyze_now") {
      lastSig = "";
      analyze();
      sendResponse({ ok: true });
    }
  });
})();
