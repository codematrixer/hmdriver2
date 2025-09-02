import time
from hmdriver2.driver import Driver


class TestExample:
    demo_test = None

    @classmethod
    def setup_class(cls):
        """类级别的前置方法，整个测试类只执行一次"""
        cls.demo_test = Driver("2PM0224423003375")
        cls.demo_test.app_start(package_name="com.qihoo.smartoh", page_name="EntryAbility")

    @classmethod
    def teardown_class(cls):
        """类级别的后置方法，整个测试类只执行一次"""
        cls.demo_test = None
        print("Driver closed")

    def setup_method(self):
        """完全对齐 uiautomator2的元素查询，属性获取"""
        # text 查询
        ele = self.demo_test(text='settings')
        print(ele.info)
        ele.click()
        self.demo_test.go_back()

        # 对齐uiautomator2 仅方法名不一样
        # 1. 判断元素消失或出现
        # 在指定时间内，如10秒内等待元素消失 或 出现。当符合条件是返回True; 否则10秒超时后，返回False
        # 1.1 text 等其他选择器
        ele_exist = self.demo_test(text='settings').wait(exists=True, timeout=10)  # exists=False 当元消失返回True
        print("元素状态", ele_exist)

        # 1.2 xpath
        xpath_exist = self.demo_test.xpath('//*[contains(@text,"card_5081e5dd2d6a")]').wait(exists=True, timeout=10)
        print("元素状态", xpath_exist)

        # 2. 元素查询
        # 2.1 text 等其他选择器
        # 10秒内一直查询，直到10秒超时： 默认返回多元素列表，对齐 uiautomator2
        text_ele = self.demo_test(text='settings').find_components(timeout=10)
        if text_ele:
            print(text_ele)
            # 链式调用
            aa = text_ele[0].bounds
            text_ele[1].click()

        # 2.2 xpath 选择器. 没有超时逻辑，可自行封装，对齐 uiautomator2
        # 2.3 高级功能 支持xpath 表达式列表。并发查询如 ['//*[contains(@text,"card_123")]', '//*[contains(@text,"card_345")]']
        xpath_elements = self.demo_test.xpath('//*[contains(@text,"card_5081e5dd2d6a")]').find_all()
        if xpath_elements:
            print(xpath_elements)
            # 链式调用
            bb = xpath_elements[0].bounds
            xpath_elements[1].click()

    def teardown_method(self):
        """方法级别的后置方法，每个测试方法执行后都会执行"""
        # 返回首页
        self.demo_test.go_back()
        time.sleep(3)

    def test_example_case(self):
        # 判断开流
        rr = self.demo_test.xpath('//*[@text="camera_rtc_duplex"]')
        time.sleep(2)
        assert rr.enabled == True

# pytest test_example.py -s -v --count=20
