import pytest

from congress_parser.utils.citation import remove_citations, resolve_citations


@pytest.mark.parametrize(
    "text",
    [
        "as defined in section 254b of this title to improve",
        "under section 254b, 254c, or 256a of this title.",
        "Rights Act. Section 603 of such Act applies.",
    ],
)
def test_tags_are_all_that_is_added(text):
    assert remove_citations(resolve_citations(text, "42")) == text
