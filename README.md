# ScholarAgent

面向百篇级本地学术 PDF 文献库（当前内置评测语料为 **54 篇中英文海冰遥感与数值模式文献、1,304 页**）的多模态解析、跨语种混合检索、LangGraph 多步问答与前后端研读工作台。

- **端到端评测报告**：[`data/eval_report.md`](data/eval_report.md)
- **切片级评测真值明细**：[`data/eval_chunk_qrels_audit.md`](data/eval_chunk_qrels_audit.md)

---

## 一、系统架构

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

### 核心实现

1. **文档解析与单文件向量存储（`scholar_rag/parsing/` + `scholar_rag/storage/`）**
   - 针对百篇级个人/课题组文献库（`7,158 × 1024` `float32` 向量矩阵约 `28 MB`），用单文件 `SQLite (WAL) + NumPy` 内存精确余弦检索替代本地嵌入式 Qdrant，避免多进程文件锁冲突与元数据/向量双写不一致（向量内积 `< 1ms`，含 BGE-M3 编码与重排的端到端检索均耗约 `280ms`）。
   - 按页检测扫描页与乱码页并按需调用 `RapidOCR`；构建父子双层分块（`2,042` 个父段落 / `7,158` 条可检索子切片）、长表格按行切分并自动重复表头（提取 `131` 张结构化表格与 `490` 张插图）、预存归一化物理页 BBox 坐标；文末 `References` 权重置 `0.0` 不参与检索，单独解析为 `356` 条库内有向引文边。

2. **跨语种混合检索与重排（`scholar_rag/retrieval.py` + `scholar_rag/citation_graph.py`）**
   - 针对中英混排语料（49 篇英文期刊 + 5 篇中文长篇学位论文）下中文提问易被中文综述占满前排的问题，实现「双语查询扩展 + `BAAI/bge-m3` 向量 + `jieba/BM25` 与 SQLite `FTS5` 检索 + 中英文分别召回后做 RRF 融合 + `BAAI/bge-reranker-base` 交叉重排」，并按章节调整权重（`Methods ×1.12`、`Results ×1.10`、`Abstract ×1.03`、`Introduction ×0.88`）及限制单篇召回条数。
   - 支持基于引文图谱的 1-Hop 邻居扩展（仅在跨篇探索场景下，当重排分数高于阈值时才加入结果；单篇或限定文献篮模式下禁用）。

3. **LangGraph 工作流编排与输出核对（`scholar_rag/graph_agent/`）**
   - 基于 LangGraph 编排状态图：非流式接口走完整闭环（`guardrail -> planner <-> tools -> finalize_evidence -> synthesize -> verify_faithfulness -> revise`），流式 SSE 接口在完成证据准备后直接流式生成并附带后置核对提示。
   - 封装 10 个工具：`filter_papers`、`search_evidence`、`read_paper_section`、`inspect_asset`、`get_citation_network`、`safe_calculate`（AST 安全算术求值）、`read_result`（从 `ResultStore` 分页读取大输出）、`load_skill`（按需加载 4 份 `SKILL.md` 并校验 `allowed_tools` 白名单），以及需要独立调用的澄清与拒答工具 `request_clarification` / `report_insufficient_data`。
   - 并发与上下文控制：通过 `asyncio.Semaphore` 实现只读工具并发（`sem=4`）与本地 GPU 检索串行（`sem=1`，遇 OOM 自动减小 Batch 或回退 CPU），配合跨会话偏好记忆召回、证据首尾重排、引用角标越界检查与高风险数值 LLM 复核。

4. **全栈研读工作台（`scholar_rag/api_routers/` + `frontend/`）**
   - **文献库管理**：支持本地 PDF 上传、arXiv 链接/编号/DOI 导入、SSE 异步入库进度、PDF 原页高亮定位与图表资产查看。
   - **溯源问答**：流式展示工具执行步骤、支持勾选「排除引言转引」、点击 `[n]` 跳转 PDF 原页高亮、导出离线 HTML 简报。
   - **写作辅助**：支持多篇文献自定义维度对比表、草稿逐句一手/转引核查与 LLM 事实复核、以及综述引文 `[1..K]` 编号重排导出（GB/T 7714、APA、IEEE、LaTeX）。

---

## 二、界面与功能演示

### 1. 文献库管理与筛选工作台
54 篇中英文学术文献与期刊/主题标签、状态筛选及单篇入口：

![文献库工作台](docs/demo/01_library_workbench.png)

### 2. LangGraph 多步对比问答与引用核对
自动加载 `comparative-analysis` Skill 并拆解多路检索，输出 Markdown 对比表、可比性口径说明、执行统计（服务端前缀缓存命中/耗时/费用/核对状态）与标注章节来源的原文证据：

![溯源对话对比表与引用核对](docs/demo/02_chat_agent_trace.png)

### 3. PDF 原页预存 BBox 高亮定位
点击正文 `[1]` 引用角标直跳对应 PDF 物理页（双栏排版第 6 页），并叠加黄色预存 BBox 坐标框精准标出支撑段落，支持 BibTeX 复制与图表资产查看：

![PDF 原页 BBox 精准高亮](docs/demo/03_pdf_bbox_highlight.png)

### 4. 四维文献对比矩阵抽取
针对多篇选定论文结构化抽取「数据源与分辨率、核心方法与流程、统计/评价口径、验证与局限」四维对比表，每个单元格附带可点击直跳原文的页码按钮并支持 Markdown/CSV 导出：

![文献对比矩阵](docs/demo/04_writing_matrix.png)

### 5. 草稿逐句一手支撑与 LLM 事实冲突检测
针对科研草稿逐句区分「一手正文支撑 / 疑似引言转引风险 / 证据偏弱」，并通过 LLM 二次事实核对识别数值或结论一致（`entailed`）与篡改冲突（`contradicted`）：

![草稿引用核查与事实冲突检测](docs/demo/05_writing_audit.png)

---

## 三、目录结构

```text
scholar-rag/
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
├── docs/demo/                     # 实机运行界面与功能演示截图
├── scripts/
│   ├── build_corpus.py            # 全量 PDF 解析建库与质量统计
│   ├── build_chunk_qrels.py       # 多路召回合并候选集与 48 题切片真值校验
│   └── run_eval.py                # 离线 4 组检索消融 + 在线端到端验收脚本
├── tests/                         # 40 项后端单元测试与接口测试
└── data/                          # 48 题评测集、真值明细与评测报告（数据库已忽略）
```

---

## 四、评测结果

### 1. 离线 4 组检索方案消融实验（48 题全集，无 API 费用）
基于 48 道科研查询（Dev 24 + Test 24，其中 40 题不含作者/年份提示），通过多路召回合并候选集并结合 DeepSeek 辅助分级（TREC 0/1/2，507 条标注原文短句 100% 逐字校验）构建切片级评测集：

| 检索方案 | Chunk-Hit@5 (G2 一手) | Chunk-Hit@5 (G>=1) | Chunk-MRR@5 (G2) | Chunk-nDCG@5 | Primary-P@5 | Doc-Hit@5 | No-Hint Doc-Hit@5 | 题均耗时 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| `bm25_only` | 13/48 (27.1%) | 33/48 (68.8%) | 0.1830 | 0.1754 | 7.1% | 25/48 (52.1%) | 19/40 | 176.5 ms |
| `vector_only` | 19/48 (39.6%) | 40/48 (83.3%) | 0.2368 | 0.2463 | 12.5% | 29/48 (60.4%) | 23/40 | 144.2 ms |
| `hybrid_rrf` | 23/48 (47.9%) | 36/48 (75.0%) | 0.3208 | 0.2336 | 14.6% | 41/48 (85.4%) | 33/40 | 164.9 ms |
| **`hybrid_rerank`** | **38/48 (79.2%)** | **47/48 (97.9%)** | **0.6094** | **0.4821** | **30.0%** | **43/48 (89.6%)** | **35/40** | **280.3 ms** |

### 2. 自动化测试与端到端验收（DeepSeek API）
- **单测与前端构建**：后端 `pytest` **40/40 通过**；前端 `eslint`、`tsc -b && vite build` 通过。
- **PDF 原页高亮抽测（跨 17 篇文献 20 个图表/正文样本）**：预存坐标定位 **`20/20`** 命中，纯文本搜索兜底 **`20/20`** 命中。
- **9 类端到端功能验收场景（`S1–S9`）**：**9/9 通过**（覆盖域外正则拒答、模糊问题澄清、多篇平衡对比、多轮缩范围追问、单篇 `Table I` 抽表、库内高被引统计与 AST 精确算术、跨会话偏好召回、非正则编程请求拒答、原文未提及超参拒答）。
- **6 句草稿事实核查测试**：3 句忠实 + 3 句篡改对照测试 **6/6** 识别准确。
- **延迟与 API 消耗统计**：多步 LLM 问答 `P50 = 11.86s / P95 = 15.53s`，DeepSeek 服务端自动前缀缓存命中率 `27.51%`，单轮平均 API 费用 `¥0.0308`（本地 `SqliteLLMCache` 默认关闭）。

---

## 五、快速启动与评测复现

```bash
# 1. 运行全部 40 项后端单测与接口测试
python -m pytest -v

# 2. 启动后端与前端工作台（访问 http://127.0.0.1:8010）
python -m uvicorn scholar_rag.api:app --host 127.0.0.1 --port 8010

# 3. 运行离线 4 组检索消融实验
python scripts/run_eval.py --phase offline

# 4. 在线端到端验收（需先在 .env 中配置 LLM_MODE=live 与 LLM_API_KEY，并启动 8010 服务）
python scripts/run_eval.py --phase live
```
