"""真实 Qt 工作线程和模拟 CAT 服务，离线检查重连生命周期。"""
import unittest
from unittest.mock import Mock, patch

from PyQt5.QtCore import QCoreApplication, Qt

from app.workers import RadioWorker, RigctlError


class ReconnectTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QCoreApplication.instance() or QCoreApplication([])

    def setUp(self):
        # 在启动线程前替换两个硬件入口，整个测试都不打开串口。
        self.worker = RadioWorker()
        for name in ("RigctlClient", "RigctldManager"):
            stub = patch("app.workers." + name, autospec=True)
            setattr(self, name, stub.start().return_value)
            self.addCleanup(stub.stop)
        self.client = self.RigctlClient
        self.manager = self.RigctldManager
        self.client.get_mode.return_value = ("USB", 2400)
        self.client.get_ptt.return_value = False
        self.client.get_freq.return_value = 14074000
        self.events = []
        self.worker.ready.connect(lambda: self.events.append("ready"), Qt.DirectConnection)
        self.worker.lost.connect(self.events.append, Qt.DirectConnection)

    def run_worker(self):
        self.worker.start()
        if not self.worker.wait(6000):
            self.worker.shutdown()
            self.worker.wait(2000)
            self.fail("线程未在限定时间内退出")
        self.assertTrue(self.worker.commands.empty())
        self.assertEqual(self.manager.stop.call_count, self.manager.connect.call_count)
        self.assertEqual(self.client.disconnect.call_count, self.manager.stop.call_count)

    def test_initial_failure(self):
        self.manager.connect.return_value = (False, "设备离线")
        self.run_worker()
        self.assertEqual(self.events, [])
        self.manager.connect.assert_called_once()
        self.client.connect.assert_not_called()

    def test_reconnect_discards_stale_commands(self):
        self.manager.connect.side_effect = [(True, "首次"), (False, "未就绪"), (True, "恢复")]
        self.client.get_freq.side_effect = [14074000, RigctlError("掉线"), 14074000]
        stale, offline, fresh = Mock(), Mock(), Mock()

        def on_ready():
            # 第一条命令后的轮询触发断线，第二条必须在重连前清除。
            if self.events.count("ready") == 1:
                self.worker.submit(lambda client: None)
                self.worker.submit(stale)
            else:
                self.worker.submit(fresh)

        fresh.side_effect = lambda client: self.worker.shutdown()
        self.worker.ready.connect(on_ready, Qt.DirectConnection)
        self.worker.lost.connect(lambda reason: self.worker.submit(offline), Qt.DirectConnection)
        self.run_worker()
        self.assertEqual(self.events, ["ready", "掉线", "ready"])
        self.assertEqual(self.manager.connect.call_count, 3)
        self.assertEqual(self.client.connect.call_count, 2)
        stale.assert_not_called()
        offline.assert_not_called()
        fresh.assert_called_once_with(self.client)
        self.client.get_power.assert_not_called()
        self.client.get_swr.assert_not_called()

    def test_shutdown_during_retry(self):
        self.manager.connect.return_value = (True, "首次")
        self.client.get_freq.side_effect = [14074000, OSError("断开")]
        self.worker.ready.connect(lambda: self.worker.submit(lambda client: None),
                                  Qt.DirectConnection)
        # 断线时请求关闭，不应再发起下一轮握手。
        self.worker.lost.connect(lambda reason: self.worker.shutdown(), Qt.DirectConnection)
        self.run_worker()
        self.assertEqual(self.events, ["ready", "断开"])
        self.manager.connect.assert_called_once()
        self.assertTrue(self.worker.cancel_scan.is_set())
