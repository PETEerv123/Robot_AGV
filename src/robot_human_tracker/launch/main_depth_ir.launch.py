from launch import LaunchDescription
from launch_ros.actions import Node


def generate_launch_description():

    return LaunchDescription(
        [
            # RealSense D415
            Node(
                package="realsense2_camera",
                executable="realsense2_camera_node",
                namespace="camera",
                name="camera",
                parameters=[
                    {
                        "initial_reset": True,
                        # Camera streams
                        "enable_color": True,
                        "enable_depth": True,
                        "enable_infra1": True,
                        "enable_infra2": False,
                        "rgb_camera.profile": "424x240x30",
                        "depth_module.profile": "424x240x30",
                        "infra_width": 424,
                        "infra_height": 240,
                        "infra_fps": 30,
                        # Alignment
                        "align_depth.enable": True,
                        # Depth settings
                        "emitter_enabled": False,
                        "depth_module.enable_auto_exposure": True,
                        # Disable IMU
                        "enable_gyro": False,
                        "enable_accel": False,
                    }
                ],
                output="screen",
            ),
            # Human depth tracker
            Node(
                package="robot_human_tracker",
                executable="depth_tracker",
                name="depth_tracker_node",
                output="screen",
            ),
            # AGV follower
            Node(
                package="robot_human_tracker",
                executable="go2_follower",
                name="go2_follower_node",
                output="screen",
            ),
        ]
    )
