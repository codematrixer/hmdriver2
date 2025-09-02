# -*- coding: utf-8 -*-
import time
import threading
from concurrent.futures import ThreadPoolExecutor, wait, FIRST_COMPLETED
from typing import Dict, Any, List, Optional, Union
from lxml import etree
from .proto import Bounds, ElementInfo, Point
from .driver import Driver
from .utils import parse_bounds

# XML相关常量
XML_ROOT_TAG = "orgRoot"
XML_ATTRIBUTE_TYPE = "type"

# 布尔属性列表
BOOL_ATTRIBUTES = ["enabled", "focused", "selected", "checked", "checkable", "clickable", "longClickable", "scrollable"]


class _XPath:
    def __init__(self, d: Driver):
        self._d = d

    def __call__(self, xpath: Union[str, list]) -> '_XPathResult':
        hierarchy_dict: dict | None = self._d.dump_hierarchy()
        if not hierarchy_dict:
            return _XPathResult([], self._d, xpath)

        xml = self._json2xml(hierarchy_dict)
        if xml is None:
            return _XPathResult([], self._d, xpath)

        if isinstance(xpath, list):
            return self._concurrent_xpath_search(xml, xpath)
        return self._single_xpath_search(xml, xpath)

    @staticmethod
    def _sanitize_text(text: str) -> str:
        """快速移除XML不兼容的控制字符"""
        return ''.join(ch for ch in text if 31 < ord(ch) < 127)

    def _single_xpath_search(self, xml: etree.Element, xpath: str) -> '_XPathResult':
        """处理单个XPath查询"""
        try:
            results = xml.xpath(xpath)
        except etree.XPathError as e:
            return _XPathResult([], self._d, xpath)
        return _XPathResult([_XMLElement(node, self._d) for node in results], self._d, xpath)

    def _concurrent_xpath_search(self, xml: etree.Element, xpath_list: List[str]) -> '_XPathResult':
        """
        并发查询多个XPath表达式
        - 返回标准的_XPathResult对象
        - 包含第一个找到结果的表达式的元素
        - 在结果对象中保存命中的XPath表达式
        """
        found_event = threading.Event()
        result_lock = threading.Lock()
        result_elements = []  # 保存找到的元素
        hit_xpath = None  # 保存命中的XPath表达式

        def worker(expr: str):
            nonlocal result_elements, hit_xpath
            # 检查是否已有结果，避免不必要计算
            if found_event.is_set():
                return
            try:
                nodes = xml.xpath(expr)
                if nodes:
                    with result_lock:
                        if not found_event.is_set():  # 双重检查
                            # 保存结果和命中的表达式
                            result_elements = [_XMLElement(node, self._d) for node in nodes]
                            hit_xpath = expr
                            found_event.set()  # 通知其他线程终止
            except etree.XPathError:
                pass  # 忽略单个表达式的语法错误

        # 使用线程池提交任务
        with ThreadPoolExecutor(max_workers=min(len(xpath_list), 10)) as executor:
            futures = [executor.submit(worker, expr) for expr in xpath_list]

            # 等待首个结果或全部完成
            done, _ = wait(futures, return_when=FIRST_COMPLETED)

            # 如果已有结果则立即取消未启动任务
            if found_event.is_set():
                for future in futures:
                    if not future.done():
                        future.cancel()

        # 返回标准化的_XPathResult对象
        return _XPathResult(
            elements=result_elements,
            d=self._d,
            xpath=hit_xpath or " | ".join(xpath_list),  # 使用命中的表达式或组合表达式
            matched_xpath=hit_xpath  # 新增字段保存命中的具体表达式
        )

    @staticmethod
    def _json2xml(hierarchy: Dict[str, Any]) -> etree.Element:
        if not isinstance(hierarchy, dict):
            return etree.Element(XML_ROOT_TAG)  # 空根元素

        stack_xml = [(hierarchy, None)]
        root = None

        while stack_xml:
            current_node, parent_node = stack_xml.pop()
            if not isinstance(current_node, dict):
                print('current_node', current_node)
                continue

            attributes = current_node.get("attributes", {})
            if not isinstance(attributes, dict):
                attributes = {}

            cleaned_attributes = {}
            for k, v in attributes.items():
                if k in BOOL_ATTRIBUTES:
                    cleaned_attributes[k] = v
                else:
                    cleaned_attributes[k] = _XPath._sanitize_text(str(v)) if v is not None else ""

            tag_name = cleaned_attributes.get(XML_ATTRIBUTE_TYPE) or XML_ROOT_TAG
            if not isinstance(tag_name, str):
                tag_name = XML_ROOT_TAG

            node = etree.Element(tag_name, attrib=cleaned_attributes)

            if parent_node is None:
                root = node
            else:
                parent_node.append(node)

            children = current_node.get("children", [])
            if not isinstance(children, list):
                children = []

            valid_children = []
            for child in children:
                if child and isinstance(child, dict):
                    valid_children.append(child)

            for child in reversed(valid_children):
                stack_xml.append((child, node))

        # 最终保障：确保永不返回None
        return root if root is not None else etree.Element(XML_ROOT_TAG)


class _XPathResult:
    __slots__ = ('elements', '_d', '_xpath', '_matched_xpath')

    def __init__(self, elements: List['_XMLElement'], d: Driver, xpath: str, matched_xpath: str = None):
        self.elements = elements
        self._d = d
        self._xpath = xpath  # 原始查询的XPath(单个或组合)
        self._matched_xpath = matched_xpath or xpath  # 实际匹配的XPath

    def find_all(self) -> List['_XMLElement']:
        """返回所有匹配的元素"""
        return self.elements

    @property
    def first(self) -> Optional['_XMLElement']:
        """返回第一个匹配的元素（如果存在）"""
        return self.elements[0] if self.elements else None

    @property
    def count(self) -> int:
        """返回匹配的元素数量"""
        return len(self.elements)

    def exists(self) -> bool:
        """检查是否存在匹配的元素"""
        return len(self.elements) > 0

    def wait(self, exists=True, timeout=1) -> bool:
        start_time = time.perf_counter()
        xpath_obj = _XPath(self._d)  # 创建新的XPath查询对象

        while time.perf_counter() - start_time < timeout:
            # 每次迭代都重新查询
            current_result = xpath_obj(self._xpath)
            current_state = current_result.exists()

            if exists:
                if current_state:
                    # 更新元素列表为当前找到的元素
                    self.elements = current_result.elements
                    return True
            else:
                if not current_state:
                    self.elements = []
                    return True
        # 最终检查
        final_result = xpath_obj(self._xpath)
        final_state = final_result.exists()
        if exists:
            if final_state:
                self.elements = final_result.elements
                return True
            return False
        else:
            if not final_state:
                self.elements = []
                return True
            return False

    def click_first(self):
        """点击第一个匹配的元素"""
        if self.elements:
            self.elements[0].click()

    def click_all(self):
        """点击所有匹配的元素"""
        for element in self.elements:
            element.click()  # 直接点击，元素不存在时会抛出异常

    def input_text(self, text: str):
        """在第一个匹配的元素输入文本"""
        if self.elements:
            self.elements[0].input_text(text)

    @property
    def matched_xpath(self) -> str:
        """返回实际匹配的XPath表达式（多查询时有效）"""
        return self._matched_xpath

    def __repr__(self) -> str:
        return f"<XPathResult: {self.count} matches, xpath='{self.matched_xpath}'>"

    def __getitem__(self, index: int) -> '_XMLElement':
        """通过索引获取元素"""
        return self.elements[index]

    def __iter__(self):
        """支持迭代"""
        return iter(self.elements)

    def __len__(self) -> int:
        """返回元素数量"""
        return self.count


class _XMLElement:
    __slots__ = ('_d', 'attrib', '_bounds', '_center')

    def __init__(self, xpath_node: Any, d: Driver):
        self._d = d
        self.attrib = xpath_node.attrib
        # 边界和中心点
        raw_bounds = self.attrib.get("bounds", "[0,0][0,0]")
        self._bounds = parse_bounds(raw_bounds)
        self._center = self._bounds.get_center()

    @property
    def bounds(self) -> Bounds:
        return self._bounds

    @property
    def center(self) -> Point:
        return self._center

    def click(self):
        """点击元素中心点"""
        self._d.click(self._center.x, self._center.y)

    def double_click(self):
        """双击元素"""
        self._d.double_click(self._center.x, self._center.y)

    def long_click(self):
        """长按元素"""
        self._d.long_click(self._center.x, self._center.y)

    def input_text(self, text):
        """在元素中输入文本"""
        self.click()
        self._d.input_text(text)

    @property
    def id(self):
        return self.attrib.get("id", "")

    @property
    def key(self):
        return self.attrib.get("key", "")

    @property
    def type(self):
        return self.attrib.get("type", "")

    @property
    def text(self):
        return self.attrib.get("text", "")

    @property
    def description(self):
        return self.attrib.get("description", "")

    @property
    def isSelected(self):
        return self.attrib.get("selected", "false") == "true"

    @property
    def isChecked(self):
        return self.attrib.get("checked", "false") == "true"

    @property
    def isEnabled(self):
        return self.attrib.get("enabled", "false") == "true"

    @property
    def isFocused(self):
        return self.attrib.get("focused", "false") == "true"

    @property
    def isCheckable(self):
        return self.attrib.get("checkable", "false") == "true"

    @property
    def isClickable(self):
        return self.attrib.get("clickable", "false") == "true"

    @property
    def isLongClickable(self):
        return self.attrib.get("longClickable", "false") == "true"

    @property
    def isScrollable(self):
        return self.attrib.get("scrollable", "false") == "true"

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
            bounds=self._bounds,
            boundsCenter=self._center
        )
