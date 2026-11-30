"""Joystick button (R3 by default) toggles the emergency stop."""

import rclpy
from rclpy.executors import ExternalShutdownException
from rclpy.node import Node
from sensor_msgs.msg import Joy

from rover_teleop.estop_toggle import EstopToggle


class JoyEstop(Node):
    def __init__(self):
        super().__init__("joy_estop_node")
        # R3 in the ps3.yaml mapping; check yours with `ros2 topic echo /joy`
        self.button = self.declare_parameter("estop_button", 2).value
        self.estop = EstopToggle(self)
        self.down = False
        self.create_subscription(Joy, "joy", self.on_joy, 10)

    def on_joy(self, msg):
        down = self.button < len(msg.buttons) and msg.buttons[self.button] == 1
        if down and not self.down:  # act on the press, not while it is held
            engaged = self.estop.toggle()
            self.get_logger().warn(f"estop {'ENGAGED' if engaged else 'released'}")
        self.down = down


def main():
    rclpy.init()
    node = JoyEstop()
    try:
        rclpy.spin(node)
    except (KeyboardInterrupt, ExternalShutdownException):
        pass
    finally:
        node.destroy_node()
        rclpy.try_shutdown()
