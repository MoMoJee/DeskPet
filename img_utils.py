from PIL import Image
import os


def gif_to_frames(gif_path, output_dir):
    """将 GIF 转换为连续帧"""
    # 打开 GIF 文件
    gif = Image.open(gif_path)

    # 创建输出目录
    os.makedirs(output_dir, exist_ok=True)

    frame_count = 0
    try:
        while True:
            # 保存当前帧
            frame = gif.copy()
            frame.save(f"{output_dir}/frame_{frame_count:04d}.png")
            frame_count += 1

            # 移动到下一帧
            gif.seek(gif.tell() + 1)
    except EOFError:
        pass  # 到达 GIF 末尾

    print(f"提取了 {frame_count} 帧")


# 使用示例
gif_to_frames("resources/animations/doro_eat.gif", "resources/animations/file_drag_hover")