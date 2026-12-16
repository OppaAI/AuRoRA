import os
from glob import glob

from setuptools import find_packages, setup

package_name = "aurora_robot"

setup(
    name=package_name,
    version="0.1.0",
    packages=find_packages(exclude=["test"]),
    data_files=[
        ("share/ament_index/resource_index/packages",
         ["resource/" + package_name]),
        ("share/" + package_name, ["package.xml"]),
        (os.path.join("share", package_name, "launch"),
         glob("launch/*.launch.py")),
        (os.path.join("share", package_name, "config"),
         glob("config/*.yaml")),
        (os.path.join("share", package_name, "missions"),
         glob("missions/*.yaml")),
    ],
    install_requires=["setuptools", "pyyaml", "pyserial"],
    zip_safe=True,
    maintainer="OppaAI",
    maintainer_email="oppa.ai.org@gmail.com",
    description="AuRoRA home robot: ROS 2 Nav2 body, brain later",
    license="AGPL-3.0",
    entry_points={
        "console_scripts": [
            "safety_node = aurora_robot.safety_node:main",
            "motor_bridge = aurora_robot.motor_bridge:main",
            "mission_node = aurora_robot.mission_node:main",
            "reasoner_node = aurora_robot.reasoner_node:main",
            "sensors_node = aurora_robot.sensors_node:main",
            "bench = aurora_robot.bench:main",
        ],
    },
)
