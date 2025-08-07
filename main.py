"""
桌宠主程序入口
这是整个应用程序的启动文件
"""
import sys
from PyQt6.QtWidgets import QApplication
from PyQt6.QtCore import Qt
from pet.pet_widget import DesktopPet


def main():
    """主函数：创建应用程序并启动桌宠"""
    # 创建QApplication实例，这是所有PyQt6应用程序的基础
    # sys.argv用于传递命令行参数
    app = QApplication(sys.argv)

    # 设置应用程序属性，退出时关闭所有窗口
    app.setQuitOnLastWindowClosed(False)

    # 创建桌宠实例
    pet = DesktopPet()

    # 显示桌宠窗口
    pet.show()

    # 进入应用程序主循环，等待用户交互
    # 这个函数会一直运行，直到应用程序退出
    sys.exit(app.exec())


if __name__ == "__main__":
    main()