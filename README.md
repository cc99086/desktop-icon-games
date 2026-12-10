# 桌面图标小游戏 (Desktop Icon Games)

把 Windows 桌面图标变成可玩的小游戏。**只读桌面图标，在一层透明置顶窗口里绘制**，不移动、不改名、不删除任何真实文件；退出后浮层消失，桌面原样。

> 灵感来自「桌面图标台球」：让桌面图标本身成为游戏元素，而不是再开一个普通游戏窗口。

## 包含两个游戏

### 1. 桌面图标黄金矿工 (`desktop_gold_miner.py`)
图标按类型变成金块、钻石、福袋、石头，带缩略图和价值。钩子摆动抓取计分，60 秒内达到目标分即清台进入下一关。

- **空格 / ↓ / 鼠标左键**：放钩
- **↑**：炸掉已抓到的石头或福袋
- **R**：重开；**Esc** 或 **Ctrl+Alt+X**：退出

### 2. 桌面图标贪吃蛇 (`desktop_snake.py`)
桌面图标变成食物，吃到就增长计分，速度逐渐加快。默认蛇身为金黄色；若在脚本同目录放置 `cat.png` / `cat.jpg` / `小猫.png`，会自动裁成圆形当蛇头。

- **方向键 / WASD**：移动
- **空格**：暂停 / 继续
- **R**：重开；**Esc**：退出

## 安装与运行

需要 Windows，Python 3.8+。

```bash
pip install -r requirements.txt
python desktop_gold_miner.py
# 或
python desktop_snake.py
```

`run.cmd` 是一键启动黄金矿工的脚本。依赖仅 `pywin32` 与 `Pillow`。

## 实现原理

通过 `SHGetFileInfo` 读取桌面图标位图，用 pywin32 创建 `WS_EX_LAYERED` 透明置顶窗口，配合 `UpdateLayeredWindow` 逐帧绘制。游戏逻辑为纯 Python，无需图形引擎。

## 许可

MIT
