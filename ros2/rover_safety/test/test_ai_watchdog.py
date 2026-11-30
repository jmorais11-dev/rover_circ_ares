"""Silence after a heartbeat cancels all Nav2 goals once; no AI seen = no action."""

import time

from action_msgs.srv import CancelGoal
import rclpy
from rclpy.executors import SingleThreadedExecutor
from std_msgs.msg import Bool, Empty

from rover_safety.ai_watchdog import CANCEL_SERVICES, AiWatchdog


def spin_for(ex, secs):
    end = time.monotonic() + secs
    while time.monotonic() < end:
        ex.spin_once(timeout_sec=0.05)


def test_cancels_once_after_heartbeat_stops():
    rclpy.init(args=["--ros-args", "-p", "timeout:=0.5"])
    dog = AiWatchdog()
    fake = rclpy.create_node("fake_nav2")
    calls, explore = [], []

    def cancel(req, res):
        calls.append(list(req.goal_info.goal_id.uuid))
        return res

    for name in CANCEL_SERVICES:
        fake.create_service(CancelGoal, name, cancel)
    fake.create_subscription(Bool, "explore/resume", lambda m: explore.append(m.data), 10)
    beat = fake.create_publisher(Empty, "ai/heartbeat", 10)
    ex = SingleThreadedExecutor()
    ex.add_node(dog)
    ex.add_node(fake)
    try:
        spin_for(ex, 1.5)
        assert calls == [] and explore == []  # no AI ever connected

        for _ in range(10):  # AI alive for 1 s
            beat.publish(Empty())
            spin_for(ex, 0.1)
        assert calls == []

        spin_for(ex, 2.0)  # AI gone; well past the 0.5 s timeout
        assert explore == [False]
        assert calls == [[0] * 16, [0] * 16]  # cancel-all on both servers, once
    finally:
        dog.destroy_node()
        fake.destroy_node()
        rclpy.shutdown()
