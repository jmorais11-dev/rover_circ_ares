"""Single owner of the emergency stop state.

Anyone publishes std_msgs/Bool on /estop (true = stop, false = release). This node
keeps the last value and republishes it on /estop_latched, transient_local (a late
or restarted subscriber gets it at once) and every 0.2 s (twist_mux only takes a
volatile subscription; its lock times out to "locked" if this node goes silent).
"""

import rclpy
from rclpy.executors import ExternalShutdownException
from rclpy.node import Node
from rclpy.qos import DurabilityPolicy, QoSProfile
from std_msgs.msg import Bool

PERIOD = 0.2  # s; twist_mux lock timeout (1.0 s) must stay well above it
LATCHED = QoSProfile(depth=1, durability=DurabilityPolicy.TRANSIENT_LOCAL)


class EstopLatch(Node):
    def __init__(self):
        super().__init__("estop_latch")
        # fail-safe default: a (re)started latch cannot know the previous state
        self.engaged = self.declare_parameter("start_engaged", True).value
        self.pub = self.create_publisher(Bool, "estop_latched", LATCHED)
        # volatile subscription matches both volatile and transient_local publishers
        self.create_subscription(Bool, "estop", self.on_estop, 10)
        self.create_timer(PERIOD, self.publish)
        self.publish()
        self.get_logger().info(f"estop {'ENGAGED' if self.engaged else 'released'}")

    def on_estop(self, msg):
        if msg.data != self.engaged:
            self.get_logger().warn(f"estop {'ENGAGED' if msg.data else 'released'}")
        self.engaged = msg.data
        self.publish()

    def publish(self):
        self.pub.publish(Bool(data=self.engaged))


def main():
    rclpy.init()
    node = EstopLatch()
    try:
        rclpy.spin(node)
    except (KeyboardInterrupt, ExternalShutdownException):
        pass
    finally:
        node.destroy_node()
        rclpy.try_shutdown()
