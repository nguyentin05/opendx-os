# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 DX-OS Open-Core Contributors

import re
from collections.abc import Iterable
from dataclasses import dataclass
from functools import cache
from importlib.resources import files

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

FRONT_MATTER = re.compile(r"\A---\r?\n(.*?)\r?\n---\r?\n(.*)\Z", re.S)
TOOL_NAME = re.compile(r"[a-z][a-z0-9_]{0,63}")


class SkillConfigurationError(RuntimeError):
    pass


class SkillTrigger(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    command: str = Field(pattern=r"^/[a-z][a-z0-9_-]{0,31}$")

    def matches(self, query: str) -> bool:
        return query.split(maxsplit=1)[:1] == [self.command]


class SkillSpec(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    name: str = Field(pattern=r"^[a-z][a-z0-9_-]{0,63}$")
    trigger: SkillTrigger
    requires_tools: tuple[str, ...] = Field(default=(), max_length=16)

    @field_validator("requires_tools")
    @classmethod
    def valid_tools(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        if len(set(value)) != len(value):
            raise ValueError("requires_tools must be unique")
        if any(not TOOL_NAME.fullmatch(name) for name in value):
            raise ValueError("invalid tool name")
        return value


@dataclass(frozen=True)
class Skill:
    spec: SkillSpec
    body: str


def parse_skill(text: str, *, source: str = "SKILL.md") -> Skill:
    """Parse and validate one SKILL.md file, including its YAML frontmatter."""
    match = FRONT_MATTER.match(text)
    if match is None:
        raise SkillConfigurationError(f"Invalid skill {source}")
    try:
        meta = yaml.safe_load(match.group(1))
        if not isinstance(meta, dict):
            raise ValueError
        spec = SkillSpec.model_validate(meta)
    except (ValidationError, yaml.YAMLError, ValueError, TypeError):
        raise SkillConfigurationError(f"Invalid skill {source}") from None
    body = match.group(2).strip()
    if not body:
        raise SkillConfigurationError(f"Invalid skill {source}")
    return Skill(spec, body)


def build_skills(texts: Iterable[str]) -> tuple[Skill, ...]:
    skills = tuple(parse_skill(text) for text in texts)
    names = [skill.spec.name for skill in skills]
    if len(set(names)) != len(names):
        raise SkillConfigurationError("Duplicate skill name")
    commands = [skill.spec.trigger.command for skill in skills]
    if len(set(commands)) != len(commands):
        raise SkillConfigurationError("Duplicate skill trigger")
    return skills


@cache
def discover_skills() -> tuple[Skill, ...]:
    root = files("dxos_ai.agent").joinpath("skills")
    texts = []
    for entry in sorted(root.iterdir(), key=lambda item: item.name):
        if not entry.is_dir():
            continue
        path = entry.joinpath("SKILL.md")
        if path.is_file():
            texts.append(path.read_text(encoding="utf-8"))
    return build_skills(texts)


def active_skills(
    skills: tuple[Skill, ...], query: str, tool_names: Iterable[str],
) -> tuple[Skill, ...]:
    available = set(tool_names)
    return tuple(
        skill for skill in skills
        if skill.spec.trigger.matches(query)
        and available.issuperset(skill.spec.requires_tools)
    )
