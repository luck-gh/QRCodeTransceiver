"""接收端补传方案比较. 预览和选择只使用当前选区的编码结果."""

import tkinter as tk
from tkinter import font, ttk

from repair_request import ranges


def encoding_name(feedback):
    if feedback.codec == 'bitmap':
        return '位图'
    direction = '缺块' if feedback.mode == 'missing' else '成功块'
    return direction + ('差分' if feedback.codec == 'delta' else '区间')


def _block_ranges(indices):
    parts = [f'#{start}' if count == 1 else f'#{start}–{start + count - 1}'
             for start, count in ranges(indices)]
    # 大量零散块分行展示, 避免 Tk 为一条超长逻辑行反复计算折行.
    return '\n'.join('、'.join(parts[i:i + 64]) for i in range(0, len(parts), 64))


def _scrollbar(bar, first, last):
    """只有内容溢出时才显示滚动条."""
    if float(first) <= 0 and float(last) >= 1:
        bar.grid_remove()
    else:
        bar.grid()
        bar.set(first, last)


class RepairOptionsDialog(tk.Toplevel):
    """用同一张表核对每种反馈码的完整长度和每轮实际补发量."""

    def __init__(self, parent, colors, scope, chunk_size, exact, alternatives, current, apply):
        super().__init__(parent)
        self.title('比较补传方案')
        self.transient(parent)
        self.configure(background=colors['bg'])
        self.exact = exact
        self.chunk_size = chunk_size
        self.apply = apply
        self.required = set(exact[0].requested)
        self.options = exact + alternatives
        self.expanded = tk.BooleanVar(self, value=current in exact[1:])
        body = ttk.Frame(self, padding=16)
        body.pack(fill='both', expand=True)
        body.columnconfigure(0, weight=1)
        body.rowconfigure(1, weight=1)
        header = ttk.Frame(body)
        header.grid(row=0, column=0, sticky='ew', pady=(0, 8))
        description = f'{scope}   ·   缺 {len(self.required):,} 块   ·   每包 {chunk_size:,} 字节'
        ttk.Label(header, text=description).pack(side='left')
        ttk.Checkbutton(header, text='显示全部精确编码', variable=self.expanded,
                        command=self._toggle_encodings).pack(side='right')

        table = ttk.Frame(body)
        table.grid(row=1, column=0, sticky='nsew')
        table.columnconfigure(0, weight=1)
        table.rowconfigure(0, weight=1)
        normal = font.nametofont('TkDefaultFont', root=self)
        heading = font.nametofont('TkHeadingFont', root=self)
        self.row_height = normal.metrics('linespace') + 12
        style = ttk.Style(self)
        style.configure('Repair.Treeview', rowheight=self.row_height, foreground=colors['fg'],
                        background=colors['field'], fieldbackground=colors['field'])
        style.map('Repair.Treeview', foreground=[('selected', colors['accent_fg'])],
                  background=[('selected', colors['accent'])])
        columns = ('方案', '反馈码字符', '每轮包数', '额外包数', '块载荷 (B)')
        self.tree = ttk.Treeview(table, columns=columns, show='headings', selectmode='browse',
                                 style='Repair.Treeview')
        self.tree.grid(row=0, column=0, sticky='nsew')
        vertical = ttk.Scrollbar(table, command=self.tree.yview)
        vertical.grid(row=0, column=1, sticky='ns')
        self.tree.configure(yscrollcommand=lambda start, end: _scrollbar(vertical, start, end))
        self.rows = [self._row(option) for option in self.options]
        for index, title in enumerate(columns):
            anchor = 'w' if index == 0 else 'e'
            width = max(heading.measure(title), *(normal.measure(row[index]) for row in self.rows)) + 24
            self.tree.heading(title, text=title, anchor=anchor)
            self.tree.column(title, anchor=anchor, width=width, minwidth=width, stretch=index == 0)
        horizontal = ttk.Scrollbar(table, orient='horizontal', command=self.tree.xview)
        horizontal.grid(row=1, column=0, sticky='ew')
        self.tree.configure(xscrollcommand=lambda start, end: _scrollbar(horizontal, start, end))

        self.summary = ttk.Label(body, width=1)
        self.summary.grid(row=2, column=0, sticky='ew', pady=(12, 5))
        details = ttk.Frame(body)
        details.grid(row=3, column=0, sticky='ew')
        details.columnconfigure(0, weight=1)
        self.details = tk.Text(details, height=4, width=1, wrap='char', font=normal, relief='flat',
                               padx=8, pady=6, background=colors['field'], foreground=colors['fg'],
                               selectbackground=colors['accent'], selectforeground=colors['accent_fg'],
                               highlightbackground=colors['border'], highlightcolor=colors['accent'])
        scroll = ttk.Scrollbar(details, command=self.details.yview)
        self.details.configure(yscrollcommand=lambda start, end: _scrollbar(scroll, start, end))
        scroll.grid(row=0, column=1, sticky='ns')
        self.details.grid(row=0, column=0, sticky='ew')
        buttons = ttk.Frame(body)
        buttons.grid(row=4, column=0, sticky='ew', pady=(12, 0))
        self.accept = ttk.Button(buttons, text='使用此方案', style='Primary.TButton', command=self._accept)
        self.accept.pack(side='right')
        ttk.Button(buttons, text='取消', command=self.destroy).pack(side='right', padx=8)
        self.bind('<Escape>', lambda _: self.destroy())
        self.tree.bind('<<TreeviewSelect>>', self._details)
        self.tree.bind('<Return>', lambda _: self._accept())
        self._fill(self.options.index(current))
        self.update_idletasks()
        width = min(self.winfo_screenwidth() - 60, max(self.winfo_reqwidth(), 650))
        self._resize(width)
        self.minsize(min(width, self.winfo_reqwidth()), min(self.winfo_height(), 310))
        self.grab_set()
        self.tree.focus_set()

    def _row(self, option):
        count = len(option.requested)
        extra = count - len(self.required)
        if option.mode == 'all':
            label = '全部重发'
        elif extra:
            label = f'合并短码 · 省 {len(self.exact[0].code) - len(option.code):,} 字符'
        elif option is self.exact[0]:
            label = f'精确 · {encoding_name(option)}（自动最短）'
        else:
            label = f'精确 · {encoding_name(option)}'
        return label, f'{len(option.code):,}', f'{count:,}', f'{extra:,}', f'{count * self.chunk_size:,}'

    def _fill(self, selected):
        self.tree.delete(*self.tree.get_children())
        for index, row in enumerate(self.rows):
            if self.expanded.get() or index == 0 or index >= len(self.exact) or index == selected:
                self.tree.insert('', 'end', iid=str(index), values=row)
        self.tree.configure(height=len(self.tree.get_children()))
        self.tree.selection_set(str(selected))
        self.tree.focus(str(selected))

    def _resize(self, width):
        self.update_idletasks()
        height = min(self.winfo_screenheight() - 100, self.winfo_reqheight())
        self.geometry(f'{width}x{height}')
        self.update_idletasks()
        self.tree.see(self.tree.focus())

    def _toggle_encodings(self):
        self._fill(int(self.tree.selection()[0]))
        self._resize(self.winfo_width())

    def _selection(self):
        return self.options[int(self.tree.selection()[0])]

    def _details(self, _event):
        option = self._selection()
        extra = len(option.requested) - len(self.required)
        if option.mode == 'all':
            text = f'全部重发将包含 {extra:,} 个已恢复块。'
        elif extra:
            text = f'比精确最短码少 {len(self.exact[0].code) - len(option.code):,} 个字符，每轮多发 {extra:,} 包。'
        else:
            text = '只补发当前范围内的缺块。'
        self.summary.configure(text=text)
        self.details.configure(state='normal')
        self.details.delete('1.0', 'end')
        if extra:
            additional = (index for index in option.requested if index not in self.required)
            self.details.insert('end', f'额外包含  {_block_ranges(additional)}\n')
        self.details.insert('end', f'请求块号  {_block_ranges(option.requested)}')
        self.details.configure(state='disabled')
        self.details.yview_moveto(0)

    def _accept(self):
        self.apply(self._selection())
        self.destroy()
