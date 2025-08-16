import socket
import json
import time

def send_command(command):
    """发送命令到桌宠"""
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            s.connect(('127.0.0.1', 9999))
            s.send(json.dumps(command).encode('utf-8'))
            response = s.recv(1024)
            return json.loads(response.decode('utf-8'))
    except Exception as e:
        return {"status": "error", "message": str(e)}

# 获取初始状态
print("=== 初始状态 ===")
result = send_command({"action": "get_status"})
print(result)

# 播放动画
print("\n=== 播放动画 ===")
result = send_command({
    "action": "play_animation",
    "animation_name": "working_1",
    "loop": True,
    "priority": False
})
print(result)

# 等待一下让动画开始
time.sleep(0.5)

# 检查状态
print("\n=== 动画播放后状态 ===")
result = send_command({"action": "get_status"})
print(result)

# 等待几秒观察动画
print("\n等待5秒观察动画...")
time.sleep(5)

# 停止动画
print("\n=== 停止动画 ===")
result = send_command({"action": "stop_animation"})
print(result)

# 检查最终状态
print("\n=== 最终状态 ===")
result = send_command({"action": "get_status"})
print(result)