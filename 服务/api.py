# -*- coding: utf-8 -*-
"""本地推理服务：TF-IDF 模型 → HTTP API。
启动：python 产品/服务/api.py
文档：http://127.0.0.1:8000/docs
"""
import json
import os
import sys

import joblib
import numpy as np
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse
from pydantic import BaseModel

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from crawler import (cookie_status, crawl_reviews, delete_cookie, load_cookie,
                     save_cookie_string)
import advice as advice_lib
import llm

PRODUCT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))  # 产品/
ROOT = os.path.dirname(PRODUCT_DIR)
# 独立运行时用 产品/模型；在总项目里优先用根目录的模型
BASE = ROOT if os.path.exists(os.path.join(ROOT, "模型", "v4", "tfidf_lr_v4.joblib")) else PRODUCT_DIR
# 优先 v4（639 条定稿人工标签，干净）；其次 v3/v2/v1
if os.path.exists(os.path.join(BASE, "模型", "v4", "tfidf_lr_v4.joblib")):
    MODEL_DIR = os.path.join(BASE, "模型", "v4")
    STAFF = joblib.load(os.path.join(MODEL_DIR, "tfidf_lr_v4.joblib"))
    META = json.load(open(os.path.join(MODEL_DIR, "model_meta_v4.json"), encoding="utf-8"))
elif os.path.exists(os.path.join(BASE, "模型", "v3", "tfidf_lr_v3.joblib")):
    MODEL_DIR = os.path.join(BASE, "模型", "v3")
    STAFF = joblib.load(os.path.join(MODEL_DIR, "tfidf_lr_v3.joblib"))
    META = json.load(open(os.path.join(MODEL_DIR, "model_meta_v3.json"), encoding="utf-8"))
elif os.path.exists(os.path.join(BASE, "模型", "v2", "tfidf_lr_v2.joblib")):
    MODEL_DIR = os.path.join(BASE, "模型", "v2")
    STAFF = joblib.load(os.path.join(MODEL_DIR, "tfidf_lr_v2.joblib"))
    META = json.load(open(os.path.join(MODEL_DIR, "model_meta_v2.json"), encoding="utf-8"))
else:
    MODEL_DIR = os.path.join(BASE, "模型", "v1")
    STAFF = joblib.load(os.path.join(MODEL_DIR, "tfidf_lr_v1.joblib"))
    META = json.load(open(os.path.join(MODEL_DIR, "model_meta.json"), encoding="utf-8"))
TAU = float(META.get("tau", 0.5))

app = FastAPI(title="评价可信度 API", version="1.0")
app.add_middleware(
    CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"],
)


def tier_of(p: float) -> str:
    if p >= 0.70 or p < 0.15:
        return "高"
    if p >= 0.50 or p < 0.30:
        return "中"
    return "低"


import re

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


def evidence(text: str, k: int = 4):
    vec = STAFF.named_steps["tfidf"]
    clf = STAFF.named_steps["clf"]
    X = vec.transform([text])
    coef = clf.coef_[0]
    names = vec.get_feature_names_out()
    idx = X.nonzero()[1]
    if len(idx) == 0:
        return [], []
    scores = [(names[i], float(X[0, i] * coef[i])) for i in idx]
    pos = [n for n, s in sorted(scores, key=lambda x: -x[1]) if s > 0][:k]
    neg = [n for n, s in sorted(scores, key=lambda x: x[1]) if s < 0][:k]
    return pos, neg


class AnalyzeIn(BaseModel):
    texts: list[str]


class CookieIn(BaseModel):
    cookie: str


class CrawlIn(BaseModel):
    item: str
    max_pages: int = 10
    cookie: str | None = None


class AdviceIn(BaseModel):
    item: str
    max_pages: int = 10
    use_llm: bool = True


def label_texts(texts: list[str]):
    if not texts:
        return []
    probs = STAFF.predict_proba(texts)[:, list(STAFF.classes_).index("低可信")]
    results = []
    for t, p in zip(texts, probs):
        lab = "低可信" if p >= TAU else "可信"
        pos, neg = evidence(t)
        results.append({
            "label": lab,
            "prob_low": round(float(p), 4),
            "tier": tier_of(float(p)),
            "reasons": reasons(t, lab),
            "evidence_low": pos,
            "evidence_trust": neg,
        })
    return results


def summarize(results):
    labels = [r["label"] for r in results]
    n = len(results) or 1
    return {
        "n": len(results),
        "trusted": labels.count("可信"),
        "low": labels.count("低可信"),
        "high_conf": sum(1 for r in results if r["tier"] == "高"),
        "low_rate": round(labels.count("低可信") / n, 3) if results else 0,
    }


@app.get("/health")
def health():
    return {"status": "ok", "model": META.get("model"), "tau": TAU,
            "version": META.get("version", "v1"), "cookie": cookie_status(),
            "llm": llm.status()}


@app.post("/api/analyze")
def analyze(payload: AnalyzeIn):
    texts = [str(t)[:500] for t in payload.texts][:500]
    if not texts:
        return {"results": [], "summary": {"n": 0}}
    results = label_texts(texts)
    return {"results": results, "summary": summarize(results)}


@app.get("/api/cookie/status")
def cookie_api_status():
    return cookie_status()


@app.post("/api/cookie")
def cookie_api_save(payload: CookieIn):
    try:
        save_cookie_string(payload.cookie)
    except ValueError as e:
        return {"ok": False, "message": str(e)}
    return {"ok": True, "status": cookie_status()}


@app.delete("/api/cookie")
def cookie_api_delete():
    delete_cookie()
    return {"ok": True, "status": cookie_status()}


@app.post("/api/crawl")
def crawl(payload: CrawlIn):
    ck = (payload.cookie or "").strip() or load_cookie()
    if not ck:
        return {"ok": False, "message": "未设置 Cookie：请先粘贴淘宝登录 Cookie（页面里 F12 → Network → 复制 Cookie）。"}
    if payload.cookie and payload.cookie.strip():
        try:
            save_cookie_string(payload.cookie)
        except ValueError as e:
            return {"ok": False, "message": str(e)}
    res = crawl_reviews(payload.item, ck, max_pages=max(1, min(int(payload.max_pages or 10), 50)))
    if not res.get("ok"):
        return res
    rows = res["rows"][:1000]
    preds = label_texts([r["text"] for r in rows])
    reviews = []
    for r, p in zip(rows, preds):
        reviews.append({
            "rid": r["rid"], "text": r["text"], "date": r["date"],
            "rating": r["rating"], "user": r["user"], "sku": r["sku"],
            "label": p["label"], "prob_low": p["prob_low"], "tier": p["tier"],
            "reasons": p["reasons"],
        })
    return {"ok": True, "message": "ok", "auction_id": res["auction_id"],
            "title": res.get("title", ""), "total_pages": res.get("total_pages"),
            "fetched_pages": res.get("fetched_pages"), "reviews": reviews,
            "summary": summarize(preds)}


@app.post("/api/advice")
def advice(payload: AdviceIn):
    ck = load_cookie()
    if not ck:
        return {"ok": False, "message": "未设置 Cookie：请先粘贴淘宝登录 Cookie（页面里 F12 → Network → 复制 Cookie）。"}
    res = crawl_reviews(payload.item, ck, max_pages=max(1, min(int(payload.max_pages or 10), 50)))
    if not res.get("ok"):
        return res
    rows = res["rows"][:300]
    preds = label_texts([r["text"] for r in rows])
    adv = advice_lib.summarize_reviews(
        rows, preds, title=res.get("title", ""), item=res.get("auction_id", ""),
        use_llm=bool(payload.use_llm))
    reviews = []
    for r, p in zip(rows, preds):
        reviews.append({
            "rid": r["rid"], "text": r["text"], "date": r["date"],
            "rating": r["rating"], "label": p["label"], "prob_low": p["prob_low"],
            "tier": p["tier"], "reasons": p["reasons"],
        })
    return {"ok": True, "auction_id": res["auction_id"], "title": res.get("title", ""),
            "total_pages": res.get("total_pages"), "fetched_pages": res.get("fetched_pages"),
            "reviews": reviews, **adv}


@app.get("/demo", response_class=HTMLResponse)
def demo():
    p = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "demo_page.html")
    return open(p, encoding="utf-8").read()


if __name__ == "__main__":
    import uvicorn
    host = os.environ.get("API_HOST", "127.0.0.1")
    port = int(os.environ.get("API_PORT", "8000"))
    uvicorn.run("api:app", host=host, port=port, log_level="warning")
