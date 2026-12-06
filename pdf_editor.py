#!/usr/bin/env python3
"""
Offline PDF Editor
依賴: pip install pymupdf pillow
"""

import tkinter as tk
from tkinter import ttk, filedialog, messagebox, simpledialog, colorchooser
import os
import io
import threading

try:
    import fitz  # PyMuPDF
except ImportError:
    import subprocess, sys
    subprocess.check_call([sys.executable, "-m", "pip", "install", "pymupdf"])
    import fitz

try:
    from PIL import Image, ImageTk
except ImportError:
    import subprocess, sys
    subprocess.check_call([sys.executable, "-m", "pip", "install", "pillow"])
    from PIL import Image, ImageTk


# ─────────────────────────────────────────────
#  工具列按鈕定義
# ─────────────────────────────────────────────
TOOLS = [
    ("選取",    "select"),
    ("加文字",  "text"),
    ("螢光筆",  "highlight"),
    ("畫線",    "line"),
    ("矩形",    "rect"),
    ("刪除線",  "strikeout"),
    ("底線",    "underline"),
]


class PDFEditor(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("離線 PDF 編輯器")
        self.geometry("1100x780")
        self.resizable(True, True)

        # 文件狀態
        self.doc: fitz.Document | None = None
        self.filepath: str = ""
        self.current_page: int = 0
        self.zoom: float = 1.2
        self.current_tool: str = "select"
        self.annot_color: tuple = (1, 0, 0)   # RGB 0-1
        self.font_size: int = 14

        # 拖曳繪圖狀態
        self._drag_start: tuple | None = None
        self._drag_rect_id = None

        self._build_ui()
        self.bind("<Configure>", lambda e: None)

    # ─── UI 建構 ─────────────────────────────
    def _build_ui(self):
        self._build_menu()
        self._build_toolbar()
        self._build_main()
        self._build_statusbar()

    def _build_menu(self):
        mb = tk.Menu(self)
        self.config(menu=mb)

        fm = tk.Menu(mb, tearoff=False)
        mb.add_cascade(label="檔案", menu=fm)
        fm.add_command(label="開啟 PDF…", accelerator="Ctrl+O", command=self.open_file)
        fm.add_command(label="儲存",      accelerator="Ctrl+S", command=self.save_file)
        fm.add_command(label="另存新檔…", accelerator="Ctrl+Shift+S", command=self.save_as)
        fm.add_separator()
        fm.add_command(label="匯出為圖片…", command=self.export_images)
        fm.add_separator()
        fm.add_command(label="結束", command=self.quit)

        pm = tk.Menu(mb, tearoff=False)
        mb.add_cascade(label="頁面", menu=pm)
        pm.add_command(label="新增空白頁", command=self.add_blank_page)
        pm.add_command(label="刪除目前頁", command=self.delete_page)
        pm.add_command(label="旋轉 90°",   command=self.rotate_page)
        pm.add_separator()
        pm.add_command(label="合併 PDF…",  command=self.merge_pdf)

        em = tk.Menu(mb, tearoff=False)
        mb.add_cascade(label="擷取", menu=em)
        em.add_command(label="擷取全部文字", command=self.extract_text)

        self.bind_all("<Control-o>", lambda e: self.open_file())
        self.bind_all("<Control-s>", lambda e: self.save_file())
        self.bind_all("<Control-S>", lambda e: self.save_as())

    def _build_toolbar(self):
        tb = ttk.Frame(self, relief="raised", padding=4)
        tb.pack(side="top", fill="x")

        ttk.Button(tb, text="開啟", width=6, command=self.open_file).pack(side="left", padx=2)
        ttk.Button(tb, text="儲存", width=6, command=self.save_file).pack(side="left", padx=2)
        ttk.Separator(tb, orient="vertical").pack(side="left", fill="y", padx=4)

        # 工具選擇
        self._tool_var = tk.StringVar(value="select")
        for label, key in TOOLS:
            rb = ttk.Radiobutton(tb, text=label, variable=self._tool_var,
                                 value=key, command=lambda k=key: self._set_tool(k))
            rb.pack(side="left", padx=2)

        ttk.Separator(tb, orient="vertical").pack(side="left", fill="y", padx=4)

        # 顏色選擇
        self._color_btn = tk.Button(tb, text=" 顏色 ", bg="#ff0000",
                                    command=self._pick_color, relief="groove")
        self._color_btn.pack(side="left", padx=2)

        # 字型大小
        ttk.Label(tb, text="字級:").pack(side="left", padx=(8, 0))
        self._font_var = tk.StringVar(value="14")
        fs = ttk.Spinbox(tb, from_=6, to=72, textvariable=self._font_var, width=4,
                         command=lambda: setattr(self, "font_size", int(self._font_var.get())))
        fs.pack(side="left")

        ttk.Separator(tb, orient="vertical").pack(side="left", fill="y", padx=4)

        # 縮放
        ttk.Label(tb, text="縮放:").pack(side="left")
        self._zoom_var = tk.StringVar(value="120%")
        zooms = ["50%", "75%", "100%", "120%", "150%", "200%"]
        zc = ttk.Combobox(tb, textvariable=self._zoom_var, values=zooms, width=6, state="readonly")
        zc.pack(side="left", padx=2)
        zc.bind("<<ComboboxSelected>>", self._on_zoom_change)

    def _build_main(self):
        paned = ttk.PanedWindow(self, orient="horizontal")
        paned.pack(fill="both", expand=True)

        # 左側頁面縮圖列表
        left = ttk.Frame(paned, width=140)
        paned.add(left, weight=0)
        ttk.Label(left, text="頁面").pack()
        self._page_list = tk.Listbox(left, width=14, selectmode="single", exportselection=False)
        self._page_list.pack(fill="both", expand=True)
        self._page_list.bind("<<ListboxSelect>>", self._on_page_select)

        # 右側畫布
        right = ttk.Frame(paned)
        paned.add(right, weight=1)

        h_scroll = ttk.Scrollbar(right, orient="horizontal")
        v_scroll = ttk.Scrollbar(right, orient="vertical")
        self.canvas = tk.Canvas(right, bg="#808080",
                                xscrollcommand=h_scroll.set,
                                yscrollcommand=v_scroll.set,
                                cursor="crosshair")
        h_scroll.config(command=self.canvas.xview)
        v_scroll.config(command=self.canvas.yview)
        h_scroll.pack(side="bottom", fill="x")
        v_scroll.pack(side="right",  fill="y")
        self.canvas.pack(fill="both", expand=True)

        self.canvas.bind("<ButtonPress-1>",   self._on_canvas_press)
        self.canvas.bind("<B1-Motion>",        self._on_canvas_drag)
        self.canvas.bind("<ButtonRelease-1>",  self._on_canvas_release)
        self.canvas.bind("<MouseWheel>",       self._on_mousewheel)
        self.canvas.bind("<Button-4>",         self._on_mousewheel)
        self.canvas.bind("<Button-5>",         self._on_mousewheel)

    def _build_statusbar(self):
        self._status = tk.StringVar(value="請開啟一個 PDF 檔案")
        ttk.Label(self, textvariable=self._status, anchor="w",
                  relief="sunken").pack(side="bottom", fill="x")

    # ─── 工具 / 顏色 ─────────────────────────
    def _set_tool(self, key):
        self.current_tool = key

    def _pick_color(self):
        hex_col, rgb = colorchooser.askcolor(title="選擇顏色")
        if rgb:
            r, g, b = rgb
            self.annot_color = (r / 255, g / 255, b / 255)
            hex_str = "#{:02x}{:02x}{:02x}".format(int(r), int(g), int(b))
            self._color_btn.config(bg=hex_str)

    def _on_zoom_change(self, _=None):
        txt = self._zoom_var.get().replace("%", "")
        try:
            self.zoom = int(txt) / 100
        except ValueError:
            pass
        self.render_page()

    # ─── 檔案操作 ────────────────────────────
    def open_file(self):
        path = filedialog.askopenfilename(
            title="開啟 PDF",
            filetypes=[("PDF 檔案", "*.pdf"), ("全部", "*.*")]
        )
        if not path:
            return
        try:
            self.doc = fitz.open(path)
            self.filepath = path
            self.current_page = 0
            self._refresh_page_list()
            self.render_page()
            self.title(f"離線 PDF 編輯器 — {os.path.basename(path)}")
            self._status.set(f"已開啟：{path}  ({len(self.doc)} 頁)")
        except Exception as e:
            messagebox.showerror("錯誤", f"無法開啟檔案：{e}")

    def save_file(self):
        if not self.doc:
            return
        if not self.filepath:
            self.save_as()
            return
        try:
            self.doc.save(self.filepath, incremental=True, encryption=fitz.PDF_ENCRYPT_KEEP)
            self._status.set(f"已儲存：{self.filepath}")
        except Exception as e:
            messagebox.showerror("儲存失敗", str(e))

    def save_as(self):
        if not self.doc:
            return
        path = filedialog.asksaveasfilename(
            defaultextension=".pdf",
            filetypes=[("PDF", "*.pdf")],
            title="另存新檔"
        )
        if not path:
            return
        try:
            self.doc.save(path)
            self.filepath = path
            self.title(f"離線 PDF 編輯器 — {os.path.basename(path)}")
            self._status.set(f"已另存：{path}")
        except Exception as e:
            messagebox.showerror("儲存失敗", str(e))

    def export_images(self):
        if not self.doc:
            return
        folder = filedialog.askdirectory(title="選擇匯出資料夾")
        if not folder:
            return
        dpi = simpledialog.askinteger("解析度", "請輸入 DPI（建議 150-300）：",
                                      initialvalue=150, minvalue=72, maxvalue=600)
        if not dpi:
            return
        mat = fitz.Matrix(dpi / 72, dpi / 72)
        for i, page in enumerate(self.doc):
            pix = page.get_pixmap(matrix=mat)
            out = os.path.join(folder, f"page_{i+1:04d}.png")
            pix.save(out)
        messagebox.showinfo("完成", f"已匯出 {len(self.doc)} 張圖片至\n{folder}")

    # ─── 頁面操作 ────────────────────────────
    def _refresh_page_list(self):
        self._page_list.delete(0, "end")
        if self.doc:
            for i in range(len(self.doc)):
                self._page_list.insert("end", f"第 {i+1} 頁")
            self._page_list.selection_set(self.current_page)

    def _on_page_select(self, _=None):
        sel = self._page_list.curselection()
        if sel:
            self.current_page = sel[0]
            self.render_page()

    def add_blank_page(self):
        if not self.doc:
            return
        self.doc.new_page(pno=self.current_page + 1)
        self._refresh_page_list()
        self.current_page += 1
        self.render_page()

    def delete_page(self):
        if not self.doc or len(self.doc) <= 1:
            messagebox.showwarning("警告", "至少需保留一頁")
            return
        if messagebox.askyesno("確認", f"確定刪除第 {self.current_page+1} 頁？"):
            self.doc.delete_page(self.current_page)
            self.current_page = max(0, self.current_page - 1)
            self._refresh_page_list()
            self.render_page()

    def rotate_page(self):
        if not self.doc:
            return
        page = self.doc[self.current_page]
        page.set_rotation((page.rotation + 90) % 360)
        self.render_page()

    def merge_pdf(self):
        if not self.doc:
            messagebox.showwarning("提示", "請先開啟一個主 PDF")
            return
        path = filedialog.askopenfilename(
            title="選擇要合併的 PDF",
            filetypes=[("PDF", "*.pdf")]
        )
        if not path:
            return
        try:
            other = fitz.open(path)
            self.doc.insert_pdf(other)
            other.close()
            self._refresh_page_list()
            self._status.set(f"已合併：{path}")
        except Exception as e:
            messagebox.showerror("合併失敗", str(e))

    # ─── 文字擷取 ────────────────────────────
    def extract_text(self):
        if not self.doc:
            return
        win = tk.Toplevel(self)
        win.title("擷取文字")
        win.geometry("600x500")
        txt = tk.Text(win, wrap="word", font=("Helvetica", 11))
        sb = ttk.Scrollbar(win, command=txt.yview)
        txt.config(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        txt.pack(fill="both", expand=True)
        for i, page in enumerate(self.doc):
            txt.insert("end", f"─── 第 {i+1} 頁 ───\n")
            txt.insert("end", page.get_text() + "\n\n")
        txt.config(state="disabled")

        def save_txt():
            p = filedialog.asksaveasfilename(defaultextension=".txt",
                                              filetypes=[("文字檔", "*.txt")])
            if p:
                with open(p, "w", encoding="utf-8") as f:
                    f.write(txt.get("1.0", "end"))
        ttk.Button(win, text="儲存為 .txt", command=save_txt).pack(pady=4)

    # ─── 渲染 ────────────────────────────────
    def render_page(self):
        if not self.doc:
            return
        page = self.doc[self.current_page]
        mat = fitz.Matrix(self.zoom, self.zoom)
        pix = page.get_pixmap(matrix=mat)
        img = Image.frombytes("RGB", [pix.width, pix.height], pix.samples)
        self._photo = ImageTk.PhotoImage(img)

        self.canvas.delete("all")
        self.canvas.config(scrollregion=(0, 0, pix.width, pix.height))
        self.canvas.create_image(0, 0, anchor="nw", image=self._photo)
        self._status.set(
            f"{os.path.basename(self.filepath)}  |  "
            f"第 {self.current_page+1}/{len(self.doc)} 頁  |  "
            f"縮放 {int(self.zoom*100)}%"
        )
        self._page_list.selection_clear(0, "end")
        self._page_list.selection_set(self.current_page)
        self._page_list.see(self.current_page)

    # ─── 畫布事件 ────────────────────────────
    def _canvas_to_pdf(self, cx, cy):
        """把 canvas 座標轉換成 PDF 頁面座標（考慮縮放與捲動）"""
        x = self.canvas.canvasx(cx) / self.zoom
        y = self.canvas.canvasy(cy) / self.zoom
        return x, y

    def _on_canvas_press(self, event):
        self._drag_start = (event.x, event.y)

    def _on_canvas_drag(self, event):
        if self.current_tool in ("line", "rect", "highlight", "strikeout", "underline"):
            if self._drag_rect_id:
                self.canvas.delete(self._drag_rect_id)
            x0, y0 = self._drag_start
            color = "#{:02x}{:02x}{:02x}".format(
                int(self.annot_color[0]*255),
                int(self.annot_color[1]*255),
                int(self.annot_color[2]*255))
            self._drag_rect_id = self.canvas.create_rectangle(
                x0, y0, event.x, event.y, outline=color, width=2, dash=(4, 2))

    def _on_canvas_release(self, event):
        if not self.doc or self._drag_start is None:
            return
        x0, y0 = self._drag_start
        x1, y1 = event.x, event.y
        self._drag_start = None
        if self._drag_rect_id:
            self.canvas.delete(self._drag_rect_id)
            self._drag_rect_id = None

        px0, py0 = self._canvas_to_pdf(x0, y0)
        px1, py1 = self._canvas_to_pdf(x1, y1)

        tool = self.current_tool
        page = self.doc[self.current_page]
        color = self.annot_color

        try:
            if tool == "text":
                text = simpledialog.askstring("加入文字", "請輸入文字：")
                if text:
                    fs = int(self._font_var.get())
                    page.insert_text(
                        fitz.Point(px0, py0), text,
                        fontsize=fs, color=color
                    )
            elif tool == "highlight":
                rect = fitz.Rect(px0, py0, px1, py1)
                annot = page.add_highlight_annot(rect)
                annot.set_colors(stroke=color)
                annot.update()
            elif tool == "strikeout":
                rect = fitz.Rect(px0, py0, px1, py1)
                annot = page.add_strikeout_annot(rect)
                annot.set_colors(stroke=color)
                annot.update()
            elif tool == "underline":
                rect = fitz.Rect(px0, py0, px1, py1)
                annot = page.add_underline_annot(rect)
                annot.set_colors(stroke=color)
                annot.update()
            elif tool == "rect":
                rect = fitz.Rect(px0, py0, px1, py1)
                annot = page.add_rect_annot(rect)
                annot.set_colors(stroke=color, fill=None)
                annot.update()
            elif tool == "line":
                annot = page.add_line_annot(
                    fitz.Point(px0, py0), fitz.Point(px1, py1))
                annot.set_colors(stroke=color)
                annot.update()
        except Exception as e:
            messagebox.showerror("操作失敗", str(e))
            return

        self.render_page()

    def _on_mousewheel(self, event):
        if event.num == 4 or event.delta > 0:
            self.canvas.yview_scroll(-1, "units")
        else:
            self.canvas.yview_scroll(1, "units")


if __name__ == "__main__":
    app = PDFEditor()
    app.mainloop()
