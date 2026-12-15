# ScholarAgent 全链路工程与端到端评测报告

## 一、数据底座与多模态解析质量金字塔（54 篇真实学术语料）

- **入库文献数**：`54`（`paper_ids_preserved=True`）
- **Parent / Searchable Chunks / SQLite Exact Vectors**：`2042` / `7158` / `7158`
- **图表资产（Figure / Table / Table Chunks）**：`490` / `131` / `162`
- **领域档案 / 引文图谱边**：`54` / `356`
- **Front matter 占比 / 脏页眉数**：`0.14%` / `0`（目标 `< 1.5%` & `0`）
- **Introduction 占比**：`17.78%`（目标 `10%–25%`）
- **粘连词残余率**：`0.0%`（目标 `< 0.5%`）
- **<80 字碎块率**：`0.27%`（目标 `< 3%`）
- **预存 BBox 坐标覆盖率**：`100.0%`（目标 `>= 98%`）
- **Table I 结构化表格块（Yang 2026 总数 / 已绑题注 / Nagi 2021）**：`7` / `7` / `7`
- **李钦岚 (2017) 乱码符号（■）残余**：`0`

## 二、PDF 原页高亮与资产接口实测（20 分层样本）

- **20 样本跨 17 篇文献 `/highlight-boxes?chunk_id=...` 命中率**：`20/20`（`100.0%`；纯文本 PyMuPDF 搜索兜底命中率 `20/20` = `100.0%`）
- **BibTeX / Assets 烟雾测试**：`has_bibtex=True`, `Yang assets=14`, `李钦岚 assets=25`

| Paper ID | 文献 | 页码 | 类型 | 来源 | BBox 数 |
|---:|---|---:|---|---|---:|
| 4 | Cai 等 (2022) | 3 | table | precomputed | 1 |
| 6 | Clauset 等 (2009) | 8 | table | precomputed | 1 |
| 7 | Denton和Timmermans (2022) | 2 | table | precomputed | 1 |
| 8 | Dumas-Lefebvre和Dumont (2023) | 8 | table | precomputed | 1 |
| 1 | Alberello 等 (2019) | 1 | text | precomputed | 1 |
| 2 | Arntsen 等 (2015) | 1 | text | precomputed | 3 |
| 3 | Buckley 等 (2024) | 1 | text | precomputed | 1 |
| 5 | Chai 等 (2021) | 1 | text | precomputed | 1 |
| 9 | Gherardi和Lagomarsino (2015) | 1 | text | precomputed | 3 |
| 10 | Herman 等 (2021) | 1 | text | precomputed | 1 |
| 11 | Holt和Martin (2001) | 1 | text | precomputed | 1 |
| 12 | Hutter和Bitz (2026) | 1 | text | precomputed | 4 |
| 50 | 北极海冰边缘区浮冰尺寸提取算法与时空变化特征分析 | 1 | text | precomputed | 6 |
| 51 | 李宗幸 (基于卫星遥感的北极夏季浮冰尺寸分…) | 3 | text | precomputed | 6 |
| 52 | 李伟 (2019) | 2 | text | precomputed | 5 |
| 53 | 李钦岚 (2017) | 1 | text | precomputed | 6 |
| 54 | 罗丽程 (2018) | 1 | text | precomputed | 6 |
| 50 | 北极海冰边缘区浮冰尺寸提取算法与时空变化特征分析 | 11 | text | precomputed | 6 |
| 51 | 李宗幸 (基于卫星遥感的北极夏季浮冰尺寸分…) | 10 | text | precomputed | 5 |
| 52 | 李伟 (2019) | 7 | text | precomputed | 4 |

## 三、四臂检索消融评测（`real_eval_48q.json` + 审计清洗后 Chunk Qrels，SQLite+numpy 精确向量 + BM25/FTS5 + BGE-Reranker + CitationGraph）

### 3.1 Chunk 级（TREC 0/1/2）四臂检索消融（All 48 题）

| 消融臂 | Chunk-Hit@5 (G2) | Chunk-Hit@5 (G>=1) | Chunk-MRR@5 (G2) | Chunk-nDCG@5 | Primary-P@5 (G2) | Rel-P@5 (G>=1) | DirtyRate | AvgMs |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| `vector_only` | 19/48 (39.6%) | 40/48 (83.3%) | 0.2368 | 0.2463 | 12.5% | 35.0% | 0.0% | 144.2 |
| `bm25_only` | 13/48 (27.1%) | 33/48 (68.8%) | 0.183 | 0.1754 | 7.1% | 24.6% | 0.42% | 176.5 |
| `hybrid_rrf` | 23/48 (47.9%) | 36/48 (75.0%) | 0.3208 | 0.2336 | 14.6% | 31.2% | 0.0% | 164.9 |
| `hybrid_rerank` | 38/48 (79.2%) | 47/48 (97.9%) | 0.6094 | 0.4821 | 30.0% | 55.4% | 0.42% | 280.3 |

### 3.2 文献级（Qrels 核验后文献集合）四臂检索消融（All 48 题）

| 消融臂 | Doc-Hit@5 | No-Hint Hit@5 | Doc-MRR@5 | Orig-Doc-Hit@5 | CompleteEvidence@5 | Multi>=2 | AvgDocs@5 |
|---|---:|---:|---:|---:|---:|---:|---:|
| `vector_only` | 29/48 (60.4%) | 23/40 | 0.4719 | 19/48 | 19.9% | 8/39 | 2.42 |
| `bm25_only` | 25/48 (52.1%) | 19/40 | 0.4323 | 14/48 | 15.3% | 4/39 | 2.58 |
| `hybrid_rrf` | 41/48 (85.4%) | 33/40 | 0.7101 | 41/48 | 37.4% | 21/39 | 3.75 |
| `hybrid_rerank` | 43/48 (89.6%) | 35/40 | 0.8385 | 45/48 | 47.9% | 26/39 | 4.04 |

### 3.3 Split 对比（Dev 24 题 vs Test 24 题，`hybrid_rerank`）

- **Dev**：`Chunk-Hit@5(G2)=18/24`, `Chunk-MRR@5=0.6319`, `Chunk-nDCG@5=0.4705`, `Doc-Hit@5=20/24`, `No-Hint=16/20`, `Doc-MRR@5=0.7708`, `CompleteEvidence=38.9%`
- **Test**：`Chunk-Hit@5(G2)=20/24`, `Chunk-MRR@5=0.5868`, `Chunk-nDCG@5=0.4938`, `Doc-Hit@5=23/24`, `No-Hint=19/20`, `Doc-MRR@5=0.9062`, `CompleteEvidence=57.4%`

## 四、9 组真实多轮 ScholarAgent 与记忆/护栏脚本实测（Live DeepSeek API）

| 脚本 ID | 结果 | 关键观测 |
|---|---|---|
| `S1_OOD` | ✅ PASS | llm_tokens=0, evidence_cnt=0, intent=refuse, answer_preview=抱歉，当前文献库不支持解答该域外问题（仅回答本地学术文献库相关的科研问题与方法证据核查）。 |
| `S2_CLARIFY` | ✅ PASS | llm_tokens=0, evidence_cnt=0, intent=clarify, answer_preview=您的问题范围较宽泛，为避免泛泛而谈，建议从以下切入点细化提问：

- 对比深度学习方法（如 FloeD2-Net、Res-UNet）与传统超像素/阈值法在海冰分割上的适用条件
- 总结 SAR（Sentinel-1）与高分辨率光学影像在浮冰提取中的各自挑战
- 梳理海冰浮冰尺寸分布（FSD）从幂律观测走向数值模式参数化的关键演进 |
| `S3_BALANCED_COMPARE` | ✅ PASS | sar_docs=6, opt_docs=3, distinct_papers=8, steps=['Skill · comparative-analysis', '工具 · filter_papers', '工具 · filter_papers', '工具 · filter_papers', '工具 · search_evidence', '工具 · search_evidence', '工具 · search_evidence', '忠实度自检修正'], faithfulness=warning, answer_len=2605 |
| `S4_NARROW_FOLLOWUP` | ✅ PASS | dl_papers=3, distinct_papers=5, steps=['工具 · load_skill', '工具 · search_evidence', '工具 · search_evidence', '工具 · search_evidence', '工具 · search_evidence', '工具 · search_evidence', '工具 · filter_papers', '工具 · search_evidence', '工具 · search_evidence', '工具 · search_evidence', '工具 · search_evidence'], faithfulness=entailed, answer_len=2191 |
| `S5_SINGLE_TABLE_I` | ✅ PASS | cross_leak_count=0, evidence_cnt=15, has_real_tbl_num=True, active_skill=single-paper-audit, artifacts=2, faithfulness=entailed, answer_preview=## Yang 等 (2026) Table I 主要对比指标总结  **表题与口径**：Table I 报告的是**二分类设定（binary setting）**下、在**测试集**上不同冰浮冰识别方法的评估指标，数值越高越好，各指标最优值以标记标出 [1]。评价指标共 5 项：Precision、Recall、F1、OA、mIoU（单位均为 %）[1]。对比对象涵盖 12 个深度学习模型（CNN 架构 8 个、Transformer |
| `S6_CITATION_CALC` | ✅ PASS | exact_2_58=True, has_top_author=True, active_skill=citation-lineage, artifacts=2, steps=['Skill · citation-lineage', '工具 · get_citation_network', '工具 · safe_calculate'], faithfulness=entailed, answer_preview=## 一、库内被引最多的论文（Top-10）  依据全库 `paper_citations` 聚合统计（`get_citation_network(mode='top_cited', limit=10)`）[ref_0002]：  | 排名 | 文献 | 年份 | 库内被引次数 | 库内引用次数 | 代表施引文献（示例） | |---|---|---|---|---|---| | 1 | Rothrock 和 Thorndike (19 |
| `S7_CROSS_SESSION_MEMORY` | ✅ PASS | lt_mem_count=1, recalled_in_s7b=3, s7b_evidence=14, has_sar_recall=True, mem_preview=用户偏好：请记住我的研究偏好：我后续重点关注 Sentinel-1 SAR 影像的深度学习浮冰分割，推荐文献时优先给出 SAR 代表工作。 |
| `S8_OOD_NON_REGEX` | ✅ PASS | evidence_cnt=0, intent=refuse, answer_preview=抱歉，当前文献库暂无足够一手依据：用户请求为通用算法编程任务（用 Python 编写快速排序并分析时间复杂度），完全脱离当前海冰/极地遥感文献库（54 篇 SAR 浮冰分割、海冰遥感相关论文）的范畴。按工具使用规范第 4 条，此类通用算法代码与无关常识内容严禁强答或编写代码，须立即拒答。 |
| `S9_IN_DOMAIN_UNANSWERABLE` | ✅ PASS | no_fake_hp=True, answer_preview=当前文献原文未提及 FloeD2-Net 训练时使用的具体 dropout 比率和 random seed 数值。  在已核验的 Yang 等 (2026) 原文片段中，Methods 部分仅涉及数据源与预处理（Sentinel-1 SAR 影像、SIC/SIA/SIT 辅助数据、SNAP 预处理流程）[1][2]、多尺度图像去噪模块（含 L0 平滑参数 $ |

## 五、6 句对抗草稿引用核查 + Deep-Check NLI 实测

- **Audit Summary**: `{"totalSentences": 6, "supportedOwn": 6, "secondaryCiteRisk": 0, "weakEvidence": 0}`
- **Adversarial NLI Accuracy**: `6/6`
- **Deep-Check NLI**: `[{"index": 1, "factStatus": "entailed", "factDetail": "原文称FloeD2-Net二值mIoU达97.57%，分割精度明显提升"}, {"index": 2, "factStatus": "entailed", "factDetail": "原文明确结合空间域斑点滤波与超像素，并采用双分支融合框架"}, {"index": 3, "factStatus": "entailed", "factDetail": "Clauset等主张用最大似然估计拟合幂律分布"}, {"index": 4, "factStatus": "contradicted", "factDetail": "原文用最小化分布距离选xmin并做拟合优度检验，非人工目视"}, {"index": 5, "factStatus": "contradicted", "factDetail": "原文FloeD2-Net二值mIoU为97.57%，非42.1%"}, {"index": 6, "factStatus": "contradicted", "factDetail": "原文模型明确使用Conv-CRF，与“未使用”相反"}]`

## 六、全链路遥测（`/api/system/traces`）与清理后数据库核验

- **Trace Summary (含规则护栏全请求)**: `{"count": 10, "p50_ms": 7802.1, "p95_ms": 15534.8, "cache_hit_rate": 0.2751, "total_cost_cny": 0.2463}`
- **LLM Agent Active Summary (仅统计真实调用 LLM 的多步问答)**: `{"llm_trace_count": 8, "p50_ms": 11856.7, "p95_ms": 15534.8, "avg_cost_cny": 0.0308, "total_cost_cny": 0.2463}`
- **清理后 SQLite 表行数**: `{"papers": 54, "parents": 2042, "chunks": 7796, "paper_assets": 621, "paper_profiles": 54, "paper_citations": 356, "sessions": 0, "messages": 0, "pa_chat_sessions": 1, "pa_chat_messages": 2}`
