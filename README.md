<h1 align="center">ScholarAgent · 学术文献多模态 RAG 与研读工作台</h1>

<p align="center"><strong>面向百篇级本地学术 PDF 文献库的检索增强问答与研读系统，重点解决长表格切分丢失表头、中英文混排检索被中文综述垄断、大模型回答缺乏原文位置核对及多工具并发显存争抢问题。</strong></p>

<p align="center">
  FastAPI × LangGraph × SQLite (WAL / FTS5) + NumPy × BGE-M3 + BGE-Reranker × PyMuPDF / RapidOCR × React 19
</p>

<p align="center">
  <img alt="Python 3.11+" src="https://img.shields.io/badge/Python-3.11%2B-3776AB">
  <img alt="FastAPI" src="https://img.shields.io/badge/API-FastAPI-009688">
  <img alt="LangGraph" src="https://img.shields.io/badge/Agent-LangGraph-1f2937">
  <img alt="React 19" src="https://img.shields.io/badge/Frontend-React%2019-61DAFB">
</p>

---

## 界面与功能演示

### 1. 溯源问答与多篇对比
自动加载 `comparative-analysis` Skill 拆解多路检索，输出 Markdown 对比表、可比性口径说明、执行统计（服务端前缀缓存命中 / 耗时 / 费用 / 核对状态）以及标注章节来源的原文证据：

<p align="center">
  <img src="docs/demo/02_chat_agent_trace.png" alt="ScholarAgent 溯源对话对比表与引用核对" width="900">
</p>

### 2. PDF 原页预存 BBox 高亮定位
点击回答正文中的 `[1]` 引用角标，直接跳转至对应 PDF 物理页（如双栏排版第 6 页），并叠加黄色预存 BBox 坐标框标出支撑段落，同时支持 BibTeX 复制与图表资产查看：

<p align="center">
  <img src="docs/demo/03_pdf_bbox_highlight.png" alt="PDF 原页 BBox 高亮定位" width="900">
</p>

### 3. 文献库管理与筛选工作台
支持 54 篇中英文期刊论文与学位论文的分类标签筛选、本地 PDF 上传、arXiv 链接/DOI 导入及单篇精读入口：

<p align="center">
  <img src="docs/demo/01_library_workbench.png" alt="文献库管理工作台" width="900">
</p>

### 4. 四维文献对比矩阵抽取
针对选定论文结构化抽取「数据源与分辨率、核心方法与流程、统计/评价口径、验证与局限」四维对比表，每个单元格附带可点击直跳原文的页码按钮并支持 Markdown / CSV 导出：

<p align="center">
  <img src="docs/demo/04_writing_matrix.png" alt="四维文献对比矩阵" width="900">
</p>

### 5. 草稿逐句引用核查与事实冲突检测
针对科研草稿逐句区分「一手正文支撑 / 疑似引言转引风险 / 证据偏弱」，并通过 LLM 二次事实核对识别数值或结论一致（`entailed`）与篡改冲突（`contradicted`）：

<p align="center">
  <img src="docs/demo/05_writing_audit.png" alt="草稿引用核查与事实冲突检测" width="900">
</p>

---

## 解决什么问题

把通用知识库问答直接套在学术 PDF 文献库上，常见错答与工程问题主要集中在五个方面：

| 维度 | 常见简单 RAG 的做法 | 本项目的处理 | 代码入口 |
| :--- | :--- | :--- | :--- |
| **扫描乱码与长表格** | 整本跑 OCR 过慢，固定长度滑窗切块把长表切碎并丢失表头 | 按页检测扫描页与乱码页按需调用 `RapidOCR`；父子双层分块，长表格按行切分并自动重复表头，参考文献置 `weight=0` 不参与检索 | [`probe.py`](scholar_rag/parsing/probe.py) · [`chunker.py`](scholar_rag/parsing/chunker.py) |
| **本地存储与高亮** | 嵌入式向量库多进程锁冲突，双写易漂移；点击引用临时搜文本易漏匹配 | 单文件 `SQLite (WAL) + NumPy` 内存精确检索（约 28MB），解析阶段预存归一化物理页 BBox，配合 PyMuPDF 文本检索兜底 | [`repository.py`](scholar_rag/storage/repository.py) · [`papers.py`](scholar_rag/api_routers/papers.py) |
| **中英混排偏置** | 中文提问在单池检索时，常被中文长篇学位论文的文献综述占满前排 | 双语查询扩展 + `BGE-M3` 向量与 `BM25/FTS5` 检索 + 中英文分别召回后做 RRF 融合 + `BGE-Reranker` 重排，按章节加权并限制单篇召回条数 | [`retrieval.py`](scholar_rag/retrieval.py) |
| **多工具并发与控制** | 无并发控制导致本地 GPU 显存争抢，大工具结果直接塞进上下文引发超长 | LangGraph 状态图编排 10 个工具，通过信号量实现只读工具并发（`sem=4`）与 GPU 检索串行（`sem=1`，OOM 自动降 Batch）；`ResultStore` 分页回读与 AST 算术求值 | [`graph.py`](scholar_rag/graph_agent/graph.py) · [`tools.py`](scholar_rag/graph_agent/tools.py) |
| **引用错乱与数值幻觉** | 长文回答出现越界引用角标或编造实验指标，缺乏自动复核手段 | 引入跨会话偏好记忆与证据首尾重排，输出侧执行 `[1..N]` 引用角标越界检查与高风险数值 LLM 复核（非流式触发单轮自动修正） | [`faithfulness.py`](scholar_rag/graph_agent/faithfulness.py) · [`memory_service.py`](scholar_rag/services/memory_service.py) |

---

## 系统架构

```mermaid
flowchart TB
  subgraph Ingestion["1. 离线解析与入库层 (parsing/ + scripts/build_corpus.py)"]
    direction LR
    PDF["中英文学术 PDF<br/>54 篇 / 1,304 页"] --> Probe["按页质量检测<br/>识别扫描页与乱码页"]
    Probe -->|"异常页"| OCR["RapidOCR 按需识别"]
    Probe -->|"正常页"| PyMu["PyMuPDF 版面抽取<br/>长表 Markdown / 300DPI 插图 / BBox"]
    OCR --> Chunk["父子双层分块<br/>2,042 父段落 / 7,158 子切片<br/>长表重复表头 + 参考文献 weight=0"]
    PyMu --> Chunk
    Chunk --> Embed["BGE-M3 向量编码<br/>1024 维 L2 归一化"]
  end

  subgraph Storage["2. 单文件存储与混合检索层 (storage/ + retrieval.py)"]
    direction LR
    DB[("SQLite WAL 单文件库<br/>parents · chunks(28MB NumPy)<br/>FTS5 索引 · 356 引文边 · 预存 BBox")]
    Hybrid["跨语种混合检索<br/>双语扩展 + 精确内积 + BM25/FTS5<br/>中英文分别召回 RRF + BGE-Reranker 章节加权"]
    DB <--> Hybrid
  end

  subgraph Agent["3. LangGraph 编排与控制层 (graph_agent/)"]
    direction LR
    Guard["前置规则拦截<br/>域外拒答 / 模糊澄清<br/>跨会话记忆召回"] --> Planner["LangGraph Planner<br/>按需加载 4 份 SKILL.md<br/>allowed_tools 白名单"]
    Planner <--> Tools["10 个结构化工具<br/>只读并发 sem=4 / GPU 串行 sem=1<br/>ResultStore 分页回读 + AST 算术"]
    Planner --> Synth["证据重排与答案生成"]
    Synth --> Verify["角标越界检查 +<br/>高风险数值 LLM 复核"]
    Verify -->|"异常 (非流式)"| Revise["单轮自动修正"]
  end

  subgraph App["4. 全栈工作台与评测层 (api_routers/ + frontend/ + scripts/run_eval.py)"]
    direction LR
    API["FastAPI + SSE 流式接口<br/>预存 BBox + PyMuPDF 文本兜底高亮"] --> UI["React 19 研读工作台<br/>文献管理 · 溯源对话 · 对比矩阵 · 草稿核查"]
    Eval["评测体系<br/>48 题 4 组检索消融 · 20 样本高亮抽测<br/>9 类端到端验收 · 40 项 pytest 单测"]
  end

  Embed --> DB
  Tools <--> Hybrid
  Verify -->|"通过"| API
  Revise --> API
```

一次问答请求先经过前置规则拦截（过滤域外提问与过宽泛提问，并召回跨会话研究偏好），再进入 LangGraph 状态图按需加载 `SKILL.md` 并循环调用工具：检索工具走 `双语扩展 -> NumPy 精确向量 + BM25/FTS5 -> 中英文分别 RRF -> BGE-Reranker 章节加权（Methods ×1.12 / Results ×1.10 / Abstract ×1.03 / Introduction ×0.88）` 并回填父段落上下文；表格精读、引文统计与 AST 算术结果写入 `ResultStore`；最终按 Token 预算组织证据生成回答，并执行引用角标越界检查与高风险数值 LLM 复核。

---

## 快速开始

### 1. 安装环境

需要 **Python 3.11+**（前端开发构建需 Node.js 18+）：

```bash
git clone https://github.com/yingjun-huang/scholar-agent.git
cd scholar-agent
pip install -e ".[dev]"
cp .env.example .env
```

> Windows PowerShell 可用 `Copy-Item .env.example .env`。

在 `.env` 中配置兼容 OpenAI 接口的模型密钥（默认对接 DeepSeek）：

```env
LLM_MODE=live
LLM_API_KEY=your_deepseek_api_key_here
LLM_BASE_URL=https://api.deepseek.com
LLM_MODEL=deepseek-chat
HF_HUB_OFFLINE=1
```

> 保持默认 `LLM_MODE=offline_mock` 时无需配置 API Key，即可运行全部 40 项离线单元测试。

### 2. 启动服务与前端工作台

```bash
# 启动后端 API（默认端口 8010）
python -m uvicorn scholar_rag.api:app --host 127.0.0.1 --port 8010

# 如需前端开发模式热重载
cd frontend && npm install && npm run dev
```

打开 **`http://127.0.0.1:8010`** 即可访问工作台；接口文档位于 `/docs`，运行状态与存储自检位于 `/api/system/capabilities`。

### 3. 接口调用示例

```bash
# 检查服务状态与索引统计
curl -s http://127.0.0.1:8010/api/system/capabilities

# 发起非流式多步问答（含后置核对与单轮自动修正）
curl -s http://127.0.0.1:8010/api/chat/rag \
  -H "content-type: application/json" \
  -d '{"message":"对比 SAR 与光学影像在浮冰分割中的主要方法与局限","scope":"library"}'
```

流式接口为 `POST /api/chat/rag/stream`，通过 SSE 依次推送工具执行轨迹、流式回答内容及后置核对状态。

---

## 评测结果

完整评测数据见 [`data/eval_report.md`](data/eval_report.md) 与 [`data/eval_chunk_qrels_audit.md`](data/eval_chunk_qrels_audit.md)。

### 1. 离线 4 组检索方案消融实验（48 题全集，无 API 费用）

基于 54 篇中英文论文（1,304 页、7,158 条可检索子切片）构建 48 道科研查询（Dev 24 + Test 24，其中 40 题不含作者/年份提示），通过多路召回合并候选集并结合 DeepSeek 辅助分级（TREC 0/1/2，507 条标注原文短句 100% 逐字校验）：

| 检索方案 | Chunk-Hit@5 (G2 一手) | Chunk-Hit@5 (G>=1) | Chunk-MRR@5 (G2) | Chunk-nDCG@5 | Primary-P@5 | Doc-Hit@5 | No-Hint Doc-Hit@5 | 题均耗时 |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `bm25_only` | 13/48 (27.1%) | 33/48 (68.8%) | 0.1830 | 0.1754 | 7.1% | 25/48 (52.1%) | 19/40 | 176.5 ms |
| `vector_only` | 19/48 (39.6%) | 40/48 (83.3%) | 0.2368 | 0.2463 | 12.5% | 29/48 (60.4%) | 23/40 | 144.2 ms |
| `hybrid_rrf` | 23/48 (47.9%) | 36/48 (75.0%) | 0.3208 | 0.2336 | 14.6% | 41/48 (85.4%) | 33/40 | 164.9 ms |
| **`hybrid_rerank`** | **38/48 (79.2%)** | **47/48 (97.9%)** | **0.6094** | **0.4821** | **30.0%** | **43/48 (89.6%)** | **35/40** | **280.3 ms** |

### 2. 自动化测试与端到端验收（DeepSeek API）

- **单测与前端构建**：后端 `pytest` **40/40 通过**；前端 `eslint`、`tsc -b && vite build` 通过。
- **PDF 原页高亮抽测（跨 17 篇文献 20 个图表/正文样本）**：预存坐标定位 **`20/20`** 命中，PyMuPDF 文本搜索兜底 **`20/20`** 命中。
- **9 类端到端功能验收场景（`S1–S9`）**：**9/9 通过**（覆盖域外正则拒答、模糊问题澄清、多篇平衡对比、多轮缩范围追问、单篇 `Table I` 抽表、库内高被引统计与 AST 精确算术、跨会话偏好召回、非正则编程请求拒答、原文未提及超参拒答）。
- **6 句草稿事实核查测试**：3 句忠实 + 3 句篡改对照测试 **6/6** 识别准确。
- **延迟与 API 消耗统计**：多步 LLM 问答 `P50 = 11.86s / P95 = 15.53s`，DeepSeek 服务端自动前缀缓存命中率 `27.51%`，单轮平均 API 费用 `¥0.0308`（本地 `SqliteLLMCache` 默认关闭）。

### 本地复现命令

```bash
# 1. 运行全部 40 项后端单元测试与接口测试
python -m pytest -v

# 2. 运行离线 4 组检索消融实验
python scripts/run_eval.py --phase offline

# 3. 运行在线端到端验收（需先配置 .env 中 LLM_MODE=live 并启动 8010 服务）
python scripts/run_eval.py --phase live
```

---

## 目录结构

```text
scholar-agent/
├── docs/demo/                     # 实机运行界面与功能演示截图
├── scholar_rag/
│   ├── api.py / container.py      # FastAPI 入口与依赖注入容器
│   ├── api_routers/               # 模块化路由 (papers, chat, writing, system)
│   ├── parsing/                   # 扫描与乱码检测、长表切分、父子分块、插图提取、引文解析
│   ├── storage/                   # SQLite WAL 仓储、Schema 迁移与 FTS5 索引
│   ├── retrieval.py               # 中英文分别召回 RRF + BGE-M3 + BGE-Reranker 混合检索器
│   ├── citation_graph.py          # NetworkX 库内有向引文图谱
│   ├── graph_agent/               # LangGraph 状态图、工具运行时、Skill 加载、ResultStore、输出核对
│   ├── services/                  # 跨会话记忆服务、SSE 事件总线、后台入库 Worker
│   └── providers/                 # 本地 LLM 缓存模块、Token 统计与 GPU 显存保护
├── skills/                        # 4 份任务规范 (SKILL.md)
├── frontend/                      # React 19 + TypeScript + Zustand + Tailwind 前端
├── scripts/
│   ├── build_corpus.py            # 全量 PDF 解析建库与质量统计
│   ├── build_chunk_qrels.py       # 多路召回合并候选集与 48 题切片真值校验
│   └── run_eval.py                # 离线 4 组检索消融 + 在线端到端验收脚本
├── tests/                         # 40 项后端单元测试与接口测试
└── data/                          # 48 题评测集、真值明细与评测报告（本地数据库已忽略）
```

---

## 使用边界与设计取舍

本项目定位为**面向个人与课题组的本地学术文献研读与评测原型**，以下边界属于刻意取舍：

- **单文件 `SQLite + NumPy` 而非独立向量数据库**：当前 7,158 条 1024 维 `float32` 向量常驻内存仅约 `28 MB`，精确矩阵内积耗时 `< 1ms`，避免了嵌入式 Qdrant 的多进程锁冲突与双写漂移；当切片规模增长至 10 万–50 万级或演进为多机多租户部署时，再平滑切换至独立部署的 Qdrant / pgvector HNSW 索引。
- **流式 SSE 与后置修订的权衡**：非流式接口 `/api/chat/rag` 完整执行 `verify -> revise` 单轮自动修正；交互式流式接口 `/api/chat/rag/stream` 为保证首字响应体验，在流结束后运行引用越界与高风险数值复核并追加提示，不回滚已推送文本。
- **数据版权与评测边界**：因原始期刊论文涉及版权，公开仓库不包含原始 PDF、`scholar_rag.db` 数据库与裁剪插图；48 题切片真值集采用多路召回合并候选集 + DeepSeek 辅助分级 + 原文逐字短句校验构建，用于本地检索消融对比，不等同于大规模公开盲测基准。
