"""Standalone editorial HTML research brief renderer modeled on dsh-kb-rag answer pages."""

from __future__ import annotations

import html
import json
import re
from typing import Any


def _inline_md(text: str) -> str:
    esc = html.escape(text)
    esc = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", esc)
    esc = re.sub(r"`([^`]+?)`", r"<code>\1</code>", esc)
    esc = re.sub(r"\[(\d+)\]", r'<a class="cite-pill" href="#ref-\1">[\1]</a>', esc)
    return esc


def markdown_to_clean_html(md_text: str) -> str:
    lines = md_text.splitlines()
    out: list[str] = []
    i = 0
    while i < len(lines):
        ln = lines[i].strip()
        if not ln:
            i += 1
            continue
        if ln.startswith("### "):
            out.append(f"<h3>{_inline_md(ln[4:])}</h3>")
            i += 1
            continue
        if ln.startswith("## "):
            out.append(f"<h2>{_inline_md(ln[3:])}</h2>")
            i += 1
            continue
        if ln.startswith("> "):
            quote_lines = []
            while i < len(lines) and lines[i].strip().startswith("> "):
                quote_lines.append(_inline_md(lines[i].strip()[2:]))
                i += 1
            out.append(f'<blockquote class="callout">{"<br/>".join(quote_lines)}</blockquote>')
            continue
        if "|" in ln and i + 1 < len(lines) and re.match(r"^\|?\s*[:\-| ]+\s*\|?$", lines[i + 1].strip()):
            header_cells = [c.strip() for c in ln.strip("|").split("|")]
            i += 2
            rows: list[list[str]] = []
            while i < len(lines) and "|" in lines[i].strip():
                row_raw = lines[i].strip().strip("|")
                cells = [c.replace("\\|", "|").strip() for c in re.split(r"(?<!\\)\|", row_raw)]
                rows.append(cells)
                i += 1
            th_html = "".join(f"<th>{_inline_md(c)}</th>" for c in header_cells)
            tr_html = "".join(
                "<tr>" + "".join(f"<td>{_inline_md(c)}</td>" for c in r) + "</tr>"
                for r in rows
            )
            out.append(
                f'<div class="table-wrap"><table><thead><tr>{th_html}</tr></thead><tbody>{tr_html}</tbody></table></div>'
            )
            continue
        if re.match(r"^(?:-|\d+\.)\s+", ln):
            is_ol = bool(re.match(r"^\d+\.\s+", ln))
            tag = "ol" if is_ol else "ul"
            items: list[str] = []
            while i < len(lines):
                cur = lines[i].strip()
                if not cur:
                    break
                if re.match(r"^(?:-|\d+\.)\s+", cur):
                    stripped = re.sub(r"^(?:-|\d+\.)\s+", "", cur)
                    items.append(f"<li>{_inline_md(stripped)}</li>")
                    i += 1
                elif items and lines[i].startswith("  "):
                    items[-1] = items[-1][:-5] + "<br/>" + _inline_md(cur) + "</li>"
                    i += 1
                else:
                    break
            out.append(f"<{tag}>{''.join(items)}</{tag}>")
            continue

        out.append(f"<p>{_inline_md(ln)}</p>")
        i += 1
    return "\n".join(out)


def render_standalone_html_report(msg: dict[str, Any]) -> str:
    if not msg.get("exportable"):
        raise ValueError("当前状态不允许导出独立科研简报（仅校验通过的问答或对比结果支持导出）。")

    query = html.escape(msg["query_text"])
    state = html.escape(msg["state"])
    created_at = html.escape(msg.get("created_at", ""))
    latency_ms = int(msg.get("latency_ms", 0))
    scope = msg.get("scope") or {}
    scope_label = html.escape(scope.get("category_label", "全部文献"))
    scoped_count = int(scope.get("scoped_paper_count", 0))
    citations: list[dict[str, Any]] = msg.get("citations") or []
    comparability = msg.get("comparability") or {}
    warnings = list(msg.get("validation_warnings") or [])
    if msg.get("table_warning"):
        warnings.append("本回答引用了实验表格或图题注片段；由于学术三线表结构复杂，关键数值请对照下方原文片段或 PDF 原页核验。")

    body_html = markdown_to_clean_html(msg["answer_md"])

    comp_banner = ""
    if state == "COMPARE" and comparability:
        is_comp = comparability.get("comparable", True)
        cls = "banner-ok" if is_comp else "banner-warn"
        title = "可比性预检：条件一致" if is_comp else "可比性红线提醒：禁止直接排名"
        reason = html.escape(str(comparability.get("reason", "")))
        comp_banner = f'<div class="banner {cls}"><strong>{title}</strong><p>{reason}</p></div>'

    warn_html = ""
    if warnings:
        li = "".join(f"<li>{html.escape(w)}</li>" for w in warnings)
        warn_html = f'<section id="sec-warnings" class="warn-box"><h2>02 核验与自检提示</h2><ul>{li}</ul></section>'

    refs_html_items: list[str] = []
    for c in citations:
        idx = int(c["index"])
        pg_lbl = html.escape(c.get("page_label") or f"PDF 第 {int(c['page_num'])} 页")
        sec = f" · §{html.escape(c['section'])}" if c.get("section") else ""
        role_badge = (
            f'<span class="role-badge {"role-intro" if c.get("section") == "Introduction" else ""}">{html.escape(c["section_role"])}</span>'
            if c.get("section_role")
            else ""
        )
        doi_html = (
            f' · <span class="doi-tag">DOI {html.escape(c["doi"])}</span>' if c.get("doi") else ""
        )
        tag = '<span class="tag-table">含图表/表格</span>' if c.get("is_caption_or_table") else ""

        cited_refs = c.get("cited_refs") or []
        cites_sub = ""
        if cited_refs:
            cr_lis = "".join(
                f'<li><span class="lib-badge {"lib-in" if cr.get("in_library") else "lib-out"}">'
                f'{"库内 · " + html.escape(cr.get("lib_short_label", "")) if cr.get("in_library") else "库外"}'
                f'</span><strong>[{html.escape(str(cr.get("label") or ("Ref " + str(int(cr.get("n", 0))))))}]</strong> {html.escape(cr["text"])}</li>'
                for cr in cited_refs
            )
            cites_sub = f'<div class="sub-cites"><div class="sub-cites-title">↳ 段落引文关联</div><ul>{cr_lis}</ul></div>'

        refs_html_items.append(
            f"""
            <article id="ref-{idx}" class="ref-card">
              <div class="ref-head">
                <span class="ref-num">[{idx}]</span>
                <strong>{html.escape(c['short_label'])}</strong>
                {role_badge}
                <span class="ref-meta">{pg_lbl}{sec}{doi_html} · {html.escape(c.get('category_label', ''))}</span>
                {tag}
              </div>
              <div class="ref-title">{html.escape(c.get('title', ''))}</div>
              <blockquote class="ref-snippet">{html.escape(c.get('text', ''))}</blockquote>
              {cites_sub}
            </article>
            """
        )

    raw_md_js = json.dumps(msg["answer_md"], ensure_ascii=False).replace("</", "<\\/")

    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>{query} · ScholarRAG 科研简报</title>
  <style>
    :root {{
      color-scheme: light;
      --bg: #e7e1d5;
      --paper: #fbf9f4;
      --card: #fffdf8;
      --hover: #f5f1e7;
      --ink: #191c1e;
      --ink-2: #3b4144;
      --muted: #757065;
      --line: #ddd5c6;
      --line-2: #ece6d9;
      --accent: #1f5fa8;
      --tint: #e8eff7;
      --warn-bg: #fcf6e8;
      --warn-border: #a9832f;
      --serif: "Times New Roman", Times, "Microsoft YaHei", "PingFang SC", serif;
      --mono: Consolas, "Courier New", "Microsoft YaHei", monospace;
    }}
    [data-theme="night"] {{
      color-scheme: dark;
      --bg: #0c0e0c;
      --paper: #151713;
      --card: #1a1c17;
      --hover: #1f221c;
      --ink: #f0eadb;
      --ink-2: #cfc7b5;
      --muted: #98907f;
      --line: #2b2e27;
      --line-2: #232620;
      --accent: #83c7b2;
      --tint: #1c2a24;
      --warn-bg: #231f14;
      --warn-border: #d4ac64;
    }}
    * {{ box-sizing: border-box; }}
    html {{ scroll-behavior: smooth; }}
    body {{
      margin: 0; background: var(--bg); color: var(--ink);
      font: 15.5px/1.75 var(--serif); -webkit-font-smoothing: antialiased;
    }}
    .progress {{ position: fixed; inset: 0 0 auto 0; height: 2px; z-index: 60; pointer-events: none; }}
    .progress i {{ display: block; height: 100%; width: 0; background: var(--accent); transition: width .1s linear; }}
    .sheet {{
      max-width: 1120px; margin: 40px auto 64px; background: var(--paper);
      border: 1px solid var(--line); box-shadow: 0 40px 90px -60px rgba(45, 38, 24, .55);
      padding: 36px 54px 44px;
    }}
    .rail {{
      display: flex; justify-content: space-between; align-items: center; gap: 16px; flex-wrap: wrap;
      font: 10.5px/1.4 var(--mono); letter-spacing: .14em; text-transform: uppercase; color: var(--muted);
      border-bottom: 1px solid var(--line); padding-bottom: 12px;
    }}
    .brand {{ display: flex; align-items: center; gap: 10px; }}
    .mark {{
      display: inline-grid; place-items: center; width: 20px; height: 20px; border-radius: 3px;
      background: var(--accent); color: var(--paper); font: 700 11px/1 var(--serif);
    }}
    .rail-right {{ display: flex; gap: 8px; flex-wrap: wrap; }}
    .iconbtn {{
      border: 1px solid var(--line); background: var(--card); color: var(--muted);
      font: 11px var(--mono); padding: 5px 10px; border-radius: 7px; cursor: pointer;
    }}
    .iconbtn:hover {{ color: var(--accent); border-color: var(--accent); }}
    .hero {{ padding: 26px 0 20px; border-bottom: 1px solid var(--line-2); }}
    .eyebrow {{ margin: 0; font: 10.5px var(--mono); letter-spacing: .18em; text-transform: uppercase; color: var(--accent); }}
    h1 {{ font-family: var(--serif); font-weight: 600; font-size: clamp(24px, 3.6vw, 38px); line-height: 1.18; margin: 12px 0; }}
    .chips {{ display: flex; flex-wrap: wrap; gap: 8px; margin-top: 14px; }}
    .chip {{
      font: 10.5px var(--mono); color: var(--muted); border: 1px solid var(--line);
      border-radius: 999px; padding: 3px 10px; background: var(--card);
    }}
    .chip.accent {{ color: var(--accent); border-color: var(--accent); background: var(--tint); }}
    .layout {{ display: grid; grid-template-columns: 176px minmax(0, 1fr); gap: 46px; margin-top: 28px; }}
    aside {{ position: sticky; top: 24px; align-self: start; }}
    .aside-label {{ margin: 0 0 10px; font: 10px var(--mono); letter-spacing: .16em; text-transform: uppercase; color: var(--muted); }}
    .toc {{ display: flex; flex-direction: column; border-top: 1px solid var(--line-2); }}
    .toc a {{
      display: block; padding: 7px 0 7px 8px; border-bottom: 1px solid var(--line-2);
      border-left: 2px solid transparent; color: var(--ink-2); font-size: 13px; text-decoration: none;
    }}
    .toc a:hover {{ color: var(--accent); border-left-color: var(--accent); }}
    .aside-meta {{ margin-top: 16px; font: 11px/1.7 var(--mono); color: var(--muted); }}
    .banner {{ padding: 12px 16px; border-radius: 6px; margin-bottom: 20px; border-left: 3px solid; }}
    .banner p {{ margin: 4px 0 0; font-size: 14px; }}
    .banner-warn {{ background: var(--warn-bg); border-color: var(--warn-border); }}
    .banner-ok {{ background: var(--tint); border-color: var(--accent); }}
    h2 {{ font-size: 18px; margin: 26px 0 12px; padding-bottom: 6px; border-bottom: 1px solid var(--line); }}
    h3 {{ font-size: 16px; margin: 18px 0 8px; }}
    .callout {{
      margin: 12px 0; padding: 10px 14px; background: var(--warn-bg);
      border-left: 3px solid var(--warn-border); font-size: 14px;
    }}
    .table-wrap {{ overflow-x: auto; margin: 16px 0; }}
    table {{ width: 100%; border-collapse: collapse; font-size: 13.5px; background: var(--card); }}
    th, td {{ border: 1px solid var(--line); padding: 9px 11px; text-align: left; vertical-align: top; }}
    th {{ background: var(--hover); font-weight: 700; }}
    .cite-pill {{
      display: inline-block; padding: 0 5px; margin: 0 1px; border-radius: 4px;
      background: var(--tint); color: var(--accent); font: 700 11.5px var(--mono); text-decoration: none;
    }}
    .warn-box {{ margin-top: 24px; padding: 12px 16px; background: var(--warn-bg); border: 1px solid var(--warn-border); border-radius: 6px; }}
    .warn-box h2 {{ border-bottom: 0; margin-top: 0; font-size: 15px; }}
    .ref-card {{ padding: 14px 16px; border: 1px solid var(--line); background: var(--card); border-radius: 8px; margin-bottom: 12px; }}
    .ref-head {{ display: flex; flex-wrap: wrap; gap: 8px; align-items: center; font-size: 14px; }}
    .ref-num {{ color: var(--accent); font: 700 13px var(--mono); }}
    .ref-meta {{ color: var(--muted); font: 11.5px var(--mono); }}
    .doi-tag {{ color: var(--accent); }}
    .role-badge {{ font: 700 10px var(--mono); padding: 1px 6px; border-radius: 4px; background: var(--tint); color: var(--accent); border: 1px solid var(--line); }}
    .role-badge.role-intro {{ background: var(--warn-bg); color: #a9832f; border-color: var(--warn-border); }}
    .tag-table {{ font: 10.5px var(--mono); padding: 1px 6px; border-radius: 4px; background: var(--warn-bg); border: 1px solid var(--warn-border); }}
    .ref-title {{ font-size: 13px; color: var(--ink-2); margin: 4px 0 8px; font-weight: 600; }}
    .ref-snippet {{
      margin: 0; padding: 10px 12px; background: var(--paper); border-left: 2px solid var(--line);
      font-size: 13px; color: var(--ink-2); white-space: pre-wrap;
    }}
    .sub-cites {{ margin-top: 10px; padding-top: 8px; border-top: 1px dashed var(--line); }}
    .sub-cites-title {{ font: 11px var(--mono); color: var(--muted); margin-bottom: 5px; }}
    .sub-cites ul {{ margin: 0; padding-left: 16px; font-size: 12.5px; color: var(--ink-2); }}
    .lib-badge {{ display: inline-block; font: 700 10px var(--mono); padding: 1px 5px; border-radius: 3px; margin-right: 5px; }}
    .lib-in {{ background: var(--tint); color: var(--accent); border: 1px solid var(--accent); }}
    .lib-out {{ background: var(--hover); color: var(--muted); border: 1px solid var(--line); }}
    footer {{ margin-top: 30px; padding-top: 14px; border-top: 1px solid var(--line); font: 11px var(--mono); color: var(--muted); }}
    @media print {{
      body {{ background: #fff; }}
      .sheet {{ margin: 0; border: 0; box-shadow: none; padding: 0; max-width: none; }}
      .layout {{ display: block; }}
      aside, .rail-right, .progress {{ display: none; }}
    }}
    @media (max-width: 820px) {{
      .sheet {{ margin: 0; padding: 20px 16px; }}
      .layout {{ grid-template-columns: 1fr; gap: 20px; }}
      aside {{ position: static; }}
    }}
  </style>
</head>
<body>
  <div class="progress"><i id="prog-bar"></i></div>
  <div class="sheet">
    <header class="rail">
      <div class="brand">
        <span class="mark">S</span>
        <span><b>SCHOLARRAG</b> · TRACEABLE RESEARCH BRIEF</span>
      </div>
      <div class="rail-right">
        <button class="iconbtn" onclick="copyMarkdown()">复制 Markdown</button>
        <button class="iconbtn" onclick="window.print()">打印 / PDF</button>
        <button class="iconbtn" onclick="toggleTheme()">◐ 纸张 / 夜间</button>
      </div>
    </header>

    <section class="hero">
      <p class="eyebrow">LITERATURE QUERY &amp; COMPARISON · {state}</p>
      <h1>{query}</h1>
      <div class="chips">
        <span class="chip accent">检索范围：{scope_label}（{scoped_count} 篇）</span>
        <span class="chip">命中证据：{len(citations)} 条</span>
        <span class="chip">耗时：{latency_ms} ms</span>
      </div>
    </section>

    <div class="layout">
      <aside>
        <p class="aside-label">REPORT OUTLINE</p>
        <nav class="toc">
          <a href="#sec-answer">01 分析与对比结论</a>
          {"<a href='#sec-warnings'>02 核验与自检提示</a>" if warnings else ""}
          <a href="#sec-refs">03 内嵌原文出处 ({len(citations)})</a>
        </nav>
        <div class="aside-meta">
          <div>MODE: {state}</div>
          <div>DATE: {created_at}</div>
          <div>PORTABLE: NO LOCAL LINKS</div>
        </div>
      </aside>

      <main>
        {comp_banner}
        <section id="sec-answer">
          <h2>01 分析与对比结论</h2>
          {body_html}
        </section>
        {warn_html}
        <section id="sec-refs">
          <h2>03 内嵌原文出处（含段落引文关联）</h2>
          {''.join(refs_html_items)}
        </section>
      </main>
    </div>

    <footer>
      SCHOLARRAG · OFFLINE SELF-CONTAINED ARCHIVE · 所有引用均已内嵌原文片段与物理 PDF 页码，支持独立邮件分享与打印归档。
    </footer>
  </div>

  <script>
    const RAW_MD = {raw_md_js};
    function copyMarkdown() {{
      navigator.clipboard.writeText(RAW_MD).then(() => alert('已复制 Markdown 内容到剪贴板'));
    }}
    function toggleTheme() {{
      const root = document.documentElement;
      root.setAttribute('data-theme', root.getAttribute('data-theme') === 'night' ? '' : 'night');
    }}
    window.addEventListener('scroll', () => {{
      const h = document.documentElement.scrollHeight - window.innerHeight;
      const pct = h > 0 ? Math.min(100, (window.scrollY / h) * 100) : 0;
      document.getElementById('prog-bar').style.width = pct + '%';
    }});
  </script>
</body>
</html>
"""
