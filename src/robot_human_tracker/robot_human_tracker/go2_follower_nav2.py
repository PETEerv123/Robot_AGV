#!/usr/bin/env python3

import time
import math

import rclpy
from rclpy.node import Node

from geometry_msgs.msg import Vector3, PoseStamped
from std_msgs.msg import Bool
from nav2_msgs.action import NavigateToPose

from rclpy.action import ActionClient

from tf2_ros import Buffer, TransformListener
from tf2_geometry_msgs import do_transform_pose


class HumanFollower(Node):
    def __init__(self):
        super().__init__("human_follower")

        self.human_target_topic = "/human_tracker/target"
        self.cmd_follow_topic = "/human_tracker/follow_flag"
        self.NavigateToPoseTopic = "/navigate_to_pose"

        self.follow_flag = False

        # ============================================================
        # FOLLOW PARAMETERS
        # ============================================================
        self.TARGET_DISTANCE = 1.2
        self.DISTANCE_TOL = 0.10
        self.LATERAL_TOL = 0.08

        self.TRACKER_TIMEOUT = 2.0
        self.last_target_time = time.monotonic()

        # ============================================================
        # TARGET DEBOUNCE  ← NEW (fix #1)
        # ============================================================
        self.miss_counter = 0
        self.detect_counter = 0

        # Số frame miss liên tiếp mới unlock target
        self.MISS_THRESHOLD = 5  # ~0.33s at 15Hz
        # Số frame detect liên tiếp mới lock
        self.DETECT_THRESHOLD = 2  # ~0.13s at 15Hz

        # ============================================================
        # TARGET STATE
        # ============================================================
        self.target_locked = False
        self.target_distance = 0.0
        self.target_lateral = 0.0

        # ============================================================
        # NAV2
        # ============================================================
        self.nav_client = ActionClient(
            self,
            NavigateToPose,
            self.NavigateToPoseTopic,
        )

        self.goal_handle = None
        self.current_goal = None
        self.last_goal_time = 0.0

        # Tăng để giảm spam goal  ← fix #3
        self.GOAL_UPDATE_INTERVAL = 1.0  # trước: 0.5
        self.GOAL_UPDATE_THRESHOLD = 0.35  # trước: 0.20

        self.last_local_goal = None

        # ============================================================
        # TF
        # ============================================================
        self.tf_buffer = Buffer()
        self.tf_listener = TransformListener(self.tf_buffer, self)

        # ============================================================
        # SUBSCRIBERS
        # ============================================================
        self.sub_target = self.create_subscription(
            Vector3, self.human_target_topic, self.target_callback, 10
        )
        self.sub_follow = self.create_subscription(
            Bool, self.cmd_follow_topic, self.follow_callback, 10
        )

        # ============================================================
        # CONTROL LOOP
        # ============================================================
        self.control_timer = self.create_timer(0.1, self.control_loop)

        self.get_logger().info("Human Follower + Nav2 started (yaw locked = 0)")

    # ================================================================
    # TARGET CALLBACK (debounced)
    # ================================================================
    def target_callback(self, msg):
        self.last_target_time = time.monotonic()

        if not self.follow_flag:
            return

        if msg.z > 0.5:
            # Valid detection
            self.miss_counter = 0

            if not self.target_locked:
                # Debounce on acquire — tránh false positive 1 frame
                self.detect_counter += 1
                if self.detect_counter >= self.DETECT_THRESHOLD:
                    self.target_locked = True
                    self.detect_counter = 0
                    self.target_distance = float(msg.x)
                    self.target_lateral = float(msg.y)
                    self.get_logger().info("Target LOCKED")
            else:
                # Đã lock — cập nhật vị trí
                self.target_distance = float(msg.x)
                self.target_lateral = float(msg.y)
        else:
            # No target
            self.detect_counter = 0
            self.miss_counter += 1
            if self.miss_counter >= self.MISS_THRESHOLD:
                if self.target_locked:
                    self.get_logger().info("Target LOST (debounced)")
                self.target_locked = False
                self.miss_counter = self.MISS_THRESHOLD  # cap

    # ================================================================
    # FOLLOW FLAG
    # ================================================================
    def follow_callback(self, msg):
        self.follow_flag = msg.data
        self.get_logger().info(f"FOLLOW {'Enable' if self.follow_flag else 'Disable'}")
        if not self.follow_flag:
            self.target_locked = False
            self.last_local_goal = None
            self.miss_counter = 0
            self.detect_counter = 0
            self.cancel_nav_goal()

    # ================================================================
    # CONTROL LOOP
    # ================================================================
    def control_loop(self):
        if not self.follow_flag:
            return

        now = time.monotonic()

        # Tracker timeout (chỉ khi tracker chết hẳn — không publish gì)
        if now - self.last_target_time > self.TRACKER_TIMEOUT:
            self.get_logger().warn("Tracker timeout -> cancel Nav2 goal")
            self.cancel_nav_goal()
            self.last_local_goal = None
            self.miss_counter = 0
            self.detect_counter = 0
            return

        if not self.target_locked:
            self.cancel_nav_goal()
            self.last_local_goal = None
            return

        distance = self.target_distance
        lateral = self.target_lateral

        goal_x = distance - self.TARGET_DISTANCE
        goal_y = lateral

        # Đã đến vị trí mong muốn
        if abs(goal_x) <= self.DISTANCE_TOL and abs(goal_y) <= self.LATERAL_TOL:
            self.cancel_nav_goal()
            self.last_local_goal = None
            return

        # Không gửi goal liên tục
        if now - self.last_goal_time < self.GOAL_UPDATE_INTERVAL:
            return

        # Target chưa thay đổi đủ nhiều
        if self.last_local_goal is not None:
            old_x, old_y = self.last_local_goal
            delta = math.sqrt((goal_x - old_x) ** 2 + (goal_y - old_y) ** 2)
            if delta < self.GOAL_UPDATE_THRESHOLD:
                return

        self.send_follow_goal(goal_x, goal_y)

    # ================================================================
    # SEND NAV2 GOAL (yaw = 0)
    # ================================================================
    def send_follow_goal(self, x, y):
        if not self.nav_client.server_is_ready():
            self.get_logger().warn("Nav2 action server not ready")
            return

        try:
            transform = self.tf_buffer.lookup_transform(
                "map", "base_footprint", rclpy.time.Time()
            )
        except Exception as e:
            self.get_logger().warn(f"TF map -> base_footprint unavailable: {e}")
            return

        # Local goal trong base_footprint
        local_pose = PoseStamped()
        local_pose.header.frame_id = "base_footprint"
        local_pose.header.stamp = self.get_clock().now().to_msg()
        local_pose.pose.position.x = x
        local_pose.pose.position.y = y
        local_pose.pose.position.z = 0.0

        # Yaw = 0 trong local
        local_pose.pose.orientation.x = 0.0
        local_pose.pose.orientation.y = 0.0
        local_pose.pose.orientation.z = 0.0
        local_pose.pose.orientation.w = 1.0

        # Transform sang frame map
        global_pose_data = do_transform_pose(local_pose.pose, transform)

        # Override yaw = 0 trong map (robot luôn hướng +X của map)
        global_pose_data.orientation.x = 0.0
        global_pose_data.orientation.y = 0.0
        global_pose_data.orientation.z = 0.0
        global_pose_data.orientation.w = 1.0

        global_pose = PoseStamped()
        global_pose.header.frame_id = "map"
        global_pose.header.stamp = self.get_clock().now().to_msg()
        global_pose.pose = global_pose_data

        goal_msg = NavigateToPose.Goal()
        goal_msg.pose = global_pose

        self.current_goal = (
            global_pose.pose.position.x,
            global_pose.pose.position.y,
        )
        self.last_local_goal = (x, y)
        self.last_goal_time = time.monotonic()

        future = self.nav_client.send_goal_async(goal_msg)
        future.add_done_callback(self.goal_response_callback)

        self.get_logger().info(
            f"Nav2 follow goal sent: local=({x:.2f},{y:.2f}) "
            f"map=({global_pose.pose.position.x:.2f},"
            f"{global_pose.pose.position.y:.2f}) yaw=0"
        )

    def goal_response_callback(self, future):
        try:
            goal_handle = future.result()
        except Exception as e:
            self.get_logger().error(f"Nav2 goal failed: {e}")
            return
        if not goal_handle.accepted:
            self.get_logger().warn("Nav2 goal rejected")
            return
        self.goal_handle = goal_handle
        self.get_logger().info("Nav2 follow goal accepted")

    def cancel_nav_goal(self):
        if self.goal_handle is not None:
            try:
                self.goal_handle.cancel_goal_async()
            except Exception:
                pass
            self.goal_handle = None
        self.current_goal = None

    def destroy_node(self):
        self.cancel_nav_goal()
        super().destroy_node()


def main(args=None):
    rclpy.init(args=args)
    node = HumanFollower()
    try:
        rclpy.spin(node)
    except KeyboardInterrupt:
        pass
    finally:
        node.destroy_node()
        rclpy.shutdown()


if __name__ == "__main__":
    main()
