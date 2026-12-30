export PATH=/usr/bin:/bin:/usr/sbin:/sbin
# rm -rf build install log
# rm -rf build/robot_nav2
# rm -rf install/robot_nav2
#
# rm -rf build/robot_ekf
# rm -rf install/robot_ekf
#
# rm -rf build/robot_slam
# rm -rf install/robot_slam

unset AMENT_PREFIX_PATH
unset CMAKE_PREFIX_PATH
source /opt/ros/humble/setup.bash # setup biến môi trường
colcon build --packages-select serial

colcon build --packages-select robot_bridge_node

colcon build --packages-select robot_description
colcon build --packages-select robot_ekf
colcon build --packages-select rplidar_ros
colcon build --packages-select robot_lidar
colcon build --packages-select robot_slam
colcon build --packages-select robot_nav2
colcon build --packages-select robot_gui
colcon build --packages-select robot_human_tracker
colcon build --symlink-install --packages-up-to explore_lite
#source ./install/setup.bash && ros2 launch explore_lite explore.launch.py use_sim_time:=false
source ./install/setup.bash

ros2 pkg prefix robot_lidar
ros2 pkg prefix robot_bridge_node
