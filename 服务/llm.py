# -*- coding: utf-8 -*-
"""LLM 客户端（OpenAI 兼容接口），用于可选的「购物建议」生成。

Key 读取顺序：
  1) 环境变量 LLM_API_KEY
  2) ~/.reviewai_llm.env
Key 永远不打印、不返回给前端、不写入仓库。
"""
import json
import os
import re

import httpx

ENV_FILE = os.path.join(os.path.expanduser("~"), ".reviewai_llm.env")
DEFAULT_BASE = "https://api.deepseek.com"
DEFAULT_MODEL = "deepseek-chat"


def _read_env_file():
    vals = {}
    if os.path.exists(ENV_FILE):
        try:
            with open(ENV_FILE, encoding="utf-8-sig") as f:
                for line in f:
                    line = line.strip()
                    if not line or line.startswith("#") or "=" not in line:
                        continue
                    k, v = line.split("=", 1)
                    vals[k.strip()] = v.strip().strip('"').strip("'")
        except Exception:
            pass
    return vals


def _load():
    vals = _read_env_file()
    for k in ("LLM_API_KEY", "LLM_BASE_URL", "LLM_MODEL"):
        if os.environ.get(k):
            vals[k] = os.environ[k]
    key = vals.get("LLM_API_KEY", "") or ""
    return {
        "api_key": key,
        "base_url": (vals.get("LLM_BASE_URL") or DEFAULT_BASE).rstrip("/"),
        "model": vals.get("LLM_MODEL") or DEFAULT_MODEL,
        "source": "env" if os.environ.get("LLM_API_KEY") else ("file" if key else "none"),
    }


def status():
    """给界面看的 LLM 状态；不包含 Key。"""
    cfg = _load()
    return {
        "configured": bool(cfg["api_key"]),
        "model": cfg["model"],
        "base_url": cfg["base_url"],
        "source": cfg["source"],
    }


def _safe(text, n=300):
    text = str(text or "")
    text = re.sub(r"sk-[A-Za-z0-9_-]+", "sk-***", text)
    return text[:n]


def chat_json(system_prompt, user_prompt, max_tokens=900, temperature=0.2, timeout=60):
    """调用 /chat/completions，要求返回 JSON 对象。

    返回 {"ok": True, "data": dict, "usage": dict} 或 {"ok": False, "error": str}。
    """
    cfg = _load()
    if not cfg["api_key"]:
        return {"ok": False, "error": "LLM 未配置"}
    url = cfg["base_url"] + "/chat/completions"
    payload = {
        "model": cfg["model"],
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
        "temperature": temperature,
        "max_tokens": max_tokens,
        "response_format": {"type": "json_object"},
    }
    headers = {
        "Authorization": "Bearer " + cfg["api_key"],
        "Content-Type": "application/json",
    }
    try:
        resp = httpx.post(url, headers=headers, json=payload, timeout=timeout)
    except Exception as e:
        return {"ok": False, "error": _safe("LLM 请求网络失败: " + type(e).__name__)}
    if resp.status_code != 200:
        msg = ""
        try:
            j = resp.json()
            msg = (j.get("error") or {}).get("message") or ""
        except Exception:
            msg = resp.text[:200]
        return {"ok": False, "error": _safe(f"LLM HTTP {resp.status_code}: {msg}")}
    try:
        data = resp.json()
        content = data["choices"][0]["message"]["content"].strip()
        if content.startswith("```"):
            content = re.sub(r"^```(?:json)?\s*|\s*```$", "", content, flags=re.S).strip()
        parsed = json.loads(content)
        return {"ok": True, "data": parsed, "usage": data.get("usage", {})}
    except Exception as e:
        return {"ok": False, "error": _safe("LLM 输出无法解析为 JSON: " + type(e).__name__)}
