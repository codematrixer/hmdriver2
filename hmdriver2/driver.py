# -*- coding: utf-8 -*-
import json
import time
import uuid
import atexit
from typing import Type, Tuple, Dict, Union, List, Optional
from functools import cached_property
from weakref import WeakValueDictionary
from .utils import delay
from ._client import HmClient
from ._uiobject import UiObject
from .hdc import list_devices
from .exception import DeviceNotFoundError
from .proto import HypiumResponse, KeyCode, Point, DisplayRotation, DeviceInfo, CommandResult


class Driver:
    _instance: Dict[str, "Driver"] = WeakValueDictionary()  # 改用弱引用字典
    _cleanup_registered = False

    def __new__(cls: Type["Driver"], serial: Optional[str] = None) -> "Driver":
        """
        Ensure that only one instance of Driver exists per serial.
        If serial is None, use the first serial from list_devices().
        """
        serial = cls._prepare_serial(serial)

        if serial not in cls._instance:
            instance = super().__new__(cls)
            cls._instance[serial] = instance
            instance._serial_for_init = serial  # 临时存储serial用于初始化

            # 注册全局清理（仅第一次）
            if not cls._cleanup_registered:
                atexit.register(cls._global_cleanup)
                cls._cleanup_registered = True

        return cls._instance[serial]

    def __init__(self, serial: Optional[str] = None):
        """Initialize only once per instance."""
        if hasattr(self, "_initialized"):
            return

        serial = getattr(self, "_serial_for_init", serial)
        if serial is None:
            raise ValueError("Serial number is required for initialization.")

        self.serial = serial
        print("开始启动", time.time())
        self._client = HmClient(self.serial)
        self._client.start()
        print("启动成功", time.time())
        self.hdc = self._client.hdc
        self._initialized = True
        del self._serial_for_init

    @classmethod
    def _global_cleanup(cls):
        """Safe cleanup during program exit."""
        for serial, instance in list(cls._instance.items()):
            instance.close()
            del cls._instance[serial]

    def close(self):
        """Explicit resource release."""
        if hasattr(self, "_client") and self._client:
            self._client.release()
            self._client = None

    def __call__(self, **kwargs) -> UiObject:
        return UiObject(self._client, **kwargs)

    def _invoke(self, api: str, args=None) -> HypiumResponse:
        if args is None:
            args = []
        return self._client.invoke(api, this="Driver#0", args=args)

    @classmethod
    def _prepare_serial(cls, serial: Optional[str]) -> str:
        """Validate device serial or auto-select first available."""
        devices = list_devices()
        if not devices:
            raise DeviceNotFoundError("No devices found.")

        if serial is None:
            return devices[0]
        if serial not in devices:
            raise DeviceNotFoundError(f"Device [{serial}] not found")
        return serial

    def app_start(self, package_name: str, page_name: Optional[str] = None):
        """
        Start an application on the device.
        If the `package_name` is empty, it will retrieve main ability using `get_app_main_ability`.

        Args:
            package_name (str): The package name of the application.
            page_name (Optional[str]): Ability Name within the application to start.
        """
        if not page_name:
            page_name = self.get_app_main_ability(package_name).get('name', 'MainAbility')
        self._client.hdc.app_start(package_name, page_name)

    def force_app_start(self, package_name: str, page_name: Optional[str] = None):
        self.go_home()
        self.app_stop(package_name)
        self.app_start(package_name, page_name)

    def app_stop(self, package_name: str):
        self._client.hdc.app_stop(package_name)

    def clear_app(self, package_name: str):
        """
        Clear the application's cache and data.
        """
        self._client.hdc.shell(f"bm clean -n {package_name} -c")  # clear cache
        self._client.hdc.shell(f"bm clean -n {package_name} -d")  # clear data

    def install_app(self, apk_path: str):
        self._client.hdc.install(apk_path)

    def uninstall_app(self, package_name: str):
        self._client.hdc.uninstall(package_name)

    def list_apps(self) -> List:
        return self._client.hdc.list_apps()

    def has_app(self, package_name: str) -> bool:
        return self._client.hdc.has_app(package_name)

    def current_app(self) -> Tuple[str, str]:
        """
        Get the current foreground application information.

        Returns:
            Tuple[str, str]: A tuple contain the package_name andpage_name of the foreground application.
                             If no foreground application is found, returns (None, None).
        """

        return self._client.hdc.current_app()

    def get_app_info(self, package_name: str) -> Dict:
        """
        Get detailed information about a specific application.

        Args:
            package_name (str): The package name of the application to retrieve information for.

        Returns:
            Dict: A dictionary containing the application information. If an error occurs during parsing,
                  an empty dictionary is returned.
        """
        app_info = {}
        data: CommandResult = self._client.hdc.shell(f"bm dump -n {package_name}")
        output = data.output
        try:
            json_start = output.find("{")
            json_end = output.rfind("}") + 1
            json_output = output[json_start:json_end]

            app_info = json.loads(json_output)
        except Exception as e:
            print(f"An error occurred:{e}")
        return app_info

    def get_app_abilities(self, package_name: str) -> List[Dict]:
        """
        Get the abilities of an application.

        Args:
            package_name (str): The package name of the application.

        Returns:
            List[Dict]: A list of dictionaries containing the abilities of the application.
        """
        result = []
        app_info = self.get_app_info(package_name)
        hap_module_infos = app_info.get("hapModuleInfos")
        main_entry = app_info.get("mainEntry")
        for hap_module_info in hap_module_infos:
            # 尝试读取moduleInfo
            try:
                ability_infos = hap_module_info.get("abilityInfos")
                module_main = hap_module_info["mainAbility"]
            except Exception as e:
                print(f"解析模块信息项失败, {repr(e)}")
                continue
            # 尝试读取abilityInfo
            for ability_info in ability_infos:
                try:
                    is_launcher_ability = False
                    skills = ability_info['skills']
                    if len(skills) > 0 or "action.system.home" in skills[0]["actions"]:
                        is_launcher_ability = True
                    icon_ability_info = {
                        "name": ability_info["name"],
                        "moduleName": ability_info["moduleName"],
                        "moduleMainAbility": module_main,
                        "mainModule": main_entry,
                        "isLauncherAbility": is_launcher_ability
                    }
                    result.append(icon_ability_info)
                except Exception as e:
                    print(f"解析ability_info项失败, {repr(e)}")
                    continue
        return result

    def get_app_main_ability(self, package_name: str) -> Dict:
        """
        Get the main ability of an application.

        Args:
            package_name (str): The package name of the application to retrieve information for.

        Returns:
            Dict: A dictionary containing the main ability of the application.

        """
        if not (abilities := self.get_app_abilities(package_name)):
            return {}
        for item in abilities:
            score = 0
            if (name := item["name"]) and name == item["moduleMainAbility"]:
                score += 1
            if (module_name := item["moduleName"]) and module_name == item["mainModule"]:
                score += 1
            item["score"] = score
        abilities.sort(key=lambda x: (not x["isLauncherAbility"], -x["score"]))
        return abilities[0]

    @cached_property
    def toast_watcher(self):
        obj = self

        class _Watcher:
            def start(self) -> bool:
                api = "Driver.uiEventObserverOnce"
                resp: HypiumResponse = obj._invoke(api, args=["toastShow"])
                return resp.result

            def get_toast(self, timeout: int = 3) -> Union[str, None]:
                api = "Driver.getRecentUiEvent"
                resp: HypiumResponse = obj._invoke(api, args=[timeout])
                if resp.result:
                    return resp.result.get("text")
                return None

        return _Watcher()

    def go_back(self):
        self._client.hdc.send_key(KeyCode.BACK)

    def go_home(self):
        self._client.hdc.send_key(KeyCode.HOME)

    def press_key(self, key_code: Union[KeyCode, int]):
        self._client.hdc.send_key(key_code)

    def screen_on(self):
        self._client.hdc.wakeup()

    def screen_off(self):
        self._client.hdc.wakeup()
        self.press_key(KeyCode.POWER)

    @delay
    def unlock(self):
        self.screen_on()
        w, h = self.display_size
        self.swipe(0.5 * w, 0.8 * h, 0.5 * w, 0.2 * h, speed=6000)

    @cached_property
    def display_size(self) -> Tuple[int, int]:
        api = "Driver.getDisplaySize"
        resp: HypiumResponse = self._invoke(api)
        w, h = resp.result.get("x"), resp.result.get("y")
        return w, h

    def window_size(self) -> Tuple[int, int]:
        api = "Driver.getDisplaySize"
        resp: HypiumResponse = self._invoke(api)
        w, h = resp.result.get("x"), resp.result.get("y")
        return w, h

    @cached_property
    def display_rotation(self) -> DisplayRotation:
        api = "Driver.getDisplayRotation"
        value = self._invoke(api).result
        return DisplayRotation.from_value(value)

    def set_display_rotation(self, rotation: DisplayRotation):
        """
        Sets the display rotation to the specified orientation.

        Args:
            rotation (DisplayRotation): display rotation.
        """
        api = "Driver.setDisplayRotation"
        self._invoke(api, args=[rotation.value])

    @cached_property
    def device_info(self) -> DeviceInfo:
        """
        Get detailed information about the device.

        Returns:
            DeviceInfo: An object containing various properties of the device.
        """
        hdc = self._client.hdc
        return DeviceInfo(
            productName=hdc.product_name(),
            model=hdc.model(),
            sdkVersion=hdc.sdk_version(),
            sysVersion=hdc.sys_version(),
            cpuAbi=hdc.cpu_abi(),
            wlanIp=hdc.wlan_ip(),
            displaySize=self.display_size,
            displayRotation=self.display_rotation
        )

    @delay
    def open_url(self, url: str, system_browser: bool = True):
        if system_browser:
            # Use the system browser
            self._client.hdc.shell(f"aa start -A ohos.want.action.viewData -e entity.system.browsable -U {url}")
        else:
            # Default method
            self._client.hdc.shell(f"aa start -U {url}")

    def pull_file(self, rpath: str, lpath: str):
        """
        Pull a file from the device to the local machine.

        Args:
            rpath (str): The remote path of the file on the device.
            lpath (str): The local path where the file should be saved.
        """
        self._client.hdc.recv_file(rpath, lpath)

    def push_file(self, lpath: str, rpath: str):
        """
        Push a file from the local machine to the device.

        Args:
            lpath (str): The local path of the file.
            rpath (str): The remote path where the file should be saved on the device.
        """
        self._client.hdc.send_file(lpath, rpath)

    def screenshot(self, path: str) -> str:
        """
        Take a screenshot of the device display.

        Args:
            path (str): The local path to save the screenshot.

        Returns:
            str: The path where the screenshot is saved.
        """
        _uuid = uuid.uuid4().hex
        _tmp_path = f"/data/local/tmp/_tmp_{_uuid}.jpeg"
        self.shell(f"snapshot_display -f {_tmp_path}")
        self.pull_file(_tmp_path, path)
        self.shell(f"rm -rf {_tmp_path}")  # remove local path
        return path

    def shell(self, cmd) -> CommandResult:
        return self._client.hdc.shell(cmd)

    def to_abs_pos(self, x: Union[int, float], y: Union[int, float]) -> Point:
        """
        Convert percentages to absolute screen coordinates.

        Args:
            x (Union[int, float]): X coordinate as a percentage or absolute value.
            y (Union[int, float]): Y coordinate as a percentage or absolute value.

        Returns:
            Point: A Point object with absolute screen coordinates.
        """
        assert x >= 0
        assert y >= 0

        w, h = self.display_size

        if x < 1:
            x = int(w * x)
        if y < 1:
            y = int(h * y)
        return Point(int(x), int(y))

    def click(self, x: Union[int, float], y: Union[int, float]):
        # todo 使用hdc自带的uinput命令点击速度更快
        self._client.hdc.tap(x, y)
        # point = self.to_abs_pos(x, y)
        # api = "Driver.click"
        # self._invoke(api, args=[point.x, point.y])

    def double_click(self, x: Union[int, float], y: Union[int, float]):
        point = self.to_abs_pos(x, y)
        api = "Driver.doubleClick"
        self._invoke(api, args=[point.x, point.y])

    def long_click(self, x: Union[int, float], y: Union[int, float]):
        point = self.to_abs_pos(x, y)
        api = "Driver.longClick"
        self._invoke(api, args=[point.x, point.y])

    def swipe(self, x1, y1, x2, y2, speed=2000):
        """
        Perform a swipe action on the device screen.

        Args:
            x1 (float): The start X coordinate as a percentage or absolute value.
            y1 (float): The start Y coordinate as a percentage or absolute value.
            x2 (float): The end X coordinate as a percentage or absolute value.
            y2 (float): The end Y coordinate as a percentage or absolute value.
            speed (int, optional): The swipe speed in pixels per second. Default is 2000. Range: 200-40000,
            If not within the range, set to default value of 2000.
        """
        point1 = self.to_abs_pos(x1, y1)
        point2 = self.to_abs_pos(x2, y2)

        if speed < 200 or speed > 40000:
            speed = 2000

        api = "Driver.swipe"
        self._invoke(api, args=[point1.x, point1.y, point2.x, point2.y, speed])

    @cached_property
    def swipe_ext(self):
        """
        d.swipe_ext("up")
        d.swipe_ext("up", box=(0.2, 0.2, 0.8, 0.8))
        """
        from ._swipe import SwipeExt
        return SwipeExt(self)

    def input_text(self, text: str):
        """
        在当前焦点输入框中输入文本

        注意：调用此方法前，输入框必须已获得焦点

        Args:
            text: 要输入的文本

        Returns:
            HypiumResponse: API 调用响应
        """
        return self._invoke("Driver.inputText", args=[{"x": 1, "y": 1}, text])

    def dump_hierarchy(self) -> Union[dict, None]:
        """
        导出界面层次结构

        Returns:
            str: 界面层次结构的 JSON 字符串
        """
        # 环形缓冲区要设置大一些，才能获取到消息头和尾部。完美解决
        result = self._client.invoke_captures("captureLayout")
        if result:
            xml_result = result.result
            if isinstance(xml_result, dict):
                return xml_result
            return json.loads(xml_result)
        return None

    @cached_property
    def gesture(self):
        from ._gesture import _Gesture
        return _Gesture(self)

    def _invalidate_cache(self, attribute_name):
        """
        Invalidate the cached property.

        Args:
            attribute_name (str): The name of the attribute to invalidate.
        """
        if attribute_name in self.__dict__:
            del self.__dict__[attribute_name]

    @cached_property
    def xpath(self):
        """
        d.xpath("//*[@text='Hello']").click()
        """
        from ._xpath import _XPath
        return _XPath(self)
