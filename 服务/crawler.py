# -*- coding: utf-8 -*-
"""淘宝/天猫 H5 评论接口：抓取 + Cookie 本地保存。"""
import hashlib
import json
import os
import re
import time

import httpx

APP_KEY = "12574478"
COOKIE_PATH = os.path.join(os.path.expanduser("~"), ".reviewai_taobao_cookie")
USER_AGENT = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
              "(KHTML, like Gecko) Chrome/131.0 Safari/537.36")

RATING_MAP = {"1": "好评", "0": "中评", "-1": "差评"}


# ---------------- Cookie ----------------
def parse_cookie_string(cookie_str: str) -> dict:
    cookies = {}
    for part in str(cookie_str or "").split(";"):
        if "=" in part:
            k, v = part.split("=", 1)
            cookies[k.strip()] = v.strip()
    return cookies


def load_cookie() -> str:
    env = os.environ.get("TAOBAO_COOKIE")
    if env:
        return env.strip()
    if os.path.exists(COOKIE_PATH):
        return open(COOKIE_PATH, encoding="utf-8").read().strip()
    return ""


def save_cookie_string(cookie_str: str) -> str:
    s = str(cookie_str or "").strip()
    if not s:
        raise ValueError("Cookie 为空")
    jar = parse_cookie_string(s)
    if "_m_h5_tk" not in jar:
        raise ValueError("Cookie 里没有 _m_h5_tk；请先登录淘宝并打开任意淘宝页面再复制。")
    os.makedirs(os.path.dirname(COOKIE_PATH), exist_ok=True)
    with open(COOKIE_PATH, "w", encoding="utf-8") as f:
        f.write(s)
    return COOKIE_PATH


def delete_cookie() -> None:
    if os.path.exists(COOKIE_PATH):
        os.remove(COOKIE_PATH)


def cookie_status() -> dict:
    c = load_cookie()
    jar = parse_cookie_string(c)
    return {
        "set": bool(c),
        "has_m_h5_tk": "_m_h5_tk" in jar,
        "has_cookie2": "cookie2" in jar,
        "length": len(c),
        "file": COOKIE_PATH,
    }


# ---------------- 请求签名 ----------------
def sign_request(token, t, data_str):
    raw = f"{token}&{t}&{APP_KEY}&{data_str}"
    return hashlib.md5(raw.encode("utf-8")).hexdigest()


def parse_jsonp_loose(text: str) -> dict:
    try:
        start, end = text.find("{"), text.rfind("}")
        if start == -1 or end <= start:
            raise ValueError("无法定位 JSON 边界")
        return json.loads(text[start:end + 1])
    except Exception:
        m = re.search(r"mtopjsonp\d*\((.*)\)\s*;?\s*$", text, re.S)
        if m:
            body = m.group(1).strip().rstrip(";")
            return json.loads(body)
        raise


def _apply_set_cookies(cookies: dict, resp) -> None:
    """把响应里的 Set-Cookie 合并回 cookie jar（用于 _m_h5_tk 过期后续期）。"""
    for sc in resp.headers.get_list("set-cookie"):
        nv = sc.split(";", 1)[0]
        if "=" in nv:
            k, v = nv.split("=", 1)
            cookies[k.strip()] = v.strip()


def _is_token_error(api_json: dict) -> bool:
    ret = api_json.get("ret") if isinstance(api_json, dict) else None
    if not ret:
        return False
    joined = " ".join(str(x).upper() for x in ret)
    return "TOKEN" in joined and any(x in joined for x in ("EXPIRED", "EXOIRED", "EMPTY", "INVALID"))


def get_comment_data(auction_id: str, cookies: dict, page: int, page_size: int = 20,
                     retries: int = 2) -> dict:
    data = None
    for attempt in range(retries + 1):
        params_data = {
            "showTrueCount": False, "auctionNumId": str(auction_id),
            "pageNo": page, "pageSize": page_size, "rateType": "", "rateSrc": "pc_rate_list",
        }
        eP_data = json.dumps(params_data, separators=(",", ":"))
        token_cookie = cookies.get("_m_h5_tk", "")
        if not token_cookie or "_" not in token_cookie:
            raise RuntimeError("Cookie 中未找到 _m_h5_tk")
        token = token_cookie.split("_")[0]
        t = str(int(time.time() * 1000))
        sign = sign_request(token, t, eP_data)
        url = "https://h5api.m.tmall.com/h5/mtop.taobao.rate.detaillist.get/6.0/"
        headers = {"referer": "https://detail.tmall.com/", "user-agent": USER_AGENT}
        params = {
            "jsv": "2.7.4", "appKey": APP_KEY, "t": t, "sign": sign,
            "api": "mtop.taobao.rate.detaillist.get", "v": "6.0",
            "type": "jsonp", "dataType": "jsonp", "callback": "mtopjsonppcdetail4", "data": eP_data,
        }
        resp = httpx.get(url, headers=headers, cookies=cookies, params=params, timeout=30)
        resp.raise_for_status()
        _apply_set_cookies(cookies, resp)
        data = parse_jsonp_loose(resp.text)
        if _is_token_error(data) and attempt < retries:
            continue
        return data
    return data


def extract_comment_items(api_json: dict):
    d = api_json.get("data", {}) if isinstance(api_json, dict) else {}
    if isinstance(d.get("rateDetail"), dict):
        rd = d["rateDetail"]
        for k in ("rateList", "rateDetailList", "rateListResult"):
            if isinstance(rd.get(k), list):
                return rd[k]
    for k in ("rateList", "rateDetailList"):
        if isinstance(d.get(k), list):
            return d[k]
    if isinstance(d.get("rateDetail"), list):
        return d["rateDetail"]
    for v in d.values():
        if isinstance(v, list) and v and isinstance(v[0], dict):
            return v
    return []


def extract_total_pages(api_json: dict, page_size: int = 20) -> int:
    d = api_json.get("data", {}) if isinstance(api_json, dict) else {}
    if isinstance(d, dict):
        tp = d.get("totalPage")
        if tp:
            try:
                return int(tp)
            except Exception:
                pass
        total = d.get("total")
        if total:
            try:
                return max(1, (int(total) + page_size - 1) // page_size)
            except Exception:
                pass
    paginator = None
    if isinstance(d.get("rateDetail"), dict):
        paginator = d["rateDetail"].get("paginator")
    if not paginator:
        paginator = d.get("paginator")
    if paginator and isinstance(paginator, dict):
        items = int(paginator.get("items", 0) or 0)
        ps = int(paginator.get("pageSize", page_size) or page_size)
        if items:
            return max(1, (items + ps - 1) // ps)
    return 1


# ---------------- 商品 ID / 抓取 ----------------
def parse_item_id(value: str):
    v = str(value or "").strip()
    if not v:
        return None
    if v.isdigit():
        return v
    m = re.search(r"[?&](?:id|itemId|item_id)=(\d+)", v)
    if m:
        return m.group(1)
    m = re.search(r"(\d{6,})", v)
    return m.group(1) if m else None


def _row(item: dict, auction_id: str) -> dict:
    text = item.get("feedback") or item.get("rateContent") or item.get("content") or ""
    text = re.sub(r"\s+", " ", str(text)).strip()
    rating = item.get("rateType")
    rating = RATING_MAP.get(str(rating), str(rating) if rating not in (None, "") else "")
    return {
        "rid": str(item.get("id") or ""),
        "auction_id": auction_id,
        "text": text,
        "date": item.get("feedbackDate") or item.get("rateDate") or item.get("createTime") or "",
        "rating": rating,
        "user": item.get("userNick") or item.get("displayUserNick") or "",
        "sku": item.get("skuValueStr") or item.get("skuInfo") or "",
    }


def _check_ret(api_json: dict):
    ret = api_json.get("ret") if isinstance(api_json, dict) else None
    if not ret:
        return ""
    joined = "；".join(str(x) for x in ret)
    if "SUCCESS" in joined.upper():
        return ""
    return joined


def crawl_reviews(item: str, cookie_str: str, max_pages: int = 10,
                  page_size: int = 20, sleep: float = 1.5) -> dict:
    """按商品链接/ID 抓取评论。返回 {ok, message, auction_id, title, total_pages,
    fetched_pages, rows}。"""
    auction_id = parse_item_id(item)
    if not auction_id:
        return {"ok": False, "message": "无法识别商品 ID；请粘贴商品链接或纯数字 ID。"}
    cookies = parse_cookie_string(cookie_str)
    if not cookies.get("_m_h5_tk"):
        return {"ok": False, "message": "Cookie 中缺少 _m_h5_tk；请重新复制登录后的 Cookie。"}
    initial_cookies = dict(cookies)

    try:
        data = get_comment_data(auction_id, cookies, 1, page_size)
    except Exception as e:
        return {"ok": False, "message": f"请求失败：{e}", "auction_id": auction_id}
    err = _check_ret(data)
    if err:
        return {"ok": False, "message": f"接口返回：{err}", "auction_id": auction_id}

    items = extract_comment_items(data)
    if not items:
        return {"ok": False, "message": "接口没有返回评论（可能被风控、商品无评论或登录态失效）。",
                "auction_id": auction_id}
    total_pages = extract_total_pages(data, page_size)
    pages_to_fetch = max(1, min(int(total_pages or 1), int(max_pages or 1)))

    rows, seen = [], set()
    title = ""
    for page in range(1, pages_to_fetch + 1):
        if page > 1:
            try:
                data = get_comment_data(auction_id, cookies, page, page_size)
            except Exception:
                break
            if _check_ret(data):
                break
            items = extract_comment_items(data)
            if not items:
                break
            time.sleep(max(sleep, 0))
        for it in items:
            r = _row(it, auction_id)
            if not title:
                title = it.get("auctionTitle") or ""
            if not r["text"]:
                continue
            key = r["rid"] or (r["user"], r["date"], r["text"])
            if key in seen:
                continue
            seen.add(key)
            rows.append(r)
    if not rows:
        return {"ok": False, "message": "没有抓到有效评论。", "auction_id": auction_id}
    if cookies != initial_cookies:
        try:
            save_cookie_string("; ".join(f"{k}={v}" for k, v in cookies.items()))
        except Exception:
            pass
    return {"ok": True, "message": "ok", "auction_id": auction_id, "title": title,
            "total_pages": total_pages, "fetched_pages": pages_to_fetch, "rows": rows}
