"""
Working-pattern definitions.

These are included because they answer a question the velocity family cannot:
if output rose, did it rise because the work got easier, or because people
started working evenings and weekends? Those two explanations have opposite
implications and look identical on a commit chart.

Every metric here is deliberately reported at team level or above by default.
Per-person after-hours data is a wellbeing signal that becomes a surveillance
signal the moment it is used to compare colleagues, and the caveats say so.
"""

from __future__ import annotations

from .base import CAVEAT_HISTORY_REWRITE, CAVEAT_PEOPLE_SENSITIVE, Definition

DEFS: tuple[Definition, ...] = (
    Definition(
        id="temporal.after_hours_share",
        label="Share of work saved outside working hours",
        unit="percent",
        family="temporal",
        tier="proxy",
        direction="lower_is_better",
        confidence="medium",
        also_known_as=("after-hours coding", "out-of-hours activity"),
        plain_english=(
            "The share of saved work recorded before 8am or after 7pm in the author's own recorded time "
            "zone. Roughly: how much of the work happens outside a normal working day."
        ),
        why_it_matters=(
            "This is the cheapest early warning of unsustainable pace available, and it usually moves "
            "before attrition does. It also acts as a control on the velocity numbers: output that rose "
            "alongside this figure was bought with people's evenings, not with efficiency."
        ),
        how_to_read=(
            "Under 15% is normal — everyone has the occasional late night. A sustained rise, especially "
            "one that starts at a specific date, is worth a conversation rather than a target. Watch "
            "for it moving in step with a deadline or a tool rollout."
        ),
        formula="{after_hours} commits outside {start}:00-{end}:00 local / {n} commits = {value}%",
        assumptions=(
            "Uses the timezone offset git recorded on each commit, which reflects the machine's clock "
            "at the time. This is the author's real local time in almost all cases.",
        ),
        caveats=(
            "Commit time is when work was saved, not when it was done. Someone who codes in the "
            "afternoon and commits at 9pm looks like a late worker.",
            "Genuinely distributed teams and deliberate flexible schedules both show up as after-hours "
            "work. This is a prompt to ask, never a conclusion on its own.",
            CAVEAT_PEOPLE_SENSITIVE,
        ),
    ),
    Definition(
        id="temporal.weekend_share",
        label="Share of work saved at weekends",
        unit="percent",
        family="temporal",
        tier="proxy",
        direction="lower_is_better",
        confidence="medium",
        plain_english=(
            "The share of saved work recorded on a Saturday or Sunday. Unlike a late evening, which "
            "can be a personal preference, weekend work is usually a response to a deadline that "
            "the working week could not absorb."
        ),
        why_it_matters=(
            "Weekend work is the clearest signal that a schedule is not working. Unlike a late evening, "
            "it rarely happens by preference, and it correlates strongly with the periods teams later "
            "describe as their worst."
        ),
        how_to_read=(
            "Under 5% is background noise. A sustained figure above 15% means the plan depends on "
            "weekends, which means the plan is wrong rather than the team being slow."
        ),
        formula="{weekend} commits on Saturday or Sunday / {n} commits = {value}%",
        caveats=(
            "Assumes a Saturday-Sunday weekend, which is wrong for parts of the world. Configure it "
            "per team where that applies.",
            CAVEAT_PEOPLE_SENSITIVE,
        ),
    ),
    Definition(
        id="temporal.peak_hour",
        label="Busiest hour of the day",
        unit="text",
        family="temporal",
        tier="measured",
        direction="neutral",
        confidence="high",
        plain_english=(
            "The hour of the day when the most work gets saved, in each author's own local time."
        ),
        why_it_matters=(
            "It shows when the team is actually productive, which is what meeting schedules should be "
            "built around. A team whose peak is late afternoon is being interrupted all morning."
        ),
        how_to_read=(
            "Mid-morning or mid-afternoon peaks are typical and healthy. A late-evening peak means the "
            "working day is being consumed by something other than the work."
        ),
        formula="hour with the most commits over {n} commits = {value}",
        caveats=(CAVEAT_HISTORY_REWRITE,),
    ),
    Definition(
        id="temporal.burstiness",
        label="How bursty the work pattern is",
        unit="ratio",
        family="temporal",
        tier="proxy",
        direction="neutral",
        confidence="low",
        plain_english=(
            "Whether work arrives in a steady stream or in concentrated bursts. It compares the "
            "variability of the gaps between saved checkpoints against their average length. Higher "
            "means more feast-and-famine."
        ),
        why_it_matters=(
            "Bursty patterns usually mean people are blocked and then suddenly unblocked, which is a "
            "flow problem rather than an effort problem. It is also a documented signature of "
            "AI-assisted workflows, where a long exploratory pause is followed by rapid acceptance of "
            "several suggestions."
        ),
        how_to_read=(
            "Around 1.0 means gaps vary about as much as their average, which is ordinary. Above 2.0 "
            "means strongly bursty. Interpret as a shift over time rather than a level to fix."
        ),
        formula="standard deviation of inter-commit gaps / mean gap over {n} gaps = {value}",
        caveats=(
            "Holidays, sprint boundaries and release freezes all create bursts that have nothing to do "
            "with how anyone works.",
            "Sensitive to the size of the window measured. Compare like-for-like periods only.",
        ),
    ),
)
