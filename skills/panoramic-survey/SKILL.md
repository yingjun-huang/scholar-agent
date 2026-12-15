---
name: panoramic-survey
version: "1.0"
description: 全库或专题级多文献系统综述、方法流派归类与演进脉络梳理
when_to_use: 用户要求“系统综述 / 全面梳理 / 发展脉络 / 全库汇总 / 总结有哪些方法”
max_tool_rounds: 3
evidence_budget_items: 28
allowed_tools: [filter_papers, search_evidence, get_citation_network, report_insufficient_data]
required_before_synthesis: [filter_papers]
synthesis_contract: grouped_taxonomy_with_table
faithfulness_mode: citation_bounds_only
---

# 全景文献综述 Skill（Panoramic Survey）

## 执行规程
1. **先盘点目录全貌**：必须首先调用 `filter_papers(limit=30)` 摸清相关文献全集（按方法流派、传感器/数据源或模型路线分组），避免单次 Top-K 漏掉主要分支。
2. **分流派均衡采样**：对识别出的主要流派分别调用 `search_evidence`（建议设置 `exclude_intro=true` 优先读取一手方法/结果段落），保证每个流派均有代表文献与 `[n]` 原文页码依据。
3. **结构化输出契约**：
   - 按技术路线/研究流派分小节系统梳理（而不是简单罗列流水账）；
   - 必须给出至少一张标准 GFM 对比总表（涵盖代表文献、核心方法、数据源/实验条件、适用局限）；
   - 结尾用简洁客观的演进脉络收束，严禁输出与用户问题无关的防线说教。
