# -*- coding: utf-8 -*-
import os
import json
import socket
import struct
import time
import hashlib
from datetime import datetime
from functools import cached_property
from .exception import InvokeHypiumError, InvokeCaptures
from .hdc import HdcWrapper
from .proto import HypiumResponse


class SocketConfig:
    PORT = 8012
    TIMEOUT = 5
    BUFFER_SIZE = 8192


class MessageProtocol:
    HEADER = b'_uitestkit_rpc_message_head_'  # 消息头
    TAILER = b'_uitestkit_rpc_message_tail_'  # 消息尾
    SESSION_ID_LENGTH = 4
    LENGTH_FIELD_LENGTH = 4
    HEADER_LENGTH = len(HEADER)
    TAILER_LENGTH = len(TAILER)
    FULL_HEADER_LENGTH = HEADER_LENGTH + SESSION_ID_LENGTH + LENGTH_FIELD_LENGTH


LOCAL_HOST = "127.0.0.1"
API_MODULE = "com.ohos.devicetest.hypiumApiHelper"
API_METHOD_HYPIUM = "callHypiumApi"
API_METHOD_CAPTURES = "Captures"
DEFAULT_THIS = "Driver#0"


class MessageCircularBuffer:
    """环形缓冲区实现"""

    def __init__(self, initial_capacity: int = 65536, max_capacity: int = 10 * 1024 * 1024):
        self.initial_capacity = initial_capacity
        self.max_capacity = max_capacity
        self.buffer = bytearray(initial_capacity)
        self.capacity = initial_capacity
        self.head = 0
        self.tail = 0
        self.size = 0

    def _ensure_capacity(self, required: int) -> None:
        if self.size + required <= self.capacity:
            return

        new_capacity = self.capacity
        while new_capacity < self.size + required:
            new_capacity = min(new_capacity * 2, self.max_capacity)

        if new_capacity > self.capacity:
            self._expand(new_capacity)

    def _expand(self, new_capacity: int) -> None:
        if new_capacity <= self.capacity:
            return

        new_buffer = bytearray(new_capacity)
        if self.size > 0:
            if self.tail < self.head:
                new_buffer[0:self.size] = self.buffer[self.tail:self.head]
            else:
                first_part = self.capacity - self.tail
                new_buffer[0:first_part] = self.buffer[self.tail:self.capacity]
                new_buffer[first_part:self.size] = self.buffer[0:self.head]

        self.buffer = new_buffer
        self.capacity = new_capacity
        self.tail = 0
        self.head = self.size

    def write(self, data: bytes) -> int:
        data_len = len(data)
        if data_len == 0:
            return 0

        self._ensure_capacity(data_len)
        write_len = min(data_len, self.capacity - self.size)

        if self.head + write_len <= self.capacity:
            self.buffer[self.head:self.head + write_len] = data[:write_len]
            self.head = (self.head + write_len) % self.capacity
        else:
            first_part = self.capacity - self.head
            self.buffer[self.head:self.capacity] = data[:first_part]
            second_part = write_len - first_part
            self.buffer[0:second_part] = data[first_part:first_part + second_part]
            self.head = second_part

        self.size += write_len
        return write_len

    def read(self, length: int) -> bytearray:
        if length <= 0 or self.size == 0:
            return bytearray()

        read_len = min(length, self.size)
        result = bytearray(read_len)

        if self.tail + read_len <= self.capacity:
            result[:] = self.buffer[self.tail:self.tail + read_len]
            self.tail = (self.tail + read_len) % self.capacity
        else:
            first_part = self.capacity - self.tail
            result[0:first_part] = self.buffer[self.tail:self.capacity]
            second_part = read_len - first_part
            result[first_part:read_len] = self.buffer[0:second_part]
            self.tail = second_part

        self.size -= read_len
        return result

    def peek(self, length: int) -> bytearray:
        if length <= 0 or self.size == 0:
            return bytearray()

        read_len = min(length, self.size)
        result = bytearray(read_len)

        if self.tail + read_len <= self.capacity:
            result[:] = self.buffer[self.tail:self.tail + read_len]
        else:
            first_part = self.capacity - self.tail
            result[0:first_part] = self.buffer[self.tail:self.capacity]
            second_part = read_len - first_part
            result[first_part:read_len] = self.buffer[0:second_part]

        return result

    def discard(self, length: int) -> int:
        if length <= 0 or self.size == 0:
            return 0

        discard_len = min(length, self.size)
        self.tail = (self.tail + discard_len) % self.capacity
        self.size -= discard_len
        return discard_len

    def find(self, pattern: bytes, start: int = 0) -> int:
        if not pattern or self.size == 0 or start >= self.size:
            return -1

        pattern_len = len(pattern)
        if pattern_len == 0:
            return start

        for i in range(start, self.size - pattern_len + 1):
            match = True
            for j in range(pattern_len):
                pos = (self.tail + i + j) % self.capacity
                if self.buffer[pos] != pattern[j]:
                    match = False
                    break
            if match:
                return i

        return -1

    def clear(self) -> None:
        self.buffer = bytearray(self.initial_capacity)
        self.capacity = self.initial_capacity
        self.head = 0
        self.tail = 0
        self.size = 0


class HmClient:
    """Harmony OS 设备通信客户端"""

    def __init__(self, serial: str):
        self.hdc = HdcWrapper(serial)
        self.sock: socket.socket | None = None
        self.recv_buffer = MessageCircularBuffer()

    @cached_property
    def local_port(self) -> int:
        return self.hdc.forward_port(SocketConfig.PORT)

    def _rm_local_port(self) -> None:
        self.hdc.rm_forward(self.local_port, SocketConfig.PORT)

    def _connect_sock(self) -> None:
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.sock.settimeout(SocketConfig.TIMEOUT)
        self.sock.connect((LOCAL_HOST, self.local_port))
        self.recv_buffer.clear()

    def _send_msg(self, msg: dict) -> None:
        msg_str = json.dumps(msg, ensure_ascii=False, separators=(',', ':'))
        msg_bytes = msg_str.encode('utf-8')

        session_id = self._generate_session_id(msg_str)
        header = (
                MessageProtocol.HEADER +
                struct.pack('>I', session_id) +
                struct.pack('>I', len(msg_bytes))
        )

        if self.sock is None:
            raise ConnectionError("Socket 未连接")

        self.sock.sendall(header + msg_bytes + MessageProtocol.TAILER)

    @staticmethod
    def _generate_session_id(message: str) -> int:
        combined = str(int(time.time() * 1000)) + message + os.urandom(4).hex()
        return struct.unpack('>I', hashlib.sha256(combined.encode()).digest()[:4])[0] | 0x80000000

    def _recv_msg(self, decode: bool = False) -> bytearray | str:
        try:
            while True:
                result = self._try_parse_message()
                if result is not None:
                    return result.decode('utf-8') if decode else result

                if self.sock is None:
                    raise ConnectionError("Socket 未连接")

                chunk = self.sock.recv(SocketConfig.BUFFER_SIZE)
                if not chunk:
                    raise ConnectionError("连接已关闭")

                self.recv_buffer.write(chunk)

        except (socket.timeout, ValueError, json.JSONDecodeError) as e:
            print(f"接收消息时出错: {e}")
            return bytearray() if not decode else ""

    def _try_parse_message(self) -> bytearray | None:
        """尝试从缓冲区中解析一个完整消息"""
        MAX_MESSAGE_SIZE = 5 * 1024 * 1024

        while True:
            header_pos = self.recv_buffer.find(MessageProtocol.HEADER)
            if header_pos == -1:
                # 没有找到消息头，保留数据等待更多数据
                # 但需要防止缓冲区被填满，如果数据量过大可能不是合法数据
                if self.recv_buffer.size > MessageProtocol.FULL_HEADER_LENGTH * 3:
                    keep_size = MessageProtocol.FULL_HEADER_LENGTH * 2
                    # 丢弃部分数据，避免缓冲区溢出
                    discard_len = self.recv_buffer.size - keep_size
                    if discard_len > 0:
                        self.recv_buffer.discard(discard_len)
                return None
            # 丢弃头部之前的数据
            if header_pos > 0:
                self.recv_buffer.discard(header_pos)
            # 检查是否有完整的消息头
            if self.recv_buffer.size < MessageProtocol.FULL_HEADER_LENGTH:
                return None
            # 提取消息头
            header_data = self.recv_buffer.peek(MessageProtocol.FULL_HEADER_LENGTH)
            # 验证消息头格式
            if header_data[:MessageProtocol.HEADER_LENGTH] != MessageProtocol.HEADER:
                # 无效的消息头，丢弃一个字节后重试
                self.recv_buffer.discard(1)
                continue

            length_pos = MessageProtocol.HEADER_LENGTH + MessageProtocol.SESSION_ID_LENGTH
            msg_length = struct.unpack('>I', header_data[length_pos:length_pos + 4])[0]

            if msg_length > MAX_MESSAGE_SIZE or msg_length == 0:
                print(f"无效的消息长度: {msg_length}，丢弃数据")
                self.recv_buffer.discard(MessageProtocol.FULL_HEADER_LENGTH)
                continue
            # 计算完整消息长度
            full_msg_length = MessageProtocol.FULL_HEADER_LENGTH + msg_length + MessageProtocol.TAILER_LENGTH
            # 检查是否有完整消息
            if self.recv_buffer.size < full_msg_length:
                return None
            # 提取完整消息
            full_msg = self.recv_buffer.read(full_msg_length)
            # 验证消息尾
            tail_start = MessageProtocol.FULL_HEADER_LENGTH + msg_length
            tailer = full_msg[tail_start:tail_start + MessageProtocol.TAILER_LENGTH]

            if tailer != MessageProtocol.TAILER:
                print("消息尾不匹配，可能数据损坏")
                next_header_pos = self.recv_buffer.find(MessageProtocol.HEADER)
                if next_header_pos != -1:
                    self.recv_buffer.discard(next_header_pos)
                continue

            return full_msg[MessageProtocol.FULL_HEADER_LENGTH:tail_start]

    @staticmethod
    def _build_request(method: str, api: str, args: list, this=None, message_type=None) -> dict:
        params = {"api": api, "args": args}
        if this is not None:
            params["this"] = this

        if message_type is not None:
            params["message_type"] = message_type

        return {
            "module": API_MODULE,
            "method": method,
            "params": params,
            "request_id": datetime.now().strftime("%Y%m%d%H%M%S%f")
        }

    def _invoke_common(self, method: str, api: str, args: list | None, this: str | None, message_type,
                       exception_class) -> HypiumResponse:
        if args is None:
            args = []

        msg = self._build_request(method, api, args, this, message_type)
        self._send_msg(msg)

        raw_data = self._recv_msg(decode=True)
        if not raw_data:
            raise exception_class("接收响应失败")

        try:
            data = HypiumResponse(**(json.loads(raw_data)))
        except json.JSONDecodeError as e:
            raise exception_class(f"解析响应失败: {e}")

        if data.exception:
            raise exception_class(data.exception)
        return data

    def invoke(self, api: str, this: str | None = DEFAULT_THIS, args: list | None = None) -> HypiumResponse:
        return self._invoke_common(API_METHOD_HYPIUM, api, args, this, "hypium", InvokeHypiumError)

    def invoke_captures(self, api: str, args: list | None = None) -> HypiumResponse:
        return self._invoke_common(API_METHOD_CAPTURES, api, args, None, None, InvokeCaptures)

    def start(self) -> None:
        _UITestService(self.hdc).init()
        self._connect_sock()

    def release(self) -> None:
        try:
            if self.sock:
                self.sock.close()
                self.sock = None
            self._rm_local_port()
            self.recv_buffer.clear()
        except Exception as e:
            print(f"释放资源时出错: {e}")


class _UITestService:
    """UITest 服务管理类"""

    def __init__(self, hdc: HdcWrapper):
        self.hdc = hdc
        self._remote_agent_path = "/data/local/tmp/agent.so"

    def init(self) -> None:
        local_path = self._get_local_agent_path()
        self._kill_uitest_service()
        self._setup_device_agent(local_path, self._remote_agent_path)
        self._start_uitest_daemon()
        time.sleep(0.5)

    def _get_local_agent_path(self) -> str:
        target_agent = "uitest_agent_v1.1.7.so"
        return os.path.join(os.path.dirname(os.path.realpath(__file__)), "assets", target_agent)

    def _get_remote_md5sum(self, file_path: str) -> str | None:
        output = self.hdc.shell(f"md5sum {file_path}").output.strip()
        return output.split()[0] if output else None

    def _get_local_md5sum(self, file_path: str) -> str:
        hash_md5 = hashlib.md5()
        with open(file_path, "rb") as f:
            for chunk in iter(lambda: f.read(4096), b""):
                hash_md5.update(chunk)
        return hash_md5.hexdigest()

    def _is_remote_file_exists(self, file_path: str) -> bool:
        result = self.hdc.shell(f"[ -f {file_path} ] && echo 'exists' || echo 'not exists'").output.strip()
        return "exists" in result

    def _setup_device_agent(self, local_path: str, remote_path: str) -> None:
        if self._is_remote_file_exists(remote_path):
            local_md5 = self._get_local_md5sum(local_path)
            remote_md5 = self._get_remote_md5sum(remote_path)
            if local_md5 == remote_md5:
                self.hdc.shell(f"chmod +x {remote_path}")
                return
            self.hdc.shell(f"rm {remote_path}")

        self.hdc.send_file(local_path, remote_path)
        self.hdc.shell(f"chmod +x {remote_path}")

    def _get_uitest_pid(self) -> list:
        result = self.hdc.shell("pgrep -f 'uitest start-daemon singleness'").output.strip()
        return result.splitlines() if result else []

    def _kill_uitest_service(self) -> None:
        for pid in self._get_uitest_pid():
            self.hdc.shell(f"kill -9 {pid}")

    def _start_uitest_daemon(self) -> None:
        self.hdc.shell("uitest start-daemon singleness")
