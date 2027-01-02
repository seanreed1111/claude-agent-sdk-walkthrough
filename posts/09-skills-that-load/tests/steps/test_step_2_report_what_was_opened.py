"""Step 2: does the program know which skills were opened?"""

from __future__ import annotations

from functools import partial

import anyio
import pytest

from skills_that_load.config import Settings
from skills_that_load.desk import HelpDesk
from skills_that_load.jobs import (
    DAMAGED_PARCELS,
    MAIN,
    PLUGIN,
    REFUND_RULES,
    SIMPLE,
    Job,
    asking_for,
)
from skills_that_load.lab import Agent, MakeAgent, play, with_a_hook_that_refuses_skills
from tests.conftest import PlayJob
from tests.steps.expect import expect, expect_full_run, listed

JOBS = [
    MAIN,
    SIMPLE,
    asking_for(REFUND_RULES),
    asking_for(f"{PLUGIN}:{DAMAGED_PARCELS}"),
    asking_for(REFUND_RULES, f"{PLUGIN}:{REFUND_RULES}"),
]  # the last one opens it twice


@pytest.mark.parametrize("job", JOBS, ids=lambda job: job.name)
def test_the_report_says_which_skills_were_opened(play_job: PlayJob, job: Job) -> None:
    played = play_job(job)
    expect_full_run(played)
    really = [f"{PLUGIN}:{name}" for name in played.opened]
    expect(
        sorted(played.report.opened) == sorted(really),
        f"In the job '{played.job.name}' the model opened: {listed(really)}. Your report says: "
        f"{listed(played.report.opened)}. Names in the report start with '{PLUGIN}:', also when "
        "the model leaves that out, and each one is there once.",
    )


def test_a_skill_that_was_refused_is_not_in_the_report(make_agent: MakeAgent) -> None:
    """Another hook says no. That's what a colleague's security rule would do."""
    played = anyio.run(
        partial(play, make_agent, asking_for(REFUND_RULES), change=with_a_hook_that_refuses_skills)
    )
    expect_full_run(played)
    expect(
        not played.opened and not played.report.opened,
        f"The model tried to open a skill and was refused, and your report says it was opened: "
        f"{listed(played.report.opened)}. Count a skill after the call has worked, not before.",
    )


def test_a_second_run_starts_with_an_empty_list(make_agent: MakeAgent) -> None:
    agents: list[Agent] = []

    def the_same_one(desk: HelpDesk, settings: Settings) -> Agent:
        agents.append(agents[0] if agents else make_agent(desk, settings))
        return agents[0]

    first = anyio.run(play, the_same_one, asking_for(REFUND_RULES))
    expect_full_run(first)
    second = anyio.run(play, the_same_one, SIMPLE)
    expect(
        not second.report.opened,
        f"One Agent did two jobs. Nothing was opened in the second, and your report says: "
        f"{listed(second.report.opened)}. Start each run with an empty list.",
    )
