# -*- coding: utf-8 -*-
"""
Desktop Icon Snake / 桌面图标贪吃蛇

和「桌面图标黄金矿工」同款方案：只读桌面图标，用透明置顶浮层绘制游戏。
桌面图标变成食物，吃到就长大计分。支持把猫咪照片当蛇头：
把 cat.png / cat.jpg / 小猫.png 放到本脚本同目录即可自动使用。

运行：python desktop_snake.py
依赖：pip install -r requirements.txt
"""

import math
import os
import random
import time

from PIL import Image, ImageDraw, ImageFont
import win32api
import win32con
import win32gui

from desktop_gold_miner import (
    DIB, desktop_items, file_icon, load_font, pressed, wnd_proc,
)

VK_LEFT, VK_RIGHT, VK_UP, VK_DOWN = 0x25, 0x27, 0x26, 0x28
VK_A, VK_D, VK_W, VK_S = 0x41, 0x44, 0x57, 0x53
VK_SPACE, VK_R, VK_ESC = 0x20, 0x52, 0x1B
VK_LBUTTON = 0x01

CAT_NAMES = ("cat.png", "cat.jpg", "cat.jpeg", "小猫.png", "小猫.jpg", "小猫.jpeg")


def load_cat_image(root, size=48):
    for name in CAT_NAMES:
        path = os.path.join(root, name)
        if os.path.exists(path):
            try:
                img = Image.open(path).convert("RGBA")
                side = min(img.size)
                img = img.crop(((img.width - side) // 2, (img.height - side) // 2,
                                (img.width + side) // 2, (img.height + side) // 2))
                return img.resize((size, size), Image.LANCZOS)
            except Exception:
                pass
    return None


class SnakeGame:
    def __init__(self, width, height, items):
        self.w, self.h = width, height
        self.items = items or []
        if not self.items:
            self.items = [{"name": "猫粮", "path": "", "is_dir": False, "ext": ""}]
        self.cell = 44
        self.grid_x0 = 30
        self.grid_y0 = 112
        self.cols = max(8, (self.w - 2 * self.grid_x0) // self.cell)
        self.rows = max(6, (self.h - self.grid_y0 - 28) // self.cell)
        self.cat = load_cat_image(os.path.dirname(os.path.abspath(__file__)), 96)
        self.best = 0
        self.reset()

    def reset(self):
        cx, cy = self.cols // 2, self.rows // 2
        self.snake = [(cx - i, cy) for i in range(5)]
        self.direction = (1, 0)
        self.next_direction = (1, 0)
        self.score = 0
        self.speed = 8.0
        self.acc = 0.0
        self.state = "run"   # run / pause / over
        self.food = None
        self.spawn_food()

    def spawn_food(self):
        occupied = set(self.snake)
        free = [(x, y) for x in range(self.cols) for y in range(self.rows)
                if (x, y) not in occupied]
        if not free:
            self.state = "over"
            return
        col, row = random.choice(free)
        item = random.choice(self.items)
        self.food = {
            "col": col, "row": row,
            "name": item["name"],
            "path": item["path"],
            "icon": file_icon(item["path"], 64) if item["path"] else None,
            "value": random.choice((5, 10, 20, 50)),
        }

    def turn(self, dx, dy):
        if (dx, dy) == (-self.direction[0], -self.direction[1]):
            return
        self.next_direction = (dx, dy)

    def step(self):
        self.direction = self.next_direction
        head_col, head_row = self.snake[0]
        nx, ny = head_col + self.direction[0], head_row + self.direction[1]
        if not (0 <= nx < self.cols and 0 <= ny < self.rows):
            self.state = "over"
            return
        if (nx, ny) in self.snake[:-1]:
            self.state = "over"
            return
        self.snake.insert(0, (nx, ny))
        if self.food and (nx, ny) == (self.food["col"], self.food["row"]):
            self.score += self.food["value"]
            self.best = max(self.best, self.score)
            self.speed = min(20.0, self.speed + 0.35)
            self.spawn_food()
        else:
            self.snake.pop()

    def update(self, dt):
        if self.state != "run":
            return
        self.acc += min(0.1, dt)
        interval = 1.0 / self.speed
        while self.acc >= interval and self.state == "run":
            self.acc -= interval
            self.step()

    def cell_center(self, col, row):
        return (self.grid_x0 + col * self.cell + self.cell // 2,
                self.grid_y0 + row * self.cell + self.cell // 2)


def paste_round(canvas, image, cx, cy, size):
    image = image.resize((size, size), Image.LANCZOS)
    mask = Image.new("L", (size, size), 0)
    ImageDraw.Draw(mask).ellipse((0, 0, size - 1, size - 1), fill=255)
    canvas.paste(image, (int(cx - size / 2), int(cy - size / 2)), mask)


def render(canvas, game):
    w, h = canvas.size
    d = ImageDraw.Draw(canvas, "RGBA")
    f_mid = load_font(17, True)
    f_small = load_font(14)
    f_big = load_font(34, True)

    # 只画一个区域框，不铺底板、不画网格：直接透出真实的电脑桌面背景
    x0 = game.grid_x0 - 12
    y0 = game.grid_y0 - 12
    x1 = game.grid_x0 + game.cols * game.cell + 12
    y1 = game.grid_y0 + game.rows * game.cell + 12
    d.rounded_rectangle((x0, y0, x1, y1), radius=20,
                        outline=(190, 240, 215, 150), width=3)
    d.rounded_rectangle((x0 + 8, y0 + 8, x0 + 74, y0 + 32), radius=8,
                        fill=(10, 20, 28, 170))
    d.text((x0 + 41, y0 + 20), "游戏区", font=f_small, fill=(190, 240, 215, 255), anchor="mm")

    # 食物
    if game.food:
        cx, cy = game.cell_center(game.food["col"], game.food["row"])
        r = game.cell // 2 - 2
        d.ellipse((cx - r - 2, cy - r - 2, cx + r + 2, cy + r + 2),
                  fill=(0, 0, 0, 90))
        d.ellipse((cx - r, cy - r, cx + r, cy + r),
                  fill=(255, 120, 130, 80), outline=(255, 180, 180, 255), width=3)
        if game.food["icon"]:
            paste_round(canvas, game.food["icon"], cx, cy, r * 2 - 4)
            d.ellipse((cx - r + 2, cy - r + 2, cx + r - 2, cy + r - 2),
                      outline=(255, 255, 255, 210), width=2)
        else:
            d.text((cx, cy), "★", font=f_mid, fill=(255, 230, 150, 255), anchor="mm")
        d.text((cx, cy + r + 10), "+%d" % game.food["value"], font=f_mid,
               fill=(255, 220, 170, 255), anchor="mm")

    # 蛇身
    for i, (col, row) in enumerate(reversed(game.snake)):
        cx, cy = game.cell_center(col, row)
        if i == len(game.snake) - 1:
            if game.cat:
                d.ellipse((cx - game.cell // 2 + 1, cy - game.cell // 2 + 1,
                           cx + game.cell // 2 - 1, cy + game.cell // 2 - 1),
                          fill=(0, 0, 0, 90))
                paste_round(canvas, game.cat, cx, cy, game.cell - 4)
                d.ellipse((cx - game.cell // 2 + 2, cy - game.cell // 2 + 2,
                           cx + game.cell // 2 - 2, cy + game.cell // 2 - 2),
                          outline=(255, 255, 255, 200), width=2)
            else:
                d.ellipse((cx - 18, cy - 18, cx + 18, cy + 18),
                          fill=(0, 0, 0, 90))
                d.ellipse((cx - 16, cy - 16, cx + 16, cy + 16),
                          fill=(255, 208, 56, 255), outline=(150, 100, 16, 255), width=3)
                d.ellipse((cx - 8, cy - 6, cx - 3, cy - 1), fill=(45, 30, 10, 255))
                d.ellipse((cx + 3, cy - 6, cx + 8, cy - 1), fill=(45, 30, 10, 255))
        else:
            shade = max(120, int(215 - i * 4))
            r = game.cell // 2 - 4
            d.ellipse((cx - r + 1, cy - r + 1, cx + r + 1, cy + r + 1),
                      fill=(0, 0, 0, 70))
            d.ellipse((cx - r, cy - r, cx + r, cy + r),
                      fill=(255, shade, 60, 250), outline=(175, 115, 20, 240), width=3)

    # 顶栏
    d.rounded_rectangle((12, 10, w - 12, 70), radius=13,
                        fill=(10, 16, 26, 225), outline=(110, 200, 160, 150), width=2)
    d.text((28, 25), "🐍 桌面图标贪吃蛇", font=f_mid, fill=(170, 240, 190, 255))
    d.text((w // 2 - 160, 25), "得分 %d   最佳 %d   长度 %d" %
           (game.score, game.best, len(game.snake)), font=f_mid, fill=(235, 245, 255, 255))
    d.text((w - 350, 25), "方向键/WASD 移动 · 空格 暂停 · R 重开 · Esc 退出",
           font=f_small, fill=(180, 205, 220, 255))

    if game.state == "pause":
        d.text((w // 2, h // 2), "已暂停 · 空格继续", font=f_big,
               fill=(255, 235, 160, 255), anchor="mm")
    elif game.state == "over":
        d.rounded_rectangle((w // 2 - 190, h // 2 - 70, w // 2 + 190, h // 2 + 70), radius=18,
                            fill=(8, 18, 30, 238), outline=(255, 130, 120, 220), width=3)
        d.text((w // 2, h // 2 - 25), "游戏结束", font=f_big,
               fill=(255, 150, 140, 255), anchor="mm")
        d.text((w // 2, h // 2 + 25), "得分 %d · 按 R 或空格重开" % game.score,
               font=f_mid, fill=(235, 240, 250, 255), anchor="mm")


def main():
    monitor = win32api.MonitorFromPoint((0, 0))
    work = win32api.GetMonitorInfo(monitor)["Work"]
    x, y = work[0], work[1]
    w, h = work[2] - work[0], work[3] - work[1]

    class_name = "DesktopIconSnake_%d" % os.getpid()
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
        class_name, "桌面图标贪吃蛇", win32con.WS_POPUP,
        x, y, w, h, 0, 0, wc.hInstance, None,
    )
    win32gui.ShowWindow(hwnd, win32con.SW_SHOW)

    items = desktop_items()
    game = SnakeGame(w, h, items)
    dib = DIB(w, h)
    screen_dc = win32gui.GetDC(0)
    prev = {}
    last = time.perf_counter()
    start = last
    test_mode = os.environ.get("SNAKE_TEST") == "1"
    print("桌面图标贪吃蛇已启动：%d 个图标。Esc 退出。" % len(items))

    try:
        while True:
            win32gui.PumpWaitingMessages()
            if pressed(VK_ESC, prev):
                break
            if pressed(VK_LEFT, prev) or pressed(VK_A, prev):
                game.turn(-1, 0)
            if pressed(VK_RIGHT, prev) or pressed(VK_D, prev):
                game.turn(1, 0)
            if pressed(VK_UP, prev) or pressed(VK_W, prev):
                game.turn(0, -1)
            if pressed(VK_DOWN, prev) or pressed(VK_S, prev):
                game.turn(0, 1)
            if pressed(VK_SPACE, prev) or pressed(VK_LBUTTON, prev):
                if game.state == "over":
                    game.reset()
                elif game.state == "run":
                    game.state = "pause"
                elif game.state == "pause":
                    game.state = "run"
            if pressed(VK_R, prev):
                game.reset()

            now = time.perf_counter()
            game.update(now - last)
            last = now

            canvas = Image.new("RGBA", (w, h), (0, 0, 0, 0))
            render(canvas, game)
            if test_mode and not os.path.exists("desktop_snake_preview.png"):
                import ctypes
                from PIL import ImageOps
                preview = Image.new("RGBA", (w, h), (36, 52, 72, 255))
                buf = ctypes.create_unicode_buffer(260)
                try:
                    ctypes.windll.user32.SystemParametersInfoW(0x0073, 260, buf, 0)
                    wall = buf.value
                    if wall and os.path.exists(wall):
                        bg = Image.open(wall).convert("RGBA")
                        preview = ImageOps.fit(bg, (w, h), method=Image.LANCZOS)
                except Exception:
                    pass
                preview.alpha_composite(canvas)
                preview.convert("RGB").save("desktop_snake_preview.png")
            dib.update(canvas)
            win32gui.UpdateLayeredWindow(
                hwnd, screen_dc, (x, y), (w, h), dib.mem_dc, (0, 0), 0,
                (0, 0, 255, 1), 2,
            )
            if test_mode and time.perf_counter() - start > 1.6:
                print("测试模式：渲染正常，自动退出。")
                break
            time.sleep(0.016)
    finally:
        win32gui.ReleaseDC(0, screen_dc)
        dib.close()
        win32gui.DestroyWindow(hwnd)
        print("已退出，桌面恢复原样。")


if __name__ == "__main__":
    main()
