"""A late subscriber gets the current estop state at once; default start is engaged."""

import pytest
import rclpy
from rclpy.executors import SingleThreadedExecutor
from std_msgs.msg import Bool

from rover_safety.estop_latch import LATCHED, EstopLatch


@pytest.fixture
def ros():
    rclpy.init()
    yield
    rclpy.shutdown()


def late_subscriber_sees(latch):
    """Join after the latch published, like a restarted arm_driver."""
    node = rclpy.create_node("late_sub")
    got = []
    node.create_subscription(
        Bool, "estop_latched", lambda m: got.append(m.data), LATCHED
    )
    ex = SingleThreadedExecutor()
    ex.add_node(node)
    for _ in range(50):  # PERIOD republish is not spun: only latching can deliver
        ex.spin_once(timeout_sec=0.05)
        if got:
            break
    node.destroy_node()
    return got[0] if got else None


def test_starts_engaged_and_latches_release(ros):
    latch = EstopLatch()
    assert late_subscriber_sees(latch) is True
    latch.on_estop(Bool(data=False))
    assert late_subscriber_sees(latch) is False
    latch.destroy_node()
