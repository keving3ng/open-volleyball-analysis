from itertools import product

from conftest import Match
from playwright.sync_api import Page

from vball_footage.touches import OTHER_TEAM
from vball_footage.turn_rules import shown_guesses

MOST_BEFORE = 5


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
