from ibx_deis.quotes import check

LINK = "[Ch. 2, p. 2](https://www.mta.info/document/1#page=2)"
PAGES = [
    "The first page says little.",
    "Trains would run every 5 min-\nutes at “peak” hours,",
    "all day.",
]


def results(quote: str) -> tuple[int, list[str]]:
    return check(f"Text.\n\n{quote}\n\n{LINK}\n", {"1": PAGES})


def test_layout_does_not_matter() -> None:
    assert results('> Trains would run every 5 minutes at "peak" hours, all day.') == (1, [])


def test_each_side_of_an_ellipsis_is_checked() -> None:
    right, [wrong] = results("> Trains would run every ... two minutes, all night long.")
    assert right == 1
    assert wrong.startswith("line 3: not found (1 p. 2)")


def test_a_quote_has_to_be_on_the_page_it_links_to() -> None:
    _, [wrong] = results("> The first page says little.")
    assert "on another page" in wrong


def test_a_quote_needs_a_link() -> None:
    assert check("> Trains would run every 5 minutes.\n", {}) == (0, ["line 1: no link"])
