import os
from glob import glob

from setuptools import find_packages, setup

package_name = "base"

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
            "safety_node = base.safety_node:main",
            "motor_bridge = base.motor_bridge:main",
            "mission_node = base.mission_node:main",
            "reasoner_node = base.reasoner_node:main",
            "sensors_node = base.sensors_node:main",
            "bench = base.bench:main",
            "speech_node = base.speech_node:main",
            "pantilt_node = base.pantilt_node:main",
            "find_master_node = base.find_master_node:main",
            "asr_node = base.asr_node:main",
            "hwtest = base.hwtest:main",
            "webui_node = base.webui_node:main",
            "display_node = base.display_node:main",
            "camera_node = base.camera_node:main",
            "oak_node = base.oak_node:main",
            "lidar_node = base.lidar_node:main",
            "embedl_autostart = base.embedl_autostart:main",
            "narrate_node = base.narrate_node:main",
        ],
    },
)
