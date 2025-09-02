# -*- coding: utf-8 -*-
import enum
import time
from typing import List, Union, Optional, Any
from ._client import HmClient
from .exception import ElementNotFoundError
from .proto import ComponentData, ByData, HypiumResponse, Point, Bounds, ElementInfo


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
    isBefore = "isBefore"  # 表示找前一个元素
    isAfter = "isAfter"  # 表示找后一个元素

    @classmethod
    def verify(cls, value):
        return any(value == item.value for item in cls)


class UiElement:
    """表示单个UI元素，封装所有元素操作"""

    def __init__(self, client: HmClient, component: ComponentData) -> None:
        self._client = client
        self._component = component
        self._last_check_time = 0  # 记录最后检查时间
        self._cached_state = None  # 缓存元素状态
        self._state_cache = {}
        self._cache_expiry = 0

    def __operate(self, api, args=None):
        if args is None:
            args = []
        resp: HypiumResponse = self._client.invoke(api, this=self._component.value, args=args)
        return resp.result

    def _get_cached_property(self, prop_name: str) -> Any:
        """带缓存的属性获取"""
        current_time = time.perf_counter()
        if current_time - self._cache_expiry < UiObject.CACHE_TTL:
            return self._state_cache.get(prop_name)

        # 刷新整个状态缓存
        self._state_cache = {
            key: self.__operate(f"Component.{key}")
            for key in (
                "isSelected", "isChecked", "isEnabled",
                "isFocused", "isClickable", "isLongClickable"
            )
        }
        self._cache_expiry = current_time
        return self._state_cache.get(prop_name)

    @property
    def id(self) -> str:
        return self._get_cached_property("getId")

    @property
    def key(self) -> str:
        return self._get_cached_property("getId")

    @property
    def type(self) -> str:
        return self._get_cached_property("getType")

    @property
    def text(self) -> str:
        return self._get_cached_property("getText")

    @property
    def description(self) -> str:
        return self._get_cached_property("getDescription")

    @property
    def isSelected(self) -> bool:

        return self._get_cached_property("isSelected")

    @property
    def isChecked(self) -> bool:
        return self._get_cached_property("isChecked")

    @property
    def isEnabled(self) -> bool:
        return self._get_cached_property("isEnabled")

    @property
    def isFocused(self) -> bool:
        return self._get_cached_property("isFocused")

    @property
    def isCheckable(self) -> bool:
        return self._get_cached_property("isCheckable")

    @property
    def isClickable(self) -> bool:
        return self._get_cached_property("isClickable")

    @property
    def isLongClickable(self) -> bool:
        return self._get_cached_property("isLongClickable")

    @property
    def isScrollable(self) -> bool:
        return self._get_cached_property("isScrollable")

    @property
    def bounds(self) -> Bounds:
        _raw = self._get_cached_property("getBounds")
        return Bounds(**_raw)

    @property
    def boundsCenter(self) -> Point:
        _raw = self._get_cached_property("getBoundsCenter")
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

    def click(self):
        print(111)
        return self.__operate("Component.click")

    def double_click(self):
        return self.__operate("Component.doubleClick")

    def long_click(self):
        return self.__operate("Component.longClick")

    def drag_to(self, element: 'UiElement'):
        return self.__operate("Component.dragTo", [element._component.value])

    def input_text(self, text: str):
        return self.__operate("Component.inputText", [text])

    def clear_text(self):
        return self.__operate("Component.clearText")

    def pinch_in(self, scale: float = 0.5):
        return self.__operate("Component.pinchIn", [scale])

    def pinch_out(self, scale: float = 2):
        return self.__operate("Component.pinchOut", [scale])


class UiElementList:
    """管理多个UI元素的集合类"""

    def __init__(self, elements: List[UiElement]) -> None:
        self.elements = elements

    def __len__(self):
        return len(self.elements)

    def __getitem__(self, index):
        return self.elements[index]

    def __iter__(self):
        return iter(self.elements)

    @property
    def first(self) -> Optional[UiElement]:
        return self.elements[0] if self.elements else None

    @property
    def last(self) -> Optional[UiElement]:
        return self.elements[-1] if self.elements else None

    def click_all(self):
        for element in self.elements:
            element.click()

    def get_by_index(self, index: int) -> Optional[UiElement]:
        if 0 <= index < len(self.elements):
            return self.elements[index]
        return None


class UiObject:
    DEFAULT_TIMEOUT = 2
    POLL_INTERVAL = 0.001  # 10ms轮询间隔
    CACHE_TTL = 0.05  # 缓存有效期200ms

    def __init__(self, client: HmClient, **kwargs) -> None:
        self._client = client
        self._raw_kwargs = kwargs
        self._isBefore = kwargs.pop("isBefore", False)
        self._isAfter = kwargs.pop("isAfter", False)
        self._kwargs = kwargs
        self.__verify()
        self._cache = None  # 查找结果缓存
        self._cache_time = 0  # 缓存时间戳
        self._by_cache = None  # ByData缓存

    def __str__(self) -> str:
        return f"UiObject [{self._raw_kwargs}"

    def __verify(self):
        for k, v in self._kwargs.items():
            if not ByType.verify(k):
                raise ReferenceError(f"{k} is not allowed.")

    def _invalidate_cache(self):
        """使缓存失效"""
        self._cache = None
        self._cache_time = 0
        self._by_cache = None

    @property
    def count(self) -> int:
        elements = self.find_components()
        return len(elements) if elements else 0

    def __len__(self):
        return self.count

    def exists(self, timeout=0) -> bool:
        """检查元素是否存在，支持即时检测"""
        return len(self.find_components(timeout, use_cache=False)) > 0

    def wait(self, exists=True, timeout=1) -> bool:
        """等待元素出现或消失，延迟控制在10ms以内"""
        start_time = time.perf_counter()
        last_state = self.exists(0)

        # 初始状态检查
        if exists == last_state:
            return exists

        # 优化后的轮询逻辑
        while time.perf_counter() - start_time < timeout:
            current_state = self.exists(0)
            # 状态变化立即返回
            if current_state != last_state:
                if exists == current_state:
                    return True
                last_state = current_state

            time.sleep(self.POLL_INTERVAL)

        # 超时后最终检查
        return exists == self.exists(0)

    def _poll_for_elements(self, timeout) -> list:
        """封装轮询逻辑"""
        start_time = time.perf_counter()
        while True:
            if components := self.__find_components():
                return [UiElement(self._client, comp) for comp in components]

            # 超时或无需轮询时退出
            if timeout <= 0 or (time.perf_counter() - start_time) >= timeout:
                return []

            time.sleep(self.POLL_INTERVAL)

    def find_components(self, timeout=DEFAULT_TIMEOUT, use_cache=True) -> UiElementList:
        """改进的查找方法，支持禁用缓存"""
        current_time = time.perf_counter()

        # 缓存有效且启用缓存时直接返回
        if use_cache and self._cache and current_time - self._cache_time < self.CACHE_TTL:
            return UiElementList(self._cache)

        # 直接查找或轮询逻辑
        elements = self._poll_for_elements(timeout)

        # 更新缓存
        self._cache = elements
        self._cache_time = time.perf_counter()
        return UiElementList(elements)

    def __find_components(self) -> Union[List[ComponentData], None]:
        """查找组件并缓存ByData"""
        if self._by_cache:
            by = self._by_cache
        else:
            by = self.__get_by()
            self._by_cache = by

        resp: HypiumResponse = self._client.invoke("Driver.findComponents", args=[by.value])
        if not resp.result:
            return None
        return [ComponentData(item) for item in resp.result]

    def __get_by(self) -> ByData:
        """链式构建 ByData 对象"""
        seed = None
        # 动态构建查询链
        for k, v in self._kwargs.items():
            api = f"On.{k}"
            this = seed or "On#seed"
            resp = self._client.invoke(api, this, [v])
            seed = resp.result

        # 处理位置关系
        position_actions = {
            "isBefore": "On.isBefore",
            "isAfter": "On.isAfter"
        }
        for attr, api in position_actions.items():
            if getattr(self, f"_{attr}", False):
                resp = self._client.invoke(api, seed, [seed])
                seed = resp.result

        return ByData(seed)

    # def _perform_action(self, action: str, *args, **kwargs):
    #     """统一操作调度方法"""
    #     elements = self.find_components()
    #     if not elements or not elements.first:
    #         if kwargs.get("ignore_not_found"):
    #             return
    #         raise ElementNotFoundError(f"Element({self}) not found")
    #
    #     # 动态调用 UiElement 方法
    #     method = getattr(elements.first, action)
    #     return method(*args)

    def click(self):
        """点击找到的第一个元素"""
        elements = self.find_components()
        if not elements:
            raise ElementNotFoundError(f"Element({self}) not found")
        elements.first.click()

    def click_first(self):
        """点击找到的第一个元素"""
        elements = self.find_components()
        if not elements:
            raise ElementNotFoundError(f"Element({self}) not found")
        elements.first.click()

    def info(self):
        """点击找到的第一个元素"""
        elements = self.find_components()
        if not elements:
            raise ElementNotFoundError(f"Element({self}) not found")
        return elements.first.info

    def double_click(self):
        """点击找到的第一个元素"""
        elements = self.find_components()
        if not elements:
            raise ElementNotFoundError(f"Element({self}) not found")
        elements.first.double_click()

    def long_click(self):
        """点击找到的第一个元素"""
        elements = self.find_components()
        if not elements:
            raise ElementNotFoundError(f"Element({self}) not found")
        elements.first.long_click()

    def drag_to(self, element: 'UiElement'):
        """点击找到的第一个元素"""
        elements = self.find_components()
        if not elements:
            raise ElementNotFoundError(f"Element({self}) not found")
        elements.first.drag_to(element)

    def input_text(self, text: str):
        """点击找到的第一个元素"""
        elements = self.find_components()
        if not elements:
            raise ElementNotFoundError(f"Element({self}) not found")
        elements.first.input_text(text)

    def clear_text(self):
        """点击找到的第一个元素"""
        elements = self.find_components()
        if not elements:
            raise ElementNotFoundError(f"Element({self}) not found")
        elements.first.clear_text()

    def pinch_in(self, scale: float = 0.5):
        """点击找到的第一个元素"""
        elements = self.find_components()
        if not elements:
            raise ElementNotFoundError(f"Element({self}) not found")
        elements.first.pinch_in(scale)

    def pinch_out(self, scale: float = 2):
        """点击找到的第一个元素"""
        elements = self.find_components()
        if not elements:
            raise ElementNotFoundError(f"Element({self}) not found")
        elements.first.pinch_out(scale)
