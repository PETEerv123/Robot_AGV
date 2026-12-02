export PATH=/usr/bin:/bin:/usr/sbin:/sbin

unset AMENT_PREFIX_PATH
unset CMAKE_PREFIX_PATH

source ./install/setup.bash && ros2 run nav2_map_server map_saver_cli -f ~/Desktop/Robot_AGV/maps/map_1
# ros2 run nav2_map_server map_server \ --ros-args \-p yaml_filename:=/home/jetson/Desktop/Robot_AGV/maps/map_1.yaml
