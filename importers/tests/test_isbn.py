import pytest

from checkoutclock_importers.isbn import ISBNError, is_valid_isbn10, is_valid_isbn13, to_isbn13


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("9798000079195", "9798000079195"),
        ("979-8-00-007919-5", "9798000079195"),
        ("ISBN 978-0-306-40615-7", "9780306406157"),
        ("0-306-40615-2", "9780306406157"),
        ("080442957x", "9780804429573"),
        ("9780306406157.0", "9780306406157"),
        (9780306406157, "9780306406157"),
        (9780306406157.0, "9780306406157"),
        ("306406152", "9780306406157"),  # leading zero lost in a spreadsheet
    ],
)
def test_to_isbn13_accepts_common_spellings(raw, expected):
    assert to_isbn13(raw) == expected


@pytest.mark.parametrize("raw", [None, "", "12345", "9780306406158", "9.78031E+12", "abc", 1.5, "1234567890123"])
def test_to_isbn13_rejects_bad_values(raw):
    with pytest.raises(ISBNError):
        to_isbn13(raw)


def test_scientific_notation_message_explains_the_fix():
    with pytest.raises(ISBNError, match="rounded by a spreadsheet"):
        to_isbn13("9.78031E+12")


def test_validators():
    assert is_valid_isbn13("9780306406157")
    assert not is_valid_isbn13("1230306406157")  # wrong prefix
    assert is_valid_isbn10("0306406152")
    assert not is_valid_isbn10("0306406153")
