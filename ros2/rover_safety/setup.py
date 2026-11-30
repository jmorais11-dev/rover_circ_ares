from setuptools import setup

package_name = "rover_safety"

setup(
    name=package_name,
    version="0.1.0",
    packages=[package_name],
    data_files=[
        ("share/ament_index/resource_index/packages", ["resource/" + package_name]),
        ("share/" + package_name, ["package.xml"]),
    ],
    install_requires=["setuptools"],
    zip_safe=True,
    description="Rover safety nodes: latched emergency stop, AI heartbeat watchdog",
    license="MIT",
    tests_require=["pytest"],
    entry_points={
        "console_scripts": [
            "estop_latch = rover_safety.estop_latch:main",
            "ai_watchdog = rover_safety.ai_watchdog:main",
        ],
    },
)
