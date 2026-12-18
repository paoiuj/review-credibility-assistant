# -*- coding: utf-8 -*-
"""产品与指标的最小测试集：清洗 / 输出解析 / 指标计算。"""
import os
import sys

import joblib
import numpy as np
import pandas as pd
import pytest

PRODUCT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(PRODUCT_DIR, "服务"))

MODEL = joblib.load(os.path.join(PRODUCT_DIR, "模型", "v4", "tfidf_lr_v4.joblib"))
import crawler  # noqa: E402


# 1) 清洗规则
def test_text_length_filter():
    texts = pd.Series(["", "a", "质量很好", "太薄了，用了两天就开线"])
    cleaned = texts[texts.str.strip().str.len() >= 2]
    assert len(cleaned) == 2


# 2) 输出解析（模型输出可解析、概率合法）
def test_model_output_shape():
    p = MODEL.predict_proba(["质量很好，值得购买"])
    assert p.shape == (1, 2)
    assert abs(p.sum() - 1.0) < 1e-6
    assert 0 <= p[0][0] <= 1


def test_model_separates_templates_and_defects():
    probs = MODEL.predict_proba(["质量很好，物流很快，值得购买", "太薄了，用了两天就开线"])
    idx_neg = list(MODEL.classes_).index("低可信")
    assert probs[0][idx_neg] > 0.5, "模板好评应偏向低可信"
    assert probs[1][idx_neg] < 0.5, "具体故障应偏向可信"


# 3) 指标计算
def test_macro_f1():
    from sklearn.metrics import f1_score
    y = ["可信", "低可信", "可信", "低可信"]
    p = ["可信", "低可信", "可信", "低可信"]
    assert f1_score(y, p, average="macro") == 1.0
    f1 = f1_score(y, ["可信"] * 4, labels=["可信", "低可信"], average="macro", zero_division=0)
    assert abs(f1 - 0.3333) < 0.01


def test_tier_rule():
    def tier(p):
        if p >= 0.70 or p < 0.15:
            return "高"
        if p >= 0.50 or p < 0.30:
            return "中"
        return "低"
    assert tier(0.9) == "高" and tier(0.1) == "高"
    assert tier(0.5) == "中"
    assert tier(0.4) == "低"


def test_threshold_decision():
    TAU = 0.50
    assert ("低可信" if 0.65 >= TAU else "可信") == "低可信"
    assert ("低可信" if 0.35 >= TAU else "可信") == "可信"


def test_crawler_item_id_and_cookie():
    assert crawler.parse_item_id("https://detail.tmall.com/item.htm?id=987308939601&ns=1") == "987308939601"
    assert crawler.parse_item_id("987308939601") == "987308939601"
    assert crawler.parse_item_id("https://item.taobao.com/item.htm?id=123456") == "123456"
    assert crawler.parse_item_id("不是链接") is None
    jar = crawler.parse_cookie_string("a=1; _m_h5_tk=abc_123; cookie2=xyz")
    assert jar["_m_h5_tk"] == "abc_123" and jar["cookie2"] == "xyz"


def test_llm_status_has_no_key():
    import llm
    st = llm.status()
    assert "api_key" not in st
    assert "sk-" not in repr(st)


def test_advice_fallback_without_llm():
    import advice
    rows = [
        {"text": "用了一周，确实好用", "rating": "好评"},
        {"text": "质量很好，物流很快", "rating": "好评"},
    ]
    labels = [
        {"label": "可信", "prob_low": 0.2, "tier": "高"},
        {"label": "低可信", "prob_low": 0.8, "tier": "高"},
    ]
    r = advice.summarize_reviews(rows, labels, use_llm=False)
    assert r["advice"]["verdict"]
    assert r["counts"]["n"] == 2 and r["counts"]["trusted"] == 1
    assert r["llm"]["used"] is False
