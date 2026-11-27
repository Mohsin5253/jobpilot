"""The agent skills (.claude/skills/*/SKILL.md) stay true to the code: every agent in the graph has one, each is a
valid skill file, and every file path and code identifier a skill names still exists. A rename that would leave a
skill pointing at nothing fails here instead of misleading whoever reads it next."""

import re
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
SKILLS = REPO / ".claude" / "skills"
ROOTS = [REPO, REPO / "backend", REPO / "frontend"]
# Graph agents and the skill that documents them (the approval gate and Dispatch share one).
AGENT_SKILL = {"approval": "agent-dispatch", "dispatch": "agent-dispatch"}


def skill_files() -> list[Path]:
    return sorted(SKILLS.glob("*/SKILL.md"))


def frontmatter(text: str) -> dict[str, str]:
    m = re.match(r"---\n(.*?)\n---\n", text, re.S)
    assert m, "a skill starts with --- frontmatter ---"
    return dict(line.split(": ", 1) for line in m.group(1).splitlines() if ": " in line)


def test_every_agent_in_the_graph_has_a_skill():
    from app.agents.graph import AGENTS

    names = {p.parent.name for p in skill_files()}
    wanted = {AGENT_SKILL.get(a, f"agent-{a}") for a in AGENTS} | {"agent-pilot", "jobpilot"}
    assert wanted <= names, f"missing skills: {sorted(wanted - names)}"


@pytest.mark.parametrize("path", skill_files(), ids=lambda p: p.parent.name)
def test_skill_is_valid_and_names_only_real_things(path: Path):
    text = path.read_text()
    meta = frontmatter(text)
    assert meta.get("name") == path.parent.name
    assert 40 <= len(meta.get("description", "")) <= 1024

    code_text = "\n".join(p.read_text(errors="ignore") for root in ("backend/app", "backend/evals", "backend/scripts", "frontend/components", "frontend/lib", "frontend/app") for p in (REPO / root).rglob("*") if p.suffix in (".py", ".ts", ".tsx"))
    code_text += "\n".join(p.read_text(errors="ignore") for p in [REPO / "render.yaml", REPO / "backend" / "app" / "config.py"])

    missing_paths, missing_names = [], []
    for token in re.findall(r"`([^`\n]+)`", text):
        token = token.strip()
        if token.startswith(("/", "uv ", "npm ", "POST ", "GET ")) or " " in token:
            continue  # API routes and commands
        if "/" in token and re.search(r"\.(py|tsx?|md|json|jsonl|ya?ml)$|/$", token):
            if not any(list(root.glob(token)) for root in ROOTS):
                missing_paths.append(token)
        elif re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*(\(\))?", token) and "_" in token:
            name = token.removesuffix("()")
            if not re.search(rf"\b{re.escape(name)}\b", code_text, re.I if name.isupper() else 0):
                missing_names.append(name)
    assert not missing_paths, f"{path.parent.name} names files that don't exist: {missing_paths}"
    assert not missing_names, f"{path.parent.name} names identifiers that don't exist in the code: {missing_names}"
