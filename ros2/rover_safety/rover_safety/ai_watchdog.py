"""Stop what the AI started when the AI goes away.

The MCP proxy (tools/rover_mcp_safe) publishes std_msgs/Empty on /ai/heartbeat
over rosbridge while it is connected. Once a heartbeat was seen, `timeout` s of
silence (process died, chat server lost, Wi-Fi dropped) pauses explore_lite and
cancels every Nav2 goal, like the stop_navigation tool. It fires once per loss.
"""

import time

from action_msgs.srv import CancelGoal
import rclpy
from rclpy.executors import ExternalShutdownException
from rclpy.node import Node
from std_msgs.msg import Bool, Empty

CANCEL_SERVICES = (
    "navigate_to_pose/_action/cancel_goal",
    "navigate_through_poses/_action/cancel_goal",
)


class AiWatchdog(Node):
    def __init__(self):
        super().__init__("ai_watchdog")
        self.timeout = self.declare_parameter("timeout", 3.0).value
        self.last = None  # monotonic time of the last heartbeat; None = no AI
        self.create_subscription(Empty, "ai/heartbeat", self.on_beat, 10)
        self.explore = self.create_publisher(Bool, "explore/resume", 10)
        self.cancels = [self.create_client(CancelGoal, s) for s in CANCEL_SERVICES]
        # wall clock on purpose: the heartbeat is wall time, even in the sim
        self.create_timer(0.5, self.check)

    def on_beat(self, _):
        if self.last is None:
            self.get_logger().info("AI heartbeat: AI connected")
        self.last = time.monotonic()

    def check(self):
        if self.last is None or time.monotonic() - self.last <= self.timeout:
            return
        self.last = None
        self.get_logger().warn(
            f"AI heartbeat lost for {self.timeout} s: pausing exploration and "
            "canceling every Nav2 goal"
        )
        self.explore.publish(Bool(data=False))  # first, or explore_lite re-sends goals
        for client in self.cancels:
            if client.service_is_ready():
                # zero goal id + zero stamp = cancel every goal on that server
                client.call_async(CancelGoal.Request())
            else:
                self.get_logger().error(f"{client.srv_name} not available")


def main():
    rclpy.init()
    node = AiWatchdog()
    try:
        rclpy.spin(node)
    except (KeyboardInterrupt, ExternalShutdownException):
        pass
    finally:
        node.destroy_node()
        rclpy.try_shutdown()
