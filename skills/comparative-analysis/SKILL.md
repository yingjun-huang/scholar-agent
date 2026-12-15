---
name: comparative-analysis
version: "1.0"
description: 跨文献、跨传感器或跨模型流派的多侧均衡对比分析
when_to_use: 用户要求对比两种或多种方法/数据源/模型（如 A vs B、对比某几篇文献差异、缩范围继续对比）
max_tool_rounds: 3
evidence_budget_items: 18
allowed_tools: [filter_papers, search_evidence, read_paper_section, inspect_asset, safe_calculate, request_clarification, report_insufficient_data]
required_before_synthesis: [search_evidence]
synthesis_contract: balanced_compare_table
faithfulness_mode: risk_gated_nli
---

# 跨文献均衡对比 Skill（Comparative Analysis）

## 执行规程
1. **分侧配额检索**：严禁把“A 与 B 对比”揉成单次查询；应先用 `filter_papers` 锁定 A 侧与 B 侧代表 `paper_id`，再拆分为多次 `search_evidence(target_paper_ids=...)`，确保每侧均有充分一手依据。
2. **口径并列而非武断排名**：
   - 当用户仅做方法/条件对比（未强迫排名）时，只需用一句话客观交代传感器、分辨率或数据集口径差异，禁止重复说教；
   - 当用户显式追问“哪个精度最高/排名第一”且口径异构时，给出客观条件与指标并列，明确拒绝无条件排名。
3. **输出契约**：先给核心结论摘要，再用 GFM Markdown 表格逐维对比（方法架构、数据源与条件、评价指标、各自局限），所有关键数值后紧跟 `[n]`。
