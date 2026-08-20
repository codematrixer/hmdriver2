# -*- coding: utf-8 -*-
"""HDC port-forward lifecycle: no Harmony device required."""

from unittest.mock import MagicMock, patch

import pytest

from hmdriver2._client import UITEST_SERVICE_PORT, HmClient
from hmdriver2.driver import Driver
from hmdriver2.hdc import FPORT_RM_TIMEOUT, HdcWrapper, _execute_command
from hmdriver2.proto import CommandResult


@pytest.fixture(autouse=True)
def _clean_driver_registry():
    Driver._instance.clear()
    yield
    Driver._instance.clear()


@patch("hmdriver2.hdc.list_devices", return_value=["SERIAL"])
@patch("hmdriver2.hdc._execute_command")
def test_rm_forward_runs_fport_rm_with_timeout(mock_ex, _mock_list):
    mock_ex.return_value = CommandResult("", "", 0)
    hdc = HdcWrapper("SERIAL")
    hdc.rm_forward(10001, UITEST_SERVICE_PORT)

    args, kwargs = mock_ex.call_args
    assert "fport rm tcp:10001 tcp:%s" % UITEST_SERVICE_PORT in args[0]
    assert kwargs.get("timeout") == FPORT_RM_TIMEOUT


@patch("hmdriver2.hdc.list_devices", return_value=["SERIAL"])
@patch("hmdriver2.hdc.FreePort")
@patch("hmdriver2.hdc._execute_command")
def test_forward_port_runs_hdc_fport(mock_ex, mock_free_port, _mock_list):
    mock_ex.return_value = CommandResult("", "", 0)
    mock_free_port.return_value.get.return_value = 12345
    hdc = HdcWrapper("SERIAL")
    assert hdc.forward_port(UITEST_SERVICE_PORT) == 12345
    assert "fport tcp:12345 tcp:%s" % UITEST_SERVICE_PORT in mock_ex.call_args[0][0]


def test_execute_command_timeout_does_not_block():
    result = _execute_command("sleep 10", timeout=0.2)
    assert result.exit_code != 0
    assert "timeout" in result.error.lower()


@patch("hmdriver2._client.HdcWrapper")
def test_client_release_removes_forward(mock_hdc_cls):
    hdc = MagicMock()
    hdc.forward_port.return_value = 10001
    hdc.list_fport.return_value = []
    mock_hdc_cls.return_value = hdc

    client = HmClient("SERIAL")
    assert client.local_port == 10001
    hdc.forward_port.assert_called_once_with(UITEST_SERVICE_PORT)

    sock = MagicMock()
    client.sock = sock
    client.release()

    sock.close.assert_called_once()
    hdc.rm_forward.assert_called_once_with(10001, UITEST_SERVICE_PORT)
    assert client._local_port is None

    client.release()
    assert hdc.rm_forward.call_count == 1


@patch("hmdriver2._client.HdcWrapper")
def test_release_without_local_port_does_not_open_forward(mock_hdc_cls):
    hdc = MagicMock()
    mock_hdc_cls.return_value = hdc

    client = HmClient("SERIAL")
    client.release()

    hdc.forward_port.assert_not_called()
    hdc.rm_forward.assert_not_called()


@patch("hmdriver2._client.HdcWrapper")
@patch("hmdriver2._client.atexit.register")
def test_local_port_registers_atexit(mock_register, mock_hdc_cls):
    hdc = MagicMock()
    hdc.forward_port.return_value = 10001
    hdc.list_fport.return_value = []
    mock_hdc_cls.return_value = hdc

    client = HmClient("SERIAL")
    _ = client.local_port
    mock_register.assert_called()
    assert mock_register.call_args[0][0] == client.release


@patch("hmdriver2._client.HdcWrapper")
def test_client_context_manager_releases_forward(mock_hdc_cls):
    hdc = MagicMock()
    hdc.forward_port.return_value = 10002
    hdc.list_fport.return_value = []
    mock_hdc_cls.return_value = hdc

    with patch.object(HmClient, "start", autospec=True) as mock_start:
        def _start(self):
            self.sock = MagicMock()
            _ = self.local_port

        mock_start.side_effect = _start
        with HmClient("SERIAL") as client:
            assert client.local_port == 10002

    hdc.rm_forward.assert_called_once_with(10002, UITEST_SERVICE_PORT)


@patch("hmdriver2.driver.HmClient")
@patch("hmdriver2.driver.list_devices", return_value=["SERIAL"])
def test_driver_close_releases_client_and_frees_singleton(mock_list, mock_hm):
    client = MagicMock()
    mock_hm.return_value = client

    d = Driver("SERIAL")
    d.close()

    client.release.assert_called()
    assert "SERIAL" not in Driver._instance

    d.close()
    assert client.release.call_count == 1


@patch("hmdriver2.driver.HmClient")
@patch("hmdriver2.driver.list_devices", return_value=["SERIAL"])
def test_driver_stop_and_context_manager_release(mock_list, mock_hm):
    client = MagicMock()
    mock_hm.return_value = client

    d = Driver("SERIAL")
    d.stop()
    client.release.assert_called()
    assert "SERIAL" not in Driver._instance

    d2 = Driver("SERIAL")
    with d2:
        pass
    assert client.release.call_count == 2
    assert "SERIAL" not in Driver._instance


@patch("hmdriver2.driver.HmClient")
@patch("hmdriver2.driver.list_devices", return_value=["AAA", "BBB"])
def test_close_one_serial_keeps_other(mock_list, mock_hm):
    mock_hm.side_effect = lambda serial: MagicMock()

    da = Driver("AAA")
    db = Driver("BBB")
    da.close()

    assert "AAA" not in Driver._instance
    assert Driver._instance.get("BBB") is db


@patch("hmdriver2.driver.HmClient")
@patch("hmdriver2.driver.list_devices", return_value=["SERIAL"])
@patch("hmdriver2.driver.atexit.register")
def test_driver_registers_atexit_close(mock_register, mock_list, mock_hm):
    mock_hm.return_value = MagicMock()
    d = Driver("SERIAL")
    mock_register.assert_called()
    assert mock_register.call_args[0][0] == d.close
