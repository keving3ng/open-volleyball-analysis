from itertools import product

from conftest import Match
from playwright.sync_api import Page

from vball_footage.touches import OTHER_TEAM
from vball_footage.turn_rules import shown_guesses

MOST_BEFORE = 5
MOST_BEFORE_WITH_OPPONENTS = 4


def test_the_page_and_the_benchmark_show_the_same_guesses(page: Page, match: Match) -> None:
    page.goto(match.rallies_page)
    page.wait_for_function("typeof items !== 'undefined' && items.length > 0")  # asked before the script ran, it is not there
    choices = ["p1", "p2"]
    befores = [list(before) for length in range(MOST_BEFORE + 1) for before in product(["p1", "p2", OTHER_TEAM, None], repeat=length)]
    on_the_page = page.evaluate("""([befores, choices]) => {
        const kept = items;
        const shown = befores.map((before) => {
            items = [...before.map((player) => ({ player })), { choices }];
            return guessesFor(items[before.length]);
        });
        items = kept;
        return shown;
    }""", [befores, choices])
    assert on_the_page == [shown_guesses(before, choices) for before in befores]


def test_the_same_with_opponents_known_by_name(page: Page, match: Match) -> None:
    page.goto(match.rallies_page)
    page.wait_for_function("typeof items !== 'undefined' && items.length > 0")
    players = ["p1", "p2", "them1", "them2", OTHER_TEAM, None]
    befores = [list(before) for length in range(MOST_BEFORE_WITH_OPPONENTS + 1) for before in product(players, repeat=length)]
    on_the_page = page.evaluate("""(befores) => {
        const kept = [items, opponents];
        opponents = new Set(["them1", "them2"]);
        const shown = befores.map((before) => {
            items = [...before.map((player) => ({ player })), { choices: ["p1", "p2"], their_choices: ["them1", "them2"] }];
            return guessesFor(items[before.length]);
        });
        [items, opponents] = kept;
        return shown;
    }""", befores)
    assert on_the_page == [shown_guesses(before, ["p1", "p2"], ["them1", "them2"], {"them1", "them2"}) for before in befores]


def test_with_a_team_model_the_ball_says_whose_touch_it_is_and_named_touches_stay(page: Page, match: Match) -> None:
    page.goto(match.rallies_page)
    page.wait_for_function("typeof items !== 'undefined' && items.length > 0")
    shown = page.evaluate("""() => {
        const touch = (far, player) => ({ far, player, choices: ["p1", "p2"] });
        const firsts = (list) => { items = list; return list.map((item) => guessesFor(item)[0]); };
        rallies[current].ourSide = "near";
        const byRules = firsts([touch(0.99), touch(0.99)]);
        teamTurns = { stays: [0.5, 0.5, 0.5], far_share: 0.5, serve_stays: 0.1, false_contact: 0.1 };
        const nothingNamed = firsts([touch(0.99), touch(0.01)]);
        const afterNaming = firsts([touch(0.99, "p2"), touch(0.01)]);
        return { byRules, nothingNamed, afterNaming, named: items[0].player };
    }""")
    assert shown["byRules"] == ["p1", "p1"]
    assert shown["nothingNamed"] == [OTHER_TEAM, "p1"]
    assert shown["afterNaming"][1] == "p1"
    assert shown["named"] == "p2"
