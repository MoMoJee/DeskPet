"""
桌宠主窗口类
这个文件包含桌宠的主要功能实现
"""
import sys
import time
from enum import Enum

from PyQt6.QtWidgets import (
    QMainWindow, QLabel, QMenu, QSystemTrayIcon,
    QVBoxLayout, QWidget, QMessageBox, QProgressBar
)

from PyQt6.QtCore import Qt, QTimer, QPoint, pyqtSignal, QTime, QPropertyAnimation, QEasingCurve, QObject, QThread
from PyQt6.QtGui import QPixmap, QAction, QIcon, QCursor, QPainter, QColor, QLinearGradient

import os
from typing import TYPE_CHECKING, Optional, List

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


class ScreenshotDetector(QObject):
    """截屏检测器类 - 在单独线程中运行"""

    # 定义信号
    screenshot_detected = pyqtSignal(str)  # 检测到截屏时发出信号，参数为可能的文件路径

    def __init__(self):
        super().__init__()
        self.is_running = False
        self.hook = None

        # Windows 常用截屏快捷键
        self.screenshot_keys = {
            # Print Screen 键
            0x2C: "PrintScreen",
            # Alt + Print Screen
            (0x12, 0x2C): "Alt+PrintScreen",
            # Win + Shift + S (Windows 截图工具)
            (0x5B, 0x10, 0x53): "Win+Shift+S",
        }

        # 按键状态跟踪
        self.pressed_keys = set()
        self.last_screenshot_time = 0
        self.screenshot_cooldown = 1.0  # 防止重复检测的冷却时间（秒）

        # Windows API 函数引用
        self.user32 = None
        self.kernel32 = None
        self.hook_proc = None

        if WINDOWS_API_AVAILABLE:
            self.setup_windows_hook()

    def setup_windows_hook(self):
        """设置 Windows 系统钩子"""
        try:
            print("🔧 开始初始化Windows API...")

            # 获取 Windows API 函数
            self.user32 = ctypes.windll.user32
            self.kernel32 = ctypes.windll.kernel32

            # 定义常量
            self.WH_KEYBOARD_LL = 13
            self.WM_KEYDOWN = 0x0100
            self.WM_KEYUP = 0x0101
            self.WM_SYSKEYDOWN = 0x0104
            self.WM_SYSKEYUP = 0x0105

            # 定义 KBDLLHOOKSTRUCT 结构体
            class KBDLLHOOKSTRUCT(ctypes.Structure):
                _fields_ = [
                    ("vkCode", wintypes.DWORD),
                    ("scanCode", wintypes.DWORD),
                    ("flags", wintypes.DWORD),
                    ("time", wintypes.DWORD),
                    ("dwExtraInfo", ctypes.POINTER(ctypes.c_ulong))
                ]

            self.KBDLLHOOKSTRUCT = KBDLLHOOKSTRUCT

            # 定义钩子函数类型 - 关键修复：确保正确的调用约定
            self.HOOKPROC = ctypes.WINFUNCTYPE(
                ctypes.c_int,  # 返回类型
                ctypes.c_int,  # nCode
                wintypes.WPARAM,  # wParam
                wintypes.LPARAM  # lParam
            )

            # 设置函数签名 - 关键修复：明确指定参数和返回类型
            self.user32.SetWindowsHookExW.argtypes = [
                ctypes.c_int,  # idHook
                self.HOOKPROC,  # lpfn
                wintypes.HINSTANCE,  # hMod
                wintypes.DWORD  # dwThreadId
            ]
            self.user32.SetWindowsHookExW.restype = wintypes.HANDLE

            self.user32.CallNextHookEx.argtypes = [
                wintypes.HANDLE,  # hhk
                ctypes.c_int,  # nCode
                wintypes.WPARAM,  # wParam
                wintypes.LPARAM  # lParam
            ]
            self.user32.CallNextHookEx.restype = ctypes.c_int

            self.user32.UnhookWindowsHookEx.argtypes = [wintypes.HANDLE]
            self.user32.UnhookWindowsHookEx.restype = wintypes.BOOL

            self.kernel32.GetModuleHandleW.argtypes = [wintypes.LPCWSTR]
            self.kernel32.GetModuleHandleW.restype = wintypes.HINSTANCE

            self.kernel32.GetLastError.argtypes = []
            self.kernel32.GetLastError.restype = wintypes.DWORD

            # 创建钩子处理函数 - 关键修复：确保函数对象不被垃圾回收
            self.hook_proc = self.HOOKPROC(self.low_level_keyboard_proc)

            print("✅ Windows API 初始化完成")
            print("✅ 截屏检测器初始化成功")

        except Exception as e:
            print(f"❌ 初始化截屏检测器失败: {e}")
            import traceback
            traceback.print_exc()
            self.hook_proc = None

    def check_screenshot_combination(self, current_time):
        """检查是否按下了截屏组合键"""
        # 防止重复检测
        if current_time - self.last_screenshot_time < self.screenshot_cooldown:
            return

        print(f"🔍 检查截屏组合键，当前按键: {[hex(k) for k in self.pressed_keys]}")

        # 检查 Print Screen 键
        if 0x2C in self.pressed_keys:  # VK_SNAPSHOT (Print Screen)
            screenshot_type = "PrintScreen"

            # 检查修饰键
            alt_pressed = (0x12 in self.pressed_keys or  # VK_MENU (Alt)
                           0xA4 in self.pressed_keys or  # VK_LMENU (Left Alt)
                           0xA5 in self.pressed_keys)  # VK_RMENU (Right Alt)

            if alt_pressed:
                screenshot_type = "Alt+PrintScreen"

            print(f"🎯 检测到截屏组合: {screenshot_type}")
            self.on_screenshot_detected(screenshot_type)
            self.last_screenshot_time = current_time
            return

        # 检查 Win + Shift + S 组合
        win_pressed = (0x5B in self.pressed_keys or  # VK_LWIN (Left Windows)
                       0x5C in self.pressed_keys)  # VK_RWIN (Right Windows)

        shift_pressed = (0x10 in self.pressed_keys or  # VK_SHIFT (通用Shift)
                         0xA0 in self.pressed_keys or  # VK_LSHIFT (Left Shift)
                         0xA1 in self.pressed_keys)  # VK_RSHIFT (Right Shift)

        s_pressed = 0x53 in self.pressed_keys  # 'S' key

        print(f"🔍 Win+Shift+S检查: Win={win_pressed}, Shift={shift_pressed}, S={s_pressed}")

        if win_pressed and shift_pressed and s_pressed:
            print("🎯 检测到截屏组合: Win+Shift+S")
            self.on_screenshot_detected("Win+Shift+S")
            self.last_screenshot_time = current_time

    def low_level_keyboard_proc(self, nCode, wParam, lParam):
        """低级键盘钩子处理函数"""
        if nCode >= 0:
            try:
                # 获取键盘信息
                kb_struct = ctypes.cast(lParam, ctypes.POINTER(self.KBDLLHOOKSTRUCT)).contents
                vk_code = kb_struct.vkCode

                # 调试信息：打印相关按键事件
                debug_keys = [0x2C, 0x12, 0xA4, 0xA5, 0x10, 0xA0, 0xA1, 0x5B, 0x5C, 0x53]  # 扩展监控范围
                if vk_code in debug_keys:
                    key_names = {
                        0x2C: "PrintScreen",
                        0x12: "Alt",
                        0xA4: "LAlt",
                        0xA5: "RAlt",
                        0x10: "Shift",
                        0xA0: "LShift",  # 这是你实际按下的键
                        0xA1: "RShift",
                        0x5B: "LWin",
                        0x5C: "RWin",
                        0x53: "S"
                    }
                    key_name = key_names.get(vk_code, f"Key_{vk_code:02X}")
                    action = "按下" if wParam in (self.WM_KEYDOWN, self.WM_SYSKEYDOWN) else "释放"
                    print(f"🔍 键盘事件: {key_name} {action} (vkCode: 0x{vk_code:02X})")

                current_time = time.time()

                if wParam in (self.WM_KEYDOWN, self.WM_SYSKEYDOWN):
                    # 按键按下
                    self.pressed_keys.add(vk_code)
                    if vk_code in debug_keys:  # 只在相关按键时打印
                        print(f"🔍 当前按下的键: {[hex(k) for k in sorted(self.pressed_keys)]}")
                    self.check_screenshot_combination(current_time)

                elif wParam in (self.WM_KEYUP, self.WM_SYSKEYUP):
                    # 按键释放
                    self.pressed_keys.discard(vk_code)

            except Exception as e:
                print(f"⚠️ 键盘钩子处理错误: {e}")
                import traceback
                traceback.print_exc()

        # 调用下一个钩子
        try:
            return self.user32.CallNextHookEx(None, nCode, wParam, lParam)
        except Exception as e:
            print(f"⚠️ CallNextHookEx 错误: {e}")
            return 0

    def on_screenshot_detected(self, screenshot_type):
        """检测到截屏时的处理"""
        print(f"🖼️ 检测到截屏操作: {screenshot_type}")

        # 发出信号，通知主线程
        placeholder_path = f"截屏检测 ({screenshot_type})"
        self.screenshot_detected.emit(placeholder_path)

    def start_detection(self):
        """开始截屏检测"""
        if not WINDOWS_API_AVAILABLE:
            print("❌ Windows API 不可用")
            return False

        if not self.hook_proc:
            print("❌ 钩子处理函数未初始化")
            return False

        if self.is_running:
            print("⚠️ 截屏检测已在运行")
            return True

        try:
            print("🚀 开始安装键盘钩子...")

            # 关键修复：获取当前 Python 解释器的模块句柄
            # 不使用 GetModuleHandleW(None)，而是获取包含钩子函数的实际模块

            # 方法1：尝试获取当前 Python 解释器模块
            python_dll = None
            for name in ["python3.dll", "python311.dll", "python310.dll", "python39.dll", "python38.dll"]:
                try:
                    python_dll = self.kernel32.GetModuleHandleW(name)
                    if python_dll:
                        print(f"✅ 找到Python模块: {name}, 句柄: 0x{python_dll:x}")
                        break
                except:
                    continue

            # 方法2：如果找不到Python DLL，使用kernel32.dll
            if not python_dll:
                python_dll = self.kernel32.GetModuleHandleW("kernel32.dll")
                if python_dll:
                    print(f"✅ 使用kernel32.dll模块句柄: 0x{python_dll:x}")
                else:
                    print("❌ 无法获取任何可用的模块句柄")
                    return False

            print(f"🔧 最终使用模块句柄: 0x{python_dll:x}")
            print(f"🔧 钩子类型: {self.WH_KEYBOARD_LL}")
            print(f"🔧 钩子函数: {self.hook_proc}")

            # 安装键盘钩子
            self.hook = self.user32.SetWindowsHookExW(
                self.WH_KEYBOARD_LL,  # 低级键盘钩子
                self.hook_proc,  # 钩子处理函数
                python_dll,  # 模块句柄
                0  # 全局钩子（所有线程）
            )

            print(f"🔧 返回的钩子句柄: {self.hook}")

            if self.hook and self.hook != wintypes.HANDLE(0).value:
                self.is_running = True
                print("✅ 键盘钩子安装成功！")
                print("✅ 截屏检测已启动")
                print("🧪 测试方法: 按下任意键（A, B, C等）看是否有键盘事件输出")
                print("🧪 如果没有任何键盘事件输出，说明钩子权限不足")
                return True
            else:
                # 获取详细错误信息
                error_code = self.kernel32.GetLastError()
                error_messages = {
                    0: "未知错误（GetLastError返回0）",
                    5: "访问被拒绝 - 需要管理员权限",
                    87: "参数错误",
                    126: "找不到指定的模块",
                    127: "找不到指定的程序",
                    1428: "无效的钩子句柄",
                    1429: "无效的钩子筛选器",
                    1430: "无效的钩子过程",
                }
                error_msg = error_messages.get(error_code, f"未知错误 (代码: {error_code})")
                print(f"❌ 安装键盘钩子失败: {error_msg}")

                # 详细的解决建议
                if error_code == 5:
                    print("💡 解决方案: 以管理员身份运行程序")
                elif error_code == 126:
                    print("💡 解决方案: 模块定位问题，检查Python环境")
                    print("💡 尝试: 重新安装Python或使用不同版本")
                elif error_code == 1430:
                    print("💡 解决方案: 钩子函数问题，检查函数签名")

                return False

        except Exception as e:
            print(f"❌ 启动截屏检测异常: {e}")
            import traceback
            traceback.print_exc()
            return False

    def stop_detection(self):
        """停止截屏检测"""
        if self.hook and self.is_running:
            try:
                print("🛑 正在停止键盘钩子...")
                result = self.user32.UnhookWindowsHookEx(self.hook)
                if result:
                    print("✅ 键盘钩子已成功移除")
                else:
                    error_code = self.kernel32.GetLastError()
                    print(f"⚠️ 移除键盘钩子失败，错误码: {error_code}")

                self.hook = None
                self.is_running = False

            except Exception as e:
                print(f"❌ 停止截屏检测失败: {e}")


class ScreenshotDetectorThread(QThread):
    """截屏检测线程"""

    def __init__(self):
        super().__init__()
        self.detector = ScreenshotDetector()
        self.should_stop = False

    def run(self):
        """线程运行函数"""
        print("🚀 截屏检测线程启动")

        if not self.detector.start_detection():
            print("❌ 无法启动截屏检测，退出线程")
            return

        # Windows 消息循环
        if WINDOWS_API_AVAILABLE:
            try:
                print("🔄 进入Windows消息循环...")

                user32 = ctypes.windll.user32
                msg = wintypes.MSG()

                while not self.should_stop and self.detector.is_running:
                    try:
                        # 使用 GetMessageW 进行阻塞式消息获取
                        bRet = user32.GetMessageW(
                            ctypes.byref(msg),
                            None,  # 获取所有窗口的消息
                            0,  # 最小消息值
                            0  # 最大消息值
                        )

                        if bRet == 0:  # WM_QUIT
                            print("📨 收到WM_QUIT消息，退出消息循环")
                            break
                        elif bRet == -1:  # 错误
                            error = ctypes.windll.kernel32.GetLastError()
                            print(f"⚠️ GetMessage错误: {error}")
                            break

                        # 处理消息
                        user32.TranslateMessage(ctypes.byref(msg))
                        user32.DispatchMessageW(ctypes.byref(msg))

                    except Exception as e:
                        print(f"⚠️ 消息循环内部错误: {e}")
                        break

            except Exception as e:
                print(f"❌ 消息循环错误: {e}")
                import traceback
                traceback.print_exc()

        print("🔚 消息循环结束")
        self.detector.stop_detection()

    def stop(self):
        """停止线程"""
        print("🛑 请求停止截屏检测线程")
        self.should_stop = True

        if hasattr(self, 'detector'):
            self.detector.stop_detection()

        # 向消息循环发送退出消息
        if WINDOWS_API_AVAILABLE:
            try:
                # 获取当前线程ID并发送WM_QUIT消息
                kernel32 = ctypes.windll.kernel32
                user32 = ctypes.windll.user32
                thread_id = kernel32.GetCurrentThreadId()
                user32.PostThreadMessageW(thread_id, 0x0012, 0, 0)  # WM_QUIT
                print("📨 已发送WM_QUIT消息")
            except Exception as e:
                print(f"⚠️ 发送退出消息失败: {e}")


class DesktopPet(QMainWindow):
    """
    桌宠主窗口类
    继承自QMainWindow，提供了菜单栏、工具栏、状态栏等基础窗口组件
    """

    # 定义自定义信号，用于窗口间通信
    drag_detected: pyqtSignal = pyqtSignal(DragType)  # 拖拽检测信号
    click_sequence_detected: pyqtSignal = pyqtSignal(list)  # 点击序列检测信号
    pet_clicked: pyqtSignal = pyqtSignal()  # 桌宠被点击时发出的信号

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
        self.click_sequence_timeout = 1800  # 点击序列超时时间（毫秒）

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

        # 图片变换动画（缩放、旋转等）
        self.scale_factor = 1.0  # 当前缩放因子
        self.rotation_angle = 0.0  # 当前旋转角度
        self.transform_animation_timer = QTimer()

        # 窗口移动动画
        self.move_animation = QPropertyAnimation(self, b"pos")
        self.move_animation.setDuration(800)  # 动画持续时间
        self.move_animation.setEasingCurve(QEasingCurve.Type.OutBack)  # 回弹效果

        # 截屏检测相关变量
        self.screenshot_paths: List[str] = []  # 截屏路径列表
        self.max_screenshot_history = 100  # 最大保存截屏历史数量
        self.screenshot_detector_thread: Optional[ScreenshotDetectorThread] = None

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

        # 初始化截屏检测
        self.init_screenshot_detection()

        # 初始化系统托盘
        self.init_system_tray()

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
        separator1 = tray_menu.addSeparator()

        # 设置动作
        settings_action = QAction("设置", self)
        settings_action.triggered.connect(self.show_settings)  # type: ignore

        # 关于动作
        about_action = QAction("关于", self)
        about_action.triggered.connect(self.show_about)  # type: ignore

        # 分隔符
        separator2 = tray_menu.addSeparator()

        # 退出动作
        quit_action = QAction("退出", self)
        quit_action.triggered.connect(self.quit_application)  # type: ignore

        # 添加动作到菜单
        tray_menu.addAction(show_action)
        tray_menu.addAction(hide_action)
        tray_menu.addSeparator()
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

        # TODO: 在这里加载动画帧
        # 示例：加载动画序列图片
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

            # 其他动画配置保持不变...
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

    def init_screenshot_detection(self):
        """初始化截屏检测功能"""
        print("🚀 初始化截屏检测功能...")

        if not WINDOWS_API_AVAILABLE:
            print("❌ 当前系统不支持截屏检测功能")
            return

        # 检查管理员权限
        is_admin = self.is_admin()
        print(f"👑 管理员权限: {'✅ 是' if is_admin else '❌ 否'}")

        if not is_admin:
            print("⚠️ 警告: 未以管理员身份运行，可能导致钩子安装失败")
            print("💡 建议: 右键程序 -> '以管理员身份运行'")

        try:
            # 创建截屏检测线程
            self.screenshot_detector_thread = ScreenshotDetectorThread()

            # 连接信号
            self.screenshot_detector_thread.detector.screenshot_detected.connect(
                self.on_screenshot_detected
            )

            # 启动检测线程
            self.screenshot_detector_thread.start()
            print("🔧 截屏检测线程已启动")

            # 延迟检查启动状态
            QTimer.singleShot(3000, self.check_screenshot_detection_status)

        except Exception as e:
            print(f"❌ 初始化截屏检测失败: {e}")
            import traceback
            traceback.print_exc()
            self.screenshot_detector_thread = None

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
        """播放手势动画"""
        if gesture_name not in self.gesture_animation_frames:
            print(f"未找到手势动画: {gesture_name}")
            return

        # 停止当前的手势动画
        self.stop_gesture_animation()

        # 获取动画数据
        animation_data = self.gesture_animation_frames[gesture_name]
        frames = animation_data["frames"]
        config = animation_data["config"]

        if not frames:
            print(f"手势动画 {gesture_name} 没有帧数据")
            return

        print(f"开始播放手势动画: {gesture_name}")

        # 设置当前动画
        self.current_gesture_animation = gesture_name
        self.current_gesture_frame = 0
        self.gesture_animation_loop = config["loop"]
        self.gesture_animation_duration = config["total_duration"]

        # 暂停待机动画
        self.animation_timer.stop()

        # 播放第一帧
        self.show_gesture_frame(0)

        # 启动手势动画定时器
        frame_duration = config["frame_duration"]
        self.gesture_animation_timer.start(frame_duration)

        # 执行附加的移动动画
        if config.get("movement"):
            self.play_movement_animation(config["movement"])

        # 设置总时长计时器 - 无论是否循环都要设置结束时间
        if self.gesture_animation_duration > 0:
            QTimer.singleShot(self.gesture_animation_duration, self.stop_gesture_animation)
            print(f"设置动画总时长: {self.gesture_animation_duration}ms 后自动停止")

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

        # 停止动画定时器
        self.gesture_animation_timer.stop()

        # 重置变量
        self.current_gesture_animation = None
        self.current_gesture_frame = 0

        # 重置变换效果
        self.scale_factor = 1.0
        self.rotation_angle = 0.0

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

        about_action = context_menu.addAction("关于")
        about_action.triggered.connect(self.show_about)  # type: ignore

        context_menu.addSeparator()

        hide_action = context_menu.addAction("隐藏")
        hide_action.triggered.connect(self.hide)  # type: ignore

        quit_action = context_menu.addAction("退出")
        quit_action.triggered.connect(self.quit_application)  # type: ignore

        # 在鼠标位置显示菜单
        context_menu.exec(event.globalPos())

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
            # 例如：转圈动画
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
        # 停止所有定时器
        self.animation_timer.stop()

        # 停止截屏检测
        if self.screenshot_detector_thread:
            print("正在停止截屏检测...")
            self.screenshot_detector_thread.stop()
            self.screenshot_detector_thread.wait(3000)  # 等待最多3秒
            if self.screenshot_detector_thread.isRunning():
                print("强制终止截屏检测线程")
                self.screenshot_detector_thread.terminate()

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

    # ============ 截屏检测相关方法 ============
    def check_screenshot_detection_status(self):
        """检查截屏检测状态"""
        if (self.screenshot_detector_thread and
                hasattr(self.screenshot_detector_thread.detector, 'is_running') and
                self.screenshot_detector_thread.detector.is_running):
            print("✅ 截屏检测功能正常运行")
            print("🎯 支持检测: Print Screen, Alt+Print Screen, Win+Shift+S")
        else:
            print("❌ 截屏检测功能未能正常启动")
            print("💡 请检查管理员权限或系统兼容性")

    def is_admin(self) -> bool:
        """检查是否以管理员身份运行"""
        try:
            if WINDOWS_API_AVAILABLE:
                return ctypes.windll.shell32.IsUserAnAdmin()
            return False
        except:
            return False

    def on_screenshot_detected(self, screenshot_info: str):
        """响应截屏检测事件"""
        print(f"🖼️  检测到系统截屏: {screenshot_info}")

        # 添加到截屏路径列表
        self.add_screenshot_path(screenshot_info)

        # 播放截屏检测动画（可选）
        self.play_screenshot_detected_animation()

        # TODO: 这里可以添加更多处理逻辑
        # 比如：自动处理截屏文件、显示通知等

    def add_screenshot_path(self, screenshot_path: str):
        """添加截屏路径到列表"""
        # 添加时间戳
        from datetime import datetime
        timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        screenshot_entry = f"[{timestamp}] {screenshot_path}"

        # 添加到列表开头
        self.screenshot_paths.insert(0, screenshot_entry)

        # 限制列表长度
        if len(self.screenshot_paths) > self.max_screenshot_history:
            self.screenshot_paths = self.screenshot_paths[:self.max_screenshot_history]

        print(f"📋 截屏历史已更新，当前共 {len(self.screenshot_paths)} 条记录")
        self.print_screenshot_history()

    def print_screenshot_history(self):
        """打印截屏历史记录"""
        print("\n" + "=" * 60)
        print("📸 截屏历史记录:")
        print("=" * 60)

        if not self.screenshot_paths:
            print("暂无截屏记录")
        else:
            for i, entry in enumerate(self.screenshot_paths[:10], 1):  # 只显示最近10条
                print(f"  {i:2d}. {entry}")

            if len(self.screenshot_paths) > 10:
                print(f"  ... 还有 {len(self.screenshot_paths) - 10} 条更早的记录")

        print("=" * 60 + "\n")

    def get_screenshot_paths(self) -> List[str]:
        """获取截屏路径列表"""
        return self.screenshot_paths.copy()

    def clear_screenshot_history(self):
        """清空截屏历史"""
        self.screenshot_paths.clear()
        print("截屏历史已清空")

    def play_screenshot_detected_animation(self):
        """播放截屏检测动画"""
        print("🎭 播放截屏检测动画")
        # TODO: 可以添加专门的截屏检测动画
        # self.play_gesture_animation("screenshot_detected")

        # 临时显示检测到截屏的提示
        if hasattr(self, 'pet_label') and self.original_style:
            original_text = self.pet_label.text()
            original_style = self.pet_label.styleSheet()

            # 显示截屏检测提示
            self.pet_label.setText("📸\n检测到截屏!\n")

            screenshot_style = """
                QLabel {
                    color: #FF6F00;
                    background-color: rgba(255, 245, 157, 220);
                    border: 2px solid #FFA000;
                    border-radius: 10px;
                    padding: 10px;
                    font-size: 12px;
                    font-weight: bold;
                }
            """
            self.pet_label.setStyleSheet(screenshot_style)

            # 1.5秒后恢复
            QTimer.singleShot(1500, lambda: self.restore_after_screenshot_animation(original_text, original_style))

    def restore_after_screenshot_animation(self, original_text: str, original_style: str):
        """截屏动画后恢复原状"""
        if hasattr(self, 'pet_label'):
            self.pet_label.setText(original_text)
            self.pet_label.setStyleSheet(original_style)
