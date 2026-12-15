"""Contract-bound progressive SkillLoader for ScholarAgent."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

ALLOWED_SKILLS: frozenset[str] = frozenset(
    {
        "panoramic-survey",
        "comparative-analysis",
        "single-paper-audit",
        "citation-lineage",
    }
)
_SAFE_NAME_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,63}$")


@dataclass(frozen=True)
class SkillContract:
    """Parsed YAML frontmatter binding Skill methodology to runtime Harness limits & synthesis rules."""

    name: str
    version: str
    description: str
    when_to_use: str
    max_tool_rounds: int = 3
    evidence_budget_items: int = 14
    allowed_tools: tuple[str, ...] = ()
    required_before_synthesis: tuple[str, ...] = ()
    synthesis_contract: str = "standard"
    faithfulness_mode: str = "risk_gated_nli"


@dataclass(frozen=True)
class LoadedSkill:
    contract: SkillContract
    body: str
    path: Path


def _parse_list_val(raw: str) -> tuple[str, ...]:
    inner = raw.strip()
    if inner.startswith("[") and inner.endswith("]"):
        inner = inner[1:-1]
    parts = [p.strip().strip('"').strip("'") for p in inner.split(",")]
    return tuple(p for p in parts if p)


def _parse_frontmatter(raw_text: str, source_path: Path) -> tuple[dict[str, str], str]:
    lines = raw_text.splitlines()
    if not lines or lines[0].strip() != "---":
        raise ValueError(f"Skill missing frontmatter opening '---': {source_path}")
    close_idx = None
    for idx in range(1, len(lines)):
        if lines[idx].strip() == "---":
            close_idx = idx
            break
    if close_idx is None:
        raise ValueError(f"Skill missing frontmatter closing '---': {source_path}")

    meta: dict[str, str] = {}
    for line in lines[1:close_idx]:
        s = line.strip()
        if not s or s.startswith("#") or ":" not in s:
            continue
        k, v = s.split(":", 1)
        val = v.strip()
        if (val.startswith('"') and val.endswith('"')) or (val.startswith("'") and val.endswith("'")):
            val = val[1:-1]
        meta[k.strip()] = val
    body = "\n".join(lines[close_idx + 1 :]).strip()
    return meta, body


class SkillLoader:
    """Whitelist-enforced progressive loader for contract-bound academic SKILL.md files."""

    def __init__(
        self,
        skills_dir: Path | str | None = None,
        *,
        allowed_skills: frozenset[str] = ALLOWED_SKILLS,
    ) -> None:
        default_dir = Path(__file__).resolve().parent.parent.parent / "skills"
        self.skills_dir = Path(skills_dir or default_dir).resolve()
        self.allowed_skills = allowed_skills
        self._cache: dict[str, LoadedSkill] = {}

    def validate_name(self, skill_name: str) -> str:
        cleaned = (skill_name or "").strip()
        if not cleaned or "/" in cleaned or "\\" in cleaned or ".." in cleaned or not _SAFE_NAME_RE.match(cleaned):
            raise ValueError(f"Invalid skill_name: {skill_name!r}")
        if cleaned not in self.allowed_skills:
            raise ValueError(f"Skill '{cleaned}' is not in whitelist {sorted(self.allowed_skills)}")
        return cleaned

    def load(self, skill_name: str) -> LoadedSkill:
        name = self.validate_name(skill_name)
        if name in self._cache:
            return self._cache[name]
        skill_file = (self.skills_dir / name / "SKILL.md").resolve()
        if not skill_file.is_relative_to(self.skills_dir) or not skill_file.is_file():
            raise FileNotFoundError(f"Missing skill file: {skill_file}")
        meta, body = _parse_frontmatter(skill_file.read_text(encoding="utf-8"), skill_file)
        if meta.get("name") != name:
            raise ValueError(f"Skill frontmatter name mismatch in {skill_file}: {meta.get('name')!r}")
        contract = SkillContract(
            name=name,
            version=meta.get("version", "1.0"),
            description=meta.get("description", ""),
            when_to_use=meta.get("when_to_use", ""),
            max_tool_rounds=max(1, min(6, int(meta.get("max_tool_rounds") or 3))),
            evidence_budget_items=max(6, min(36, int(meta.get("evidence_budget_items") or 14))),
            allowed_tools=_parse_list_val(meta.get("allowed_tools", "")),
            required_before_synthesis=_parse_list_val(meta.get("required_before_synthesis", "")),
            synthesis_contract=meta.get("synthesis_contract", "standard"),
            faithfulness_mode=meta.get("faithfulness_mode", "risk_gated_nli"),
        )
        loaded = LoadedSkill(contract=contract, body=body, path=skill_file)
        self._cache[name] = loaded
        return loaded

    def list_catalog(self) -> list[dict[str, str]]:
        out: list[dict[str, str]] = []
        for name in sorted(self.allowed_skills):
            try:
                sk = self.load(name)
                out.append(
                    {
                        "name": sk.contract.name,
                        "description": sk.contract.description,
                        "when_to_use": sk.contract.when_to_use,
                    }
                )
            except Exception:
                continue
        return out
