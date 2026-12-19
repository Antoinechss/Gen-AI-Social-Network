"""Facts expire (ADR 0063). When a published post changes where the genial lives, what it does
or who shares its life, the facts that are no longer true are written again as they are now.
The old words stay in the history of each fact, and nothing is checked against them."""

import logging

from genai_social.agents.reasoning.canon import DATA_RULE, relevant_canon
from genai_social.agents.reasoning.ports import PipelineDeps
from genai_social.agents.reasoning.steps import persona_system_prompt
from genai_social.agents.schemas.canon import FactsNow
from genai_social.agents.schemas.loop import PublishRequest
from genai_social.agents.schemas.memory import MAX_FACT_CHARS, NewCanonFact
from genai_social.agents.schemas.persona import Persona

logger = logging.getLogger(__name__)

SITUATION = "situation"


async def replace_facts(
    deps: PipelineDeps, persona: Persona, request: PublishRequest
) -> int:
    """Returns how many old facts were replaced. Never fails the publication: canon then
    keeps the old fact, as it did before. Safe to repeat: the new fact is added last."""
    story, pid = deps.story, persona.core.id
    new = request.plan.situation.strip()[:MAX_FACT_CHARS]
    if story is None or not new:
        return 0
    try:
        facts = await relevant_canon(story, pid, new)
        if any(f.text == new for f in facts):
            return 0
        replaced = 0
        if facts:
            listed = "\n".join(f"{n}. {f.text}" for n, f in enumerate(facts, start=1))
            answer = await deps.llm.generate(
                persona=persona,
                step="FactsNow",
                tier="mid",
                system=persona_system_prompt(persona),
                prompt=(
                    "Your situation changed. Which of these facts about you are no "
                    "longer true because of it? Give each one's number and the fact as "
                    "it is now, in one sentence. A past event stays true: leave it out. "
                    f"{DATA_RULE}\nWhat changed: {new}\nFacts:\n{listed}"
                ),
                output_type=FactsNow,
            )
            for change in answer.changed:
                if change.number <= len(facts):
                    old = facts[change.number - 1]
                    await story.edit_canon(
                        pid, old.fact_id, change.now, SITUATION, f"changed by: {new}"
                    )
                    replaced += 1
        await story.add_canon(
            pid,
            NewCanonFact(
                kind="event", text=new, identity=True, source_post_id=request.request_id
            ),
            SITUATION,
        )
        return replaced
    except Exception:
        logger.warning("the old facts stay: they can't be replaced", exc_info=True)
        return 0
