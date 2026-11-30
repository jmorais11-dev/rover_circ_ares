"""Hardware-free check of the latched estop chain: estop_latch -> twist_mux -> /cmd_vel.

Run inside the container after `colcon build` and sourcing install/setup.bash:
  ROS_DOMAIN_ID=77 python3 -u tools/estop_check.py
Starts its own twist_mux + estop_latch (do not run next to the sim).
"""

import os
import subprocess
import sys
import time

import rclpy
from ament_index_python.packages import get_package_prefix, get_package_share_directory
from geometry_msgs.msg import Twist
from std_msgs.msg import Bool

MUX = [
    os.path.join(get_package_prefix("twist_mux"), "lib/twist_mux/twist_mux"),
    "--ros-args",
    "--params-file",
    os.path.join(
        get_package_share_directory("rover_motor_controller_cpp"),
        "config/twist_mux.yaml",
    ),
    "-r",
    "cmd_vel_out:=cmd_vel",
]
LATCH = [
    os.path.join(get_package_prefix("rover_safety"), "lib/rover_safety/estop_latch")
]

rclpy.init()
node = rclpy.create_node("estop_check")
key = node.create_publisher(Twist, "cmd_vel_key", 10)
estop = node.create_publisher(Bool, "estop", 10)
out = []
node.create_subscription(
    Twist, "cmd_vel", lambda m: out.append((time.time(), m.linear.x)), 10
)
drive = Twist()
drive.linear.x = 0.3


def moving_after(seconds):
    """Drive on cmd_vel_key for `seconds`; True if twist_mux still forwards at the end."""
    out.clear()
    end = time.time() + seconds
    while time.time() < end:
        key.publish(drive)
        rclpy.spin_once(node, timeout_sec=0.05)
    # twist_mux goes silent when locked, so look only at the last 0.4 s
    return any(t > end - 0.4 and x > 0 for t, x in out)


def release(state):
    for _ in range(3):
        estop.publish(Bool(data=state))
        rclpy.spin_once(node, timeout_sec=0.05)


procs = {"mux": subprocess.Popen(MUX), "latch": subprocess.Popen(LATCH)}
fails = 0


def check(name, ok):
    global fails
    fails += not ok
    print(f"{'PASS' if ok else 'FAIL'}: {name}", flush=True)


try:
    time.sleep(2.0)
    check("boot engaged: no motion", not moving_after(1.5))
    release(False)
    check("estop false: motion", moving_after(1.5))
    release(True)
    check("estop true: stops", not moving_after(1.5))
    procs["mux"].terminate()
    procs["mux"].wait()
    procs["mux"] = subprocess.Popen(MUX)
    time.sleep(2.0)
    check("twist_mux restarted while engaged: still stopped", not moving_after(1.5))
    release(False)
    check("released again: motion", moving_after(1.5))
    procs["latch"].terminate()
    procs["latch"].wait()
    time.sleep(0.2)
    check("estop_latch died: stops within 1.5 s", not moving_after(1.5))
finally:
    for p in procs.values():
        p.terminate()
        p.wait()
    node.destroy_node()
    rclpy.shutdown()
sys.exit(fails > 0)
