# 评价可信度助手（淘宝/天猫悬浮购物助手）

> **一条评价，既像真人写的、又有实际帮助，才算可信。**
> 在淘宝/天猫商品页，悬浮窗会先给出建议：**小贴士 / 不推荐购买的点 / 要注意的点**；再把 `可信评论` 和 `低可信评论` 折叠起来，需要时展开看原文。

<p align="center">
  <img src="截图/悬浮窗_建议.png" width="390" alt="商品页悬浮窗">
</p>

## 它是什么

- **悬浮购物助手（扩展，主入口）**：打开淘宝/天猫商品页后自动识别商品 ID，调用本地 `/api/advice`，在页面右上角弹出悬浮窗。建议优先，评论折叠。
- **Web 分析台**：粘贴商品链接或 ID → 抓评论 → v4 模型标注 → AI 建议 → 表格 + CSV。
- **分析台（文本）**：单条 / 批量粘贴评论分析；数据集、实验、痛点、方法与局限。
- 核心模型完全本地运行；只有「AI 购物建议」会调用 LLM，没配 Key 时自动退回统计摘要。

## 快速开始

> 本目录自带模型与界面数据（`模型/`、`数据/`），可以脱离总项目独立运行。

```bash
# 在本目录
pip install -r requirements.txt

# Windows：双击 Start.bat；或
python run.py
```

启动后：
- Web 分析台：http://127.0.0.1:7860
- API 文档：http://127.0.0.1:8000/docs
- 演示页：http://127.0.0.1:8000/demo

### 1）获取一次淘宝 Cookie（约 2 分钟）

1. 在 Chrome / Edge 登录淘宝，打开任意淘宝页面
2. F12 → Network（网络）→ 刷新
3. 点任意一个发往 `taobao.com` / `tmall.com` 的请求
4. 在 Request Headers 里复制 `Cookie:` 整串值（必须包含 `_m_h5_tk` 和 `cookie2`）
5. 回到 Web 分析台「商品抓取」页，粘贴并点「保存 Cookie」

Cookie 只保存到本机 `~/.reviewai_taobao_cookie`（不会上传、不会进代码库、不进交付包）。点「删除 Cookie」可清除。`_m_h5_tk` 过期时，抓取器会自动读取接口返回的新 Token 续期并重试。

### 2）配置 LLM（可选，用于 AI 购物建议）

1. 到 DeepSeek 等 OpenAI 兼容平台创建 API Key
2. 在用户目录创建 `~/.reviewai_llm.env`（不要放进仓库）：

```ini
LLM_API_KEY=sk-REPLACE_ME
LLM_BASE_URL=https://api.deepseek.com
LLM_MODEL=deepseek-chat
```

3. 刷新/重启服务。界面会显示 `LLM：已配置（deepseek-chat）`
4. 不配 Key 也能用：AI 建议退回本地统计摘要

- Key 只保存在本机用户目录；扩展/前端拿不到 Key
- 发送给 LLM 的只有选中的评论文本、评分、可信度标签；不会发送 Cookie、用户名
- `.env.example` 是占位模板；`.gitignore` 已排除真实 Key 文件
- 公开分享前请确认 `~/.reviewai_llm.env` 不在仓库/网盘里

### 3）安装悬浮助手（Chrome / Edge）

1. 确认本地服务已启动（`python run.py`）
2. 打开 `chrome://extensions` 或 `edge://extensions`，打开「开发者模式」
3. 点「加载已解压的扩展程序」，选择本目录的 `extension/`
4. 在浏览器里登录淘宝/天猫，打开任意商品页，等 10–30 秒
5. 右上角出现悬浮窗；关闭后，右下角会出现「评价可信度」按钮，可重新打开

说明：
- 扩展**只在淘宝/天猫商品页**工作；它不抓页面 DOM，而是用商品 ID 调本地 API，因此不依赖页面结构
- 需要先在本地分析台设置 Cookie；Cookie 过期会提示重新获取
- 扩展里不含 Key；Key 只在本地服务的 `~/.reviewai_llm.env` 中

<details>
<summary>展开「可信评论」后的效果</summary>

<img src="截图/悬浮窗_折叠评论.png" width="300" alt="折叠评论展开">

</details>

### 4）Web 分析台（可选）

在「商品抓取」页粘贴：
- 商品链接：`https://detail.tmall.com/item.htm?id=...` 或 `https://item.taobao.com/item.htm?id=...`
- 或纯数字商品 ID

设置最多抓取页数（每页 20 条，默认 10 页），点「抓取并分析」。结果：
- 上方：AI 购物建议（勾选「生成 AI 购物建议」时）
- 汇总：抓到多少条、低可信占比、高置信数
- 表格：判定 / 置信档 / 概率 / 评论文本 / 依据 / 日期 / 评分
- 下载 CSV

![商品抓取结果](截图/商品抓取_结果.png)

## 它怎么工作

```
Chrome/Edge 商品页（extension）
        │ 商品 ID
        ▼
本地 FastAPI（127.0.0.1:8000）
  ├─ /api/advice     抓取 + v4 标注 + 可信评论汇总（JSON）
  ├─ /api/crawl      抓取商品评论并标注
  ├─ /api/analyze    纯文本标注
  ├─ /api/cookie     保存/查看/删除 Cookie
  └─ /health
        │
        ├─ 模型 v4：TF-IDF + 逻辑回归（639 条人工标签）
        └─ 可选：LLM（DeepSeek / OpenAI 兼容）只读「可信评论」
        │
        ▼
Gradio Web 应用（127.0.0.1:7860）
  ├─ 商品抓取：抓取 + 标注 + AI 建议
  └─ 分析台：单条 / 批量文本、数据集、实验、痛点、方法
```

悬浮窗只渲染 `/api/advice` 的结构化结果：建议带证据编号，评论按可信度折叠。LLM 只负责把「可信评论」归纳成人话；证据和计数由本地代码提供。

## 目录

```
产品/
├── Start.bat / run.py        一键启动
├── 服务/
│   ├── api.py                本地 API（分析 / 抓取 / AI 建议 / Cookie）
│   ├── crawler.py            淘宝 H5 评论抓取 + Cookie 本地保存 + 自动续期
│   ├── llm.py                LLM 客户端（Key 只读本机文件/环境变量）
│   └── advice.py             证据选择 + Prompt + JSON 校验 + 降级
├── app.py                    Gradio 分析台（商品抓取 / 分析台 / 数据集 / 实验 / 痛点 / 方法）
├── 模型/v4/                  模型（TF-IDF + LR，639 条人工标签）
├── 数据/                     界面数据（定稿金标准 639、实验表、三档、痛点表）
├── extension/                悬浮购物助手（Manifest V3，淘宝/天猫）
├── demo_page.html            演示页
├── 截图/
├── tests/test_pipeline.py
├── requirements.txt
├── .env.example              Key 占位模板（不含真实 Key）
├── .dockerignore
├── Dockerfile
└── README.md
```

## 模型

- TF-IDF（字符 1–3 元，min_df=2，max_features=50,000）+ 逻辑回归（C=1.0，class_weight=balanced）
- 训练集：定稿标准人工标签 639 条（400 重标 + 新品 239）
- 阈值 τ = 0.50；高 p≥0.70 或 p<0.15；中 p≥0.50 或 p<0.30；其余低
- 639 条 5 折 CV：宏 F1 **0.802**（CI [0.761, 0.841]），acc 0.862
- 跨集合：0.731 / 0.756
- 分类型：低可信 F1 0.911，可信 F1 0.692

## 已知限制（必须知道）

- **抓取需要登录 Cookie**；匿名请求会被风控并跳登录页。
- **仅支持淘宝/天猫**（同一套 H5 评论接口）；京东/拼多多需另行适配。
- **有风控风险**：抓取按每页 2 秒限速，默认最多 10 页；不要用主号大量抓取。
- 悬浮窗需要本地服务在线、已设 Cookie；服务没启动时会提示。
- 只看文本，**不判断评价真伪，也不判断商品质量**；只判「文本层面的参考价值」。
- 模型有类别不平衡：可信类 F1 只有 0.692；高置信只覆盖 34.3% 的样本。
- Cookie 存在本机，权限等同登录态；请自行保管，不用时删除。
- AI 建议是「可信评论的归纳」，**不是商品事实**；可能遗漏或出错，必须看证据编号并回到原文核对。
- 可信评论占比可能很低（实测某个商品 100 条只有 16 条可信）；证据不足时会出现空栏目，这是诚实降级，不是 bug。
- 开启 AI 建议会把选中的评论文本发给 LLM 服务商；不会发送 Cookie / 用户名。没有 Key 时只显示统计摘要。

## Docker（可选）

```bash
docker build -t review-credibility .
docker run --rm -p 7860:7860 -p 8000:8000 review-credibility
```

要启用 AI 建议，用 `--env-file` 传入 Key（不要把 Key 写进镜像）：

```bash
docker run --rm -p 7860:7860 -p 8000:8000 --env-file ~/.reviewai_llm.env review-credibility
```

然后打开 `http://127.0.0.1:7860`（Web）与 `http://127.0.0.1:8000/docs`（API）。
容器内的 Cookie 不持久，每次新容器需要重新粘贴一次；抓取仍然需要淘宝登录 Cookie。
`.dockerignore` 已排除 `.env`、`*.key` 等密钥文件，防止被 `COPY . .` 打进镜像。

## 许可证

- 代码：MIT（见 `LICENSE`）。
- 数据（`数据/`、自采评论、金标准）：仅用于学术研究，不再分发或商用。
- 使用抓取功能时请遵守平台条款，仅用于个人/研究场景。

## 测试

```bash
python -m pytest tests/test_pipeline.py -q
```
