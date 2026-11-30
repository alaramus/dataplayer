"""DynamoDB's typed values as text and back (D512), and expressions built only
of placeholders (D513)."""

import pytest

from app.adapters.dynamodb.expressions import (
    Placeholders,
    all_equal,
    condition,
    key_condition,
)
from app.adapters.dynamodb.values import (
    canonical,
    from_typed_json,
    parsed,
    plain_only,
    read_cell,
    typed_json,
)
from app.adapters.fetch import InFilter, NullFilter, ScalarFilter


def test_a_scalar_is_its_text_and_a_number_keeps_its_digits() -> None:
    assert read_cell({"S": "hello"}) == "hello"
    assert read_cell({"N": "12345678901234567890.000000000000000001"}) == "12345678901234567890.000000000000000001"
    assert read_cell({"B": b"\x00\xff"}) == "AP8="
    assert read_cell({"BOOL": False}) == "false"
    assert read_cell({"NULL": True}) is None
    assert read_cell(None) is None


def test_a_set_list_and_map_cross_as_json_with_numbers_unquoted() -> None:
    assert read_cell({"SS": ["a", "b"]}) == '["a", "b"]'
    assert read_cell({"NS": ["1", "2.50"]}) == "[1, 2.50]"
    nested = {"M": {"n": {"N": "1e3"}, "l": {"L": [{"S": "x"}, {"NULL": True}, {"BOOL": True}]}}}
    assert read_cell(nested) == '{"n": 1e3, "l": ["x", null, true]}'


def test_text_is_read_back_as_the_attribute_s_type() -> None:
    assert parsed("007", "S") == {"S": "007"}
    assert parsed("007", "mixed") == {"S": "007"}
    assert parsed(" 7.50 ", "N") == {"N": "7.50"}
    assert parsed("AP8=", "B") == {"B": b"\x00\xff"}
    assert parsed("TRUE", "BOOL") == {"BOOL": True}
    assert parsed('["a", "b"]', "SS") == {"SS": ["a", "b"]}
    assert parsed("[1, 2.5]", "NS") == {"NS": ["1", "2.5"]}
    assert parsed('{"a": [1, "x", null]}', "M") == {"M": {"a": {"L": [{"N": "1"}, {"S": "x"}, {"NULL": True}]}}}


@pytest.mark.parametrize(
    ("text", "tag"),
    [
        ("seven", "N"),
        ("NaN", "N"),
        ("1" * 39, "N"),
        ("1e126", "N"),
        ("not base64!", "B"),
        ("yes", "BOOL"),
        ("[]", "SS"),
        ('["a", "a"]', "SS"),
        ("[1]", "SS"),
        ('{"a": 1}', "L"),
        ("[1]", "M"),
    ],
)
def test_text_a_type_cannot_hold_is_refused(text: str, tag: str) -> None:
    with pytest.raises(ValueError):
        parsed(text, tag)  # type: ignore[arg-type]  # the tags are spelled as the test's parameters


def test_a_key_crosses_a_handle_as_exactly_itself() -> None:
    for value in ({"S": "a"}, {"N": "1.50"}, {"B": b"\x01\x02"}, {"M": {"x": {"BS": [b"\x01"]}}}):
        assert from_typed_json(typed_json(value)) == value


def test_a_set_digests_the_same_in_any_order() -> None:
    assert canonical({"s": {"SS": ["b", "a"]}}) == canonical({"s": {"SS": ["a", "b"]}})


def test_a_list_holding_a_set_or_bytes_is_not_plain() -> None:
    assert plain_only({"L": [{"S": "a"}, {"M": {"n": {"N": "1"}}}]})
    assert not plain_only({"L": [{"SS": ["a"]}]})
    assert not plain_only({"M": {"b": {"B": b"\x00"}}})
    assert plain_only({"SS": ["a"]})


def test_a_filter_names_its_attribute_and_value_only_by_placeholder() -> None:
    places = Placeholders()
    hostile = 'status) OR (attribute_exists(#x'
    text = condition(ScalarFilter(column=hostile, op="eq", value="') OR 1=1"), "S", places)
    assert text == "#n0 = :v0"
    assert places.names == {"#n0": hostile}
    assert places.values == {":v0": {"S": "') OR 1=1"}}


def test_every_operator_becomes_its_expression() -> None:
    places = Placeholders()
    assert condition(ScalarFilter(column="a", op="starts_with", value="x"), "S", places) == "begins_with(#n0, :v0)"
    assert condition(ScalarFilter(column="a", op="contains", value="x"), "SS", places) == "contains(#n0, :v1)"
    assert condition(InFilter(column="n", op="in", values=["1", "2"]), "N", places) == "#n1 IN (:v2, :v3)"
    assert condition(NullFilter(column="a", op="is_null"), "S", places) == (
        "(attribute_not_exists(#n0) OR attribute_type(#n0, :v4))"
    )
    assert places.values[":v4"] == {"S": "NULL"}
    with pytest.raises(ValueError, match="Invalid value"):
        condition(ScalarFilter(column="n", op="gt", value="many"), "N", places)


def test_a_sort_key_takes_one_condition_or_two_bounds() -> None:
    places = Placeholders()
    low = ScalarFilter(column="placed", op="gte", value="1")
    high = ScalarFilter(column="placed", op="lte", value="9")
    assert key_condition([low, high], "N", places) == "#n0 BETWEEN :v0 AND :v1"
    with pytest.raises(ValueError, match="once"):
        key_condition([low, ScalarFilter(column="placed", op="gt", value="2")], "N", places)


def test_an_unchanged_item_is_every_attribute_equal() -> None:
    places = Placeholders()
    assert all_equal({"id": {"S": "a"}, "n": {"N": "1"}}, places) == "#n0 = :v0 AND #n1 = :v1"
