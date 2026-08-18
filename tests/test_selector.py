# -*- coding: utf-8 -*-
"""No-device tests for selector allowlist and On.* construction (issue #53)."""

import pytest

from hmdriver2.proto import HypiumResponse
from hmdriver2._uiobject import (
    ALLOWED_SELECTOR_KEYS,
    ByType,
    MatchPattern,
    UiObject,
    build_on_args,
    iter_on_calls,
    resolve_on_selector,
)


class FakeClient:
    def __init__(self):
        self.calls = []
        self._n = 0

    def invoke(self, api, this="Driver#0", args=None):
        args = [] if args is None else args
        self.calls.append({"api": api, "this": this, "args": list(args)})
        self._n += 1
        return HypiumResponse(result=f"On#{self._n}")


def test_allowlist_keeps_existing_exact_keys():
    for key in (
        "id", "key", "text", "type", "description",
        "clickable", "longClickable", "scrollable", "enabled",
        "focused", "selected", "checked", "checkable",
    ):
        assert ByType.verify(key)
        assert key in ALLOWED_SELECTOR_KEYS


def test_allowlist_accepts_official_fuzzy_and_regex_aliases():
    for key in (
        "textContains", "textStartsWith", "textEndsWith", "textMatches", "textMatchesIcase",
        "descriptionContains", "descriptionStartsWith", "descriptionEndsWith",
        "descriptionMatches", "descriptionMatchesIcase",
        "idContains", "idMatches",
        "typeContains", "typeMatches",
    ):
        assert ByType.verify(key), key
        assert key in ALLOWED_SELECTOR_KEYS


def test_allowlist_rejects_unknown_and_fake_on_methods():
    for key in ("textContain", "xpath", "resourceId", "className", "hint", "visible"):
        assert not ByType.verify(key)
        with pytest.raises(ReferenceError, match=f"{key} is not allowed"):
            UiObject(None, **{key: "x"})


def test_issue53_text_contains_is_allowed():
    obj = UiObject(None, textContains="同意")
    assert obj._selector_calls() == [("On.text", ["同意", MatchPattern.CONTAINS])]


def test_text_matches_maps_to_on_text_reg_exp():
    obj = UiObject(None, textMatches=r"^ok\d+$")
    assert obj._selector_calls() == [("On.text", [r"^ok\d+$", MatchPattern.REG_EXP])]


def test_description_contains_maps_to_on_description():
    obj = UiObject(None, descriptionContains="icon")
    assert obj._selector_calls() == [("On.description", ["icon", MatchPattern.CONTAINS])]


def test_exact_text_stays_single_arg():
    obj = UiObject(None, text="showToast")
    assert obj._selector_calls() == [("On.text", ["showToast"])]


def test_combine_type_and_text_contains():
    obj = UiObject(None, type="Button", textContains="Toast")
    assert obj._selector_calls() == [
        ("On.type", ["Button"]),
        ("On.text", ["Toast", MatchPattern.CONTAINS]),
    ]


def test_is_after_is_not_an_on_call():
    obj = UiObject(None, textContains="a", isAfter=True)
    assert obj._isAfter is True
    assert obj._selector_calls() == [("On.text", ["a", MatchPattern.CONTAINS])]


def test_index_is_not_an_on_call():
    obj = UiObject(None, textMatches=r"tab_.*", index=2)
    assert obj._index == 2
    assert obj._selector_calls() == [("On.text", [r"tab_.*", MatchPattern.REG_EXP])]


def test_conflict_text_and_text_contains():
    with pytest.raises(ReferenceError, match="conflicts"):
        UiObject(None, text="a", textContains="b")


def test_matchpattern_official_int_values():
    assert int(MatchPattern.EQUALS) == 0
    assert int(MatchPattern.CONTAINS) == 1
    assert int(MatchPattern.STARTS_WITH) == 2
    assert int(MatchPattern.ENDS_WITH) == 3
    assert int(MatchPattern.REG_EXP) == 4
    assert int(MatchPattern.REG_EXP_ICASE) == 5


def test_resolve_and_build_on_args():
    assert resolve_on_selector("textContains") == ("text", MatchPattern.CONTAINS)
    assert resolve_on_selector("textMatches") == ("text", MatchPattern.REG_EXP)
    assert resolve_on_selector("text") == ("text", None)
    assert build_on_args("x", None) == ["x"]
    assert build_on_args("x", MatchPattern.CONTAINS) == ["x", 1]
    assert build_on_args(r"^a", MatchPattern.REG_EXP) == [r"^a", 4]


def test_iter_on_calls_never_emits_fake_on_textcontains():
    calls = list(iter_on_calls({"textContains": "foo", "descriptionMatches": r"bar.*"}))
    apis = [api for api, _ in calls]
    assert apis == ["On.text", "On.description"]
    assert "On.textContains" not in apis
    assert "On.textMatches" not in apis


def test_get_by_invokes_on_text_with_matchpattern():
    client = FakeClient()
    obj = UiObject(client, textContains="Toast")
    by = obj._UiObject__get_by()
    assert by.value == "On#1"
    assert client.calls == [
        {"api": "On.text", "this": "On#seed", "args": ["Toast", 1]},
    ]


def test_get_by_invokes_regex_and_exact_combination():
    client = FakeClient()
    obj = UiObject(client, type="Button", textMatches=r"^show")
    obj._UiObject__get_by()
    assert client.calls == [
        {"api": "On.type", "this": "On#seed", "args": ["Button"]},
        {"api": "On.text", "this": "On#seed", "args": [r"^show", 4]},
    ]
