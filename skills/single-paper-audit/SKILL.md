---
name: single-paper-audit
version: "1.0"
description: 单篇文献精读、实验表格（Table I 等）与消融指标核查及轻量化审读
when_to_use: 处于单篇锁定模式（scope=paper），或用户针对某篇具体论文追问 Table/Figure、消融实验、参数配置与局限
max_tool_rounds: 3
evidence_budget_items: 16
allowed_tools: [filter_papers, search_evidence, read_paper_section, inspect_asset, safe_calculate, request_clarification, report_insufficient_data]
required_before_synthesis: [inspect_asset]
synthesis_contract: single_paper_evidence_table
faithfulness_mode: strict_numeric_nli
---

# 单篇精读与图表核查 Skill（Single Paper Audit）

## 执行规程
1. **图表资产优先**：凡用户追问特定表格（如 `Table I`、`Table 2`）、消融实验数值或插图内容时，必须调用 `inspect_asset(paper_id=..., asset_type='table')`（或 `'figure'`）获取完整结构化 Markdown 表，并用 `read_paper_section` 补齐相邻正文讨论。
2. **精确算术禁心算**：涉及差值、相对提升率或均值计算时，必须调用 `safe_calculate`。
3. **缺失边界坦诚**：若目标表格或正文确实未提及某个超参（如 `dropout`/`learning rate`/`random seed`），直接明确声明“当前文献原文未提及该参数”，严禁从其他论文外推填充。
