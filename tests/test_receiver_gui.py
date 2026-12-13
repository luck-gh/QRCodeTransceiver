"""接收端方案预览、确认、失效及后台计算覆盖的 Tk 回归."""

import random
import tempfile
import threading
import time
import tkinter as tk
import unittest
from pathlib import Path
from unittest.mock import patch

from qrcode_rx_gui import ReceiverApp
from repair_options_view import RepairOptionsDialog
from repair_request import exact_choices
from transfer_protocol import Packet, SOURCE
from transfer_state import ReceiveTask, SendTask


class ReceiverOptionsTests(unittest.TestCase):
    def setUp(self):
        try:
            self.root = tk.Tk()
        except tk.TclError as exc:
            self.skipTest(f'Tk 需要可用显示环境: {exc}')
        self.root.withdraw()
        self.addCleanup(self.root.destroy)
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        folder = Path(temp.name)
        source = folder / 'demo.bin'
        source.write_bytes(random.Random(42).randbytes(255800))
        self.sender = SendTask.create(source, 256, False)
        task = ReceiveTask(self.sender.parameters)
        missing = set(range(240, 360)) - {246, 253, 267, 279, 282, 297, 308, 323, 342, 351}
        for index in range(1000):
            if index not in missing:
                task.feed(Packet(task.parameters, SOURCE, index, 1, self.sender.source(index)).text())
        task.finish()
        self.path = folder / 'demo.qrrx'
        task.save(self.path)
        self.app = ReceiverApp(self.root)
        self.open_task()

    def open_task(self):
        with patch('qrcode_rx_gui.filedialog.askopenfilename', return_value=str(self.path)):
            self.app.open()
        self.wait_preview()

    def wait_preview(self):
        deadline = time.monotonic() + 10
        while self.app.preview_job is not None and time.monotonic() < deadline:
            self.root.update()
            time.sleep(0.01)
        self.assertIsNone(self.app.preview_job)

    def dialog(self):
        self.app.compare_button.invoke()
        self.root.update()
        return next(w for w in self.root.winfo_children() if isinstance(w, RepairOptionsDialog))

    def test_compare_cancel_choose_export_and_generate_only_one_log(self):
        app = self.app
        original = self.path.read_bytes()
        events = list(app.task.events)
        self.assertIn('105 字符', app.code_summary.get())
        self.assertIn('110 包', app.code_summary.get())
        dialog = self.dialog()
        self.assertEqual(len(dialog.tree.get_children()), 3)
        dialog.tree.selection_set(dialog.tree.get_children()[-1])
        dialog.destroy()
        self.assertIs(app.choice, app.exact[0])
        dialog = self.dialog()
        dialog.expanded.set(True)
        dialog._toggle_encodings()
        self.assertEqual(len(dialog.tree.get_children()), 7)
        dialog.tree.selection_set(dialog.tree.get_children()[1])
        dialog.accept.invoke()
        self.assertIs(app.choice, app.exact[1])
        dialog = self.dialog()
        dialog.tree.selection_set(dialog.tree.get_children()[-2])
        self.root.update()
        self.assertIn('#246', dialog.details.get('1.0', 'end'))
        self.assertIn('#240–359', dialog.details.get('1.0', 'end'))
        dialog.accept.invoke()
        self.assertIn('多发 10 包', app.code_summary.get())
        self.assertEqual(app.task.events, events)
        self.assertEqual(self.path.read_bytes(), original)
        self.assertTrue(app.export_button.instate(['disabled']))
        app.generate_button.invoke()
        target = self.path.with_suffix('.qrreq')
        with patch('qrcode_rx_gui.filedialog.asksaveasfilename', return_value=str(target)):
            app.export_button.invoke()
        decoded = self.sender.request(target.read_text(encoding='ascii'))
        self.assertEqual(decoded.requested, tuple(range(240, 360)))
        self.assertEqual(len(decoded.code), 85)
        logs = [entry for entry in ReceiveTask.load(self.path).events if entry['action'] == '生成补传请求']
        self.assertEqual([(e['requested'], e['extra'], e['code_length']) for e in logs], [(120, 10, 85)])

    def test_explicit_resend_all_and_code_do_not_leak_into_other_scopes_or_tasks(self):
        app = self.app
        dialog = self.dialog()
        dialog.tree.selection_set(dialog.tree.get_children()[-1])
        dialog.accept.invoke()
        app.generate_button.invoke()
        self.assertEqual(len(self.sender.request(app.feedback_code).requested), 1000)
        app.select_cell(240)
        self.assertEqual(app.scope.get(), '选中区域')
        self.assertEqual(app.feedback_code, '')
        self.assertFalse(app.status.get())
        self.assertTrue(app.copy_button.instate(['disabled']))
        self.wait_preview()
        self.assertEqual(app.choice.requested, (240,))
        self.assertEqual(app.alternatives, ())
        app.select_cell(240)
        self.assertTrue(app.generate_button.instate(['disabled']))
        app.select_cell(246)
        self.wait_preview()
        self.assertIn('无需补传', app.code_summary.get())
        self.assertTrue(app.generate_button.instate(['disabled']))
        app.scope.set('整个任务')
        self.wait_preview()
        app.choose(app.alternatives[-1])
        app.new()
        self.open_task()
        self.assertIs(app.choice, app.exact[0])
        self.assertEqual(len(app.choice.requested), 110)

    def test_previous_background_result_cannot_replace_new_scope(self):
        app = self.app
        started, release = threading.Event(), threading.Event()

        def delayed(*args):
            started.set()
            release.wait(5)
            return exact_choices(*args)

        with patch('qrcode_rx_gui.exact_choices', side_effect=delayed):
            app.select_cell(240)
            self.assertTrue(started.wait(5))
        app.select_cell(241)
        self.assertTrue(app.generate_button.instate(['disabled']))
        release.set()
        self.wait_preview()
        self.assertEqual(app.choice.requested, (240, 241))
        app.generate_button.invoke()
        self.assertEqual(self.sender.request(app.feedback_code).requested, (240, 241))
        app.task.feed(Packet(app.task.parameters, SOURCE, 240, 2, self.sender.source(240)).text())
        app.update_task()
        self.assertEqual(app.feedback_code, '')
        self.wait_preview()
        self.assertEqual(app.choice.requested, (241,))
