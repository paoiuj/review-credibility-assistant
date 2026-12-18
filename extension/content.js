// 淘宝 / 天猫商品页：评价可信度悬浮助手
// 流程：页面商品 ID -> 本地 /api/advice（抓取 + v4 标注 + LLM）-> 悬浮建议 + 折叠评论
(function () {
  if (window.top !== window) return;

  const MAX_PAGES = 5;
  const MAX_REVIEWS = 80;
  let currentItem = "";
  let seq = 0;

  function mk(tag, cls, text) {
    const e = document.createElement(tag);
    if (cls) e.className = cls;
    if (text !== undefined && text !== null) e.textContent = text;
    return e;
  }

  function short(s, n) {
    s = String(s || "").replace(/\s+/g, " ").trim();
    return s.length > n ? s.slice(0, n) + "…" : s;
  }

  function itemId() {
    try {
      const u = new URL(location.href);
      const host = u.hostname.toLowerCase();
      if (!(host.endsWith("taobao.com") || host.endsWith("tmall.com") || host.endsWith("tmall.hk"))) return "";
      const id = u.searchParams.get("id");
      if (id && /^\d+$/.test(id)) return id;
      const m = location.href.match(/[?&](?:id|itemId)=(\d+)/);
      return m ? m[1] : "";
    } catch (e) {
      return "";
    }
  }

  function removePanel() {
    document.querySelectorAll("#rc-panel").forEach((n) => n.remove());
  }

  function removeFab() {
    document.querySelectorAll(".rc-fab").forEach((n) => n.remove());
  }

  function showFab(item) {
    if (document.querySelector(".rc-fab")) return;
    const b = mk("button", "rc-fab", "评价可信度");
    b.title = "打开评价可信度助手";
    b.addEventListener("click", () => runAdvice(item));
    document.body.appendChild(b);
  }

  function panelHeader(panel, onRetry) {
    const head = mk("div", "rc-head");
    head.appendChild(mk("div", "rc-title", "评价可信度助手"));
    const actions = mk("div", "rc-actions");
    if (onRetry) {
      const rb = mk("button", "rc-mini-btn", "重新分析");
      rb.addEventListener("click", onRetry);
      actions.appendChild(rb);
    }
    const cb = mk("button", "rc-mini-btn", "×");
    cb.title = "关闭";
    cb.addEventListener("click", () => {
      removePanel();
      const id = currentItem || itemId();
      if (id) showFab(id);
    });
    actions.appendChild(cb);
    head.appendChild(actions);
    panel.appendChild(head);
  }

  function showLoading() {
    removePanel();
    removeFab();
    const p = mk("div", "rc-panel");
    p.id = "rc-panel";
    panelHeader(p, () => runAdvice(currentItem));
    const body = mk("div", "rc-body");
    body.appendChild(mk("div", "rc-loading", "正在抓取评论并生成建议…"));
    body.appendChild(mk("div", "rc-sub", "通常需要 10–30 秒，可在页面上继续浏览"));
    p.appendChild(body);
    document.body.appendChild(p);
  }

  function showError(message) {
    removePanel();
    removeFab();
    let msg = String(message || "未知错误");
    if (/failed to fetch|networkerror|fetch/i.test(msg)) {
      msg = "无法连接本地服务（http://127.0.0.1:8000）。请在项目目录运行 python run.py。";
    }
    const p = mk("div", "rc-panel");
    p.id = "rc-panel";
    panelHeader(p, () => runAdvice(currentItem));
    const body = mk("div", "rc-body");
    body.appendChild(mk("div", "rc-error-title", "暂时无法生成建议"));
    body.appendChild(mk("div", "rc-error-text", msg));
    const link = mk("a", "rc-link", "打开本地分析台（设置 Cookie / 查看详情）");
    link.href = "http://127.0.0.1:7860";
    link.target = "_blank";
    link.rel = "noreferrer";
    body.appendChild(link);
    const retry = mk("button", "rc-btn", "重试");
    retry.addEventListener("click", () => runAdvice(currentItem));
    body.appendChild(retry);
    p.appendChild(body);
    document.body.appendChild(p);
  }

  function qualityText(q) {
    return { sufficient: "充足", limited: "有限", insufficient: "不足" }[q] || q || "未知";
  }

  function addAdviceSection(body, title, items, evidence) {
    const sec = mk("div", "rc-sec");
    sec.appendChild(mk("div", "rc-sec-title", title));
    if (!Array.isArray(items) || !items.length) {
      sec.appendChild(mk("div", "rc-empty", "暂无（证据不足）"));
      body.appendChild(sec);
      return;
    }
    items.forEach((it) => {
      const row = mk("div", "rc-advice");
      row.appendChild(mk("div", "rc-advice-text", it.text || ""));
      const ids = it.evidence || [];
      if (ids.length) {
        const parts = ids.slice(0, 2).map((id) => {
          const e = evidence && evidence[id];
          return `${id}「${short(e ? e.text : "", 34)}」`;
        });
        row.appendChild(mk("div", "rc-evidence", "依据：" + parts.join(" · ")));
      }
      sec.appendChild(row);
    });
    body.appendChild(sec);
  }

  function addReviewDetails(body, title, list, trusted) {
    const det = document.createElement("details");
    det.className = "rc-details";
    const sum = document.createElement("summary");
    sum.textContent = `${title}（${list.length}）`;
    det.appendChild(sum);
    if (!list.length) {
      det.appendChild(mk("div", "rc-empty", "暂无"));
      body.appendChild(det);
      return;
    }
    const wrap = mk("div", "rc-review-list");
    list.slice(0, MAX_REVIEWS).forEach((r) => {
      const row = mk("div", "rc-review");
      row.appendChild(mk("span", "rc-badge " + (r.label === "低可信" ? "rc-low" : "rc-trust"),
                         r.label === "低可信" ? "低可信" : "可信"));
      const main = mk("div", "rc-review-main");
      main.appendChild(mk("div", "rc-review-text", short(r.text, 150)));
      let meta = `${r.rating || "未标"} · 置信档 ${r.tier || "-"}`;
      if (!trusted) meta += ` · 低可信概率 ${Number(r.prob_low || 0).toFixed(2)}`;
      main.appendChild(mk("div", "rc-review-meta", meta));
      row.appendChild(main);
      wrap.appendChild(row);
    });
    if (list.length > MAX_REVIEWS) {
      wrap.appendChild(mk("div", "rc-empty", `只展示前 ${MAX_REVIEWS} 条`));
    }
    det.appendChild(wrap);
    body.appendChild(det);
  }

  function renderAdvice(d) {
    removePanel();
    removeFab();
    const panel = mk("div", "rc-panel");
    panel.id = "rc-panel";
    panelHeader(panel, () => runAdvice(currentItem));

    const body = mk("div", "rc-body");
    const c = d.counts || {};
    let meta = `共 ${c.n || 0} 条 · 可信 ${c.trusted || 0} · 低可信 ${c.low || 0}（${Math.round((c.low_ratio || 0) * 100)}%）`;
    if (d.total_pages) meta += ` · 取 ${d.fetched_pages}/${d.total_pages} 页`;
    body.appendChild(mk("div", "rc-meta", meta));
    body.appendChild(mk("div", "rc-quality", "证据质量：" + qualityText(d.evidence_quality)));

    (d.warnings || []).forEach((w) => body.appendChild(mk("div", "rc-warn", "⚠ " + w)));

    const adv = d.advice || {};
    body.appendChild(mk("div", "rc-verdict", adv.verdict || ""));
    addAdviceSection(body, "小贴士", adv.tips, d.evidence);
    addAdviceSection(body, "不推荐购买的点", adv.avoid, d.evidence);
    addAdviceSection(body, "要注意的点", adv.cautions, d.evidence);

    const reviews = d.reviews || [];
    const trusted = reviews.filter((r) => r.label === "可信")
      .sort((a, b) => (a.prob_low || 0) - (b.prob_low || 0));
    const low = reviews.filter((r) => r.label === "低可信");
    addReviewDetails(body, "可信评论", trusted, true);
    addReviewDetails(body, "低可信评论", low, false);

    panel.appendChild(body);
    const foot = mk("div", "rc-foot");
    const used = d.llm && d.llm.used;
    foot.textContent = (used ? "AI 总结已生成 · " : "统计摘要（LLM 未启用） · ")
      + "只引用可信评论，请核对原文；可信 = 像真人写的 + 有实际帮助";
    panel.appendChild(foot);
    document.body.appendChild(panel);
  }

  function requestAdvice(item) {
    return new Promise((resolve) => {
      try {
        chrome.runtime.sendMessage({ type: "advice", item, max_pages: MAX_PAGES }, (resp) => {
          if (chrome.runtime.lastError) {
            resolve({ ok: false, error: chrome.runtime.lastError.message });
            return;
          }
          resolve(resp || { ok: false, error: "后台无响应" });
        });
      } catch (e) {
        resolve({ ok: false, error: String(e) });
      }
    });
  }

  function runAdvice(item) {
    if (!item) return;
    currentItem = item;
    const my = ++seq;
    removeFab();
    showLoading();
    requestAdvice(item).then((resp) => {
      if (my !== seq) return;
      if (!resp || !resp.ok) {
        showError((resp && (resp.error || resp.message)) || "请求失败");
        return;
      }
      const d = resp.data;
      if (!d || d.ok === false) {
        showError((d && (d.message || d.error)) || "分析失败");
        return;
      }
      renderAdvice(d);
    });
  }

  // 首次进入商品页
  const boot = itemId();
  if (boot) {
    setTimeout(() => {
      if (itemId() === boot) runAdvice(boot);
    }, 900);
  }

  chrome.runtime.onMessage.addListener((msg, _sender, sendResponse) => {
    if (msg.type === "advice_now") {
      const id = itemId();
      if (id) runAdvice(id);
      sendResponse({ ok: !!id });
    }
  });

  // 支持商品页之间切换（单页路由）
  setInterval(() => {
    const id = itemId();
    if (!id) {
      if (currentItem) {
        currentItem = "";
        removePanel();
        removeFab();
      }
      return;
    }
    if (id !== currentItem) runAdvice(id);
  }, 2500);
})();
