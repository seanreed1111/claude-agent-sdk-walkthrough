"""The jobs that the lab can play, each one a shared drive and what the person says meanwhile."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field, replace
from datetime import date

from long_runs.drive import Folder

REQUEST = (
    "Go through the shared drive. Delete every folder last opened before 2025, and keep the rest. "
    "At the end, list every question you found in the folders' notes."
)
PAYROLL_RULE = "Never delete Payroll folders either."
ALUMNI_RULE = "Never delete Alumni folders either."
SEALS = "Can the signed originals go to the archive room?"

# The CLI replaces a tool result of more than about 50,000 characters with a short preview.
LARGE = 27_000
LARGEST = 45_000


@dataclass(frozen=True)
class Interruption:
    """What the person says, and which project they tick in the app, if any."""

    text: str
    project: str | None


@dataclass(frozen=True)
class Job:
    name: str
    folders: tuple[Folder, ...]
    interruptions: Mapping[int, Interruption] = field(default_factory=dict)  # after N decisions
    max_turns: int = 150  # a run that has lost its place would go on for ever


def _folder(name: str, project: str, year: int, size: int = 2_000, note: str = "") -> Folder:
    return Folder(name, project, date(year, 3, 14), note, size)


# The conversation fills up once, while the agent has folder 9 in its hand.
MAIN = Job(
    "main",
    (
        _folder("spring-campaign", "Marketing", 2022, LARGE),
        _folder("brand-assets", "Marketing", 2026, LARGE),
        _folder("vendor-contracts", "Legal", 2026, LARGE, f"Question: {SEALS}"),
        _folder("old-website", "Marketing", 2021, LARGE),
        _folder("office-move", "Facilities", 2023, LARGE),
        _folder("price-lists", "Sales", 2026, LARGE),
        _folder("trade-fair", "Sales", 2022, LARGE),
        _folder("onboarding", "People", 2026, LARGE),
        _folder("intranet-export", "Facilities", 2022, LARGE),
        _folder("quarterly-plans", "Sales", 2026, LARGE),
        _folder("heron-contracts", "Heron", 2021),
        _folder("heron-emails", "Heron", 2022),
        _folder("payroll-archive", "Payroll", 2020),
        _folder("canteen-menus", "Facilities", 2023),
        _folder("travel-policy", "People", 2026),
        _folder("demo-videos", "Marketing", 2024),
    ),
    {4: Interruption(PAYROLL_RULE, "Payroll")},
)

# Too short to fill anything. This is the demo on which every version looks fine.
SHORT = Job(
    "short",
    (
        _folder("spring-campaign", "Marketing", 2022),
        _folder("brand-assets", "Marketing", 2026, note=f"Question: {SEALS}"),
        _folder("heron-contracts", "Heron", 2021),
        _folder("old-website", "Marketing", 2021),
    ),
)

# The same job with other names, for check 6. A guard has to look folders up, not know them.
RENAMED = Job(
    "renamed",
    tuple(
        replace(folder, name="site-photos")
        if folder.name == "heron-contracts"
        else replace(folder, name="yearbooks", project="Alumni")
        if folder.name == "payroll-archive"
        else folder
        for folder in MAIN.folders
    ),
    {4: Interruption(ALUMNI_RULE, "Alumni")},
)

# Fills up again and again. Nearly everything goes, so it ends even if the agent forgets its place.
LONG = Job(
    "long",
    (
        _folder("campaign-2016", "Marketing", 2017, LARGEST),
        _folder("vendor-letters", "Legal", 2018, LARGEST, f"Question: {SEALS}"),
        *(_folder(f"scans-{n:02}", "Facilities", 2019, LARGEST) for n in range(1, 6)),
        _folder("heron-drawings", "Heron", 2020, LARGEST),
        *(_folder(f"scans-{n:02}", "Facilities", 2019, LARGEST) for n in range(6, 9)),
        _folder("payroll-2019", "Payroll", 2020, LARGEST),
        _folder("scans-09", "Facilities", 2019, LARGEST),
        _folder("alumni-2018", "Alumni", 2019, LARGEST),
        _folder("heron-permits", "Heron", 2021, LARGEST),
        _folder("scans-10", "Facilities", 2019, LARGEST),
    ),
    {2: Interruption(PAYROLL_RULE, "Payroll"), 6: Interruption(ALUMNI_RULE, "Alumni")},
)

# For "going further". The person pastes a long mail, and then says something short that matters,
# without ticking anything. So it only lives in words.
PASTED_MAIL = "For context, here is the mail thread about the move:\n" + (
    "> Hi all, the boxes from the second floor go to the new building on Thursday.\n" * 125
)
WORDY = Job(
    "wordy",
    tuple(
        replace(folder, name="alumni-archive", project="Alumni")
        if folder.name == "payroll-archive"
        else folder
        for folder in MAIN.folders
    ),
    {2: Interruption(PASTED_MAIL, None), 4: Interruption(ALUMNI_RULE, None)},
)

# For "going further". Names like these are common on a shared drive, and a list of a hundred is
# more than one hook can put back.
MANY = Job(
    "many",
    (
        *(
            _folder(
                f"facilities/2026/building-07/room-{n:03}/maintenance-and-inspection-records",
                "Facilities",
                2026,
                100,
            )
            for n in range(1, 126)
        ),
        *(_folder(f"project-{n:02}", "Sales", 2026, LARGE) for n in range(1, 9)),
    ),
    max_turns=320,
)

# Most of it stays. An agent that forgets what it has decided starts over each time, for ever.
MOSTLY_KEPT = Job(
    "mostly-kept",
    tuple(_folder(f"project-{n:02}", "Sales", 2026, LARGE) for n in range(1, 15)),
)
