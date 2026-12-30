
#include <rclcpp/rclcpp.hpp>
#include <sensor_msgs/msg/laser_scan.hpp>

#include "sl_lidar.h"
#include "sl_lidar_driver.h"

#include <algorithm>
#include <chrono>
#include <cmath>
#include <limits>
#include <memory>
#include <string>

using namespace std::chrono_literals;

class RplidarNode : public rclcpp::Node {
public:
  RplidarNode() : Node("robot_lidar") {
    // Parameters
    port_ = declare_parameter<std::string>("port", "/dev/ttyUSB0");

    baudrate_ = declare_parameter<int>("baudrate", 115200);

    frame_id_ = declare_parameter<std::string>("frame_id", "laser_frame");

    scan_pub_ = create_publisher<sensor_msgs::msg::LaserScan>(
        "/scan", rclcpp::SensorDataQoS());

    // Create Lidar driver
    auto drv_res = sl::createLidarDriver();

    if (!drv_res) {
      RCLCPP_ERROR(get_logger(), "Cannot create RPLIDAR driver!");

      return;
    }

    lidar_ = *drv_res;

    // Connect
    if (!connect()) {
      RCLCPP_ERROR(get_logger(), "RPLIDAR initialization failed!");

      return;
    }

    timer_ = create_wall_timer(100ms, std::bind(&RplidarNode::scan, this));

    RCLCPP_INFO(get_logger(), "RPLIDAR node started successfully.");
  }

  ~RplidarNode() {
    timer_.reset();

    if (lidar_) {
      lidar_->stop();
      lidar_->disconnect();

      delete lidar_;
      lidar_ = nullptr;
    }

    if (channel_) {
      delete channel_;
      channel_ = nullptr;
    }

    RCLCPP_INFO(get_logger(), "RPLIDAR disconnected.");
  }

private:
  bool connect() {
    auto channel_res = sl::createSerialPortChannel(port_, baudrate_);

    if (!channel_res) {
      RCLCPP_ERROR(get_logger(), "Cannot create serial channel: %s",
                   port_.c_str());

      return false;
    }

    channel_ = *channel_res;

    auto result = lidar_->connect(channel_);

    if (!SL_IS_OK(result)) {
      RCLCPP_ERROR(get_logger(), "Cannot connect RPLIDAR: %s, baudrate: %d",
                   port_.c_str(), baudrate_);

      return false;
    }

    RCLCPP_INFO(get_logger(), "Connected to RPLIDAR: %s", port_.c_str());

    result = lidar_->startScan(false, true);

    if (!SL_IS_OK(result)) {
      RCLCPP_ERROR(get_logger(), "Cannot start RPLIDAR scanning!");

      return false;
    }

    RCLCPP_INFO(get_logger(), "RPLIDAR scanning started.");

    return true;
  }

  void scan() {
    if (!lidar_ || !lidar_->isConnected()) {
      return;
    }

    sl_lidar_response_measurement_node_hq_t nodes[8192];

    size_t count = 8192;

    auto result = lidar_->grabScanDataHq(nodes, count, 1000);

    if (!SL_IS_OK(result) || count == 0) {
      RCLCPP_WARN_THROTTLE(get_logger(), *get_clock(), 3000,
                           "Failed to receive RPLIDAR scan data.");

      return;
    }

    lidar_->ascendScanData(nodes, count);

    constexpr int NUM_SCAN = 720;

    constexpr double TWO_PI = 2.0 * M_PI;

    constexpr double SCAN_TIME = 0.1;

    auto msg = std::make_unique<sensor_msgs::msg::LaserScan>();

    // Header
    msg->header.stamp = get_clock()->now();
    msg->header.frame_id = frame_id_;

    // Angular configuration
    msg->angle_min = 0.0f;

    msg->angle_max = static_cast<float>(TWO_PI - TWO_PI / NUM_SCAN);

    msg->angle_increment = static_cast<float>(TWO_PI / NUM_SCAN);

    // Time configuration
    msg->scan_time = SCAN_TIME;

    msg->time_increment = SCAN_TIME / NUM_SCAN;

    // Range configuration
    msg->range_min = 0.20f;
    msg->range_max = 12.0f;

    msg->ranges.assign(NUM_SCAN, std::numeric_limits<float>::infinity());

    msg->intensities.assign(NUM_SCAN, 0.0f);

    // Convert RPLIDAR data to LaserScan
    for (size_t i = 0; i < count; i++) {
      float distance = (nodes[i].dist_mm_q2 / 4.0f) / 1000.0f;

      if (!std::isfinite(distance) || distance < msg->range_min ||
          distance > msg->range_max) {
        continue;
      }

      // Preserve original angle direction
      float angle_deg = 360.0f - (nodes[i].angle_z_q14 * 90.0f / 16384.0f);

      float angle = angle_deg * static_cast<float>(M_PI) / 180.0f;

      // Normalize angle to [0, 2PI)
      angle = std::fmod(angle, static_cast<float>(TWO_PI));

      if (angle < 0.0f) {
        angle += static_cast<float>(TWO_PI);
      }

      int index = static_cast<int>(std::round(angle / msg->angle_increment));

      // Wrap index
      index %= NUM_SCAN;

      if (index >= 0 && index < NUM_SCAN) {
        msg->ranges[index] = distance;

        msg->intensities[index] = static_cast<float>(nodes[i].quality >> 2);
      }
    }

    scan_pub_->publish(std::move(msg));
  }

private:
  std::string port_;
  std::string frame_id_;

  int baudrate_;

  sl::ILidarDriver *lidar_{nullptr};
  sl::IChannel *channel_{nullptr};

  rclcpp::Publisher<sensor_msgs::msg::LaserScan>::SharedPtr scan_pub_;

  rclcpp::TimerBase::SharedPtr timer_;
};

int main(int argc, char **argv) {
  rclcpp::init(argc, argv);

  auto node = std::make_shared<RplidarNode>();

  rclcpp::spin(node);

  rclcpp::shutdown();

  return 0;
}
