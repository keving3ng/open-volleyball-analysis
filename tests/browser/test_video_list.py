import json
import shutil

from conftest import Match
from playwright.sync_api import Page, expect

LINKS = {
    "Spring cup": ("2026-04-18", ["cup-final", "cup-first"]),
    "Winter league": ("2026-12-13", ["league-game"]),
}


def _add_video(match: Match, folder: str, title: str) -> None:
    review = match.review.parent.parent / folder / "review"
    shutil.copytree(match.review, review)
    (review / "video_id.txt").write_text(folder)
    (review / "title.txt").write_text(title)


def _write_collections(match: Match) -> None:
    collections = [{"name": name, "date": date, "videos": [{"label": source, "url": f"https://youtu.be/{source}"} for source in sources]}
                   for name, (date, sources) in LINKS.items()]
    (match.review.parent.parent / "collections.json").write_text(json.dumps({"collections": collections}))


def test_videos_are_grouped_by_collection_newest_first(page: Page, match: Match) -> None:
    (match.review / "title.txt").write_text("2025-12-17 · Friendly")
    _add_video(match, "cup-first", "2026-04-18 · A semi-final")
    _add_video(match, "cup-final", "2026-04-18 · Final")
    _add_video(match, "league-game", "2026-12-13 · Game 4")
    _write_collections(match)
    page.goto(match.address)
    expect(page.locator(".group h2")).to_have_text(["Winter leagueDec 13, 2026", "Spring cupApr 18, 2026", "Other videos"])
    expect(page.locator(".group .title")).to_have_text(
        ["2026-12-13 · Game 4", "2026-04-18 · Final", "2026-04-18 · A semi-final", "2025-12-17 · Friendly"])


def test_a_broken_collections_file_still_lists_the_videos(page: Page, match: Match) -> None:
    (match.review.parent.parent / "collections.json").write_text("{}")
    page.goto(match.address)
    expect(page.locator(".group .card")).to_have_count(1)
    expect(page.locator(".group h2")).to_have_count(0)
