"""X6200 离线看板入口。

用法:
    python app/main.py        # 项目根目录下执行
    python -m app.main        # 任意 cwd 均可

入口保证 sys.path 正确，双击/任意目录启动都能找到 app 包。
注意：用绝对导入（from app.main_window），因为本文件作为脚本执行时
没有父包，相对导入会报 ImportError。
"""
import sys
from pathlib import Path

# 把项目根目录加入 sys.path，保证任意 cwd 都能 import app 包
ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def main():
    """创建 QApplication 并运行主窗口。"""
    from PyQt5.QtWidgets import QApplication
    from app.main_window import MainWindow

    app = QApplication(sys.argv)
    app.setApplicationName("X6200 离线看板")

    window = MainWindow()
    window.show()
    # 模拟模式或后台进程下也正常退出
    sys.exit(app.exec_())


if __name__ == "__main__":
    main()
