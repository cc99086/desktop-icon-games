# -*- coding: utf-8 -*-
"""
Desktop Icon Gold Miner / 桌面图标黄金矿工

把 Windows 桌面图标当作矿石：钩子自动摆动，按空格 / ↓ / 鼠标左键放钩，
抓到图标后按价值计分。游戏画在一层透明置顶窗口上，不会移动、重命名或删除
任何真实桌面图标；退出时窗口销毁，桌面原样可见。

运行（Windows 10/11 x64）：
    python desktop_gold_miner.py

依赖：pip install pillow pywin32
"""

import ctypes
import math
import os
import random
import sys
import time
from ctypes import wintypes

from PIL import Image, ImageDraw, ImageFont
import win32api
import win32con
import win32gui

try:
    ctypes.windll.user32.SetProcessDPIAware()
except Exception:
    pass

shell32 = ctypes.windll.shell32
gdi32 = ctypes.windll.gdi32
user32 = ctypes.windll.user32

# ---------- Win32 结构 ----------

class SHFILEINFOW(ctypes.Structure):
    _fields_ = [
        ("hIcon", wintypes.HICON),
        ("iIcon", ctypes.c_int),
        ("dwAttributes", wintypes.DWORD),
        ("szDisplayName", wintypes.WCHAR * 260),
        ("szTypeName", wintypes.WCHAR * 80),
    ]

class BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [
        ("biSize", wintypes.DWORD),
        ("biWidth", ctypes.c_long),
        ("biHeight", ctypes.c_long),
        ("biPlanes", wintypes.WORD),
        ("biBitCount", wintypes.WORD),
        ("biCompression", wintypes.DWORD),
        ("biSizeImage", wintypes.DWORD),
        ("biXPelsPerMeter", ctypes.c_long),
        ("biYPelsPerMeter", ctypes.c_long),
        ("biClrUsed", wintypes.DWORD),
        ("biClrImportant", wintypes.DWORD),
    ]

class BITMAPINFO(ctypes.Structure):
    _fields_ = [("bmiHeader", BITMAPINFOHEADER), ("bmiColors", wintypes.DWORD * 3)]

SHGFI_ICON = 0x100
SHGFI_USEFILEATTRIBUTES = 0x10
FILE_ATTRIBUTE_DIRECTORY = 0x10
FILE_ATTRIBUTE_NORMAL = 0x80
DI_NORMAL = 0x0003

shell32.SHGetFileInfoW.argtypes = [
    wintypes.LPCWSTR, wintypes.DWORD, ctypes.POINTER(SHFILEINFOW),
    wintypes.UINT, wintypes.UINT,
]

# ---------- DIB / 透明画布 ----------

class DIB:
    """32bpp bottom-up DIB section，用于 UpdateLayeredWindow。"""

    def __init__(self, width, height):
        self.w = int(width)
        self.h = int(height)
        size = self.w * self.h * 4
        bmi = BITMAPINFO()
        bmi.bmiHeader.biSize = 40
        bmi.bmiHeader.biWidth = self.w
        bmi.bmiHeader.biHeight = self.h  # 正数 = bottom-up
        bmi.bmiHeader.biPlanes = 1
        bmi.bmiHeader.biBitCount = 32
        bmi.bmiHeader.biCompression = 0
        bmi.bmiHeader.biSizeImage = size
        self.screen_dc = user32.GetDC(0)
        self.bits = ctypes.c_void_p()
        self.hbmp = gdi32.CreateDIBSection(
            self.screen_dc, ctypes.byref(bmi), 0, ctypes.byref(self.bits), None, 0
        )
        if not self.hbmp:
            raise RuntimeError("CreateDIBSection failed")
        self.mem_dc = gdi32.CreateCompatibleDC(self.screen_dc)
        gdi32.SelectObject(self.mem_dc, self.hbmp)
        self.buf = (ctypes.c_ubyte * size).from_address(self.bits.value)
        self.clear()

    def clear(self):
        ctypes.memset(self.buf, 0, len(self.buf))

    def update(self, image):
        flipped = image.transpose(Image.FLIP_TOP_BOTTOM).convert("RGBA")
        ctypes.memmove(self.buf, flipped.tobytes(), len(self.buf))

    def close(self):
        try:
            gdi32.DeleteObject(self.hbmp)
            gdi32.DeleteDC(self.mem_dc)
            user32.ReleaseDC(0, self.screen_dc)
        except Exception:
            pass

# ---------- 图标读取 ----------

_ICON_CACHE = {}

def file_icon(path, size=48):
    """从 SHGetFileInfoW 取图标并转成带 alpha 的 PIL 图。只读文件，不修改。"""
    key = (path.lower(), size)
    if key in _ICON_CACHE:
        return _ICON_CACHE[key]
    attrs = FILE_ATTRIBUTE_DIRECTORY if os.path.isdir(path) else FILE_ATTRIBUTE_NORMAL
    info = SHFILEINFOW()
    ok = shell32.SHGetFileInfoW(
        path, attrs, ctypes.byref(info), ctypes.sizeof(info),
        SHGFI_ICON | SHGFI_USEFILEATTRIBUTES,
    )
    result = None
    if ok and info.hIcon:
        try:
            dib = DIB(size, size)
            dib.clear()
            drawn = user32.DrawIconEx(dib.mem_dc, 0, 0, info.hIcon, size, size, 0, 0, DI_NORMAL)
            if drawn:
                result = Image.frombuffer(
                    "RGBA", (size, size), bytes(dib.buf), "raw", "BGRA", 0, 1
                ).transpose(Image.FLIP_TOP_BOTTOM).copy()
            dib.close()
        except Exception:
            result = None
        finally:
            user32.DestroyIcon(info.hIcon)
    _ICON_CACHE[key] = result
    return result

def desktop_items(max_count=45):
    """列出桌面图标（用户桌面 + 公共桌面），只读取名称。"""
    roots = [
        os.path.join(os.environ.get("USERPROFILE", ""), "Desktop"),
        os.path.join(os.environ.get("PUBLIC", r"C:\Users\Public"), "Desktop"),
    ]
    items, seen = [], set()
    for root in roots:
        if not os.path.isdir(root):
            continue
        try:
            names = os.listdir(root)
        except Exception:
            continue
        for name in names:
            if name.startswith("."):
                continue
            low = name.lower()
            if low in seen:
                continue
            seen.add(low)
            path = os.path.join(root, name)
            items.append({
                "name": os.path.splitext(name)[0][:14] or name[:14],
                "path": path,
                "is_dir": os.path.isdir(path),
                "ext": os.path.splitext(name)[1].lower(),
            })
            if len(items) >= max_count:
                return items
    return items

# ---------- 字体 ----------

def load_font(size, bold=False):
    candidates = [
        r"C:\Windows\Fonts\msyhbd.ttc" if bold else r"C:\Windows\Fonts\msyh.ttc",
        r"C:\Windows\Fonts\simhei.ttf",
    ]
    for path in candidates:
        if os.path.exists(path):
            try:
                return ImageFont.truetype(path, size)
            except Exception:
                pass
    return ImageFont.load_default()

# ---------- 游戏逻辑 ----------

COLORS = {
    "gold": (255, 193, 61),
    "diamond": (86, 226, 255),
    "bag": (255, 132, 212),
    "rock": (150, 158, 170),
}
NAMES = {"gold": "金块", "diamond": "钻石", "bag": "福袋", "rock": "石头"}

class GoldMinerGame:
    def __init__(self, width, height, items):
        self.w, self.h = width, height
        self.items = items or []
        if len(self.items) < 8:
            for i in range(8 - len(self.items)):
                self.items.append({
                    "name": ["金币", "钻石", "福袋", "石头"][i % 4],
                    "path": "", "is_dir": i % 4 == 3, "ext": "",
                })
        self.level = 1
        self.score = 0
        self.time_left = 60.0
        self.started = False
        self.state = "aim"          # aim / extend / reel / clear / over
        self.angle = math.pi / 2
        self.angle_dir = 1
        self.rope = 42.0
        self.attached = None
        self.popups = []
        self.shake = 0.0
        self.new_level()

    @property
    def pivot(self):
        return (self.w // 2, 82)

    def new_level(self):
        random.shuffle(self.items)
        count = min(14 + self.level * 3, len(self.items), 40)
        self.ores = []
        cave_top, cave_bottom = 150, self.h - 34
        cols = max(4, int(math.sqrt(count * 2.1)))
        rows = math.ceil(count / cols)
        cell_w = (self.w - 80) / cols
        cell_h = (cave_bottom - cave_top) / max(1, rows)
        for i in range(count):
            item = self.items[i % len(self.items)]
            r = random.random()
            if r < 0.12:
                kind = "diamond"
                value = random.randint(500, 800) * self.level
                weight = 0.7
            elif r < 0.24:
                kind = "bag"
                value = random.randint(50, 620) * self.level
                weight = 1.0
            elif item["is_dir"] or r < 0.46:
                kind = "rock"
                value = random.randint(10, 45) * self.level
                weight = 2.2
            else:
                kind = "gold"
                value = random.randint(90, 260) * self.level
                weight = 1.2
            col, row = i % cols, i // cols
            cx = 40 + cell_w * (col + 0.5) + random.uniform(-10, 10)
            cy = cave_top + cell_h * (row + 0.5) + random.uniform(-12, 12)
            self.ores.append({
                "name": item["name"],
                "path": item["path"],
                "kind": kind,
                "value": value,
                "weight": weight,
                "x": cx,
                "y": min(cave_bottom - 20, cy),
                "radius": 27,
                "icon": file_icon(item["path"], 44) if item["path"] else None,
            })
        self.target = max(300, int(sum(o["value"] for o in self.ores) * 0.55))
        self.rope = 42.0
        self.attached = None
        self.state = "aim"
        self.time_left = 60.0
        self.started = False
        self.angle = math.pi / 2
        self.angle_dir = 1

    def tip(self, length=None):
        px, py = self.pivot
        length = self.rope if length is None else length
        return (px + math.cos(self.angle) * length, py + math.sin(self.angle) * length)

    def drop(self):
        if self.state == "aim":
            self.state = "extend"
            self.started = True
        elif self.state == "over":
            self.score = 0
            self.level = 1
            self.new_level()
        elif self.state == "clear":
            self.level += 1
            self.new_level()

    def dynamite(self):
        if self.attached and self.attached["kind"] in ("rock", "bag"):
            ore = self.attached
            if ore in self.ores:
                self.ores.remove(ore)
            self.popups.append((ore["x"], ore["y"], "炸掉了", (255, 120, 100)))
            self.attached = None
            self.state = "reel"

    def update(self, dt):
        dt = min(0.05, max(0.0, dt))
        self.shake = max(0.0, self.shake - dt * 4)

        if self.state not in ("clear", "over"):
            self.angle += self.angle_dir * 1.35 * dt
            if self.angle <= math.pi * 0.17:
                self.angle = math.pi * 0.17
                self.angle_dir = 1
            elif self.angle >= math.pi * 0.83:
                self.angle = math.pi * 0.83
                self.angle_dir = -1

        if self.state == "extend":
            steps = max(1, int(520 * dt / 6))
            step = 520 * dt / steps
            for _ in range(steps):
                self.rope += step
                tx, ty = self.tip()
                hit = None
                for ore in self.ores:
                    if math.hypot(tx - ore["x"], ty - ore["y"]) <= ore["radius"] + 10:
                        hit = ore
                        break
                if hit:
                    self.attached = hit
                    self.state = "reel"
                    break
                if ty > self.h - 18 or tx < 8 or tx > self.w - 8:
                    self.state = "reel"
                    break

        elif self.state == "reel":
            speed = 340 if not self.attached else 340 / self.attached["weight"]
            self.rope -= speed * dt
            if self.rope <= 42:
                if self.attached:
                    ore = self.attached
                    self.score += ore["value"]
                    self.popups.append((ore["x"], ore["y"], "+%d" % ore["value"], COLORS[ore["kind"]]))
                    if ore in self.ores:
                        self.ores.remove(ore)
                    self.attached = None
                    self.shake = 0.25
                self.rope = 42.0
                self.state = "aim"
                if self.score >= self.target:
                    self.state = "clear"
                    self.started = False

        if self.started and self.state in ("aim", "extend", "reel"):
            self.time_left -= dt
            if self.time_left <= 0:
                self.time_left = 0
                self.state = "over"
                self.started = False

        # 弹出文字寿命（tuple -> list 简化处理）
        new_popups = []
        for p in self.popups:
            x, y, text, color = p[:4]
            life = p[4] if len(p) > 4 else 1.2
            life -= dt
            if life > 0:
                new_popups.append((x, y - 28 * dt, text, color, life))
        self.popups = new_popups

# ---------- 绘制 ----------

def draw_round_icon(canvas, icon, cx, cy, size):
    if icon is None:
        return
    icon = icon.resize((size, size), Image.LANCZOS)
    mask = Image.new("L", (size, size), 0)
    ImageDraw.Draw(mask).ellipse((0, 0, size - 1, size - 1), fill=255)
    canvas.paste(icon, (int(cx - size / 2), int(cy - size / 2)), mask)

def render(canvas, game):
    w, h = canvas.size
    d = ImageDraw.Draw(canvas, "RGBA")
    f_small = load_font(14)
    f_mid = load_font(17, True)
    f_big = load_font(28, True)
    f_huge = load_font(46, True)

    # 矿洞背景
    cave_top, cave_bottom = 132, h - 28
    d.rounded_rectangle((18, cave_top, w - 18, cave_bottom), radius=22,
                        fill=(8, 16, 28, 165), outline=(96, 176, 230, 130), width=2)
    for gy in range(cave_top + 36, cave_bottom, 42):
        d.line((30, gy, w - 30, gy), fill=(120, 180, 220, 22), width=1)

    # 矿石
    for ore in game.ores:
        x, y, r = ore["x"], ore["y"], ore["radius"]
        color = COLORS[ore["kind"]]
        d.ellipse((x - r - 5, y - r - 5, x + r + 5, y + r + 5), fill=(*color, 26))
        d.ellipse((x - r, y - r, x + r, y + r), fill=(*color, 60), outline=(*color, 235), width=3)
        draw_round_icon(canvas, ore["icon"], x, y - 2, 36)
        if ore["icon"] is None:
            d.text((x, y - 2), ore["name"][0], font=f_mid, fill=(255, 255, 255, 240), anchor="mm")
        d.text((x, y + r + 10), ore["name"], font=f_small, fill=(235, 242, 255, 225), anchor="mm")
        d.text((x, y - r - 11), "¥%d" % ore["value"], font=f_small, fill=(*color, 255), anchor="mm")

    # 绳子与钩子
    px, py = game.pivot
    tx, ty = game.tip()
    d.line((px, py, tx, ty), fill=(226, 235, 245, 235), width=3)
    d.ellipse((px - 9, py - 9, px + 9, py + 9), fill=(240, 180, 60, 255), outline=(255, 230, 150, 255), width=2)
    ang = game.angle
    claw = 11
    left = (tx - math.cos(ang + 0.7) * claw, ty - math.sin(ang + 0.7) * claw)
    right = (tx - math.cos(ang - 0.7) * claw, ty - math.sin(ang - 0.7) * claw)
    d.line((tx, ty, left[0], left[1]), fill=(220, 230, 240, 255), width=4)
    d.line((tx, ty, right[0], right[1]), fill=(220, 230, 240, 255), width=4)
    if game.attached:
        ore = game.attached
        draw_round_icon(canvas, ore["icon"], tx, ty + 14, 34)

    # 弹出分数
    for p in game.popups:
        x, y, text, color = p[:4]
        d.text((x, y), text, font=f_mid, fill=(*color, 255), anchor="mm")

    # 顶部工具栏
    d.rounded_rectangle((12, 10, w - 12, 70), radius=13,
                        fill=(10, 16, 26, 225), outline=(110, 180, 230, 150), width=2)
    d.text((28, 25), "⛏ 桌面图标黄金矿工", font=f_mid, fill=(255, 225, 150, 255))
    d.text((w // 2 - 190, 25), "第 %d 关   得分 %d / %d" % (game.level, game.score, game.target),
           font=f_mid, fill=(235, 245, 255, 255))
    warn = (255, 110, 110, 255) if game.time_left <= 10 else (170, 230, 255, 255)
    d.text((w // 2 + 150, 25), "剩余 %05.1fs" % game.time_left, font=f_mid, fill=warn)
    d.text((w - 300, 25), "空格/↓/点击 放钩 · ↑ 炸药 · R 重开 · Esc 退出",
           font=f_small, fill=(180, 200, 220, 255))

    # 状态覆盖层
    if game.state == "clear":
        d.rounded_rectangle((w // 2 - 210, h // 2 - 90, w // 2 + 210, h // 2 + 90), radius=20,
                            fill=(8, 18, 30, 235), outline=(120, 230, 180, 220), width=3)
        d.text((w // 2, h // 2 - 42), "清台！用时 %.1f 秒" % (60.0 - game.time_left),
               font=f_big, fill=(150, 255, 200, 255), anchor="mm")
        d.text((w // 2, h // 2 + 18), "平均每颗 %.1f 秒 · 按空格进入第 %d 关" %
               ((60.0 - game.time_left) / max(1, len(game.ores)), game.level + 1),
               font=f_mid, fill=(230, 240, 250, 255), anchor="mm")
    elif game.state == "over":
        d.rounded_rectangle((w // 2 - 210, h // 2 - 90, w // 2 + 210, h // 2 + 90), radius=20,
                            fill=(8, 18, 30, 235), outline=(255, 140, 120, 220), width=3)
        d.text((w // 2, h // 2 - 40), "时间到", font=f_huge, fill=(255, 150, 130, 255), anchor="mm")
        d.text((w // 2, h // 2 + 24), "得分 %d / %d · 按空格重开 · Esc 退出" %
               (game.score, game.target), font=f_mid, fill=(235, 240, 250, 255), anchor="mm")

# ---------- 主程序 ----------

VK_SPACE, VK_DOWN, VK_UP, VK_R, VK_ESC = 0x20, 0x28, 0x26, 0x52, 0x1B
VK_LBUTTON, VK_CTRL, VK_ALT, VK_X = 0x01, 0x11, 0x12, 0x58

def pressed(vk, prev):
    now = bool(win32api.GetAsyncKeyState(vk) & 0x8000)
    edge = now and not prev.get(vk, False)
    prev[vk] = now
    return edge

def wnd_proc(hwnd, msg, wparam, lparam):
    if msg == win32con.WM_DESTROY:
        win32gui.PostQuitMessage(0)
        return 0
    return win32gui.DefWindowProc(hwnd, msg, wparam, lparam)

def main():
    monitor = win32api.MonitorFromPoint((0, 0))
    work = win32api.GetMonitorInfo(monitor)["Work"]
    x, y = work[0], work[1]
    w, h = work[2] - work[0], work[3] - work[1]

    class_name = "DesktopIconGoldMiner_%d" % os.getpid()
    wc = win32gui.WNDCLASS()
    wc.style = win32con.CS_HREDRAW | win32con.CS_VREDRAW
    wc.lpfnWndProc = wnd_proc
    wc.hInstance = win32api.GetModuleHandle(None)
    wc.hCursor = win32gui.LoadCursor(0, win32con.IDC_ARROW)
    wc.hbrBackground = 0
    wc.lpszClassName = class_name
    try:
        win32gui.RegisterClass(wc)
    except Exception:
        pass

    hwnd = win32gui.CreateWindowEx(
        win32con.WS_EX_LAYERED | win32con.WS_EX_TOPMOST | win32con.WS_EX_TOOLWINDOW,
        class_name, "桌面图标黄金矿工", win32con.WS_POPUP,
        x, y, w, h, 0, 0, wc.hInstance, None,
    )
    win32gui.ShowWindow(hwnd, win32con.SW_SHOW)

    items = desktop_items()
    game = GoldMinerGame(w, h, items)
    dib = DIB(w, h)
    screen_dc = user32.GetDC(0)
    prev = {}
    last = time.perf_counter()
    start = time.perf_counter()
    test_mode = os.environ.get("DGM_TEST") == "1"

    print("桌面图标黄金矿工已启动：%d 个图标，%dx%d。Esc 退出。" % (len(items), w, h))
    try:
        while True:
            win32gui.PumpWaitingMessages()
            if (pressed(VK_ESC, prev) or
                    (pressed(VK_CTRL, prev) and bool(win32api.GetAsyncKeyState(VK_ALT) & 0x8000)
                     and bool(win32api.GetAsyncKeyState(VK_X) & 0x8000))):
                break
            if pressed(VK_SPACE, prev) or pressed(VK_DOWN, prev) or pressed(VK_LBUTTON, prev):
                game.drop()
            if pressed(VK_UP, prev):
                game.dynamite()
            if pressed(VK_R, prev):
                game.score = 0
                game.level = 1
                game.new_level()

            now = time.perf_counter()
            dt = now - last
            last = now
            game.update(dt)

            canvas = Image.new("RGBA", (w, h), (0, 0, 0, 0))
            render(canvas, game)
            if test_mode and not os.path.exists("desktop_gold_miner_preview.png"):
                preview = Image.new("RGBA", (w, h), (36, 52, 72, 255))
                preview.alpha_composite(canvas)
                preview.convert("RGB").save("desktop_gold_miner_preview.png")
            dib.update(canvas)
            win32gui.UpdateLayeredWindow(
                hwnd, screen_dc, (x, y), (w, h), dib.mem_dc, (0, 0), 0,
                (0, 0, 255, 1), 2,  # AC_SRC_OVER + AC_SRC_ALPHA, ULW_ALPHA
            )
            if test_mode and time.perf_counter() - start > 1.6:
                print("测试模式：渲染正常，自动退出。")
                break
            time.sleep(0.016)
    finally:
        user32.ReleaseDC(0, screen_dc)
        dib.close()
        win32gui.DestroyWindow(hwnd)
        print("已退出，桌面恢复原样。")

if __name__ == "__main__":
    main()
