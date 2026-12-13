"""有真实 Tk 环境的窗口工作流验收: 生成/复制/导出请求, 发送端校验和视频追加."""

import tempfile
import time
import sys
import tkinter as tk
from tkinter import ttk
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from qrcode_rx_gui import ReceiverApp
from qrcode_tx_gui import SenderApp
from repair_request import read
from transfer_protocol import Packet, SOURCE
from transfer_state import ReceiveTask
from ui_theme import create_root
from video_samples import samples


def check_windows_icons(root):
    """检查真实的进程分组和窗口大小图标, 任务栏最终显示仍需实机核对."""
    import ctypes
    app_id = ctypes.c_wchar_p()
    ctypes.oledll.shell32.GetCurrentProcessExplicitAppUserModelID(ctypes.byref(app_id))
    try:
        assert app_id.value == 'HOWE.QRCodeTransceiver.Receiver'
    finally:
        ctypes.windll.ole32.CoTaskMemFree(app_id)
    root.attributes('-alpha', 0)
    root.deiconify()
    root.update()
    window = ctypes.c_void_p(int(root.frame(), 0))
    get_icon = ctypes.windll.user32.SendMessageW
    get_icon.restype = ctypes.c_void_p
    for size in (0, 1):  # WM_GETICON, ICON_SMALL / ICON_BIG
        assert get_icon(window, 0x007F, size, 0)
    root.withdraw()


def wait_for_preview(app):
    deadline = time.monotonic() + 15
    while app.preview_job is not None and time.monotonic() < deadline:
        app.root.update()
        time.sleep(0.01)
    assert app.preview_job is None
    assert app.generate_button.instate(['!disabled'])


def main():
    root = create_root('Receiver')
    root.withdraw()
    sender_root = tk.Toplevel(root)
    sender_root.withdraw()
    with tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parents[1], prefix='ui-check-') as temp:
        folder = Path(temp)
        sender, body, video, partial = samples(folder)
        sender.save(folder / 'send.qrtx')
        task = ReceiveTask(sender.parameters)
        task.feed(Packet(sender.parameters, SOURCE, 0, 1, sender.source(0)).text())
        task.finish()
        task.save(folder / 'receive.qrrx')
        app = ReceiverApp(root)
        if sys.platform == 'win32':
            check_windows_icons(root)
        app.task = task
        app.output.set(str(folder / 'received'))
        app.update_task()
        wait_for_preview(app)
        app.generate_button.invoke()
        app.copy()
        code = root.clipboard_get()
        assert code == app.feedback_code and '\n' not in code
        request_file = folder / 'request.qrreq'
        with patch('qrcode_rx_gui.filedialog.asksaveasfilename', return_value=str(request_file)):
            app.export()
        assert request_file.read_text().strip() == code
        tx = SenderApp(sender_root, sender)
        for name in ('dark', 'light'):
            app.theme.set(name)
            root.update_idletasks()
            assert tx.theme.name == name
            colors = app.theme.colors
            assert app.map_view._canvas.cget('background') == colors['bg']
            assert ttk.Style(root).lookup('TLabel', 'foreground') == colors['fg']
            assert ttk.Style(root).lookup('Primary.TButton', 'foreground') == colors['accent_fg']
        tx.code.set(code)
        tx.apply_request()
        assert tuple(task.missing) == tx.requested
        app.select_cell(len(app.map_cells) - 1)
        assert app.copy_button.instate(['disabled']) and not app.feedback_code
        wait_for_preview(app)
        app.generate_button.invoke()
        result = read(app.feedback_code, sender.parameters.task_id, sender.parameters.num_chunks)
        assert result.requested == (sender.parameters.num_chunks - 1,)
        app.launch(video)
        deadline = time.monotonic() + 45
        while app.worker is not None and time.monotonic() < deadline:
            root.update()
            time.sleep(0.02)
        assert app.worker is None
        assert app.task.verified and app.saved
        assert Path(app.task.output_path).read_bytes() == body
        assert len(app.map_cells) == sender.parameters.num_chunks
        assert all(cell.color == 'green' for cell in app.map_cells)
        assert app.code.get() == ''
    root.destroy()
    print('PASS: 双端窗口生成/复制/导出/校验补传码, 逐帧恢复并重绘源块图')


if __name__ == '__main__':
    main()
