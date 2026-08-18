# -*- coding: utf-8 -*-

import enum
import time
from typing import Dict, Iterator, List, Optional, Tuple, Union

from . import logger
from .utils import delay
from ._client import HmClient
from .exception import ElementNotFoundError
from .proto import ComponentData, ByData, HypiumResponse, Point, Bounds, ElementInfo


class MatchPattern(enum.IntEnum):
    """
    Official ``@ohos.UiTest`` / ``@kit.TestKit`` MatchPattern values.

    Used as the optional second argument of ``On.text`` / ``On.description`` /
    ``On.id`` / ``On.type`` (see OpenHarmony js-apis-uitest). There is no native
    ``On.textContains`` / ``On.textMatches`` method — those Python kwargs are
    aliases that map to ``On.<attr>(value, MatchPattern)``.
    """
    EQUALS = 0
    CONTAINS = 1
    STARTS_WITH = 2
    ENDS_WITH = 3
    REG_EXP = 4          # API 18+
    REG_EXP_ICASE = 5    # API 18+


# User kwargs -> official On.<name> + optional MatchPattern.
# Exact keys keep the historical single-arg On.* call (default EQUALS).
# Fuzzy / regex names are Python aliases only; the wire API is always On.text, etc.
_ON_SELECTOR: Dict[str, Tuple[str, Optional[MatchPattern]]] = {
    "id": ("id", None),
    "key": ("key", None),
    "text": ("text", None),
    "type": ("type", None),
    "description": ("description", None),
    "clickable": ("clickable", None),
    "longClickable": ("longClickable", None),
    "scrollable": ("scrollable", None),
    "enabled": ("enabled", None),
    "focused": ("focused", None),
    "selected": ("selected", None),
    "checked": ("checked", None),
    "checkable": ("checkable", None),
    # On.text(txt, pattern?) — API 9+ (REG_EXP / REG_EXP_ICASE: API 18+)
    "textContains": ("text", MatchPattern.CONTAINS),
    "textStartsWith": ("text", MatchPattern.STARTS_WITH),
    "textEndsWith": ("text", MatchPattern.ENDS_WITH),
    "textMatches": ("text", MatchPattern.REG_EXP),
    "textMatchesIcase": ("text", MatchPattern.REG_EXP_ICASE),
    # On.description(val, pattern?) — API 11+
    "descriptionContains": ("description", MatchPattern.CONTAINS),
    "descriptionStartsWith": ("description", MatchPattern.STARTS_WITH),
    "descriptionEndsWith": ("description", MatchPattern.ENDS_WITH),
    "descriptionMatches": ("description", MatchPattern.REG_EXP),
    "descriptionMatchesIcase": ("description", MatchPattern.REG_EXP_ICASE),
    # On.id(id, pattern) — two-arg form API 18+
    "idContains": ("id", MatchPattern.CONTAINS),
    "idStartsWith": ("id", MatchPattern.STARTS_WITH),
    "idEndsWith": ("id", MatchPattern.ENDS_WITH),
    "idMatches": ("id", MatchPattern.REG_EXP),
    "idMatchesIcase": ("id", MatchPattern.REG_EXP_ICASE),
    # On.type(tp, pattern) — two-arg form API 18+
    "typeContains": ("type", MatchPattern.CONTAINS),
    "typeStartsWith": ("type", MatchPattern.STARTS_WITH),
    "typeEndsWith": ("type", MatchPattern.ENDS_WITH),
    "typeMatches": ("type", MatchPattern.REG_EXP),
    "typeMatchesIcase": ("type", MatchPattern.REG_EXP_ICASE),
}

ALLOWED_SELECTOR_KEYS = frozenset(_ON_SELECTOR.keys())


def resolve_on_selector(key: str) -> Tuple[str, Optional[MatchPattern]]:
    """Map a user selector kwarg to the official On method name and MatchPattern."""
    return _ON_SELECTOR[key]


def build_on_args(value, pattern: Optional[MatchPattern]) -> list:
    """Build Hypium ``args`` for ``On.<name>``. Exact match stays single-arg."""
    if pattern is None:
        return [value]
    return [value, int(pattern)]


def iter_on_calls(kwargs: dict) -> Iterator[Tuple[str, list]]:
    """Yield planned ``(api, args)`` Hypium On.* invokes for the given kwargs."""
    for key, value in kwargs.items():
        on_name, pattern = resolve_on_selector(key)
        yield f"On.{on_name}", build_on_args(value, pattern)


class ByType(enum.Enum):
    id = "id"
    key = "key"
    text = "text"
    type = "type"
    description = "description"
    clickable = "clickable"
    longClickable = "longClickable"
    scrollable = "scrollable"
    enabled = "enabled"
    focused = "focused"
    selected = "selected"
    checked = "checked"
    checkable = "checkable"
    isBefore = "isBefore"
    isAfter = "isAfter"

    @classmethod
    def verify(cls, value):
        if value in _ON_SELECTOR:
            return True
        return any(value == item.value for item in cls)


class UiObject:
    DEFAULT_TIMEOUT = 2

    def __init__(self, client: HmClient, **kwargs) -> None:
        self._client = client
        self._raw_kwargs = kwargs

        self._index = kwargs.pop("index", 0)
        self._isBefore = kwargs.pop("isBefore", False)
        self._isAfter = kwargs.pop("isAfter", False)

        self._kwargs = kwargs
        self.__verify()

        self._component: Union[ComponentData, None] = None  # cache

    def __str__(self) -> str:
        return f"UiObject [{self._raw_kwargs}"

    def __verify(self):
        seen_on = {}
        for k, v in self._kwargs.items():
            if not ByType.verify(k):
                raise ReferenceError(f"{k} is not allowed.")
            on_name, _ = resolve_on_selector(k)
            if on_name in seen_on:
                raise ReferenceError(
                    f"{k} conflicts with {seen_on[on_name]}; both map to On.{on_name}."
                )
            seen_on[on_name] = k

    def _selector_calls(self) -> List[Tuple[str, list]]:
        """Planned Hypium On.* invokes for this selector (no device required)."""
        return list(iter_on_calls(self._kwargs))

    @property
    def count(self) -> int:
        eleements = self.__find_components()
        return len(eleements) if eleements else 0

    def __len__(self):
        return self.count

    def exists(self, retries: int = 2, wait_time=1) -> bool:
        obj = self.find_component(retries, wait_time)
        return True if obj else False

    def __set_component(self, component: ComponentData):
        self._component = component

    def find_component(self, retries: int = 1, wait_time=1) -> ComponentData:
        for attempt in range(retries):
            components = self.__find_components()
            if components and self._index < len(components):
                self.__set_component(components[self._index])
                return self._component

            if attempt < retries:
                time.sleep(wait_time)
                logger.info(f"Retry found element {self}")

        return None

    # useless
    def __find_component(self) -> Union[ComponentData, None]:
        by: ByData = self.__get_by()
        resp: HypiumResponse = self._client.invoke("Driver.findComponent", args=[by.value])
        if not resp.result:
            return None
        return ComponentData(resp.result)

    def __find_components(self) -> Union[List[ComponentData], None]:
        by: ByData = self.__get_by()
        resp: HypiumResponse = self._client.invoke("Driver.findComponents", args=[by.value])
        if not resp.result:
            return None
        components: List[ComponentData] = []
        for item in resp.result:
            components.append(ComponentData(item))

        return components

    def __get_by(self) -> ByData:
        for api, args in iter_on_calls(self._kwargs):
            this = "On#seed"
            resp: HypiumResponse = self._client.invoke(api, this, args=args)
            this = resp.result

        if self._isBefore:
            resp: HypiumResponse = self._client.invoke("On.isBefore", this="On#seed", args=[resp.result])

        if self._isAfter:
            resp: HypiumResponse = self._client.invoke("On.isAfter", this="On#seed", args=[resp.result])

        return ByData(resp.result)

    def __operate(self, api, args=[], retries: int = 2):
        if not self._component:
            if not self.find_component(retries):
                raise ElementNotFoundError(f"Element({self}) not found after {retries} retries")

        resp: HypiumResponse = self._client.invoke(api, this=self._component.value, args=args)
        return resp.result

    @property
    def id(self) -> str:
        return self.__operate("Component.getId")

    @property
    def key(self) -> str:
        return self.__operate("Component.getId")

    @property
    def type(self) -> str:
        return self.__operate("Component.getType")

    @property
    def text(self) -> str:
        return self.__operate("Component.getText")

    @property
    def description(self) -> str:
        return self.__operate("Component.getDescription")

    @property
    def isSelected(self) -> bool:
        return self.__operate("Component.isSelected")

    @property
    def isChecked(self) -> bool:
        return self.__operate("Component.isChecked")

    @property
    def isEnabled(self) -> bool:
        return self.__operate("Component.isEnabled")

    @property
    def isFocused(self) -> bool:
        return self.__operate("Component.isFocused")

    @property
    def isCheckable(self) -> bool:
        return self.__operate("Component.isCheckable")

    @property
    def isClickable(self) -> bool:
        return self.__operate("Component.isClickable")

    @property
    def isLongClickable(self) -> bool:
        return self.__operate("Component.isLongClickable")

    @property
    def isScrollable(self) -> bool:
        return self.__operate("Component.isScrollable")

    @property
    def bounds(self) -> Bounds:
        _raw = self.__operate("Component.getBounds")
        _raw = {k: v for k, v in _raw.items() if k in {"bottom", "left", "right", "top"}}
        return Bounds(**_raw)

    @property
    def boundsCenter(self) -> Point:
        _raw = self.__operate("Component.getBoundsCenter")
        _raw = {k: v for k, v in _raw.items() if k in {"x", "y"}}
        return Point(**_raw)

    @property
    def info(self) -> ElementInfo:
        return ElementInfo(
            id=self.id,
            key=self.key,
            type=self.type,
            text=self.text,
            description=self.description,
            isSelected=self.isSelected,
            isChecked=self.isChecked,
            isEnabled=self.isEnabled,
            isFocused=self.isFocused,
            isCheckable=self.isCheckable,
            isClickable=self.isClickable,
            isLongClickable=self.isLongClickable,
            isScrollable=self.isScrollable,
            bounds=self.bounds,
            boundsCenter=self.boundsCenter)

    @delay
    def click(self):
        return self.__operate("Component.click")

    @delay
    def click_if_exists(self):
        try:
            return self.__operate("Component.click")
        except ElementNotFoundError:
            pass

    @delay
    def double_click(self):
        return self.__operate("Component.doubleClick")

    @delay
    def long_click(self):
        return self.__operate("Component.longClick")

    @delay
    def drag_to(self, component: ComponentData):
        return self.__operate("Component.dragTo", [component.value])

    @delay
    def input_text(self, text: str):
        return self.__operate("Component.inputText", [text])

    @delay
    def clear_text(self):
        return self.__operate("Component.clearText")

    @delay
    def pinch_in(self, scale: float = 0.5):
        return self.__operate("Component.pinchIn", [scale])

    @delay
    def pinch_out(self, scale: float = 2):
        return self.__operate("Component.pinchOut", [scale])
