# -*- coding: utf-8 -*-
"""评价可信度分析台（Gradio）。启动：python 产品/app.py"""
import json
import os
import re
import sys
import tempfile

# 修正环境中带方括号的 IPv6 NO_PROXY（httpx 0.29 无法解析）
os.environ["NO_PROXY"] = "localhost,127.0.0.1,::1"
os.environ["no_proxy"] = "localhost,127.0.0.1,::1"

import joblib
import numpy as np
import pandas as pd
import gradio as gr

PRODUCT_DIR = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(PRODUCT_DIR)
# 独立运行时使用 产品/模型、产品/数据；在总项目里优先用根目录的
BASE = ROOT if os.path.exists(os.path.join(ROOT, "模型", "v4", "tfidf_lr_v4.joblib")) else PRODUCT_DIR
DATA_DIR = os.path.join(BASE, "数据")
sys.path.insert(0, os.path.join(PRODUCT_DIR, "服务"))
import crawler  # noqa: E402
import advice as advice_lib  # noqa: E402
import llm  # noqa: E402

# 优先使用 v4（639 条定稿人工标签训练）
if os.path.exists(os.path.join(BASE, "模型", "v4", "tfidf_lr_v4.joblib")):
    MODEL_DIR = os.path.join(BASE, "模型", "v4")
    STAFF = joblib.load(os.path.join(MODEL_DIR, "tfidf_lr_v4.joblib"))
    META = json.load(open(os.path.join(MODEL_DIR, "model_meta_v4.json"), encoding="utf-8"))
elif os.path.exists(os.path.join(BASE, "模型", "v3", "tfidf_lr_v3.joblib")):
    MODEL_DIR = os.path.join(BASE, "模型", "v3")
    STAFF = joblib.load(os.path.join(MODEL_DIR, "tfidf_lr_v3.joblib"))
    META = json.load(open(os.path.join(MODEL_DIR, "model_meta_v3.json"), encoding="utf-8"))
else:
    MODEL_DIR = os.path.join(BASE, "模型", "v1")
    STAFF = joblib.load(os.path.join(MODEL_DIR, "tfidf_lr_v1.joblib"))
    META = json.load(open(os.path.join(MODEL_DIR, "model_meta.json"), encoding="utf-8"))
TAU = float(META.get("tau", 0.50))

GOLD = pd.read_csv(os.path.join(DATA_DIR, "阶段7", "final_gold639.csv"), encoding="utf-8-sig")
EVAL = pd.read_csv(os.path.join(DATA_DIR, "阶段7", "final_eval_v4.csv"), encoding="utf-8-sig")
TIERS = pd.read_csv(os.path.join(DATA_DIR, "阶段7", "tiers_v4.csv"), encoding="utf-8-sig")
PAIN = pd.read_csv(os.path.join(DATA_DIR, "阶段6", "pain_points.csv"), encoding="utf-8-sig")

DISCLAIMER = (
    "本结果由词袋模型（TF-IDF + 逻辑回归）自动给出，判定依据为定稿标准“像真人写的 + 有实际帮助”，"
    "仅反映文本层面，不代表对评价真实性、商品质量的认定。置信度低的样本请以人工判断为准。"
)


def tier_of(p: float) -> str:
    if p >= 0.70 or p < 0.15:
        return "高"
    if p >= 0.50 or p < 0.30:
        return "中"
    return "低"


def top_features(text: str, k: int = 6):
    """返回对预测贡献最大的字符片段（正=推向低可信，负=推向可信）。"""
    vec = STAFF.named_steps["tfidf"]
    clf = STAFF.named_steps["clf"]
    X = vec.transform([text])
    coef = clf.coef_[0]
    names = vec.get_feature_names_out()
    idx = X.nonzero()[1]
    if len(idx) == 0:
        return [], []
    scores = [(names[i], X[0, i] * coef[i]) for i in idx]
    scores.sort(key=lambda x: x[1], reverse=True)
    pos = [(n, round(float(s), 3)) for n, s in scores if s > 0][:k]
    neg = [(n, round(float(s), 3)) for n, s in scores[::-1] if s < 0][:k]
    return pos, neg


def analyze_one(text: str):
    text = (text or "").strip()
    if not text:
        return "—", "", "—", "请粘贴一条评价"
    p = float(STAFF.predict_proba([text])[0][list(STAFF.classes_).index("低可信")])
    label = "低可信" if p >= TAU else "可信"
    t = tier_of(p)
    pos, neg = top_features(text)
    ev_pos = "、".join(n for n, _ in pos) or "无"
    ev_neg = "、".join(n for n, _ in neg) or "无"
    detail = (
        f"判为低可信的概率 {p:.3f}（阈值 {TAU}）\n"
        f"置信档：{t}\n\n"
        f"推向「低可信」的片段：{ev_pos}\n"
        f"推向「可信」的片段：{ev_neg}\n\n"
        f"{DISCLAIMER}"
    )
    return label, f"{p:.3f}", t, detail


def analyze_batch(texts: str):
    lines = [l.strip() for l in (texts or "").split("\n") if l.strip()]
    if not lines:
        return pd.DataFrame(), "没有输入"
    probs = STAFF.predict_proba(lines)[:, list(STAFF.classes_).index("低可信")]
    out = []
    for tx, p in zip(lines, probs):
        out.append({"评论文本": tx[:80], "概率": round(float(p), 3),
                    "判定": "低可信" if p >= TAU else "可信", "置信档": tier_of(float(p))})
    return pd.DataFrame(out), f"共处理 {len(lines)} 条"


def dataset_view(cat: str):
    d = GOLD if cat == "全部" else GOLD[GOLD["category"] == cat]
    stats = pd.DataFrame([
        {"项": "总条数", "值": len(d)},
        {"项": "可信", "值": int((d["human"] == "可信").sum())},
        {"项": "低可信", "值": int((d["human"] == "低可信").sum())},
        {"项": "品类数", "值": int(d["category"].nunique())},
    ])
    sample = d.sample(min(50, len(d)), random_state=1)[["text", "human", "category", "source"]]
    return stats, sample


ANCHORS = [
    ("使用时长", r"用了|用了一|用两|用几|试了|试戴|试穿|试装|一周|两周|一个月|半年|几天|当天|昨天|第二次|回购"),
    ("使用场景", r"家里|家用|办公室|公司|宿舍|学校|教室|露营|户外|野餐|健身房|跑步|骑车|骑行|开车|车上|旅行|上班|上课"),
    ("使用对象", r"孩子|儿子|女儿|宝宝|老公|老婆|妈|爸|朋友|同事|家人|老人|送人|送礼|买给|送给"),
    ("具体故障", r"漏|破|坏|裂|掉漆|褪|开线|异味|臭|偏小|太大|太小|太薄|太厚|疼|打滑|卡顿|延迟|掉色|变形|缩水|起球|脏|旧|锈|霉|过期|粗糙|不贴合|色差"),
    ("数量价格", r"\d+\s*(元|块|包|个|件|瓶|盒|ml|克|斤|cm|码)(?![\u4e00-\u9fff])|\d+\s*(天|周|个月|小时)"),
    ("对比参照", r"比之前|不如|比想象|比图片|比描述|跟图片|比同价"),
]


def reasons(text: str, label: str):
    hits = [name for name, pat in ANCHORS if re.search(pat, text)]
    if label == "可信":
        return hits[:3] or ["有具体信息"]
    return ["未发现具体落点"] if not hits else ["有落点但像模板/刷单"]


def cookie_state_md():
    st = crawler.cookie_status()
    if not st["set"]:
        return "Cookie：未设置（需要先粘贴一次）"
    if not st["has_m_h5_tk"]:
        return f"Cookie：已设置但不完整（缺少 _m_h5_tk，{st['length']} 字符）"
    extra = " / cookie2" if st["has_cookie2"] else ""
    return f"Cookie：已设置（{st['length']} 字符，含 _m_h5_tk{extra}）"


def save_cookie_ui(cookie_text):
    try:
        crawler.save_cookie_string(cookie_text)
    except ValueError as e:
        return f"❌ {e}"
    return "✅ " + cookie_state_md()


def delete_cookie_ui():
    crawler.delete_cookie()
    return cookie_state_md()


def llm_state_md():
    st = llm.status()
    if st.get("configured"):
        return f"LLM：已配置（{st.get('model')}）"
    return "LLM：未配置（AI 建议将退回本地统计）"


def crawl_and_analyze(item, max_pages, cookie_text, gen_advice=True):
    if cookie_text and cookie_text.strip():
        try:
            crawler.save_cookie_string(cookie_text)
        except ValueError as e:
            return f"❌ {e}", pd.DataFrame(), None, cookie_state_md(), ""
    ck = crawler.load_cookie()
    if not ck:
        return "❌ 还没有 Cookie：请先粘贴登录 Cookie 并保存。", pd.DataFrame(), None, cookie_state_md(), ""
    res = crawler.crawl_reviews(item, ck, max_pages=int(max_pages))
    if not res.get("ok"):
        return f"❌ {res.get('message', '抓取失败')}", pd.DataFrame(), None, cookie_state_md(), ""
    rows = res["rows"]
    texts = [r["text"] for r in rows]
    probs = STAFF.predict_proba(texts)[:, list(STAFF.classes_).index("低可信")]
    out, labels = [], []
    for r, p in zip(rows, probs):
        lab = "低可信" if p >= TAU else "可信"
        tier = tier_of(float(p))
        out.append({
            "判定": lab, "置信档": tier, "概率": round(float(p), 3),
            "评论文本": r["text"], "依据": " / ".join(reasons(r["text"], lab)),
            "日期": r["date"], "评分": r["rating"],
        })
        labels.append({"label": lab, "prob_low": float(p), "tier": tier})
    df = pd.DataFrame(out)
    n = len(df)
    low = int((df["判定"] == "低可信").sum())
    high = int((df["置信档"] == "高").sum())
    summary = (
        "### 抓取完成\n"
        f"- 商品：{res.get('title') or res['auction_id']}（ID {res['auction_id']}）\n"
        f"- 抓到 **{n}** 条（总 {res.get('total_pages')} 页，取了 {res.get('fetched_pages')} 页）\n"
        f"- 低可信 **{low}** 条（{low / n:.1%}），可信 {n - low} 条，高置信 {high} 条"
    )
    advice_md = ""
    if gen_advice:
        adv = advice_lib.summarize_reviews(
            rows, labels, title=res.get("title", ""), item=res.get("auction_id", ""), use_llm=True)
        advice_md = advice_lib.to_markdown(adv)
    path = os.path.join(tempfile.gettempdir(), f"tb_reviews_{res['auction_id']}.csv")
    df.to_csv(path, index=False, encoding="utf-8-sig")
    return summary, df, path, cookie_state_md(), advice_md


with gr.Blocks(title="评价可信度助手") as demo:
    gr.Markdown("# 评价可信度助手\n"
                "**① 商品抓取**：粘贴淘宝/天猫商品链接 → 自动抓评论 → 标注；"
                "**② 分析台**：手动输入单条/批量评论。\n\n"
                "判断一条评价**作为购买参考有没有价值**（不是判断好评差评）。")

    with gr.Tab("商品抓取"):
        gr.Markdown("### 淘宝/天猫：粘贴商品链接或 ID → 自动抓评论 → 标注")
        with gr.Row():
            item_in = gr.Textbox(label="商品链接 / 商品 ID",
                                 placeholder="https://detail.tmall.com/item.htm?id=123456789")
            pages_in = gr.Slider(1, 20, value=10, step=1, label="最多抓取页数（每页 20 条）")
        cookie_in = gr.Textbox(
            label="淘宝 Cookie（一次性粘贴，本地保存；不会上传）", type="password",
            placeholder="浏览器 F12 → Network → 复制 Cookie 头（需含 _m_h5_tk、cookie2）")
        with gr.Row():
            save_cookie_btn = gr.Button("保存 Cookie")
            del_cookie_btn = gr.Button("删除 Cookie", variant="stop")
        cookie_status = gr.Markdown("Cookie：检查中…")
        llm_status_md = gr.Markdown("LLM：检查中…")
        gen_advice = gr.Checkbox(value=True, label="生成 AI 购物建议（需要 LLM Key；无 Key 时退回统计）")
        crawl_btn = gr.Button("抓取并分析", variant="primary")
        crawl_advice = gr.Markdown()
        crawl_summary = gr.Markdown()
        crawl_df = gr.Dataframe(label="逐条结果")
        crawl_file = gr.File(label="下载 CSV")
        save_cookie_btn.click(save_cookie_ui, inputs=[cookie_in], outputs=[cookie_status])
        del_cookie_btn.click(delete_cookie_ui, outputs=[cookie_status])
        crawl_btn.click(crawl_and_analyze, inputs=[item_in, pages_in, cookie_in, gen_advice],
                        outputs=[crawl_summary, crawl_df, crawl_file, cookie_status, crawl_advice])
        demo.load(lambda: cookie_state_md(), outputs=[cookie_status])
        demo.load(lambda: llm_state_md(), outputs=[llm_status_md])
        gr.Markdown("提示：Cookie 只保存在本机（`~/.reviewai_taobao_cookie`）；抓取按 2 秒/页限速；目前仅支持淘宝/天猫。")
        gr.Markdown("AI 建议由 LLM 仅基于「可信评论」生成，并带证据编号；没有 LLM Key 时只显示本地统计。")

    with gr.Tab("分析台"):
        with gr.Row():
            with gr.Column():
                txt = gr.Textbox(label="输入一条评论", lines=4,
                                 placeholder="例如：保温杯收到了，用了两天，盖子有点漏水")
                btn = gr.Button("分析", variant="primary")
            with gr.Column():
                out_label = gr.Textbox(label="判定")
                out_prob = gr.Textbox(label="低可信概率")
                out_tier = gr.Textbox(label="置信档")
                out_detail = gr.Textbox(label="说明", lines=8)

        btn.click(analyze_one, inputs=[txt], outputs=[out_label, out_prob, out_tier, out_detail])
        txt.submit(analyze_one, inputs=[txt], outputs=[out_label, out_prob, out_tier, out_detail])

        gr.Markdown("### 批量分析（一行一条）")
        batch_in = gr.Textbox(label="批量输入", lines=6)
        batch_btn = gr.Button("批量分析")
        batch_df = gr.Dataframe(label="结果")
        batch_msg = gr.Textbox(label="状态")
        batch_btn.click(analyze_batch, inputs=[batch_in], outputs=[batch_df, batch_msg])

    with gr.Tab("数据集"):
        cat = gr.Dropdown(choices=["全部"] + sorted(GOLD["category"].unique().tolist()),
                          value="全部", label="品类")
        st = gr.Dataframe(label="统计")
        sp = gr.Dataframe(label="样本（随机 50 条）")
        cat.change(dataset_view, inputs=[cat], outputs=[st, sp])
        demo.load(lambda: dataset_view("全部"), outputs=[st, sp])

    with gr.Tab("实验"):
        gr.Markdown("### 主要对照（评估集：定稿人工金标准 639 条）")
        gr.Dataframe(value=EVAL[["name", "n", "acc", "macro_f1", "f1_lo", "f1_hi"]])
        gr.Markdown("### 置信度三档（639 条 CV）")
        gr.Dataframe(value=TIERS)
        gr.Markdown(f"模型：{META['model']}\n\n阈值 τ = {TAU}")

    with gr.Tab("痛点"):
        gr.Markdown("### 差评痛点频次（168 条定稿可信差评，可多选）")
        gr.Dataframe(value=PAIN)

    with gr.Tab("方法与局限"):
        gr.Markdown(
            "## 方法\n"
            "1. 自采 3,040 条中文电商评价（20 个商品、10 个品类；旧 2,306 + 新抓取清洗后 734）\n"
            "2. 按定稿标准“像真人写的 + 有实际帮助”完成 639 条人工金标准（400 条重标 + 239 条新品类）\n"
            "3. 只用人工金标准训练 TF-IDF（字符 1–3 元）+ 逻辑回归；LLM 标签不进入训练\n"
            "4. 阈值 τ=0.50；置信度三档按概率带划分\n"
            "5. 产品入口：粘贴淘宝/天猫商品链接 → H5 评论接口抓取（需登录 Cookie，仅本地保存）→ v4 模型标注\n"
            "6. 可选 AI 建议：LLM 只基于「可信评论」生成，逐条带证据编号；无 Key 时退回统计摘要\n\n"
            "## 局限\n"
            "- 人工-LLM κ=0.455（639 条），没有人工-人工 κ\n"
            "- 人工金标准 639 条；跨集合宏 F1 0.731–0.756，低于同分布 CV 0.802\n"
            "- 可信类 F1 仅 0.692，模型更擅长判低可信\n"
            "- 痛点集原 176 条，按定稿标准重筛为 168 条；主题标签沿用早期标注\n"
            "- 抓取依赖登录 Cookie，可能过期或触发风控；目前只支持淘宝/天猫\n"
            "- AI 建议是“可信评论的归纳”，不是商品事实；低可信比例高时可用证据很少\n"
            "- 本工具只判“文本层面的参考价值”，不判真伪、不判商品质量\n\n"
            f"> {DISCLAIMER}"
        )

if __name__ == "__main__":
    host = os.environ.get("APP_HOST", "127.0.0.1")
    port = int(os.environ.get("APP_PORT", "7860"))
    demo.launch(server_name=host, server_port=port, share=False, show_error=True)
