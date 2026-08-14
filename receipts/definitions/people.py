"""People and knowledge definitions — contribution, concentration, and risk."""

from __future__ import annotations

from .base import (
    CAVEAT_LOC_NOT_VALUE,
    CAVEAT_PEOPLE_SENSITIVE,
    CAVEAT_SQUASH,
    Definition,
)

DEFS: tuple[Definition, ...] = (
    Definition(
        id="people.active_contributors",
        label="Active contributors",
        unit="people",
        family="people",
        tier="measured",
        direction="neutral",
        confidence="high",
        plain_english=(
            "How many distinct people saved work to this codebase during the period, after merging the "
            "several email addresses one person often uses and removing automated accounts."
        ),
        why_it_matters=(
            "This is the real staffing level, as opposed to the planned one. Comparing it against the "
            "team roster frequently reveals that fewer people are actually in the code than anyone "
            "believed, which reframes a delivery conversation immediately."
        ),
        how_to_read=(
            "Compare against the roster for this project. Persistently lower means the plan and the "
            "reality have diverged, and the plan is the thing that is wrong."
        ),
        formula="count(distinct human contributors after identity merge) = {value}",
        assumptions=(
            "Identities are merged by email address first, then by normalised display name, using any "
            "explicit alias rules in config/identities.yaml. Bot accounts are excluded by pattern.",
        ),
        caveats=(
            "Pair and ensemble programming credit a single author for several people's work.",
            CAVEAT_SQUASH,
        ),
    ),
    Definition(
        id="people.bus_factor",
        label="Bus factor: people holding half the code",
        unit="people",
        family="people",
        tier="measured",
        direction="higher_is_better",
        confidence="high",
        also_known_as=("key person risk", "knowledge concentration", "truck factor"),
        plain_english=(
            "The smallest number of people who between them wrote half of all the code here. If that "
            "number is one, then a single person's departure — or holiday — takes half the working "
            "knowledge of this codebase with them."
        ),
        why_it_matters=(
            "It is a staffing risk expressed as a single number, and it is the metric most likely to "
            "change a hiring, documentation or pairing decision. Unlike most risks in this report it is "
            "cheap to fix once you know precisely where it sits."
        ),
        how_to_read=(
            "One or two is a genuine risk worth acting on this quarter. Three or more on a small team "
            "is reasonable. Read it alongside the contributor list: a bus factor of one on a "
            "one-person prototype is expected, not alarming."
        ),
        formula="smallest k where the top k contributors exceed 50% of {total_lines} lines = {value}",
        assumptions=(
            "Lines written stands in for knowledge held. Reviewers and architects who shaped the code "
            "without typing much of it are invisible to this measure, so it understates resilience on "
            "teams with strong review cultures.",
        ),
        caveats=(CAVEAT_LOC_NOT_VALUE, CAVEAT_SQUASH),
    ),
    Definition(
        id="people.top_contributor_share",
        label="Share of the code written by one person",
        unit="percent",
        family="people",
        tier="measured",
        direction="lower_is_better",
        confidence="high",
        plain_english=(
            "How much of all the code in this period came from the single most prolific contributor."
        ),
        why_it_matters=(
            "It is the bus factor with the detail restored. A single person at 70% is a different "
            "conversation from three people at 25% each, even though both can produce the same bus "
            "factor, and the mitigation differs too."
        ),
        how_to_read=(
            "Above 50% on a team of several people means the work is not really shared, whatever the "
            "org chart says. On a solo project it is simply a fact rather than a finding."
        ),
        formula="{top_lines} lines from {top_name} / {total_lines} total lines = {value}%",
        caveats=(CAVEAT_LOC_NOT_VALUE, CAVEAT_PEOPLE_SENSITIVE),
    ),
    Definition(
        id="people.newcomer_share",
        label="Share of work from people new to this codebase",
        unit="percent",
        family="people",
        tier="measured",
        direction="neutral",
        confidence="high",
        plain_english=(
            "How much of the work in this period came from people whose very first change to this "
            "codebase was less than 90 days ago."
        ),
        why_it_matters=(
            "Newcomer-heavy periods need more review capacity and reliably produce more rework. That is "
            "normal and temporary. Knowing the share explains a quality dip factually, without anyone "
            "having to be blamed for it."
        ),
        how_to_read=(
            "High values on a deliberately growing team are expected and fine. High values on a team "
            "that is supposed to be stable point at turnover worth understanding."
        ),
        formula="{newcomer_lines} lines from contributors under 90 days / {total_lines} lines = {value}%",
        caveats=(
            "This measures tenure on this repository, not at the company. A twenty-year veteran "
            "joining a new project counts as a newcomer — which is the right reading for review load, "
            "and the wrong one for seniority.",
        ),
    ),
    Definition(
        id="people.knowledge_silo_share",
        label="Share of files only one person has ever touched",
        unit="percent",
        family="people",
        tier="measured",
        direction="lower_is_better",
        confidence="high",
        also_known_as=("knowledge silo", "single-owner files", "orphan risk"),
        plain_english=(
            "The share of code files that exactly one person has ever edited. Nobody else has seen "
            "them closely enough to have changed anything in them."
        ),
        why_it_matters=(
            "This is the bus factor at file resolution, which makes it actionable: it produces an "
            "actual list of files needing a second reader. It is also where incidents become long "
            "incidents, because the only person who understands the code may be asleep."
        ),
        how_to_read=(
            "Some single-owner files are inevitable and harmless. Above 50% means the codebase is a "
            "collection of private territories rather than shared property, and reviewing will not fix "
            "it on its own — deliberate pairing will."
        ),
        formula="{single_owner} files with exactly one distinct author / {files} files = {value}%",
        assumptions=(
            "Authorship comes from commit history within the collected window. A file written years "
            "ago by someone who has left, and untouched since, counts as single-owner.",
        ),
        caveats=(
            "Generated and configuration files inflate this, since one person typically sets them up "
            "and nobody needs to return to them.",
        ),
    ),
    Definition(
        id="people.contributor_retention",
        label="Share of contributors still active in the last 90 days",
        unit="percent",
        family="people",
        tier="measured",
        direction="higher_is_better",
        confidence="high",
        plain_english=(
            "Of everyone who has ever contributed to this codebase in the collected period, the share "
            "who were still contributing within the last three months."
        ),
        why_it_matters=(
            "It distinguishes a codebase with a living team from one being maintained by whoever is "
            "left. A low figure means most of the knowledge about this code now sits with people who "
            "have moved on."
        ),
        how_to_read=(
            "On a long-lived repository this is naturally low and not alarming. On a repository under "
            "active development, a low figure means the team turned over and the remaining people are "
            "working in code they did not write."
        ),
        formula="{recent} contributors active in last 90 days / {total} contributors = {value}%",
        caveats=(
            "Someone who moved to another project deliberately looks identical to someone who left the "
            "company. This measures presence in this codebase, nothing more.",
        ),
    ),
)
