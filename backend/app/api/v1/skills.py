"""The skills of the assistant: those that come with Meadas, and those of a workspace. The latter
are entries of its knowledge, so they are written and deleted there. See services/skills.py."""

from fastapi import APIRouter, HTTPException

from app.api.deps import Db, EditWorkspace, OpenWorkspace
from app.api.schemas import SkillAction, SkillFile, SkillOut, SkillsOut, SkillSwitch
from app.services import agent, skills, source_code

router = APIRouter(prefix="/skills", tags=["skills"])


def _out(x: skills.Skill, usage: skills.Usage) -> SkillOut:
    entry = x.entry
    return SkillOut(
        id=x.id, title=x.title, builtin=entry is None, area=x.area, state=x.state,
        replaces=x.replaces, tags=list(x.tags), domain=x.domain, texts=x.texts,
        by=entry and entry.added_by.display_name, updated_at=entry and entry.updated_at,
        answers=usage.answers, solved=usage.solved, named=usage.named,
    )  # fmt: skip


@router.get("")
def list_skills(s: Db, w: OpenWorkspace) -> SkillsOut:
    """Also those that are not used now, with the reason"""
    used, there = skills.usage(s, w.id), skills.listed(s, w.id)
    actions = agent.possible(code=True, files=True, skilled=False, required=True)
    return SkillsOut(
        skills=[_out(x, used.get(x.id, skills.Usage())) for x in there],
        actions=[
            SkillAction(title=title, code=x in source_code.STEPS)
            for x, title in actions.items()
            if x != "finish"
        ],
        most=skills.MOST,
        most_letters=skills.MOST_LETTERS,
        most_when=skills.MOST_WHEN,
    )


@router.put("/{name}", status_code=204)
def switch(name: str, body: SkillSwitch, s: Db, w: EditWorkspace) -> None:
    """Whether the assistant uses one that comes with Meadas in this workspace"""
    s.refresh(w, with_for_update=True)  # two people can do it at the same time
    skills.switch(w, name, body.on)
    s.commit()


@router.get("/{skill_id}/file")
def save_as_file(skill_id: str, s: Db, w: OpenWorkspace) -> SkillFile:
    x = next((x for x in skills.listed(s, w.id) if x.id == skill_id), None)
    if x is None:
        raise HTTPException(404, "This skill does not exist or was deleted.")
    return SkillFile(name=f"{skills.filename(x)}.md", text=skills.write(x))
