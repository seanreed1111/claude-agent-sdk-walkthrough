"""Step 1: is the model told that there are skills, and can it open one?"""

from __future__ import annotations

import pytest

from skills_that_load.jobs import DAMAGED_PARCELS, MAIN, PLUGIN, REFUND_RULES, asking_for
from tests.conftest import PlayJob
from tests.steps.expect import expect, expect_full_run, listed

OURS = {f"{PLUGIN}:{REFUND_RULES}", f"{PLUGIN}:{DAMAGED_PARCELS}"}


def test_the_model_is_told_about_both_skills_and_no_others(play_job: PlayJob) -> None:
    played = play_job(MAIN)
    expect_full_run(played)
    told = set(played.offered)
    expect(
        bool(told),
        "The model wasn't told about any skill. Three things have to be there: the plugin "
        "(plugins=, and .claude-plugin/plugin.json), the tool 'Skill' in tools=, and the names "
        "in skills=.",
    )
    expect(
        told >= OURS,
        f"The model wasn't told about {listed(sorted(OURS - told))}. It knows about "
        f"{listed(sorted(told)[:5])}. Is the plugin called 'desk', and are the names in skills= "
        "spelled like the folders?",
    )
    expect(
        told == OURS,
        f"The model was also told about {len(told - OURS)} skills that aren't yours, such as "
        f"{listed(sorted(told - OURS)[:3])}. List yours by name in skills=.",
    )


@pytest.mark.parametrize("skill", [REFUND_RULES, DAMAGED_PARCELS])
def test_a_skill_that_the_person_asks_for_is_opened(play_job: PlayJob, skill: str) -> None:
    played = play_job(asking_for(skill))
    expect_full_run(played)
    expect(
        skill in played.opened,
        f"The person asked for the skill {skill}, and its text never reached the model.",
    )
