# ScholarAgent · 可溯源学术文献研读与自检写作 Agent 系统

面向百篇级专业学术 PDF 语料库（基于 **54 篇中英文海冰遥感与数值模式文献、1,304 页真实语料**）构建的本地多模态解析、跨语言混合检索、LangGraph 多节点忠实度自检 Agent 与全栈研读工作台。

- **端到端评测报告**：[`data/eval_report.md`](data/eval_report.md)
- **Chunk 级真值审计**：[`data/eval_chunk_qrels_audit.md`](data/eval_chunk_qrels_audit.md)

---

## 一、系统架构概览

```mermaid
flowchart LR
  PDF["中英文学术 PDF<br/>(54 篇 / 1,304 页)"] --> Parser["多模态解析管线<br/>父子切块 + 三线表安全切分 + BBox"]
  Parser --> DB[("SQLite WAL 单文件底座<br/>7,158 精确向量 + FTS5 + 356 引文边")]
  Query["用户科研提问"] --> Guard["前置护栏 + 跨会话记忆召回"]
  Guard --> Planner["LangGraph Planner<br/>动态加载 SKILL.md 契约"]
  Planner <--> Tools["10 个受控工具<br/>并发信号量 + ResultStore 回读"]
  Tools <--> Retriever["抗语种偏置混合检索<br/>BGE-M3 + BM25/FTS5 + 分池 RRF + Reranker"]
  Retriever <--> DB
  Planner --> Synth["证据首尾重排合成"]
  Synth --> Verify["确定性 + 风险门控 NLI 校验"]
  Verify -->|"冲突/越界"| Revise["自动修订节点"]
  Verify -->|"通过"| UI["React 工作台<br/>PDF 原页 BBox 高亮 / 对比矩阵 / 草稿审计"]
  Revise --> UI
```

### 核心工程设计

1. **零锁单文件多模态存储底座（`scholar_rag/storage/` + `scholar_rag/parsing/`）**
   - 针对百篇级课题组文献库（`7,158 × 1024` `float32` 矩阵仅占 `28 MB`），采用 `SQLite (WAL) + numpy` 精确矩阵内积（`< 1ms`）取代独立向量数据库，消除本地跨进程文件锁冲突与元数据/向量双写漂移。
   - 构建父子双层切块（`2,042` 个 Parent 语义节 + `7,158` 条可检索子切片）、跨切片重复表头的三线表安全切分（提取 `131` 张结构化表格与 `490` 张插图 PNG）、`100.0%` 预存归一化物理页 BBox 坐标，并将文末 `References` 强制 `weight = 0.0` 硬隔离后解析为 `356` 条库内有向引文图谱边。

2. **抗语种偏置跨语言混合检索（`scholar_rag/retrieval.py` + `scholar_rag/citation_graph.py`）**
   - 解决中英混排语料（`91%` 英文期刊 + `9%` 中文学位论文）下中文提问同语种余弦高分垄断问题：采用 `BAAI/bge-m3`（ONNX）精确余弦 + 双语 `BM25 / SQLite FTS5` + **EN/ZH 分语言池独立 RRF** + `BAAI/bge-reranker-base` 交叉编码精排与章节认知角色加权（`Methods ×1.14 / Results ×1.10 / Introduction ×0.88`）。
   - 支持交叉编码阈值门控的 `CitationGraph` 1-Hop 引文扩展，并在单篇锁定或选集模式下强制执行作用域硬隔离（零跨篇泄漏）。

3. **LangGraph 多节点自检 Agent 与 Harness 契约工程（`scholar_rag/graph_agent/`）**
   - 状态图闭环：`guardrail -> planner -> tools -> finalize_evidence -> synthesize -> verify_faithfulness -> revise`。
   - **10 个领域无关结构化工具**：`filter_papers`、`search_evidence`、`read_paper_section`、`inspect_asset`（表格/插图精读）、`get_citation_network`、`safe_calculate`（AST 安全求值禁心算）、`read_result`（`ResultStore` 大产物分页回读）、`load_skill`（4 套声明式 `SKILL.md` 方法论与运行时 `allowed_tools` 权限拦截），以及独占控制工具 `request_clarification` / `report_insufficient_data`。
   - **并发与上下文治理**：CPU/SQLite 只读工具 `asyncio.gather` 并发执行（`Semaphore(4)`）与 GPU 检索互斥（`Semaphore(1)`）、同批混合控制调用拦截、多批次工具消息无损压缩，以及跨会话研究偏好向量记忆召回。

4. **全栈可溯源研读与写作核查工作台（`scholar_rag/api_routers/` + `frontend/`）**
   - **文献库与诊断**：支持本地 PDF 上传、arXiv 链接/编号/`10.48550/arXiv.*` DOI 导入、SSE 异步入库流、PDF 原页 BBox 高亮、图表资产面板与系统遥测 Trace 账本。
   - **溯源对话**：流式展示工具执行轨迹、支持一键开启「排除引言转引」、跨会话记忆管理、点击 `[n]` 直跳 PDF 原页高亮框与导出独立离线 HTML 简报。
   - **写作工作台**：支持多文献自定义维度 **Table-1 横向对比矩阵**、**草稿逐句一手/转引审计 + 二阶对抗 NLI 事实核查**，以及**综述草稿 `[1..K]` 编辑保序重排导出**（GB/T 7714、APA、IEEE、LaTeX）。

---

## 二、目录结构

```text
scholar-rag/
├── scholar_rag/
│   ├── api.py / container.py      # FastAPI 入口与依赖注入容器
│   ├── api_routers/               # 模块化路由 (papers, chat, writing, system)
│   ├── parsing/                   # PDF 健康探针、结构化切表、父子切块、插图提取、引文解析
│   ├── storage/                   # SQLite WAL 仓储、Schema 迁移与增量 FTS5 索引
│   ├── retrieval.py               # 分语言池 RRF + BGE-M3 + BGE-Reranker 混合检索器
│   ├── citation_graph.py          # NetworkX 库内有向引文图谱与受控 1-Hop 扩展
│   ├── graph_agent/               # LangGraph 状态机、10 工具运行时、Skill 契约、ResultStore、忠实度校验
│   ├── services/                  # 跨会话向量记忆服务、SSE 事件总线、后台异步入库 Worker
│   └── providers/                 # SQLite LLM 响应缓存、Token/成本账本与 GPU 显存守卫
├── skills/                        # 4 套声明式科研方法论契约 (SKILL.md)
├── frontend/                      # React 19 + TypeScript + Zustand + Tailwind 工作台
├── scripts/
│   ├── build_corpus.py            # 全量多模态解析建库与数据质量审计
│   ├── build_chunk_qrels.py       # 五源池化 TREC (0/1/2) 切片真值构建与逐字引文校验
│   └── run_eval.py                # 离线四臂消融 + Live 端到端 Agent/高亮/对抗 NLI 评测套件
├── tests/                         # 40 项离线单测与端到端 API 契约测试
└── data/                          # SQLite 知识库、48 题 Qrels 真值集与实测评测报告
```

---

## 三、工程量化评测基线

### 1. 48 题离线四臂检索消融（TREC 0/1/2 切片真值，¥0 API 成本）
基于 48 道真实科研查询（Dev 24 + Test 24，其中 40 题无作者/年份提示），构建五源池化真值集（`209` 条 Grade=2 一手核心切片、`298` 条 Grade=1 辅助切片，`507/507 = 100.0%` 原文逐字引文核验通过，严格剔除全部非点名引言二手转引）：

| 检索方案 | Chunk-Hit@5 (G2 一手) | Chunk-Hit@5 (G>=1) | Chunk-MRR@5 (G2) | Chunk-nDCG@5 | Primary-P@5 | Doc-Hit@5 (核验集) | No-Hint Doc-Hit@5 | 题均耗时 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| `bm25_only` | 13/48 (27.1%) | 33/48 (68.8%) | 0.1830 | 0.1754 | 7.1% | 25/48 (52.1%) | 19/40 | 176.5 ms |
| `vector_only` | 19/48 (39.6%) | 40/48 (83.3%) | 0.2368 | 0.2463 | 12.5% | 29/48 (60.4%) | 23/40 | 144.2 ms |
| `hybrid_rrf` | 23/48 (47.9%) | 36/48 (75.0%) | 0.3208 | 0.2336 | 14.6% | 41/48 (85.4%) | 33/40 | 164.9 ms |
| **`hybrid_rerank`** | **38/48 (79.2%)** | **47/48 (97.9%)** | **0.6094** | **0.4821** | **30.0%** | **43/48 (89.6%)** | **35/40** | **280.3 ms** |

> 冻结测试集 `Test (24 题)` 上，`hybrid_rerank` 取得 `Doc-Hit@5 = 23/24 (95.8%)`、`No-Hint = 19/20 (95.0%)`、`Doc-MRR@5 = 0.9062`、`Chunk-Hit@5(G2) = 20/24 (83.3%)`。

### 2. 端到端 Live 实测与性能账本（DeepSeek API）
- **自动化测试与静态门禁**：后端 `pytest` **40/40 通过**；前端 `eslint`（0 报错 0 警告）、4 项架构契约检查与 `tsc -b && vite build` 全部通过。
- **9 组端到端多轮与边界脚本（`S1–S9`）**：**9/9 全部通过**（涵盖规则护栏、澄清引导、跨 8 篇文献均衡对比并触发忠实度自检修订、多轮追问缩范围、单篇 `Table I` 零跨篇泄漏抽表、引文图谱排行 + AST 精确算术 `2.58`、无关键词提示的跨会话偏好向量召回、非正则通用编程题主动调用 `report_insufficient_data` 拒答、原文未报告超参 `dropout/seed` 零编造拒答）。
- **PDF 原页 BBox 高亮（跨 17 篇文献 20 个图表/正文样本）**：预存 `chunk_id` 坐标命中率 **`20/20 (100.0%)`**，纯文本 PyMuPDF 搜索兜底命中率 **`20/20 (100.0%)`**。
- **6 句对抗草稿审计 + Deep-Check NLI**：正反对抗准确率 **`6/6 (100.0%)`**。
- **延迟、缓存与成本**：全请求 `P50 = 7.80s / P95 = 15.53s`（纯多步 LLM Agent 问答 `P50 = 11.86s / P95 = 15.53s`），Prompt 缓存命中率 **`27.51%`**，多步 Agent 单轮平均 API 成本 **`¥0.0308`**。

---

## 四、快速启动与评测复现

```bash
# 1. 运行全部 40 项后端单测与 API 契约测试
python -m pytest -v

# 2. 启动后端与托管前端工作台（访问 http://127.0.0.1:8010）
python -m uvicorn scholar_rag.api:app --host 127.0.0.1 --port 8010

# 3. 运行离线四臂检索消融评测（¥0 API 费用）
python scripts/run_eval.py --phase offline

# 4. 在线端到端验收（需先在 .env 中配置 LLM_MODE=live 与 LLM_API_KEY，并启动 8010 服务）
python scripts/run_eval.py --phase live
```
