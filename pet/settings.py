"""
配置管理模块
用于保存和加载桌宠的各种设置
"""
import json
import os
from typing import Dict, Any


class Settings:
    """设置管理类"""

    def __init__(self, config_file: str = "config/settings.json"):
        """
        初始化设置管理器

        Args:
            config_file: 配置文件路径
        """
        self.config_file = config_file
        self.settings = self.load_default_settings()
        self.load_settings()

    def load_default_settings(self) -> Dict[str, Any]:
        """加载默认设置"""
        return {
            # 窗口设置
            "window": {
                "width": 120,
                "height": 120,
                "x": -1,  # -1 表示自动定位
                "y": -1,
                "always_on_top": True,
                "transparency": 1.0  # 透明度 0.0-1.0
            },

            # 动画设置
            "animation": {
                "frame_rate": 500,  # 动画帧间隔（毫秒）
                "auto_play": True,  # 自动播放动画
                "current_animation": "idle"  # 当前动画名称
            },

            # 行为设置
            "behavior": {
                "follow_mouse": False,  # 是否跟随鼠标
                "random_movement": True,  # 随机移动
                "click_response": True,  # 点击响应
                "auto_hide": False,  # 自动隐藏
                "auto_hide_time": 30  # 自动隐藏时间（秒）
            },

            # 音效设置
            "sound": {
                "enabled": True,  # 启用音效
                "volume": 0.5,  # 音量 0.0-1.0
                "click_sound": "click.wav",  # 点击音效文件
                "idle_sound": "idle.wav"  # 待机音效文件
            },

            # 外观设置
            "appearance": {
                "skin": "default",  # 皮肤名称
                "size_scale": 1.0,  # 尺寸缩放比例
                "flip_horizontal": False,  # 水平翻转
                "show_shadow": True  # 显示阴影
            }
        }

    def load_settings(self):
        """从文件加载设置"""
        try:
            if os.path.exists(self.config_file):
                with open(self.config_file, 'r', encoding='utf-8') as f:
                    loaded_settings = json.load(f)
                    # 合并设置，保留默认值
                    self._merge_settings(self.settings, loaded_settings)
        except Exception as e:
            print(f"加载设置失败: {e}")

    def save_settings(self):
        """保存设置到文件"""
        try:
            # 确保配置目录存在
            os.makedirs(os.path.dirname(self.config_file), exist_ok=True)

            with open(self.config_file, 'w', encoding='utf-8') as f:
                json.dump(self.settings, f, indent=4, ensure_ascii=False)
        except Exception as e:
            print(f"保存设置失败: {e}")

    def _merge_settings(self, default: Dict, loaded: Dict):
        """递归合并设置字典"""
        for key, value in loaded.items():
            if key in default:
                if isinstance(default[key], dict) and isinstance(value, dict):
                    self._merge_settings(default[key], value)
                else:
                    default[key] = value

    def get(self, key: str, default=None):
        """
        获取设置值

        Args:
            key: 设置键，支持点号分隔的路径，如 "window.width"
            default: 默认值

        Returns:
            设置值
        """
        keys = key.split('.')
        current = self.settings

        try:
            for k in keys:
                current = current[k]
            return current
        except (KeyError, TypeError):
            return default

    def set(self, key: str, value: Any):
        """
        设置值

        Args:
            key: 设置键，支持点号分隔的路径
            value: 设置值
        """
        keys = key.split('.')
        current = self.settings

        # 导航到父级字典
        for k in keys[:-1]:
            if k not in current:
                current[k] = {}
            current = current[k]

        # 设置最终值
        current[keys[-1]] = value