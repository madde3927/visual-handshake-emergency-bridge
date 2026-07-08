from setuptools import setup

package_name = "emergency_bridge"

setup(
    name=package_name,
    version="0.0.1",
    packages=[package_name],
    data_files=[
        ("share/ament_index/resource_index/packages", ["resource/" + package_name]),
        ("share/" + package_name, ["package.xml"]),
    ],
    install_requires=["setuptools", "requests"],
    zip_safe=True,
    maintainer="Your Name",
    maintainer_email="you@example.com",
    description="ROS 2 bridge nodes for Home Assistant emergency orchestration.",
    license="MIT",
    entry_points={
        "console_scripts": [
            "sim_robot_node = emergency_bridge.sim_robot_node:main",
        ],
    },
)
