"""Toggle the latched emergency stop (rover_safety/estop_latch) from a teleop input."""

from rclpy.qos import DurabilityPolicy, QoSProfile
from std_msgs.msg import Bool

LATCHED = QoSProfile(depth=1, durability=DurabilityPolicy.TRANSIENT_LOCAL)


class EstopToggle:
    """Publish /estop as the opposite of what /estop_latched reports."""

    def __init__(self, node):
        self.engaged = None  # unknown until estop_latch answers
        self.pub = node.create_publisher(Bool, "estop", 10)
        node.create_subscription(Bool, "estop_latched", self.on_state, LATCHED)

    def on_state(self, msg):
        self.engaged = msg.data

    def toggle(self):
        """Release only when known engaged; otherwise engage. Return the request."""
        engage = self.engaged is not True
        self.pub.publish(Bool(data=engage))
        self.engaged = engage  # a quick second press acts on this, not stale state
        return engage
