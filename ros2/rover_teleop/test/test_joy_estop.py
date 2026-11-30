"""R3 toggles the real estop_latch; holding the button does not repeat."""

import time

import rclpy
from rclpy.executors import SingleThreadedExecutor
from sensor_msgs.msg import Joy

from rover_safety.estop_latch import EstopLatch
from rover_teleop.joy_estop_node import JoyEstop


def spin_for(ex, secs):
    end = time.monotonic() + secs
    while time.monotonic() < end:
        ex.spin_once(timeout_sec=0.05)


def r3(pressed):
    buttons = [0] * 17
    buttons[2] = int(pressed)
    return Joy(buttons=buttons)


def test_r3_toggles_latch():
    rclpy.init()
    latch, joy = EstopLatch(), JoyEstop()  # latch boots engaged
    ex = SingleThreadedExecutor()
    ex.add_node(latch)
    ex.add_node(joy)
    try:
        spin_for(ex, 0.5)
        assert joy.estop.engaged is True
        joy.on_joy(r3(True))  # press: release
        joy.on_joy(r3(True))  # still held: nothing more
        spin_for(ex, 0.5)
        assert latch.engaged is False
        joy.on_joy(r3(False))
        joy.on_joy(r3(True))  # second press: engage
        spin_for(ex, 0.5)
        assert latch.engaged is True
        joy.on_joy(Joy(buttons=[1, 1]))  # short button list: ignored, no crash
    finally:
        latch.destroy_node()
        joy.destroy_node()
        rclpy.shutdown()
