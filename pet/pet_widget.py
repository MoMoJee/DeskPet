"""
桌宠主窗口类
这个文件包含桌宠的主要功能实现
"""
import sys
from datetime import datetime
from enum import Enum

from PyQt6.QtWidgets import (
    QMainWindow, QLabel, QMenu, QSystemTrayIcon,
    QVBoxLayout, QWidget, QMessageBox, QProgressBar, QApplication
)

from PyQt6.QtCore import Qt, QTimer, QPoint, pyqtSignal, QTime, QPropertyAnimation, QEasingCurve, QObject, QThread, \
    QRect
from PyQt6.QtGui import QPixmap, QAction, QIcon, QCursor, QPainter, QColor, QLinearGradient

import os
from typing import TYPE_CHECKING, Optional, List

import socket
import threading
import json
from enum import Enum

class ExternalAnimationState(Enum):
    """外部动画状态枚举"""
    IDLE = "idle"                    # 正常待机状态
    EXTERNAL_PLAYING = "external"    # 正在播放外部动画
    GESTURE_OVERRIDE = "gesture"     # 手势动画覆盖状态


# Windows API 相关导入
if sys.platform == "win32":
    try:
        import ctypes
        import ctypes.wintypes
        from ctypes import wintypes
        WINDOWS_API_AVAILABLE = True
    except ImportError:
        WINDOWS_API_AVAILABLE = False
        print("警告: Windows API 不可用，截屏检测功能将被禁用")
else:
    WINDOWS_API_AVAILABLE = False


if TYPE_CHECKING:
    from PyQt6.QtCore import pyqtSignal

class DragType(Enum):
    """拖拽类型枚举"""
    SLOW_LEFT = "slow_left"           # 缓慢向左拖拽
    SLOW_RIGHT = "slow_right"         # 缓慢向右拖拽
    SLOW_UP = "slow_up"               # 缓慢向上拖拽
    SLOW_DOWN = "slow_down"           # 缓慢向下拖拽
    SLOW_SHAKE = "slow_shake"         # 缓慢摇晃
    FAST_LEFT = "fast_left"           # 快速向左拖拽
    FAST_RIGHT = "fast_right"         # 快速向右拖拽
    FAST_UP = "fast_up"               # 快速向上拖拽
    FAST_DOWN = "fast_down"           # 快速向下拖拽
    FAST_SHAKE = "fast_shake"         # 快速摇晃

class ClickType(Enum):
    """点击类型枚举"""
    SHORT = "short"                   # 短单击
    LONG = "long"                     # 长单击

class ClickProgressBar(QProgressBar):
    """自定义的点击进度条"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setRange(0, 100)  # 0-100%
        self.setValue(0)

        # 设置进度条样式
        self.setStyleSheet("""
            QProgressBar {
                border: 1px solid rgba(255, 255, 255, 100);
                border-radius: 3px;
                background-color: rgba(0, 0, 0, 50);
            }
            QProgressBar::chunk {
                background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
                    stop:0 rgba(0, 255, 0, 180),
                    stop:0.5 rgba(255, 255, 0, 180),
                    stop:1 rgba(255, 0, 0, 180));
                border-radius: 2px;
            }
        """)

        # 初始状态隐藏
        self.hide()

        # 动画效果
        self.fade_animation = QPropertyAnimation(self, b"windowOpacity")
        self.fade_animation.setDuration(150)  # 150ms淡入淡出


class ScreenSelector(QWidget):
    """屏幕区域选择器"""
    selection_made = pyqtSignal(int, int, int, int)  # x, y, width, height

    def __init__(self):
        super().__init__()
        self.setWindowFlags(Qt.WindowType.FramelessWindowHint |
                            Qt.WindowType.WindowStaysOnTopHint)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setWindowState(Qt.WindowState.WindowFullScreen)

        self.start_point = QPoint()
        self.end_point = QPoint()
        self.selecting = False
        self.selection_rect = None

        # 设置鼠标光标
        self.setCursor(QCursor(Qt.CursorShape.CrossCursor))

    def mousePressEvent(self, event):
        """鼠标按下开始选择"""
        if event.button() == Qt.MouseButton.LeftButton:
            self.start_point = event.pos()
            self.selecting = True

    def mouseMoveEvent(self, event):
        """鼠标移动更新选择区域"""
        if self.selecting:
            self.end_point = event.pos()
            self.update()  # 触发重绘

    def mouseReleaseEvent(self, event):
        """鼠标释放完成选择"""
        if event.button() == Qt.MouseButton.LeftButton and self.selecting:
            self.end_point = event.pos()
            self.selecting = False

            # 计算选择矩形
            x = min(self.start_point.x(), self.end_point.x())
            y = min(self.start_point.y(), self.end_point.y())
            width = abs(self.end_point.x() - self.start_point.x())
            height = abs(self.end_point.y() - self.start_point.y())

            # 只有在有效选择区域时才发送信号
            if width > 10 and height > 10:
                self.selection_made.emit(x, y, width, height)  # type: ignore
            else:
                # 选择区域太小，直接关闭
                self.close()

    def keyPressEvent(self, event):
        """按ESC键取消选择"""
        if event.key() == Qt.Key.Key_Escape:
            self.close()

    def paintEvent(self, event):
        """绘制选择框"""
        painter = QPainter(self)

        # 绘制半透明遮罩
        painter.fillRect(self.rect(), QColor(0, 0, 0, 100))

        if self.selecting and self.start_point != self.end_point:
            # 计算选择矩形
            x = min(self.start_point.x(), self.end_point.x())
            y = min(self.start_point.y(), self.end_point.y())
            width = abs(self.end_point.x() - self.start_point.x())
            height = abs(self.end_point.y() - self.start_point.y())

            selection_rect = QRect(x, y, width, height)

            # 清除选择区域的遮罩（显示原始屏幕内容）
            painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_Clear)
            painter.fillRect(selection_rect, QColor(0, 0, 0, 0))

            # 绘制选择框边框
            painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceOver)
            painter.setPen(QColor(255, 0, 0, 255))  # 红色边框
            painter.drawRect(selection_rect)

            # 绘制尺寸信息
            if width > 50 and height > 20:
                size_text = f"{width} × {height}"
                painter.setPen(QColor(255, 255, 255, 255))
                painter.drawText(selection_rect.bottomLeft() + QPoint(5, -5), size_text)

    def closeEvent(self, event):
        """关闭事件"""
        # 确保发送父窗口显示信号
        event.accept()

class DesktopPet(QMainWindow):
    """
    桌宠主窗口类
    继承自QMainWindow，提供了菜单栏、工具栏、状态栏等基础窗口组件
    """

    # 定义自定义信号，用于窗口间通信
    drag_detected: pyqtSignal = pyqtSignal(DragType)  # 拖拽检测信号
    click_sequence_detected: pyqtSignal = pyqtSignal(list)  # 点击序列检测信号
    pet_clicked: pyqtSignal = pyqtSignal()  # 桌宠被点击时发出的信号
    # 添加外部API信号
    external_animation_start_requested: pyqtSignal = pyqtSignal(str, bool, bool)  # 动画名称, 循环, 优先级
    external_animation_stop_requested: pyqtSignal = pyqtSignal()  # 停止外部动画信号

    # 初始化
    def __init__(self):
        """初始化桌宠窗口"""
        super().__init__()

        # 拖拽相关变量
        self.drag_start_position = QPoint()
        self.is_dragging = False
        self.has_moved = False
        self.drag_path = []  # 记录拖拽路径
        self.drag_start_time = QTime()

        # 拖拽停止检测相关变量
        self.last_drag_position = QPoint()  # 上次拖拽位置
        self.last_drag_move_time = QTime()  # 上次移动时间
        self.drag_stop_timer = QTimer()  # 拖拽停止检测定时器
        self.is_drag_stopped = False  # 是否已检测到拖拽停止
        self.drag_stop_threshold = 300  # 拖拽停止阈值时间（毫秒）

        # 文件拖拽相关变量
        self.is_file_drag_active = False  # 是否正在进行文件拖拽
        self.file_drag_hover_timer = QTimer()  # 文件拖拽悬停定时器
        self.original_style = ""  # 保存原始样式
        self.is_showing_success_message = False  # 是否正在显示成功消息

        # 点击相关变量
        self.mouse_press_position = QPoint()
        self.press_time = QTime()
        self.click_sequence = []  # 记录点击序列
        self.click_timer = QTimer()  # 点击序列计时器
        self.last_click_time = QTime()

        # 点击进度相关变量
        self.click_progress_timer = QTimer()  # 高频更新定时器
        self.progress_bar = None  # 进度条引用
        self.is_showing_progress = False  # 是否正在显示进度条

        # 进度条更新频率（毫秒）
        self.progress_update_interval = 16  # 约60FPS，平滑更新

        # === 拖拽识别阈值设置 ===
        self.drag_threshold = 8  # 开始拖拽的最小距离（像素）
        self.drag_speed_threshold = 350  # 快速/缓慢拖拽的速度阈值（像素/秒）
        self.min_directional_movement = 15  # 方向性移动的最小距离阈值
        self.shake_direction_changes = 6  # 摇晃需要的方向改变次数
        self.shake_min_distance = 20  # 摇晃的最小总距离

        # === 点击识别阈值设置 ===
        self.click_distance_threshold = 5  # 点击时允许的最大移动距离
        self.long_click_threshold = 500  # 长点击的时间阈值（毫秒）
        self.double_click_interval = 500  # 双击间隔时间（毫秒）
        self.click_sequence_timeout = 1000  # 点击序列超时时间（毫秒）

        # 动画相关变量
        self.animation_timer = QTimer()  # 动画定时器
        self.current_frame = 0  # 当前动画帧
        self.animation_frames = []  # 动画帧列表

        # TODO: 在这里添加你的桌宠图片（起始图片）路径
        self.pet_image_path = "resources/images/doro_0000.png"
        # self.pet_image_path = None  # 桌宠图片路径

        # 手势动画系统
        self.gesture_animation_timer = QTimer()  # 手势动画定时器
        self.gesture_animation_frames = {}  # 存储各种手势动画帧
        self.current_gesture_animation = None  # 当前播放的手势动画名称
        self.current_gesture_frame = 0  # 当前手势动画帧
        self.gesture_animation_loop = False  # 手势动画是否循环
        self.gesture_animation_duration = 0  # 手势动画持续时间（非循环动画）

        # === 截图配置设置 ===
        self.hide_pet_during_screenshot = False  # 截图时是否隐藏桌宠（默认隐藏）
        self.screenshot_hide_delay = 200  # 隐藏后等待时间（毫秒）

        # 图片变换动画（缩放、旋转等）
        self.scale_factor = 1.0  # 当前缩放因子
        self.rotation_angle = 0.0  # 当前旋转角度
        self.transform_animation_timer = QTimer()

        # 窗口移动动画
        self.move_animation = QPropertyAnimation(self, b"pos")
        self.move_animation.setDuration(800)  # 动画持续时间
        self.move_animation.setEasingCurve(QEasingCurve.Type.OutBack)  # 回弹效果

        # === 外部接口系统 ===
        self.external_animation_state = ExternalAnimationState.IDLE
        self.current_external_animation = None  # 当前外部动画名称
        self.external_animation_priority = False  # 外部动画是否有优先权

        # 网络接口配置
        self.api_port = 9999  # API端口
        self.api_server = None
        self.api_thread = None
        self.api_running = False

        # 初始化外部接口
        self.init_external_api()

        # 创建系统托盘图标
        # TODO: 替换为你的托盘图标路径
        tray_icon_path = "resources/icons/doro.png"
        if os.path.exists(tray_icon_path):
            icon = QIcon(tray_icon_path)
        else:
            # 使用默认图标（如果没有自定义图标）
            icon = self.style().standardIcon(self.style().StandardPixmap.SP_ComputerIcon)
        self.tray_icon = QSystemTrayIcon(icon, self)

        # 初始化用户界面
        self.ui_width = 80  # 目标宽度
        self.ui_height = 80  # 目标高度
        self.init_ui()

        # 初始化系统托盘
        self.init_system_tray()

        # 初始化截图系统
        self.setup_screenshot_system()

        # 初始化动画系统
        # TODO: 在这里设置你想要的动画帧尺寸，默认和初始化时的UI尺寸一致
        # 你可以根据需要调整这些值
        self.frame_width = self.ui_width  # 目标宽度
        self.frame_height = self.ui_height  # 目标高度

        # 缩放模式选择（你可以根据需要修改）
        # Qt.AspectRatioMode.KeepAspectRatio - 保持宽高比，可能会有空白
        # Qt.AspectRatioMode.KeepAspectRatioByExpanding - 保持宽高比，裁剪超出部分
        # Qt.AspectRatioMode.IgnoreAspectRatio - 忽略宽高比，强制拉伸到指定尺寸
        self.scale_mode = Qt.AspectRatioMode.KeepAspectRatio

        # 缩放质量选择
        # Qt.TransformationMode.SmoothTransformation - 平滑缩放（质量好但慢）
        # Qt.TransformationMode.FastTransformation - 快速缩放（速度快但质量一般）
        self.transform_mode = Qt.TransformationMode.SmoothTransformation

        self.init_animations()

        # 设置点击序列计时器
        self.click_timer.setSingleShot(True)
        self.click_timer.timeout.connect(self.process_click_sequence)  # type: ignore

        # 连接自定义信号
        self.drag_detected.connect(self.on_drag_detected)
        self.click_sequence_detected.connect(self.on_click_sequence_detected)

        # 连接外部API信号
        self.external_animation_start_requested.connect(self.start_external_animation)
        self.external_animation_stop_requested.connect(self.stop_external_animation)

        # 连接进度更新信号
        self.click_progress_timer.timeout.connect(self.update_click_progress) # type: ignore
        # 连接手势动画定时器
        self.gesture_animation_timer.timeout.connect(self.update_gesture_animation)  # type: ignore
        self.transform_animation_timer.timeout.connect(self.update_transform_animation)  # type: ignore
        # 连接拖拽停止检测定时器
        self.drag_stop_timer.timeout.connect(self.check_drag_stop)  # type: ignore

        # 连接拖拽停止检测定时器
        self.drag_stop_timer.timeout.connect(self.check_drag_stop)  # type: ignore

        # 连接文件拖拽悬停定时器
        self.file_drag_hover_timer.timeout.connect(self.on_file_drag_hover_timeout)  # type: ignore
        self.file_drag_hover_timer.setSingleShot(True)  # 单次触发

    def init_ui(self):
        """初始化用户界面"""
        # 设置窗口标题（虽然无边框窗口看不到）
        self.setWindowTitle("桌面宠物")

        # 设置窗口属性
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint |  # 无边框窗口
            Qt.WindowType.WindowStaysOnTopHint |  # 窗口始终置顶
            Qt.WindowType.Tool  # 工具窗口，不在任务栏显示
        )

        # 设置窗口透明背景
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)

        # 启用文件拖拽功能
        self.setAcceptDrops(True)

        # 创建中心部件
        central_widget = QWidget()
        self.setCentralWidget(central_widget)

        # 创建布局
        layout = QVBoxLayout(central_widget)
        layout.setContentsMargins(0, 0, 0, 0)  # 移除边距

        # 创建显示桌宠图像的标签
        self.pet_label = QLabel()
        self.pet_label.setAlignment(Qt.AlignmentFlag.AlignCenter)  # 居中对齐

        # 目前使用占位符图像
        if self.pet_image_path and os.path.exists(self.pet_image_path):
            # 如果有图片路径且文件存在，加载图片
            pixmap = QPixmap(self.pet_image_path)
            # 可以在这里调整图片大小
            pixmap = pixmap.scaled(self.ui_width, self.ui_height, Qt.AspectRatioMode.KeepAspectRatio)
            self.pet_label.setPixmap(pixmap)
        else:
            # 使用文字作为占位符
            self.pet_label.setText("🐾\n桌面宠物\n(请替换为图片)")
            self.pet_label.setStyleSheet("""
                QLabel {
                    color: #333333;
                    background-color: rgba(255, 255, 255, 200);
                    border: 2px solid #cccccc;
                    border-radius: 10px;
                    padding: 10px;
                    font-size: 12px;
                }
            """)

        layout.addWidget(self.pet_label)

        # 设置窗口大小
        self.resize(120, 120)

        # 创建进度条（作为子部件）
        self.progress_bar = ClickProgressBar(self)

        # 设置进度条的初始位置和大小
        self.update_progress_bar_geometry()

        # 将窗口移动到屏幕右下角
        self.move_to_bottom_right()

    def init_system_tray(self):
        """初始化系统托盘"""
        # 检查系统是否支持系统托盘
        if not QSystemTrayIcon.isSystemTrayAvailable():
            QMessageBox.critical(self, "系统托盘",
                                 "系统不支持系统托盘功能")
            return

        # 创建托盘菜单
        tray_menu = QMenu()

        # 显示/隐藏动作
        show_action = QAction("显示", self)
        show_action.triggered.connect(self.show)  # type: ignore

        hide_action = QAction("隐藏", self)
        hide_action.triggered.connect(self.hide)  # type: ignore

        # 分隔符
        tray_menu.addSeparator()

        # 截图配置
        screenshot_menu = tray_menu.addMenu("📸 截图设置")

        hide_pet_action = QAction("截图时隐藏桌宠", self)
        hide_pet_action.setCheckable(True)
        hide_pet_action.setChecked(self.hide_pet_during_screenshot)
        hide_pet_action.triggered.connect(self.toggle_hide_pet_during_screenshot)  # type: ignore
        screenshot_menu.addAction(hide_pet_action)

        screenshot_menu.addSeparator()
        help_action = QAction("三短击=全屏, 二短一长=选择", self)
        help_action.setEnabled(False)
        screenshot_menu.addAction(help_action)

        # 设置动作
        settings_action = QAction("设置", self)
        settings_action.triggered.connect(self.show_settings)  # type: ignore

        # 关于动作
        about_action = QAction("关于", self)
        about_action.triggered.connect(self.show_about)  # type: ignore

        # 分隔符
        tray_menu.addSeparator()

        # 退出动作
        quit_action = QAction("退出", self)
        quit_action.triggered.connect(self.quit_application)  # type: ignore

        # 添加动作到菜单
        tray_menu.addAction(show_action)
        tray_menu.addAction(hide_action)
        tray_menu.addSeparator()
        tray_menu.addMenu(screenshot_menu)
        tray_menu.addAction(settings_action)
        tray_menu.addAction(about_action)
        tray_menu.addSeparator()
        tray_menu.addAction(quit_action)

        # 设置托盘菜单
        self.tray_icon.setContextMenu(tray_menu)

        # 设置托盘图标提示文字
        self.tray_icon.setToolTip("桌面宠物")

        # 显示托盘图标
        self.tray_icon.show()

        # 连接双击事件
        self.tray_icon.activated.connect(self.tray_icon_activated)  # type: ignore

    def init_animations(self):
        """初始化动画系统"""
        # 设置动画定时器
        self.animation_timer.timeout.connect(self.update_animation)  # type: ignore

        # 加载动画序列图片
        animation_folder = "resources/animations/idle"
        if os.path.exists(animation_folder):
            for filename in sorted(os.listdir(animation_folder)):
                if filename.endswith(('.png', '.jpg')):
                    frame_path = os.path.join(animation_folder, filename)

                    # 加载原始图片
                    original_pixmap = QPixmap(frame_path)

                    # 缩放图片到指定尺寸
                    scaled_pixmap = original_pixmap.scaled(
                        self.frame_width,  # 目标宽度
                        self.frame_height,  # 目标高度
                        self.scale_mode,  # 缩放模式
                        self.transform_mode  # 变换质量
                    )

                    # 将缩放后的图片添加到动画帧列表
                    self.animation_frames.append(scaled_pixmap)

                if filename.endswith('gif'):
                    print(f"gif 格式的图片暂不支持直接放映，请用 img_utils.py 中的 gif_to_frames 函数转换为帧")
        # 初始化手势动画
        self.init_gesture_animations()

        # 如果没有动画帧，创建一个简单的闪烁效果作为演示
        if not self.animation_frames:
            self.setup_demo_animation()

        # 启动动画（每100毫秒切换一次）
        self.animation_timer.start(100)

    def init_gesture_animations(self):
        """初始化手势动画"""
        # 定义各种手势动画的配置
        gesture_configs = {
            # 快速移动 - 移动到边缘
            "fast_left": {
                "frames_folder": "resources/animations/fast_left",
                "frame_duration": 2000,
                "loop": True,
                "total_duration": 2000,
                "movement": {
                    "direction": "left",
                    "fast": True  # 标记为快速移动
                }
            },

            "fast_right": {
                "frames_folder": "resources/animations/fast_right",
                "frame_duration": 2000,
                "loop": True,
                "total_duration": 2000,
                "movement": {
                    "direction": "right",
                    "fast": True
                }
            },

            "fast_up": {
                "frames_folder": "resources/animations/fast_up",
                "frame_duration": 40,
                "loop": False,
                "total_duration": 2000,
                "movement": {
                    "direction": "up",
                    "fast": True
                }
            },

            "fast_down": {
                "frames_folder": "resources/animations/fast_down",
                "frame_duration": 40,
                "loop": False,
                "total_duration": 1000,
                "movement": {
                    "direction": "down",
                    "fast": True
                }
            },

            # 慢速移动 - 按距离移动
            "slow_left": {
                "frames_folder": "resources/animations/slow_left",
                "frame_duration": 100,
                "loop": False,
                "total_duration": 2000,
                "movement": {
                    "direction": "left",
                    "distance": 100,  # 慢速移动距离
                    "fast": False
                }
            },

            "slow_right": {
                "frames_folder": "resources/animations/slow_right",
                "frame_duration": 100,
                "loop": False,
                "total_duration": 1200,
                "movement": {
                    "direction": "right",
                    "distance": 100,
                    "fast": False
                }
            },
            # 慢速移动 - 按距离移动
            "slow_up": {
                "frames_folder": "resources/animations/slow_up",
                "frame_duration": 100,
                "loop": False,
                "total_duration": 1200,
                "movement": {
                    "direction": "up",
                    "distance": 100,  # 慢速移动距离
                    "fast": False
                }
            },

            "slow_down": {
                "frames_folder": "resources/animations/slow_down",
                "frame_duration": 800,
                "loop": False,
                "total_duration": 1200,
                "movement": {
                    "direction": "down",
                    "distance": 100,
                    "fast": False
                }
            },
            "slow_shake": {
                "frames_folder": "resources/animations/shake",
                "frame_duration": 100,
                "loop": True,
                "total_duration": 2000,
                "movement": None
            },

            "fast_shake": {
                "frames_folder": "resources/animations/dizzy",
                "frame_duration": 30,
                "loop": True,
                "total_duration": 1500,
                "movement": None
            },
            # 文件拖拽相关动画
            "file_drag_enter": {
                "frames_folder": "resources/animations/file_drag_enter",
                "frame_duration": 100,
                "loop": True,
                "total_duration": 1000,
                "movement": None
            },

            "file_drag_hover": {
                "frames_folder": "resources/animations/file_drag_hover",
                "frame_duration": 150,
                "loop": True,
                "total_duration": 2000,
                "movement": None
            },

            "file_received_single": {
                "frames_folder": "resources/animations/file_received_single",
                "frame_duration": 80,
                "loop": False,
                "total_duration": 1200,
                "movement": None
            },

            "file_received_multiple": {
                "frames_folder": "resources/animations/file_received_multiple",
                "frame_duration": 60,
                "loop": False,
                "total_duration": 1500,
                "movement": None
            },
            "working_1": {
                "frames_folder": "resources/animations/working_1",
                "frame_duration": 60,
                "loop": False,
                "total_duration": 1500,
                "movement": None
            },

        }

        # 加载各种手势动画帧
        for gesture_name, config in gesture_configs.items():
            frames = self.load_animation_frames(config["frames_folder"])
            if frames:
                self.gesture_animation_frames[gesture_name] = {
                    "frames": frames,
                    "config": config
                }
            else:
                # 如果没有图片，创建文字动画
                self.gesture_animation_frames[gesture_name] = {
                    "frames": self.create_text_animation(gesture_name),
                    "config": config
                }

    def setup_demo_animation(self):
        """设置演示动画（在没有实际图片时使用）"""
        # 这里可以创建简单的文字变化动画
        self.demo_texts = ["🐾", "🐕", "🐈", "🐾"]
        self.demo_frame = 0

    def load_animation_frames(self, folder_path):
        """加载动画帧"""
        frames = []
        if os.path.exists(folder_path):
            for filename in sorted(os.listdir(folder_path)):
                if filename.endswith(('.png', '.jpg', '.jpeg')):
                    frame_path = os.path.join(folder_path, filename)
                    original_pixmap = QPixmap(frame_path)

                    # 缩放到合适尺寸
                    scaled_pixmap = original_pixmap.scaled(
                        self.frame_width,
                        self.frame_height,
                        self.scale_mode,
                        self.transform_mode
                    )
                    frames.append(scaled_pixmap)

            print(f"加载 {folder_path} 动画帧: {len(frames)} 帧")

        return frames

    def create_text_animation(self, gesture_name):
        """创建文字动画（当没有图片时使用）"""
        # 根据手势类型创建不同的文字动画
        text_animations = {
            "fast_left": ["😨", "💨", "🏃‍♀️", "💨"],
            "fast_right": ["😨", "💨", "🏃", "💨"],
            "slow_shake": ["😵", "😵‍💫", "😵", "😵‍💫"],
            "fast_shake": ["🤪", "😵‍💫", "🌪️", "😵‍💫"],
            "click_short": ["😊", "😉", "😊"],
            "click_long": ["😴", "💤", "😴"],
            "double_click": ["😄", "🎉", "🎊", "😄"]
        }

        return text_animations.get(gesture_name, ["🐾", "❓", "🐾"])

    def play_gesture_animation(self, gesture_name):
        """播放手势动画（修改版本，考虑外部动画优先级）"""
        if gesture_name not in self.gesture_animation_frames:
            print(f"未找到手势动画: {gesture_name}")
            return

        # 检查是否有优先级高的外部动画在播放
        if (self.external_animation_state == ExternalAnimationState.EXTERNAL_PLAYING and
                self.external_animation_priority):
            print(f"外部动画有优先权，手势动画 {gesture_name} 被忽略")
            return

        # 如果有外部动画但无优先权，暂时切换状态
        if self.external_animation_state == ExternalAnimationState.EXTERNAL_PLAYING:
            self.external_animation_state = ExternalAnimationState.GESTURE_OVERRIDE

        # 原有的手势动画逻辑
        self.stop_gesture_animation()

        animation_data = self.gesture_animation_frames[gesture_name]
        frames = animation_data["frames"]
        config = animation_data["config"]

        if not frames:
            print(f"手势动画 {gesture_name} 没有帧数据")
            return

        print(f"开始播放手势动画: {gesture_name}")

        self.current_gesture_animation = gesture_name
        self.current_gesture_frame = 0
        self.gesture_animation_loop = config["loop"]
        self.gesture_animation_duration = config["total_duration"]

        # 暂停待机动画
        self.animation_timer.stop()

        self.show_gesture_frame(0)

        frame_duration = config["frame_duration"]
        self.gesture_animation_timer.start(frame_duration)

        if config.get("movement"):
            self.play_movement_animation(config["movement"])

        # 设置手势动画结束后的处理
        if self.gesture_animation_duration > 0:
            QTimer.singleShot(self.gesture_animation_duration, self.on_gesture_animation_finished)

    def on_gesture_animation_finished(self):
        """手势动画完成后的处理"""
        # 如果之前有外部动画被手势动画打断，恢复它
        if (self.external_animation_state == ExternalAnimationState.GESTURE_OVERRIDE and
                self.current_external_animation):
            print(f"手势动画完成，恢复外部动画: {self.current_external_animation}")
            self.external_animation_state = ExternalAnimationState.EXTERNAL_PLAYING
            self._play_external_animation_now(self.current_external_animation, True)
        else:
            # 正常停止手势动画
            self.stop_gesture_animation()

    def show_gesture_frame(self, frame_index):
        """显示手势动画帧"""
        if self.current_gesture_animation not in self.gesture_animation_frames:
            return

        frames = self.gesture_animation_frames[self.current_gesture_animation]["frames"]

        if frame_index < len(frames):
            frame = frames[frame_index]

            if isinstance(frame, QPixmap):
                # 应用变换效果（缩放、旋转等）
                transformed_frame = self.apply_transform_effects(frame)
                self.pet_label.setPixmap(transformed_frame)
            else:
                # 文字动画
                self.pet_label.setText(f"{frame}\n手势动画")

    def apply_transform_effects(self, pixmap):
        """应用变换效果（缩放、旋转等）"""
        if self.scale_factor == 1.0 and self.rotation_angle == 0.0:
            return pixmap  # 无变换直接返回

        # 创建变换后的图片
        transform = pixmap.transformed(
            # 这里可以应用旋转、缩放等变换
            pixmap.rect(),
            Qt.TransformationMode.SmoothTransformation
        )

        return transform

    def play_movement_animation(self, movement_config):
        """播放窗口移动动画 - 支持边缘反弹效果"""
        direction = movement_config["direction"]
        distance = movement_config.get("distance", 200)
        is_fast = movement_config.get("fast", False)  # 是否为快速移动

        current_pos = self.pos()
        screen_geometry = self.screen().geometry()

        if is_fast:
            # 快速移动：直接移到边缘 + 反弹效果
            self.play_fast_edge_movement(direction, current_pos, screen_geometry)
        else:
            # 普通移动：按距离移动
            self.play_normal_movement(direction, distance, current_pos, screen_geometry)

    def play_fast_edge_movement(self, direction, current_pos, screen_geometry):
        """快速移动到边缘并反弹"""
        print('快速移动到边缘并反弹')
        # 计算边缘位置
        edge_margin = 10  # 距离边缘的最小距离
        overshoot_distance = 30  # 越过边界的距离
        bounce_back_distance = 20  # 反弹回来的距离

        if direction == "left":
            # 目标：屏幕最左侧
            edge_pos = QPoint(edge_margin, current_pos.y())
            overshoot_pos = QPoint(-overshoot_distance, current_pos.y())  # 越过左边界
            final_pos = QPoint(edge_margin + bounce_back_distance, current_pos.y())

        elif direction == "right":
            # 目标：屏幕最右侧
            edge_x = screen_geometry.width() - self.width() - edge_margin
            edge_pos = QPoint(edge_x, current_pos.y())
            overshoot_pos = QPoint(edge_x + overshoot_distance, current_pos.y())  # 越过右边界
            final_pos = QPoint(edge_x - bounce_back_distance, current_pos.y())

        elif direction == "up":
            # 目标：屏幕最上方
            edge_pos = QPoint(current_pos.x(), edge_margin)
            overshoot_pos = QPoint(current_pos.x(), -overshoot_distance)  # 越过上边界
            final_pos = QPoint(current_pos.x(), edge_margin + bounce_back_distance)

        elif direction == "down":
            # 目标：屏幕最下方
            edge_y = screen_geometry.height() - self.height() - edge_margin
            edge_pos = QPoint(current_pos.x(), edge_y)
            overshoot_pos = QPoint(current_pos.x(), edge_y + overshoot_distance)  # 越过下边界
            final_pos = QPoint(current_pos.x(), edge_y - bounce_back_distance)

        else:
            return  # 未知方向

        # 执行三段式动画：当前位置 -> 越界位置 -> 最终位置
        self.play_three_stage_animation(current_pos, overshoot_pos, final_pos, direction)

    def play_three_stage_animation(self, start_pos, overshoot_pos, final_pos, direction):
        """执行三段式动画：起始 -> 越界 -> 最终位置"""
        print("执行三段式动画：起始 -> 越界 -> 最终位置")
        print("第一段：快速移动到越界位置")
        # 第一段：快速移动到越界位置
        # 安全地清除之前的连接
        try:
            self.move_animation.finished.disconnect()  # type: ignore
        except TypeError:
            # 如果没有连接会抛出 TypeError，这是正常的
            pass

        # 设置第一段动画
        print("设置第一段动画")
        self.move_animation.setStartValue(start_pos)
        self.move_animation.setEndValue(overshoot_pos)
        self.move_animation.setDuration(2000)  # TODO 快速移动
        self.move_animation.setEasingCurve(QEasingCurve.Type.InQuad)  # 加速移动

        # 连接第一段完成后的回调
        self.move_animation.finished.connect(  # type: ignore
            lambda: self.play_bounce_back_animation(overshoot_pos, final_pos, direction)
        )

        self.move_animation.start()

        print(f"开始快速{direction}移动动画：{start_pos} -> {overshoot_pos} -> {final_pos}")

    def play_bounce_back_animation(self, overshoot_pos, final_pos, direction):
        """播放反弹动画"""
        # 第二段：从越界位置反弹到最终位置
        print("第二段：从越界位置反弹到最终位置")
        # 安全地清除之前的连接
        try:
            self.move_animation.finished.disconnect()  # type: ignore
        except TypeError:
            pass

        # 设置反弹动画
        self.move_animation.setStartValue(overshoot_pos)
        self.move_animation.setEndValue(final_pos)
        self.move_animation.setDuration(800)  # TODO 反弹时间稍短
        self.move_animation.setEasingCurve(QEasingCurve.Type.OutBounce)  # 反弹效果

        # 连接动画完成回调
        self.move_animation.finished.connect(  # type: ignore
            lambda: self.on_fast_movement_complete(direction)
        )

        self.move_animation.start()

        print(f"反弹动画：{overshoot_pos} -> {final_pos}")

    def on_fast_movement_complete(self, direction):
        """快速移动完成后的回调"""
        print(f"快速{direction}移动完成，桌宠现在停在边缘位置")

        # 可以在这里添加一些特殊效果
        # 比如：播放"到达边缘"的动画、改变表情等

        # 清除连接，避免内存泄漏
        # 安全地清除连接
        try:
            self.move_animation.finished.disconnect()  # type: ignore
        except TypeError:
            pass

    def play_normal_movement(self, direction, distance, current_pos, screen_geometry):
        """普通移动动画（原来的逻辑，用于slow移动）"""
        target_pos = QPoint(current_pos)

        if direction == "left":
            target_pos.setX(current_pos.x() - distance)
        elif direction == "right":
            target_pos.setX(current_pos.x() + distance)
        elif direction == "up":
            target_pos.setY(current_pos.y() - distance)
        elif direction == "down":
            target_pos.setY(current_pos.y() + distance)

        # 确保目标位置在屏幕范围内
        target_pos.setX(max(10, min(target_pos.x(), screen_geometry.width() - self.width() - 10)))
        target_pos.setY(max(10, min(target_pos.y(), screen_geometry.height() - self.height() - 10)))

        # 安全地清除之前的连接
        try:
            self.move_animation.finished.disconnect()  # type: ignore
        except TypeError:
            pass

        # 执行普通移动动画
        self.move_animation.setStartValue(current_pos)
        self.move_animation.setEndValue(target_pos)
        self.move_animation.setDuration(2000)  # TODO 普通移动动画时长
        self.move_animation.setEasingCurve(QEasingCurve.Type.OutBack)  # 普通回弹
        self.move_animation.start()

        print(f"执行普通移动动画: {direction} {distance}px")

    def update_gesture_animation(self):
        """更新手势动画帧"""
        if not self.current_gesture_animation:
            return

        animation_data = self.gesture_animation_frames[self.current_gesture_animation]
        frames = animation_data["frames"]

        # 切换到下一帧
        self.current_gesture_frame += 1

        if self.current_gesture_frame >= len(frames):
            if self.gesture_animation_loop:
                # 循环动画，回到第一帧
                self.current_gesture_frame = 0
            else:
                # 非循环动画，停止
                self.stop_gesture_animation()
                return

        # 显示当前帧
        self.show_gesture_frame(self.current_gesture_frame)

    def stop_gesture_animation(self):
        """停止手势动画"""
        if not self.current_gesture_animation:
            return

        print(f"停止手势动画: {self.current_gesture_animation}")

        self.gesture_animation_timer.stop()
        self.current_gesture_animation = None
        self.current_gesture_frame = 0

        # 重置变换效果
        self.scale_factor = 1.0
        self.rotation_angle = 0.0

        # 根据状态决定下一步
        if (self.external_animation_state == ExternalAnimationState.EXTERNAL_PLAYING and
                self.current_external_animation):
            # 恢复外部动画
            self._play_external_animation_now(self.current_external_animation, True)
        else:
            # 恢复待机动画
            self.animation_timer.start(100)

    def update_transform_animation(self):
        """更新变换动画（缩放、旋转等）"""
        # 这里可以实现复杂的变换动画
        pass

    def move_to_bottom_right(self):
        """将窗口移动到屏幕右下角"""
        # 获取屏幕几何信息
        screen = self.screen().geometry()

        # 计算窗口位置（右下角，留一些边距）
        x = screen.width() - self.width() - 50
        y = screen.height() - self.height() - 100

        self.move(x, y)

    def update_progress_bar_geometry(self):
        """更新进度条的位置和大小"""
        if not self.progress_bar:
            return

        # 计算进度条位置和大小
        window_width = self.width()
        window_height = self.height()

        # 进度条尺寸：宽度80%，高度5%
        bar_width = int(window_width * 0.8)
        bar_height = max(4, int(window_height * 0.05))  # 最小高度4像素

        # 进度条位置：居中，距离顶部5%
        bar_x = (window_width - bar_width) // 2
        bar_y = int(window_height * 0.05)

        self.progress_bar.setGeometry(bar_x, bar_y, bar_width, bar_height)

    # ============ 事件处理方法 ============

    def mousePressEvent(self, event):
        """鼠标按下事件"""
        if event.button() == Qt.MouseButton.LeftButton:
            current_time = QTime.currentTime()

            # 记录按下信息
            self.mouse_press_position = event.globalPosition().toPoint()
            self.drag_start_position = event.globalPosition().toPoint()
            self.press_time = current_time
            self.drag_start_time = current_time

            # 开始显示和更新进度条
            self.start_progress_display()

            # 重置状态
            self.is_dragging = False
            self.has_moved = False
            self.drag_path = [event.globalPosition().toPoint()]

    def mouseMoveEvent(self, event):
        """鼠标移动事件"""
        if event.buttons() == Qt.MouseButton.LeftButton:
            current_position = event.globalPosition().toPoint()

            # 计算从按下位置的移动距离
            move_distance = current_position - self.mouse_press_position
            total_distance = (move_distance.x() ** 2 + move_distance.y() ** 2) ** 0.5

            # 检查是否开始拖拽
            if total_distance > self.drag_threshold:
                if not self.is_dragging:
                    self.is_dragging = True
                    if self.is_showing_progress:
                        self.stop_progress_display()

                    print("开始拖拽检测...")  # 调试信息
                    # 初始化拖拽停止检测
                    self.last_drag_position = current_position
                    self.last_drag_move_time = QTime.currentTime()
                    self.is_drag_stopped = False
                    self.drag_stop_timer.start(50)  # 每50ms检查一次

                # 更新拖拽停止检测信息
                self.update_drag_stop_detection(current_position)

                self.has_moved = True

                # 记录拖拽路径
                self.drag_path.append(current_position)

                # 移动窗口
                distance = current_position - self.drag_start_position
                self.move(self.pos() + distance)
                self.drag_start_position = current_position

    def mouseReleaseEvent(self, event):
        """鼠标释放事件"""
        if event.button() == Qt.MouseButton.LeftButton:
            release_time = QTime.currentTime()
            # 停止拖拽停止检测定时器
            self.drag_stop_timer.stop()

            if self.is_dragging:
                # 如果已经检测到拖拽停止，就不处理拖拽手势了
                if not self.is_drag_stopped:
                    # 处理拖拽手势
                    drag_type = self.analyze_drag_gesture()
                    if drag_type:
                        print(f"检测到拖拽手势: {drag_type.value}")  # 调试信息
                        self.drag_detected.emit(drag_type)
                else:
                    print("拖拽已停止，不触发拖拽手势")

            else:
                # 处理点击手势
                self.handle_click_gesture(release_time)
                # 停止进度条显示
                self.stop_progress_display()

            # 重置拖拽状态
            self.is_dragging = False
            self.has_moved = False
            self.drag_path.clear()
            self.is_drag_stopped = False

    def update_drag_stop_detection(self, current_position):
        """更新拖拽停止检测"""
        # 计算与上次位置的距离
        distance_from_last = ((current_position.x() - self.last_drag_position.x()) ** 2 +
                              (current_position.y() - self.last_drag_position.y()) ** 2) ** 0.5

        # 如果移动距离超过阈值（比如5像素），认为还在移动
        if distance_from_last > 5:
            self.last_drag_position = current_position
            self.last_drag_move_time = QTime.currentTime()
            self.is_drag_stopped = False
            # print(f"拖拽移动中: 距离={distance_from_last:.1f}")  # 调试信息

    def check_drag_stop(self):
        """检查拖拽是否停止"""
        if not self.is_dragging or self.is_drag_stopped:
            return

        current_time = QTime.currentTime()
        time_since_last_move = self.last_drag_move_time.msecsTo(current_time)

        if time_since_last_move >= self.drag_stop_threshold:
            # 检测到拖拽停止
            self.is_drag_stopped = True
            self.on_drag_stopped()
            print(f"检测到拖拽停止: 停留时间={time_since_last_move}ms")

    def on_drag_stopped(self):
        """响应拖拽停止事件"""
        print("拖拽停止 - 取消移动动画，保持当前位置")

        # 停止所有移动相关的动画
        self.stop_movement_animations()

        # 停止当前的手势动画（可选，根据需求）
        self.stop_gesture_animation()

        # 可以在这里播放一个"停下来"的动画
        # self.play_gesture_animation("drag_stop")

    def stop_movement_animations(self):
        """停止所有移动动画"""
        # 停止位置移动动画
        if self.move_animation.state() == QPropertyAnimation.State.Running:
            self.move_animation.stop()
            print("已停止窗口移动动画")

        # 安全地清除移动动画的连接
        try:
            self.move_animation.finished.disconnect()  # type: ignore
        except TypeError:
            pass
        print(f"窗口保持在位置: {self.pos()}")

    def analyze_drag_gesture(self) -> DragType|None:
        """分析拖拽手势类型"""
        if len(self.drag_path) < 2:
            return None

        # 计算拖拽的总时间和总距离
        drag_duration = self.drag_start_time.msecsTo(QTime.currentTime()) / 1000.0  # 秒

        if drag_duration <= 0:
            return None

        # 计算总的移动距离
        total_distance = 0
        for i in range(1, len(self.drag_path)):
            prev_point = self.drag_path[i - 1]
            curr_point = self.drag_path[i]
            distance = ((curr_point.x() - prev_point.x()) ** 2 +
                        (curr_point.y() - prev_point.y()) ** 2) ** 0.5
            total_distance += distance

        # 计算平均速度
        avg_speed = total_distance / drag_duration if drag_duration > 0 else 0

        # 分析方向变化（用于检测摇晃）
        direction_changes = self.count_direction_changes()

        # 计算主要移动方向
        start_point = self.drag_path[0]
        end_point = self.drag_path[-1]
        horizontal_movement = end_point.x() - start_point.x()
        vertical_movement = end_point.y() - start_point.y()

        # 计算各方向的绝对移动距离
        abs_horizontal = abs(horizontal_movement)
        abs_vertical = abs(vertical_movement)

        # 判断是否为摇晃
        # 摇晃的特征：方向变化多，且净移动距离相对较小
        net_movement = (horizontal_movement ** 2 + vertical_movement ** 2) ** 0.5
        is_shake = (direction_changes >= self.shake_direction_changes and
                    total_distance >= self.shake_min_distance and
                    net_movement < total_distance * 0.4)  # 净移动距离小于总距离的40%

        # 判断速度类型
        is_fast = avg_speed > self.drag_speed_threshold

        print(f"拖拽分析: 距离={total_distance:.1f}, 速度={avg_speed:.1f}, 方向变化={direction_changes}")
        print(f"  水平移动={horizontal_movement:.1f}, 垂直移动={vertical_movement:.1f}, 净移动={net_movement:.1f}")

        if is_shake:
            return DragType.FAST_SHAKE if is_fast else DragType.SLOW_SHAKE

        # 检查是否满足方向性移动的最小阈值
        if abs_horizontal < self.min_directional_movement and abs_vertical < self.min_directional_movement:
            print("移动距离太小，不识别为方向性拖拽")
            return None

        # 判断主要移动方向（水平 vs 垂直）
        if abs_horizontal > abs_vertical:
            # 主要是水平移动
            if horizontal_movement > 0:
                return DragType.FAST_RIGHT if is_fast else DragType.SLOW_RIGHT
            else:
                return DragType.FAST_LEFT if is_fast else DragType.SLOW_LEFT
        else:
            # 主要是垂直移动
            if vertical_movement > 0:
                return DragType.FAST_DOWN if is_fast else DragType.SLOW_DOWN
            else:
                return DragType.FAST_UP if is_fast else DragType.SLOW_UP

    def count_direction_changes(self) -> int:
        """计算拖拽路径中的方向变化次数"""
        if len(self.drag_path) < 3:
            return 0

        direction_changes = 0
        prev_direction = None

        for i in range(1, len(self.drag_path)):
            prev_point = self.drag_path[i - 1]
            curr_point = self.drag_path[i]

            # 计算当前移动方向
            dx = curr_point.x() - prev_point.x()
            dy = curr_point.y() - prev_point.y()

            if abs(dx) > abs(dy):
                current_direction = 'right' if dx > 0 else 'left'
            else:
                current_direction = 'down' if dy > 0 else 'up'

            if prev_direction and prev_direction != current_direction:
                direction_changes += 1

            prev_direction = current_direction

        return direction_changes

    def handle_click_gesture(self, release_time: QTime):
        """处理点击手势"""
        # 计算按住时间
        hold_time = self.press_time.msecsTo(release_time)

        # 检查是否移动过
        move_distance = (self.mouse_press_position -
                         self.sender().mapToGlobal(QPoint(0, 0)) if hasattr(self.sender(), 'mapToGlobal')
                         else self.mouse_press_position)

        # 判断点击类型
        if hold_time >= self.long_click_threshold:
            click_type = ClickType.LONG
        else:
            click_type = ClickType.SHORT

        print(f"检测到点击: {click_type.value} (用时: {hold_time}ms)")

        # 检查是否与上次点击形成序列
        current_time = QTime.currentTime()
        time_since_last = (self.last_click_time.msecsTo(current_time)
                           if not self.last_click_time.isNull() else float('inf'))

        if time_since_last <= self.click_sequence_timeout:
            # 添加到当前序列
            self.click_sequence.append(click_type)
            print(f"点击序列: {[ct.value for ct in self.click_sequence]}")
        else:
            # 开始新序列
            if self.click_sequence:
                # 处理之前的序列
                self.process_click_sequence()
            self.click_sequence = [click_type]

        self.last_click_time = current_time

        # 重新启动序列计时器
        self.click_timer.start(self.click_sequence_timeout)

    def process_click_sequence(self):
        """处理完整的点击序列"""
        if not self.click_sequence:
            return

        sequence_str = [ct.value for ct in self.click_sequence]
        print(f"完整点击序列: {sequence_str}")

        # 发出点击序列信号
        self.click_sequence_detected.emit(self.click_sequence.copy())

        # 清空序列
        self.click_sequence.clear()

    def contextMenuEvent(self, event):
        """右键菜单事件"""
        # 创建右键菜单
        context_menu = QMenu(self)

        # 添加菜单项
        settings_action = context_menu.addAction("设置")
        settings_action.triggered.connect(self.show_settings)  # type: ignore

        # 添加截图配置子菜单
        screenshot_menu = context_menu.addMenu("📸 截图设置")

        # 截图时隐藏桌宠的选项
        hide_pet_action = QAction("截图时隐藏桌宠", self)
        hide_pet_action.setCheckable(True)
        hide_pet_action.setChecked(self.hide_pet_during_screenshot)
        hide_pet_action.triggered.connect(self.toggle_hide_pet_during_screenshot)  # type: ignore
        screenshot_menu.addAction(hide_pet_action)

        # 添加截图快捷键说明
        screenshot_menu.addSeparator()
        help_action = QAction("快捷键: 三短击=全屏, 二短一长=选择", self)
        help_action.setEnabled(False)  # 只是说明，不可点击
        screenshot_menu.addAction(help_action)

        about_action = context_menu.addAction("关于")
        about_action.triggered.connect(self.show_about)  # type: ignore

        context_menu.addSeparator()

        hide_action = context_menu.addAction("隐藏")
        hide_action.triggered.connect(self.hide)  # type: ignore

        quit_action = context_menu.addAction("退出")
        quit_action.triggered.connect(self.quit_application)  # type: ignore

        # 在鼠标位置显示菜单
        context_menu.exec(event.globalPos())

    def toggle_hide_pet_during_screenshot(self):
        """切换截图时是否隐藏桌宠"""
        self.hide_pet_during_screenshot = not self.hide_pet_during_screenshot
        status = "隐藏" if self.hide_pet_during_screenshot else "显示"
        print(f"截图时桌宠设置: {status}")

        # 可选：显示临时提示
        self.show_temporary_message(f"📸 截图时桌宠: {status}", 1500)

    def show_temporary_message(self, message, duration=2000):
        """显示临时消息"""
        if hasattr(self, 'pet_label'):
            # 保存当前内容
            original_content = self.pet_label.text() if self.pet_label.text() else None
            original_pixmap = self.pet_label.pixmap()
            original_style = self.pet_label.styleSheet()

            # 显示消息
            self.pet_label.setText(message)
            self.pet_label.setStyleSheet("""
                QLabel {
                    color: #2196F3;
                    background-color: rgba(200, 230, 255, 220);
                    border: 2px solid #2196F3;
                    border-radius: 10px;
                    padding: 10px;
                    font-size: 11px;
                    font-weight: bold;
                }
            """)

            # 定时恢复原始内容
            def restore_content():
                if original_content:
                    self.pet_label.setText(original_content)
                elif original_pixmap:
                    self.pet_label.setPixmap(original_pixmap)
                self.pet_label.setStyleSheet(original_style)

            QTimer.singleShot(duration, restore_content)

    def closeEvent(self, event):
        """窗口关闭事件"""
        # 隐藏到系统托盘而不是真正关闭
        event.ignore()
        self.hide()

        # 显示托盘消息（可选）
        if self.tray_icon.supportsMessages():
            self.tray_icon.showMessage(
                "桌面宠物",
                "程序已最小化到系统托盘",
                QSystemTrayIcon.MessageIcon.Information,
                2000  # 显示时间（毫秒）
            )

    # ============ 槽函数（响应信号的函数） ============
    def start_progress_display(self):
        """开始显示进度条"""
        if not self.progress_bar:
            return

        self.is_showing_progress = True

        # 重置进度条
        self.progress_bar.setValue(0)

        # 更新进度条几何位置（以防窗口大小变化）
        self.update_progress_bar_geometry()

        # 显示进度条
        self.progress_bar.show()
        self.progress_bar.setWindowOpacity(1.0)  # 直接设置不透明度，避免动画问题

        # 启动高频更新定时器
        self.click_progress_timer.start(self.progress_update_interval)

        print("开始显示按压进度条")  # 调试信息

    def resizeEvent(self, event):
        """窗口大小改变事件"""
        super().resizeEvent(event)
        # 更新进度条位置
        self.update_progress_bar_geometry()

    def stop_progress_display(self):
        """停止显示进度条"""
        if not self.is_showing_progress:
            return

        self.is_showing_progress = False

        # 停止更新定时器
        self.click_progress_timer.stop()

        if self.progress_bar and self.progress_bar.isVisible():
            # 直接隐藏，避免动画相关问题
            self.progress_bar.hide()

        print("停止显示按压进度条")  # 调试信息

    def update_click_progress(self):
        """更新点击进度（高频调用）"""
        if not self.is_showing_progress or not self.progress_bar:
            return

        # 计算当前按压时长
        current_time = QTime.currentTime()
        elapsed_time = self.press_time.msecsTo(current_time)

        # 计算进度百分比
        progress_percentage = min(100, int((elapsed_time / self.long_click_threshold) * 100))

        # 更新进度条
        self.progress_bar.setValue(progress_percentage)

        # 根据进度改变颜色（可选）
        self.update_progress_bar_color(progress_percentage)

    def update_progress_bar_color(self, percentage):
        """根据进度更新进度条颜色"""
        if percentage < 30:
            # 绿色阶段
            color = "rgba(0, 255, 0, 180)"
        elif percentage < 70:
            # 黄色阶段
            color = "rgba(255, 255, 0, 180)"
        else:
            # 红色阶段（接近长按）
            color = "rgba(255, 0, 0, 180)"

        self.progress_bar.setStyleSheet(f"""
            QProgressBar {{
                border: 1px solid rgba(255, 255, 255, 100);
                border-radius: 3px;
                background-color: rgba(0, 0, 0, 50);
            }}
            QProgressBar::chunk {{
                background: {color};
                border-radius: 2px;
            }}
        """)

    # ============ 文件拖拽事件处理 ============

    def dragEnterEvent(self, event):
        """文件拖拽进入事件"""
        # 检查是否包含文件URL
        if event.mimeData().hasUrls():
            urls = event.mimeData().urls()
            # 过滤出本地文件
            local_files = [url.toLocalFile() for url in urls if url.isLocalFile()]

            if local_files:
                print(f"文件拖拽进入: {len(local_files)} 个文件")
                self.is_file_drag_active = True

                # 接受拖拽事件
                event.acceptProposedAction()

                # 可以在这里改变桌宠的外观，表示可以接收文件
                self.on_file_drag_enter(local_files)
            else:
                event.ignore()
        else:
            event.ignore()

    def dragMoveEvent(self, event):
        """文件拖拽移动事件"""
        if self.is_file_drag_active and event.mimeData().hasUrls():
            event.acceptProposedAction()

            # 重新启动悬停定时器
            self.file_drag_hover_timer.start(500)  # 500ms后触发悬停效果
        else:
            event.ignore()

    def dragLeaveEvent(self, event):
        """文件拖拽离开事件"""
        if self.is_file_drag_active:
            print("文件拖拽离开")
            self.is_file_drag_active = False

            # 停止悬停定时器
            self.file_drag_hover_timer.stop()

            # 立即恢复桌宠外观
            self.restore_original_appearance()

        event.accept()

    def dropEvent(self, event):
        """文件拖拽释放事件"""
        if event.mimeData().hasUrls():
            urls = event.mimeData().urls()
            local_files = [url.toLocalFile() for url in urls if url.isLocalFile()]

            if local_files:
                print(f"收到文件拖拽: {len(local_files)} 个文件")

                # 重置文件拖拽状态（在处理文件之前）
                self.is_file_drag_active = False
                self.file_drag_hover_timer.stop()

                # 处理拖拽的文件
                self.handle_dropped_files(local_files)

                event.acceptProposedAction()
            else:
                # 重置状态并恢复外观
                self.is_file_drag_active = False
                self.file_drag_hover_timer.stop()
                self.restore_original_appearance()
                event.ignore()
        else:
            # 重置状态并恢复外观
            self.is_file_drag_active = False
            self.file_drag_hover_timer.stop()
            self.restore_original_appearance()
            event.ignore()

    def handle_dropped_files(self, file_paths):
        """处理拖拽的文件"""
        print("=" * 50)
        print("📁 收到文件拖拽:")
        print("=" * 50)

        for i, file_path in enumerate(file_paths, 1):
            abs_path = os.path.abspath(file_path)
            print(f"  {i}. 文件路径: {abs_path}")

            # 获取文件信息
            if os.path.exists(abs_path):
                file_size = os.path.getsize(abs_path)
                file_name = os.path.basename(abs_path)
                file_ext = os.path.splitext(abs_path)[1].lower()

                print(f"     文件名: {file_name}")
                print(f"     文件大小: {file_size} 字节")
                print(f"     文件扩展名: {file_ext}")

                # 判断文件类型
                if os.path.isdir(abs_path):
                    print(f"     类型: 文件夹")
                elif file_ext in ['.png', '.jpg', '.jpeg', '.gif', '.bmp']:
                    print(f"     类型: 图片文件")
                elif file_ext in ['.txt', '.py', '.java', '.cpp', '.js', '.html', '.css']:
                    print(f"     类型: 文本/代码文件")
                elif file_ext in ['.mp3', '.wav', '.mp4', '.avi']:
                    print(f"     类型: 媒体文件")
                else:
                    print(f"     类型: 其他文件")
            else:
                print(f"     ⚠️ 文件不存在或无法访问")

            print()

        print("=" * 50)

        # 播放接收文件的动画
        self.play_file_received_animation(len(file_paths))

    def on_file_drag_enter(self, file_paths):
        """文件拖拽进入时的反应"""
        print(f" 文件拖拽进入，准备接收 {len(file_paths)} 个文件")

        # 只在文字模式下改变外观
        if hasattr(self, 'pet_label') and self.pet_label.text():
            # 改变文字和样式
            self.pet_label.setText("\n可以放文件哦!\n(拖拽到这里)")

            # 设置拖拽进入时的样式
            drag_enter_style = """
                QLabel {
                    color: #2E7D32;
                    background-color: rgba(200, 255, 200, 220);
                    border: 3px dashed #4CAF50;
                    border-radius: 10px;
                    padding: 10px;
                    font-size: 12px;
                    font-weight: bold;
                }
            """
            self.pet_label.setStyleSheet(drag_enter_style)

    def restore_original_appearance(self):
        """恢复原始外观"""
        print(" 恢复原始外观")

        # 如果正在显示成功消息，不要恢复
        if self.is_showing_success_message:
            return

        if hasattr(self, 'pet_label'):
            if self.original_style:
                # 文字模式：恢复原始文字和样式
                self.pet_label.setText("\n桌面宠物\n(请替换为图片)")
                self.pet_label.setStyleSheet(self.original_style)
            else:
                # 图片模式：确保样式被清除
                self.pet_label.setStyleSheet("")

    def on_file_drag_leave(self):
        """文件拖拽离开时恢复外观"""
        print("📤 文件拖拽离开，恢复正常外观")

        # 恢复原始外观
        if hasattr(self, 'pet_label') and self.pet_label.text():
            # 恢复文字模式的样式
            self.pet_label.setText("🐾\n桌面宠物\n(请替换为图片)")
            self.pet_label.setStyleSheet("""
                QLabel {
                    color: #333333;
                    background-color: rgba(255, 255, 255, 200);
                    border: 2px solid #cccccc;
                    border-radius: 10px;
                    padding: 10px;
                    font-size: 12px;
                }
            """)

    def on_file_drag_hover_timeout(self):
        """文件拖拽悬停超时"""
        if self.is_file_drag_active:
            print("📂 文件悬停中...")
            # 可以播放一个"等待接收"的动画
            self.play_gesture_animation("file_drag_hover")

    def play_file_received_animation(self, file_count):
        """播放接收文件的动画"""
        print(f"🎉 播放接收 {file_count} 个文件的动画")

        # 可以根据文件数量播放不同的动画
        if file_count == 1:
            self.play_gesture_animation("file_received_single")
            pass
        elif file_count <= 5:
            self.play_gesture_animation("file_received_multiple")
            pass
        else:
            # self.play_gesture_animation("file_received_many")
            pass

        # 临时显示接收成功的提示（仅在文字模式下）
        if hasattr(self, 'pet_label') and self.original_style:
            self.pet_label.setText(f"✅\n收到 {file_count} 个文件!\n谢谢~")

            # 成功消息的样式
            success_style = """
                QLabel {
                    color: #1976D2;
                    background-color: rgba(200, 230, 255, 220);
                    border: 2px solid #2196F3;
                    border-radius: 10px;
                    padding: 10px;
                    font-size: 12px;
                    font-weight: bold;
                }
            """
            self.pet_label.setStyleSheet(success_style)

            # 2秒后恢复正常
            QTimer.singleShot(2000, self.restore_normal_appearance)
        else:
            # 图片模式下直接恢复
            self.is_showing_success_message = False

    def restore_normal_appearance(self):
        """恢复正常外观（成功消息显示完毕后）"""
        print(" 成功消息显示完毕，恢复正常外观")

        self.is_showing_success_message = False
        self.restore_original_appearance()

    # ============ 手势响应函数 ============

    def on_drag_detected(self, drag_type: DragType):
        """响应拖拽手势"""
        print(f"响应拖拽手势: {drag_type.value}")

        # TODO: 根据不同的拖拽类型执行不同的动作
        if drag_type == DragType.SLOW_LEFT:
            print("执行：缓慢向左拖拽动作")
            self.play_gesture_animation("slow_left")
            # 例如：播放向左慢慢移动动画，表情略显不情愿
        elif drag_type == DragType.SLOW_RIGHT:
            print("执行：缓慢向右拖拽动作")
            self.play_gesture_animation("slow_right")
            # 例如：播放向右慢慢移动动画，表情略显不情愿
        elif drag_type == DragType.SLOW_UP:
            print("执行：缓慢向上拖拽动作")
            self.play_gesture_animation("slow_up")
            # 例如：播放向上飘动画，表情有些困惑
        elif drag_type == DragType.SLOW_DOWN:
            print("执行：缓慢向下拖拽动作")
            self.play_gesture_animation("slow_down")
            # 例如：播放向下沉动画，表情有些担心
        elif drag_type == DragType.SLOW_SHAKE:
            print("执行：缓慢摇晃动作")
            self.play_gesture_animation("slow_shake")
            # 例如：播放缓慢摇摆动画，表情平静

        elif drag_type == DragType.FAST_LEFT:
            print("执行：快速向左拖拽动作")
            self.play_gesture_animation("fast_left")  # 播放快速左移动画
            # 例如：播放快速向左逃跑动画，表情惊慌
        elif drag_type == DragType.FAST_RIGHT:
            print("执行：快速向右拖拽动作")
            self.play_gesture_animation("fast_right")
            # 例如：播放快速向右逃跑动画，表情惊慌
        elif drag_type == DragType.FAST_UP:
            print("执行：快速向上拖拽动作")
            self.play_gesture_animation("fast_up")
            # 例如：播放被快速提起动画，表情惊讶或害怕
        elif drag_type == DragType.FAST_DOWN:
            print("执行：快速向下拖拽动作")
            self.play_gesture_animation("fast_down")
            # 例如：播放快速下坠动画，表情惊恐
        elif drag_type == DragType.FAST_SHAKE:
            print("执行：快速摇晃动作")
            self.play_gesture_animation("fast_shake")
            # 例如：播放眩晕动画，表情晕头转向

    def on_click_sequence_detected(self, sequence: list):
        """响应点击序列"""
        # 将序列转换为字符串形式以便匹配
        pattern = ''.join([ct.value[0].upper() for ct in sequence])  # S=Short, L=Long

        print(f"响应点击序列: {pattern}")

        # TODO: 根据不同的点击模式执行不同的动作
        if pattern == "S":
            print("执行：单短击动作")
            self.play_gesture_animation("click_short")
            # 例如：眨眼动画
        elif pattern == "L":
            print("执行：长按动作")
            self.play_gesture_animation("click_long")
            # 例如：睡觉动画
        elif pattern == "SS":
            print("执行：双击动作")
            self.play_gesture_animation("double_click")
            # 例如：跳跃动画
        elif pattern == "SL":
            print("执行：短按+长按动作")
            # 例如：思考动画
        elif pattern == "LS":
            print("执行：长按+短按动作")
            # 例如：打招呼动画
        elif pattern == "SSS":
            print("执行：三连击动作")
            print("执行：全屏截图")
            self.take_full_screenshot()
        elif pattern == "SSL":  # 二短一长击 = 矩形选择截图
            print("执行：矩形选择截图")
            self.start_region_screenshot()
        elif pattern == "SLS":
            print("执行：短-长-短动作")
            # 例如：摩尔斯电码风格动画
        elif pattern == "LSL":
            print("执行：长-短-长动作")
            # 例如：特殊技能动画
        else:
            print(f"执行：未定义的点击序列 {pattern}")
            # 例如：困惑动画

    def tray_icon_activated(self, reason):
        """系统托盘图标激活事件"""
        if reason == QSystemTrayIcon.ActivationReason.DoubleClick:
            # 双击托盘图标显示/隐藏窗口
            if self.isVisible():
                self.hide()
            else:
                self.show()
                self.activateWindow()  # 激活窗口（获得焦点）

    def show_settings(self):
        """显示设置对话框"""
        # TODO: 实现设置对话框
        QMessageBox.information(self, "设置", "设置功能待实现")

    def show_about(self):
        """显示关于对话框"""
        QMessageBox.about(self, "关于桌面宠物",
                          "桌面宠物 v1.0\n\n"
                          "一个可爱的桌面伴侣\n"
                          "使用 PyQt6 开发")

    def quit_application(self):
        """退出应用程序"""
        # 停止外部API服务
        if self.api_running:
            self.api_running = False
            print("正在停止外部API服务...")

        # 停止所有定时器
        self.animation_timer.stop()

        # 隐藏系统托盘图标
        self.tray_icon.hide()

        # 退出应用程序
        from PyQt6.QtWidgets import QApplication
        QApplication.instance().quit()

    def update_animation(self):
        """更新动画帧"""
        if self.animation_frames:
            # 如果有动画帧，循环播放
            self.current_frame = (self.current_frame + 1) % len(self.animation_frames)
            self.pet_label.setPixmap(self.animation_frames[self.current_frame])
        else:
            # 演示动画：文字变化
            if hasattr(self, 'demo_texts'):
                self.demo_frame = (self.demo_frame + 1) % len(self.demo_texts)
                self.pet_label.setText(f"{self.demo_texts[self.demo_frame]}\n桌面宠物")

    # ========== 截图相关函数 ============
    def capture_full_screen(self):
        """全屏截图"""
        # 获取主屏幕
        screen = QApplication.primaryScreen()
        # 截取整个屏幕
        screenshot = screen.grabWindow(0)  # type: ignore
        return screenshot

    def capture_region(self, x, y, width, height):
        """指定区域截图"""
        screen = QApplication.primaryScreen()
        # 截取指定矩形区域
        screenshot = screen.grabWindow(0, x, y, width, height)  # type: ignore
        return screenshot

    def setup_screenshot_system(self):
        """初始化截图系统"""
        try:
            # 创建截图文件夹
            self.screenshot_folder = os.path.join(os.getcwd(), "screenshots")
            os.makedirs(self.screenshot_folder, exist_ok=True)

            # 截图路径列表
            self.screenshot_paths = []

            print(f"截图系统初始化成功，截图将保存到: {self.screenshot_folder}")

        except Exception as e:
            print(f"截图系统初始化失败: {e}")

    def generate_screenshot_filename(self):
        """生成基于时间的文件名"""
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")[:-3]  # 精确到毫秒
        return f"screenshot_{timestamp}.png"

    def save_screenshot(self, screenshot, screenshot_type="full"):
        """保存截图并更新路径列表"""
        filename = self.generate_screenshot_filename()
        filepath = os.path.join(self.screenshot_folder, filename)

        # 保存截图
        screenshot.save(filepath, "PNG")

        # 添加到路径列表
        screenshot_info = {
            "filename": filename,
            "filepath": filepath,
            "timestamp": datetime.now(),
            "type": screenshot_type,
            "size": os.path.getsize(filepath)
        }
        self.screenshot_paths.append(screenshot_info)

        return filepath

    def take_full_screenshot(self):
        """执行全屏截图"""
        try:
            if self.hide_pet_during_screenshot:
                print("全屏截图 - 隐藏桌宠模式")
                # 1. 暂时隐藏桌宠窗口
                self.hide()
                # 2. 等待一小段时间确保界面更新
                QTimer.singleShot(self.screenshot_hide_delay, self._do_full_screenshot)
            else:
                print("全屏截图 - 保持桌宠显示模式")
                # 直接截图，不隐藏桌宠
                self._do_full_screenshot()

        except Exception as e:
            print(f"全屏截图失败: {e}")
            if self.hide_pet_during_screenshot:
                self.show()  # 出错时重新显示

    def _do_full_screenshot(self):
        """实际执行全屏截图"""
        try:
            # 截取屏幕
            screenshot = QApplication.primaryScreen().grabWindow(0)  # type: ignore

            # 保存截图
            saved_path = self.save_screenshot(screenshot, "fullscreen")

            if self.hide_pet_during_screenshot:
                # 重新显示桌宠
                self.show()

            # 播放截图成功动画
            self.play_screenshot_success_animation(saved_path)

        except Exception as e:
            print(f"执行全屏截图失败: {e}")
            # 确保窗口重新显示
            if self.hide_pet_during_screenshot:
                self.show()

    def on_region_selected(self, x, y, width, height):
        """处理矩形选择结果"""
        try:
            # 关闭选择器
            if hasattr(self, 'screen_selector'):
                self.screen_selector.close()

            print(f"选择区域: x={x}, y={y}, width={width}, height={height}")

            # 截取选定区域
            screenshot = QApplication.primaryScreen().grabWindow(0, x, y, width, height)  # type: ignore

            # 保存截图
            saved_path = self.save_screenshot(screenshot, "region")

            if self.hide_pet_during_screenshot:
                # 重新显示桌宠
                self.show()

            # 播放成功动画
            self.play_screenshot_success_animation(saved_path)

        except Exception as e:
            print(f"矩形截图失败: {e}")
            if self.hide_pet_during_screenshot:
                self.show()

    def start_region_screenshot(self):
        """开始矩形选择截图"""
        try:
            # 1. 创建选择器窗口
            self.screen_selector = ScreenSelector()
            self.screen_selector.selection_made.connect(self.on_region_selected)  # type: ignore

            if self.hide_pet_during_screenshot:
                print("矩形选择截图 - 隐藏桌宠模式")
                # 2. 暂时隐藏桌宠
                self.hide()
            else:
                print("矩形选择截图 - 保持桌宠显示模式")
                # 桌宠保持显示，但确保选择器在最上层
                self.screen_selector.setWindowFlags(
                    self.screen_selector.windowFlags() | Qt.WindowType.WindowStaysOnTopHint
                )

            # 3. 显示选择器
            self.screen_selector.show()

        except Exception as e:
            print(f"启动矩形截图失败: {e}")
            if self.hide_pet_during_screenshot:
                self.show()

    def play_screenshot_success_animation(self, screenshot_path):
        """播放截图成功动画"""
        print(f"📸 截图保存成功: {screenshot_path}")

        # 显示临时成功提示
        if hasattr(self, 'pet_label'):
            # 保存当前内容
            original_content = self.pet_label.text() if self.pet_label.text() else None
            original_pixmap = self.pet_label.pixmap()

            # 显示成功消息
            self.pet_label.setText("📸\n截图成功!\n已保存")
            self.pet_label.setStyleSheet("""
                QLabel {
                    color: #4CAF50;
                    background-color: rgba(200, 255, 200, 220);
                    border: 2px solid #4CAF50;
                    border-radius: 10px;
                    padding: 10px;
                    font-size: 12px;
                    font-weight: bold;
                }
            """)

            # 2秒后恢复原始内容
            def restore_content():
                if original_content:
                    self.pet_label.setText(original_content)
                    self.pet_label.setStyleSheet("")  # 清除样式
                elif original_pixmap:
                    self.pet_label.setPixmap(original_pixmap)
                    self.pet_label.setStyleSheet("")
                print("恢复桌宠原始外观")

            QTimer.singleShot(2000, restore_content)

    # ============外部接口相关============
    def init_external_api(self):
        """初始化外部API接口"""
        try:
            self.api_running = True
            self.api_thread = threading.Thread(target=self.run_api_server, daemon=True)
            self.api_thread.start()
            print(f"外部API服务启动成功，监听端口: {self.api_port}")
        except Exception as e:
            print(f"外部API服务启动失败: {e}")

    def run_api_server(self):
        """运行API服务器"""
        try:
            with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as server_socket:
                server_socket.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
                server_socket.bind(('127.0.0.1', self.api_port))
                server_socket.listen(5)
                print(f"API服务器监听中: 127.0.0.1:{self.api_port}")

                while self.api_running:
                    try:
                        server_socket.settimeout(1.0)  # 1秒超时，允许检查停止标志
                        client_socket, address = server_socket.accept()

                        # 在新线程中处理客户端连接
                        client_thread = threading.Thread(
                            target=self.handle_client_connection,
                            args=(client_socket, address),
                            daemon=True
                        )
                        client_thread.start()

                    except socket.timeout:
                        continue  # 超时后继续监听
                    except Exception as e:
                        if self.api_running:  # 只有在应该运行时才报错
                            print(f"API服务器接受连接失败: {e}")

        except Exception as e:
            print(f"API服务器运行失败: {e}")

    def handle_client_connection(self, client_socket, address):
        """处理客户端连接"""
        print(f"客户端连接: {address}")

        try:
            with client_socket:
                while True:
                    # 接收数据
                    data = client_socket.recv(1024)
                    if not data:
                        break

                    try:
                        # 解析JSON命令
                        command = json.loads(data.decode('utf-8'))
                        print(f"收到命令: {command}")

                        # 处理命令
                        response = self.process_api_command(command)

                        # 发送响应
                        client_socket.send(json.dumps(response).encode('utf-8'))

                    except json.JSONDecodeError:
                        error_response = {"status": "error", "message": "Invalid JSON format"}
                        client_socket.send(json.dumps(error_response).encode('utf-8'))
                    except Exception as e:
                        error_response = {"status": "error", "message": str(e)}
                        client_socket.send(json.dumps(error_response).encode('utf-8'))

        except Exception as e:
            print(f"处理客户端连接失败: {e}")
        finally:
            print(f"客户端断开: {address}")

    def process_api_command(self, command):
        """处理API命令"""
        try:
            action = command.get("action")

            if action == "play_animation":
                animation_name = command.get("animation_name")
                loop = command.get("loop", True)
                priority = command.get("priority", False)

                if animation_name:
                    # 检查动画是否存在
                    if animation_name not in self.gesture_animation_frames:
                        return {"status": "error", "message": f"Animation not found: {animation_name}"}

                    # 使用信号槽机制安全地调用GUI方法
                    self.external_animation_start_requested.emit(animation_name, loop, priority)
                    return {"status": "success", "message": f"Started animation: {animation_name}"}
                else:
                    return {"status": "error", "message": "Missing animation_name"}

            elif action == "stop_animation":
                self.external_animation_stop_requested.emit()
                return {"status": "success", "message": "Animation stopped"}

            elif action == "get_status":
                return {
                    "status": "success",
                    "data": {
                        "animation_state": self.external_animation_state.value,
                        "current_animation": self.current_external_animation,
                        "external_priority": self.external_animation_priority,
                        "current_gesture": self.current_gesture_animation  # 添加当前手势动画信息
                    }
                }

            elif action == "list_animations":
                available_animations = list(self.gesture_animation_frames.keys())
                return {
                    "status": "success",
                    "data": {"available_animations": available_animations}
                }

            else:
                return {"status": "error", "message": f"Unknown action: {action}"}

        except Exception as e:
            return {"status": "error", "message": str(e)}

    def start_external_animation(self, animation_name, loop=True, priority=False):
        """开始播放外部动画（主线程中执行）"""
        print(f"[主线程] 开始外部动画: {animation_name}, 循环: {loop}, 优先: {priority}")

        # 检查动画是否存在
        if animation_name not in self.gesture_animation_frames:
            print(f"[主线程] 动画不存在: {animation_name}")
            return False

        # 设置外部动画状态
        self.external_animation_state = ExternalAnimationState.EXTERNAL_PLAYING
        self.current_external_animation = animation_name
        self.external_animation_priority = priority

        print(f"[主线程] 外部动画状态已更新: {self.external_animation_state.value}")

        # 如果有优先权或当前没有手势动画在播放，立即播放
        if priority or not self.current_gesture_animation:
            self._play_external_animation_now(animation_name, loop)
            print(f"[主线程] 立即播放外部动画: {animation_name}")
        else:
            print(f"[主线程] 外部动画 {animation_name} 等待手势动画完成")

        return True

    def stop_external_animation(self):
        """停止外部动画（主线程中执行）"""
        print("[主线程] 停止外部动画")

        # 重置外部动画状态
        old_state = self.external_animation_state
        self.external_animation_state = ExternalAnimationState.IDLE
        self.current_external_animation = None
        self.external_animation_priority = False

        print(f"[主线程] 外部动画状态: {old_state.value} -> {self.external_animation_state.value}")

        # 如果当前播放的是外部动画，停止它
        if self.current_gesture_animation and old_state == ExternalAnimationState.EXTERNAL_PLAYING:
            print("[主线程] 停止当前播放的外部动画")
            self.stop_gesture_animation()

        # 恢复待机动画
        if not self.current_gesture_animation:
            print("[主线程] 恢复待机动画")
            self.animation_timer.start(100)

    def _play_external_animation_now(self, animation_name, loop=True):
        """立即播放外部动画（主线程中执行）"""
        print(f"[主线程] 立即播放外部动画: {animation_name}")

        # 停止当前手势动画
        if self.current_gesture_animation:
            print(f"[主线程] 停止当前手势动画: {self.current_gesture_animation}")
            self.stop_gesture_animation()

        # 停止待机动画
        print("[主线程] 停止待机动画")
        self.animation_timer.stop()

        # 播放外部动画（无时间限制，持续循环）
        self.current_gesture_animation = animation_name
        self.current_gesture_frame = 0
        self.gesture_animation_loop = loop
        self.gesture_animation_duration = 0  # 0表示无时间限制

        print(f"[主线程] 设置动画参数: {animation_name}, 循环: {loop}")

        # 获取动画配置
        animation_data = self.gesture_animation_frames[animation_name]
        config = animation_data["config"]
        frame_duration = config["frame_duration"]

        print(f"[主线程] 动画配置: 帧时长={frame_duration}ms, 帧数={len(animation_data['frames'])}")

        # 显示第一帧
        self.show_gesture_frame(0)
        print("[主线程] 显示第一帧")

        # 启动动画定时器
        self.gesture_animation_timer.start(frame_duration)
        print(f"[主线程] 启动动画定时器，间隔: {frame_duration}ms")

        # 执行移动动画（如果有）
        if config.get("movement"):
            print("[主线程] 执行移动动画")
            self.play_movement_animation(config["movement"])

