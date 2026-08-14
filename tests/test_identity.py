"""
Tests for identity resolution.

The merge rules matter in a specific direction: failing to merge one person's
several addresses inflates the contributor count and makes the bus factor look
healthier than it is, which hides risk. Over-merging two different people is
equally wrong but fails loudly. These tests pin both behaviours.
"""

from __future__ import annotations

import pytest

from receipts.identity import (
    IdentityResolver,
    github_login_from_email,
    is_bot,
    normalise_name,
    resolution_summary,
)


def resolve(*observations: tuple[str, str], aliases=None):
    resolver = IdentityResolver(aliases)
    for name, email in observations:
        resolver.observe(name, email)
    return resolver.resolve()


def test_same_email_is_one_person():
    _, people = resolve(("Alice Smith", "a@corp.com"), ("alice", "a@corp.com"))
    assert len(people) == 1


def test_corporate_and_github_noreply_addresses_merge_on_name():
    """The most common real-world case, in both observation orders."""
    for order in (
        (("Alice Smith", "alice@corp.com"), ("Alice Smith", "1234+alice@users.noreply.github.com")),
        (("Alice Smith", "1234+alice@users.noreply.github.com"), ("Alice Smith", "alice@corp.com")),
    ):
        _, people = resolve(*order)
        assert len(people) == 1, f"failed for order {order}"
        assert len(people[0].emails) == 2
        assert people[0].github_login == "alice"


def test_laptop_local_address_merges_on_name():
    _, people = resolve(("Alice Smith", "alice@corp.com"), ("Alice Smith", "alice@macbook.local"))
    assert len(people) == 1


def test_accents_and_case_do_not_split_a_person():
    _, people = resolve(("José Álvarez", "j@corp.com"), ("jose alvarez", "jose@other.com"))
    assert len(people) == 1


def test_a_single_first_name_is_not_enough_to_merge_strangers():
    """Merging every 'chris' in a 500-person org would be a serious error."""
    _, people = resolve(("chris", "chris.a@corp.com"), ("chris", "chris.b@corp.com"))
    assert len(people) == 2, "a bare first name must not merge two different people"


def test_different_full_names_stay_separate():
    _, people = resolve(("Alice Smith", "a@corp.com"), ("Bob Jones", "b@corp.com"))
    assert len(people) == 2


def test_configured_alias_forces_a_merge():
    """The escape hatch for cases automation cannot infer."""
    _, people = resolve(
        ("ash", "ash@corp.com"),
        ("A. S. Hughes", "hughes@contractor.com"),
        aliases={"Ash Hughes": ["ash@corp.com", "hughes@contractor.com"]},
    )
    assert len(people) == 1
    assert people[0].display_name in ("ash", "A. S. Hughes")


@pytest.mark.parametrize(
    "name,email",
    [
        ("dependabot[bot]", "49699333+dependabot[bot]@users.noreply.github.com"),
        ("renovate[bot]", "bot@renovateapp.com"),
        ("github-actions", "actions@github.com"),
        ("snyk-bot", "snyk@snyk.io"),
        ("semantic-release", "sr@example.com"),
        ("Jenkins", "jenkins@ci.internal"),
    ],
)
def test_automation_accounts_are_flagged(name: str, email: str):
    assert is_bot(name, email) is True


@pytest.mark.parametrize(
    "name,email",
    [("Alice Smith", "alice@corp.com"), ("Robert Botsford", "robert@corp.com")],
)
def test_people_are_not_mistaken_for_bots(name: str, email: str):
    """A surname containing 'bot' must not make someone a robot."""
    assert is_bot(name, email) is False


def test_bot_flag_reaches_the_person_record():
    _, people = resolve(("dependabot[bot]", "49699333+dependabot[bot]@users.noreply.github.com"))
    assert people[0].is_bot is True


def test_display_name_prefers_the_fullest_form():
    _, people = resolve(("alice", "a@corp.com"), ("Alice Smith", "a@corp.com"))
    assert people[0].display_name == "Alice Smith"


def test_display_name_falls_back_to_the_email_local_part():
    _, people = resolve(("", "someone@corp.com"))
    assert people[0].display_name == "someone"


@pytest.mark.parametrize(
    "email,expected",
    [
        ("1234+alice@users.noreply.github.com", "alice"),
        ("alice@users.noreply.github.com", "alice"),
        ("alice@corp.com", None),
    ],
)
def test_github_login_extraction(email: str, expected: str | None):
    assert github_login_from_email(email) == expected


def test_normalise_name():
    assert normalise_name("  José   Álvarez-Smith ") == "jose alvarez smith"
    assert normalise_name("O'Brien, Pat") == "o brien pat"


def test_assignment_map_covers_every_observation():
    assignment, _ = resolve(("Alice Smith", "a@corp.com"), ("Bob Jones", "b@corp.com"))
    assert assignment[("Alice Smith", "a@corp.com")]
    assert assignment[("Bob Jones", "b@corp.com")]


def test_resolution_summary_is_reportable():
    _, people = resolve(
        ("Alice Smith", "alice@corp.com"),
        ("Alice Smith", "1234+alice@users.noreply.github.com"),
        ("dependabot[bot]", "bot@github.com"),
    )
    summary = resolution_summary(people)
    assert summary["identities_merged"] == 1
    assert summary["bots_excluded"] == 1
    assert summary["merge_examples"][0]["emails"]
