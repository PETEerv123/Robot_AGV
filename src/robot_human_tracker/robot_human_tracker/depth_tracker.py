# #!/usr/bin/env python3
#
# import os
# import time
# import threading
#
# import cv2
# import numpy as np
#
# import torch
# import torch.nn.functional as F
#
# import rclpy
# from rclpy.node import Node
# from rclpy.qos import (
#     qos_profile_sensor_data,
#     QoSProfile,
#     ReliabilityPolicy,
#     HistoryPolicy,
# )
#
# from sensor_msgs.msg import Image, CameraInfo
# from geometry_msgs.msg import Vector3, TransformStamped
# from std_msgs.msg import Int32, String
#
# from cv_bridge import CvBridge
# from message_filters import Subscriber, ApproximateTimeSynchronizer
# from tf2_ros import TransformBroadcaster
# from ament_index_python.packages import get_package_share_directory
#
# from ultralytics import YOLO
#
# from robot_human_tracker.person_reid import PersonReID
#
#
# # ================================================================
# # CPU OPTIMIZATION
# # ================================================================
#
# cv2.setNumThreads(1)
#
# torch.set_num_threads(1)
#
# try:
#     torch.set_num_interop_threads(1)
# except RuntimeError:
#     pass
#
#
# class DepthTracker(Node):
#     def __init__(self):
#
#         super().__init__("depth_tracker_node")
#
#         # ========================================================
#         # CONFIGURATION
#         # ========================================================
#
#         self.rgb_topic = "/camera/camera/infra1/image_rect_raw"
#         self.depth_topic = "/camera/camera/depth/image_rect_raw"
#         self.info_topic = "/camera/camera/infra1/camera_info"
#
#         self.output_topic = "/human_tracker/output"
#         self.target_topic = "/human_tracker/target"
#         self.lock_id_topic = "/human_tracker/lock_id"
#         self.mode_topic = "/human_tracker/mode"
#
#         self.conf = 0.40
#         self.imgsz = 256
#
#         # AI processing frequency
#         self.processing_fps = 12.0
#         self.processing_period = 1.0 / self.processing_fps
#
#         # GUI output frequency
#         self.output_width = 640
#         self.output_height = 360
#         self.output_fps = 12.0
#
#         # Depth sampling
#         self.depth_sample_step = 3
#
#         # ========================================================
#         # TRACKING STATE
#         # ========================================================
#
#         self.mode = "IDLE"
#
#         self.locked_id = None
#         self.target_found = False
#
#         # ========================================================
#         # RE-ID
#         # ========================================================
#
#         self.reid = PersonReID(device="cuda")
#
#         self.target_embedding = None
#
#         self.reid_threshold = 0.70
#         self.reid_enabled = True
#
#         # Update reference embedding every 1 second
#         self.reid_update_interval = 2.0
#         self.last_reid_update = 1.0
#
#         # Re-ID recovery at maximum 2 Hz
#         self.reid_search_interval = 0.5
#         self.last_reid_search = 0.0
#
#         # ========================================================
#         # CAMERA INTRINSICS
#         # ========================================================
#
#         self.fx = 600.0
#         self.fy = 600.0
#         self.cx = 320.0
#         self.cy = 240.0
#
#         # ========================================================
#         # ROS
#         # ========================================================
#
#         self.bridge = CvBridge()
#
#         self.tf_broadcaster = TransformBroadcaster(self)
#
#         image_qos = QoSProfile(
#             history=HistoryPolicy.KEEP_LAST,
#             depth=1,
#             reliability=ReliabilityPolicy.BEST_EFFORT,
#         )
#         self.pub_image = self.create_publisher(
#             Image,
#             self.output_topic,
#             image_qos,
#         )
#
#         self.pub_target = self.create_publisher(
#             Vector3,
#             self.target_topic,
#             10,
#         )
#
#         self.sub_lock_id = self.create_subscription(
#             Int32,
#             self.lock_id_topic,
#             self.lock_id_callback,
#             10,
#         )
#
#         self.sub_mode_state = self.create_subscription(
#             String,
#             self.mode_topic,
#             self.mode_callback,
#             10,
#         )
#
#         # ========================================================
#         # YOLO
#         # ========================================================
#
#         pkg_share = get_package_share_directory("robot_human_tracker")
#
#         model_path = os.path.join(
#             pkg_share,
#             "models",
#             "yolov8n.pt",
#         )
#
#         if not os.path.isfile(model_path):
#             raise FileNotFoundError(f"YOLO model not found: {model_path}")
#
#         self.yolo_device = 0 if torch.cuda.is_available() else "cpu"
#
#         # FP16 trên CUDA, FP32 trên CPU
#         self.yolo_quantize = 16 if torch.cuda.is_available() else 32
#
#         self.get_logger().info(f"Loading YOLO: {model_path}")
#
#         self.model = YOLO(model_path)
#
#         # One-time warmup: avoid first real frame paying model initialization cost.
#         try:
#             warmup = np.zeros((360, 640, 3), dtype=np.uint8)
#             with torch.inference_mode():
#                 self.model.predict(
#                     warmup,
#                     imgsz=self.imgsz,
#                     conf=self.conf,
#                     classes=[0],
#                     device=self.yolo_device,
#                     quantize=self.yolo_quantize,
#                     verbose=False,
#                 )
#             del warmup
#             self.get_logger().info("YOLO warmup completed")
#         except Exception as e:
#             self.get_logger().warn(f"YOLO warmup skipped: {e}")
#
#         # self.get_logger().info(
#         #     f"YOLO device: {self.yolo_device} | FP16: {self.yolo_fp16}"
#         # )
#         #
#         # ========================================================
#         # CAMERA SUBSCRIBERS
#         # ========================================================
#
#         self.rgb_sub = Subscriber(
#             self,
#             Image,
#             self.rgb_topic,
#             qos_profile=qos_profile_sensor_data,
#         )
#
#         self.depth_sub = Subscriber(
#             self,
#             Image,
#             self.depth_topic,
#             qos_profile=qos_profile_sensor_data,
#         )
#
#         self.info_sub = Subscriber(
#             self,
#             CameraInfo,
#             self.info_topic,
#             qos_profile=qos_profile_sensor_data,
#         )
#
#         self.sync = ApproximateTimeSynchronizer(
#             [
#                 self.rgb_sub,
#                 self.depth_sub,
#                 self.info_sub,
#             ],
#             queue_size=2,
#             slop=0.05,
#         )
#
#         self.sync.registerCallback(self.camera_callback)
#
#         # ========================================================
#         # LATEST FRAME BUFFER
#         # ========================================================
#
#         self.frame_lock = threading.Lock()
#         self.frame_event = threading.Event()
#         self.latest_frame = None
#
#         # Control callbacks and inference worker share these values.
#         self.control_lock = threading.Lock()
#
#         # Target is cached by the inference worker and published by a timer.
#         self.target_lock = threading.Lock()
#         self.latest_target = Vector3()
#         self.latest_target.x = 0.0
#         self.latest_target.y = 0.0
#         self.latest_target.z = 0.0
#         self.target_last_update = 0.0
#         self.target_timeout = 0.5
#
#         # ========================================================
#         # OUTPUT IMAGE BUFFER
#         # ========================================================
#
#         self.image_lock = threading.Lock()
#
#         self.latest_image = None
#         self.latest_header = None
#
#         # Fixed-rate publishers are independent from YOLO/Re-ID execution.
#         self.target_publish_timer = self.create_timer(
#             1.0 / 20.0, self.publish_target_timer
#         )
#         self.image_publish_timer = self.create_timer(
#             1.0 / self.output_fps, self.publish_image_timer
#         )
#
#         # ========================================================
#         # PERFORMANCE MONITOR
#         # ========================================================
#
#         self.frame_count = 0
#         self.last_fps_time = time.perf_counter()
#
#         # ========================================================
#         # WORKER CONTROL
#         # ========================================================
#
#         self.running = True
#
#         self.processing_thread = threading.Thread(
#             target=self.processing_worker,
#             name="human_tracker_inference",
#             daemon=True,
#         )
#         self.processing_thread.start()
#
#         # ========================================================
#         # STARTUP LOG
#         # ========================================================
#
#         self.get_logger().info("================================")
#
#         self.get_logger().info("Human Tracker started")
#
#         self.get_logger().info(f"Infra1: {self.rgb_topic}")
#
#         self.get_logger().info(f"Depth: {self.depth_topic}")
#
#         self.get_logger().info(f"Processing FPS: {self.processing_fps}")
#
#         self.get_logger().info(f"Image publish FPS: {self.output_fps}")
#         self.get_logger().info("Target publish FPS: 20.0")
#
#         self.get_logger().info("YOLO + ByteTrack + OSNet Re-ID")
#
#         self.get_logger().info("================================")
#
#     # ================================================================
#     # CAMERA CALLBACK - STORE ONLY THE LATEST SYNCHRONIZED FRAME
#     # ================================================================
#
#     def camera_callback(self, rgb_msg, depth_msg, info_msg):
#         if not self.running:
#             return
#
#         # Keep only the newest frame. Never run conversion/AI in this callback.
#         with self.frame_lock:
#             self.latest_frame = (rgb_msg, depth_msg, info_msg)
#             self.frame_event.set()
#
#     # ================================================================
#     # INFERENCE WORKER - YOLO + BYTETRACK + RE-ID
#     # ================================================================
#
#     def processing_worker(self):
#         next_process_time = 0.0
#
#         while self.running and rclpy.ok():
#             # Sleep until a new synchronized frame arrives; no 5 ms polling loop.
#             if not self.frame_event.wait(timeout=0.2):
#                 continue
#
#             with self.frame_lock:
#                 frame = self.latest_frame
#                 self.latest_frame = None
#                 self.frame_event.clear()
#
#             if frame is None:
#                 continue
#
#             # Enforce the configured inference rate while always using the newest frame.
#             now = time.perf_counter()
#             if now < next_process_time:
#                 time.sleep(next_process_time - now)
#
#             rgb_msg, depth_msg, info_msg = frame
#
#             try:
#                 # Convert Infra1 for every synchronized frame.
#                 # This keeps /human_tracker/output alive even when IDLE
#                 # or when YOLO/Re-ID is temporarily slow or fails.
#                 image = self.bridge.imgmsg_to_cv2(rgb_msg, desired_encoding="bgr8")
#
#                 with self.control_lock:
#                     current_mode = self.mode
#
#                 # Always refresh the output buffer with the newest camera frame.
#                 # The timer publishes this buffer independently of inference.
#                 preview = cv2.resize(
#                     image,
#                     (self.output_width, self.output_height),
#                     interpolation=cv2.INTER_AREA,
#                 )
#
#                 if current_mode == "IDLE":
#                     self.target_found = False
#                     self.publish_stop_target()
#
#                     idle_display = preview.copy()
#                     cv2.putText(
#                         idle_display,
#                         "MODE: IDLE",
#                         (20, 35),
#                         cv2.FONT_HERSHEY_SIMPLEX,
#                         0.8,
#                         (0, 255, 255),
#                         2,
#                     )
#
#                     with self.image_lock:
#                         self.latest_image = idle_display
#                         self.latest_header = rgb_msg.header
#
#                     next_process_time = time.perf_counter() + self.processing_period
#                     continue
#
#                 # Save a raw preview before inference. If YOLO raises an
#                 # exception, the GUI can still receive the camera image.
#                 with self.image_lock:
#                     self.latest_image = preview
#                     self.latest_header = rgb_msg.header
#
#                 depth = self.bridge.imgmsg_to_cv2(
#                     depth_msg, desired_encoding="passthrough"
#                 )
#
#                 self.process_frame(rgb_msg, image, depth, info_msg)
#
#             except Exception as e:
#                 self.get_logger().error(f"Processing error: {e}")
#                 self.publish_stop_target()
#
#             next_process_time = time.perf_counter() + self.processing_period
#
#     # ================================================================
#     # MAIN FRAME PROCESSING
#     # ================================================================
#
#     def process_frame(
#         self,
#         rgb_msg,
#         image,
#         depth,
#         info_msg,
#     ):
#
#         start = time.perf_counter()
#
#         # ========================================================
#         # CAMERA INFO
#         # ========================================================
#
#         self.fx = float(info_msg.k[0])
#         self.fy = float(info_msg.k[4])
#         self.cx = float(info_msg.k[2])
#         self.cy = float(info_msg.k[5])
#
#         if self.fx <= 0.0 or self.fy <= 0.0:
#             self.publish_stop_target()
#
#             return
#
#         # ========================================================
#         # YOLO + BYTETRACK
#         # ========================================================
#
#         result = self.model.track(
#             image,
#             imgsz=self.imgsz,
#             conf=self.conf,
#             classes=[0],
#             device=self.yolo_device,
#             quantize=self.yolo_quantize,
#             tracker="bytetrack.yaml",
#             persist=True,
#             verbose=False,
#             show=False,
#         )[0]
#
#         # ========================================================
#         # FIND TARGET
#         # ========================================================
#
#         person = self.find_person(
#             result,
#             depth,
#             image,
#         )
#
#         # If IDLE was requested while YOLO was running, do not publish
#         # a late target from this in-flight frame.
#         with self.control_lock:
#             if self.mode == "IDLE":
#                 person = None
#
#         display = image.copy()
#
#         # ========================================================
#         # PERSON FOUND
#         # ========================================================
#
#         if person is not None:
#             x1, y1, x2, y2 = person["box"]
#
#             distance = person["depth"]
#
#             center_x = person["cx"]
#
#             lateral = (center_x - self.cx) * distance / self.fx
#
#             # Camera X right -> Robot Y left
#             lateral = -lateral
#
#             msg = Vector3()
#
#             msg.x = float(distance)
#             msg.y = float(lateral)
#             msg.z = 1.0
#
#             self.set_target(msg)
#
#             self.target_found = True
#
#             self.publish_tf(
#                 rgb_msg.header,
#                 distance,
#                 lateral,
#             )
#
#             cv2.rectangle(
#                 display,
#                 (x1, y1),
#                 (x2, y2),
#                 (0, 255, 0),
#                 2,
#             )
#
#             cv2.circle(
#                 display,
#                 (
#                     person["cx"],
#                     person["cy"],
#                 ),
#                 5,
#                 (0, 0, 255),
#                 -1,
#             )
#
#             cv2.putText(
#                 display,
#                 f"ID {person['track_id']} | {person['conf']:.2f}",
#                 (
#                     x1,
#                     max(20, y1 - 10),
#                 ),
#                 cv2.FONT_HERSHEY_SIMPLEX,
#                 0.6,
#                 (0, 255, 0),
#                 2,
#             )
#
#             cv2.putText(
#                 display,
#                 f"MODE: {self.mode}",
#                 (20, 35),
#                 cv2.FONT_HERSHEY_SIMPLEX,
#                 0.7,
#                 (255, 255, 0),
#                 2,
#             )
#
#             cv2.putText(
#                 display,
#                 f"D: {distance:.2f} m",
#                 (20, 70),
#                 cv2.FONT_HERSHEY_SIMPLEX,
#                 0.7,
#                 (0, 0, 255),
#                 2,
#             )
#
#             cv2.putText(
#                 display,
#                 f"Y: {lateral:.2f} m",
#                 (20, 105),
#                 cv2.FONT_HERSHEY_SIMPLEX,
#                 0.7,
#                 (0, 0, 255),
#                 2,
#             )
#
#             detected = True
#
#         # ========================================================
#         # NO PERSON
#         # ========================================================
#
#         else:
#             self.publish_stop_target()
#
#             self.target_found = False
#
#             cv2.putText(
#                 display,
#                 f"MODE: {self.mode}",
#                 (20, 35),
#                 cv2.FONT_HERSHEY_SIMPLEX,
#                 0.7,
#                 (255, 255, 0),
#                 2,
#             )
#
#             distance = 0.0
#             lateral = 0.0
#
#             detected = False
#
#         # ========================================================
#         # RESIZE OUTPUT
#         # ========================================================
#
#         display = cv2.resize(
#             display,
#             (
#                 self.output_width,
#                 self.output_height,
#             ),
#             interpolation=cv2.INTER_AREA,
#         )
#
#         # ========================================================
#         # LATEST IMAGE ONLY
#         # ========================================================
#
#         with self.image_lock:
#             self.latest_image = display
#
#             self.latest_header = rgb_msg.header
#
#         # ========================================================
#         # PERFORMANCE
#         # ========================================================
#
#         self.frame_count += 1
#
#         now = time.perf_counter()
#
#         if now - self.last_fps_time >= 1.0:
#             fps = self.frame_count / (now - self.last_fps_time)
#
#             process_ms = (time.perf_counter() - start) * 1000.0
#
#             self.frame_count = 0
#
#             self.last_fps_time = now
#
#             if detected:
#                 self.get_logger().info(
#                     f"PERSON: YES | "
#                     f"ID: {person['track_id']} | "
#                     f"Conf: {person['conf']:.2f} | "
#                     f"Distance: {distance:.2f} m | "
#                     f"Lateral: {lateral:.2f} m | "
#                     f"FPS: {fps:.1f} | "
#                     f"Process: {process_ms:.1f} ms"
#                 )
#
#             else:
#                 self.get_logger().info(
#                     f"PERSON: NO | FPS: {fps:.1f} | Process: {process_ms:.1f} ms"
#                 )
#
#     # ================================================================
#     # FIND PERSON
#     # ================================================================
#
#     def find_person(
#         self,
#         result,
#         depth,
#         image,
#     ):
#
#         if self.mode == "IDLE":
#             return None
#
#         boxes = result.boxes
#
#         if boxes is None or boxes.id is None:
#             return None
#
#         h, w = depth.shape[:2]
#
#         # ========================================================
#         # GPU -> CPU
#         # ========================================================
#
#         all_xyxy = boxes.xyxy.detach().cpu().numpy().astype(np.int32)
#
#         all_conf = boxes.conf.detach().cpu().numpy()
#
#         all_ids = boxes.id.detach().cpu().numpy().astype(np.int32)
#
#         candidates = []
#
#         # ========================================================
#         # EXTRACT PERSON CANDIDATES
#         # ========================================================
#
#         for xyxy, conf, track_id in zip(
#             all_xyxy,
#             all_conf,
#             all_ids,
#         ):
#             conf = float(conf)
#
#             track_id = int(track_id)
#
#             if conf < self.conf:
#                 continue
#
#             x1, y1, x2, y2 = xyxy
#
#             x1 = max(0, min(x1, w - 1))
#             x2 = max(0, min(x2, w - 1))
#
#             y1 = max(0, min(y1, h - 1))
#             y2 = max(0, min(y2, h - 1))
#
#             if x2 <= x1 or y2 <= y1:
#                 continue
#
#             cx = (x1 + x2) // 2
#             cy = (y1 + y2) // 2
#
#             # ====================================================
#             # DEPTH ROI
#             # ====================================================
#
#             rx1 = int(x1 + (x2 - x1) * 0.35)
#
#             rx2 = int(x2 - (x2 - x1) * 0.35)
#
#             ry1 = int(y1 + (y2 - y1) * 0.25)
#
#             ry2 = int(y2 - (y2 - y1) * 0.25)
#
#             step = self.depth_sample_step
#
#             roi = depth[
#                 ry1:ry2:step,
#                 rx1:rx2:step,
#             ]
#
#             valid = roi[(roi > 100) & (roi < 5000)]
#
#             if valid.size == 0:
#                 continue
#
#             distance = float(np.median(valid)) / 1000.0
#
#             if distance <= 0.0:
#                 continue
#
#             candidates.append(
#                 {
#                     "box": (
#                         x1,
#                         y1,
#                         x2,
#                         y2,
#                     ),
#                     "cx": cx,
#                     "cy": cy,
#                     "depth": distance,
#                     "conf": conf,
#                     "track_id": track_id,
#                 }
#             )
#
#         if not candidates:
#             return None
#
#         # ========================================================
#         # SEARCHING: NO LOCKED ID
#         # ========================================================
#
#         if self.locked_id is None:
#             return max(
#                 candidates,
#                 key=lambda p: p["conf"],
#             )
#
#         # ========================================================
#         # CASE 1: BYTE TRACK ID STILL EXISTS
#         # ========================================================
#
#         locked_candidate = None
#
#         for person in candidates:
#             if person["track_id"] == self.locked_id:
#                 locked_candidate = person
#
#                 break
#
#         if locked_candidate is not None:
#             now = time.perf_counter()
#
#             # Create reference embedding
#             if self.target_embedding is None:
#                 embedding = self.reid.extract(
#                     image,
#                     locked_candidate["box"],
#                 )
#
#                 if embedding is not None:
#                     self.target_embedding = embedding.clone()
#
#                     self.last_reid_update = now
#
#                     self.get_logger().info("RE-ID reference created")
#
#             # Update appearance periodically
#             elif now - self.last_reid_update >= self.reid_update_interval:
#                 new_embedding = self.reid.extract(
#                     image,
#                     locked_candidate["box"],
#                 )
#
#                 if new_embedding is not None:
#                     self.target_embedding = F.normalize(
#                         0.8 * self.target_embedding + 0.2 * new_embedding,
#                         p=2,
#                         dim=1,
#                     )
#
#                 self.last_reid_update = now
#
#             locked_candidate["reid_score"] = 1.0
#
#             return locked_candidate
#
#         # ========================================================
#         # CASE 2: BYTE TRACK ID CHANGED
#         # BATCH RE-ID
#         # ========================================================
#
#         if self.reid_enabled and self.target_embedding is not None:
#             now = time.perf_counter()
#
#             # Limit recovery search to 2 Hz
#             if now - self.last_reid_search < self.reid_search_interval:
#                 return None
#
#             self.last_reid_search = now
#
#             boxes_to_check = [person["box"] for person in candidates]
#
#             scores = self.reid.similarity_many(
#                 self.target_embedding,
#                 image,
#                 boxes_to_check,
#             )
#
#             best_candidate = None
#
#             best_score = -1.0
#
#             if len(scores) == len(candidates):
#                 for person, score in zip(
#                     candidates,
#                     scores,
#                 ):
#                     person["reid_score"] = float(score)
#
#                     if score > best_score:
#                         best_score = score
#
#                         best_candidate = person
#
#             # ====================================================
#             # RE-ID MATCH
#             # ====================================================
#
#             if best_candidate is not None and best_score >= self.reid_threshold:
#                 old_id = self.locked_id
#
#                 new_id = best_candidate["track_id"]
#
#                 best_candidate["track_id"] = old_id
#
#                 self.get_logger().info(
#                     f"RE-ID REACQUIRED: {new_id} -> {old_id} (score={best_score:.3f})"
#                 )
#
#                 new_embedding = self.reid.extract(
#                     image,
#                     best_candidate["box"],
#                 )
#
#                 if new_embedding is not None:
#                     self.target_embedding = F.normalize(
#                         0.8 * self.target_embedding + 0.2 * new_embedding,
#                         p=2,
#                         dim=1,
#                     )
#
#                 self.last_reid_update = time.perf_counter()
#
#                 return best_candidate
#
#         # ========================================================
#         # TARGET LOST
#         # ========================================================
#
#         return None
#
#     # ================================================================
#     # PUBLISH TF
#     # ================================================================
#
#     def publish_tf(
#         self,
#         header,
#         depth,
#         lateral,
#     ):
#
#         tf = TransformStamped()
#
#         tf.header.stamp = header.stamp
#
#         tf.header.frame_id = "camera_link"
#
#         tf.child_frame_id = "human_target"
#
#         tf.transform.translation.x = float(depth)
#
#         tf.transform.translation.y = float(lateral)
#
#         tf.transform.translation.z = 0.0
#
#         tf.transform.rotation.x = 0.0
#         tf.transform.rotation.y = 0.0
#         tf.transform.rotation.z = 0.0
#         tf.transform.rotation.w = 1.0
#
#         self.tf_broadcaster.sendTransform(tf)
#
#     # ================================================================
#     # FIXED-RATE IMAGE PUBLISHER
#     # ================================================================
#
#     def publish_image_timer(self):
#         # Publish the most recently processed frame at a steady GUI rate.
#         with self.image_lock:
#             image = self.latest_image
#             header = self.latest_header
#
#         if image is None or header is None:
#             return
#
#         try:
#             self.publish_image(image, header)
#         except Exception as e:
#             self.get_logger().error(f"Image publish error: {e}")
#
#     # ================================================================
#     # FIXED-RATE TARGET PUBLISHER
#     # ================================================================
#
#     def set_target(self, target_msg):
#         with self.target_lock:
#             self.latest_target = Vector3(
#                 x=float(target_msg.x),
#                 y=float(target_msg.y),
#                 z=float(target_msg.z),
#             )
#             self.target_last_update = time.monotonic()
#
#     def publish_target_timer(self):
#         # Safety: never keep sending an old human position indefinitely.
#         with self.target_lock:
#             age = time.monotonic() - self.target_last_update
#             if age <= self.target_timeout:
#                 msg = Vector3(
#                     x=float(self.latest_target.x),
#                     y=float(self.latest_target.y),
#                     z=float(self.latest_target.z),
#                 )
#             else:
#                 msg = Vector3()
#
#         self.pub_target.publish(msg)
#
#     # ================================================================
#     # PUBLISH IMAGE
#     # ================================================================
#
#     def publish_image(
#         self,
#         image,
#         header,
#     ):
#
#         msg = Image()
#
#         msg.header = header
#
#         msg.height = image.shape[0]
#
#         msg.width = image.shape[1]
#
#         msg.encoding = "bgr8"
#
#         msg.is_bigendian = 0
#
#         msg.step = image.shape[1] * 3
#
#         msg.data = image.tobytes()
#
#         self.pub_image.publish(msg)
#
#     # ================================================================
#     # MODE CALLBACK
#     # ================================================================
#
#     def mode_callback(self, msg):
#         mode = msg.data.strip().upper()
#
#         if mode == "SEARCHING":
#             with self.control_lock:
#                 self.mode = "SEARCHING"
#             self.target_found = False
#             self.get_logger().info("Mode: SEARCHING")
#
#         elif mode == "IDLE":
#             with self.control_lock:
#                 self.mode = "IDLE"
#             self.target_found = False
#             self.publish_stop_target()
#             self.get_logger().info("Mode: IDLE")
#
#         # else:
#         #     self.get_logger().warn(f"Unknown mode: {mode}")
#
#     # ================================================================
#     # LOCK ID CALLBACK
#     # ================================================================
#
#     def lock_id_callback(self, msg):
#         new_id = int(msg.data)
#
#         if new_id <= 0:
#             with self.control_lock:
#                 self.locked_id = None
#                 self.mode = "SEARCHING"
#
#             self.target_embedding = None
#             self.last_reid_update = 0.0
#             self.last_reid_search = 0.0
#             self.target_found = False
#             self.publish_stop_target()
#             self.get_logger().info("LOCK ID deleted -> SEARCHING")
#             return
#
#         with self.control_lock:
#             self.locked_id = new_id
#             self.mode = "TRACKING"
#
#         self.target_found = False
#         self.target_embedding = None
#         self.last_reid_update = 0.0
#         self.last_reid_search = 0.0
#         self.publish_stop_target()
#         self.get_logger().info(f"LOCK TARGET ID = {new_id}")
#
#     # ================================================================
#     # SET SAFE STOP TARGET
#     # ================================================================
#
#     def publish_stop_target(self):
#         # The timer is the only publisher of /human_tracker/target.
#         with self.target_lock:
#             self.latest_target = Vector3()
#             self.target_last_update = time.monotonic()
#
#     # ================================================================
#     # SHUTDOWN
#     # ================================================================
#
#     def stop_workers(self):
#
#         self.running = False
#         self.frame_event.set()
#
#         with self.frame_lock:
#             self.latest_frame = None
#
#         with self.image_lock:
#             self.latest_image = None
#
#             self.latest_header = None
#
#         if hasattr(self, "processing_thread") and self.processing_thread.is_alive():
#             self.processing_thread.join(timeout=2.0)
#
#
# # ================================================================
# # MAIN
# # ================================================================
#
#
# def main(args=None):
#
#     rclpy.init(args=args)
#
#     node = None
#
#     try:
#         node = DepthTracker()
#
#         rclpy.spin(node)
#
#     except KeyboardInterrupt:
#         pass
#
#     except Exception as e:
#         print(f"DepthTracker fatal error: {e}")
#
#     finally:
#         if node is not None:
#             node.stop_workers()
#
#             node.destroy_node()
#
#         if rclpy.ok():
#             rclpy.shutdown()
#
#
# if __name__ == "__main__":
#     main()
#!/usr/bin/env python3

import os
import time
import threading

import cv2
import numpy as np
import torch
import torch.nn.functional as F
import rclpy
from rclpy.node import Node
from rclpy.qos import (
    qos_profile_sensor_data,
    QoSProfile,
    ReliabilityPolicy,
    HistoryPolicy,
)

from sensor_msgs.msg import Image, CameraInfo
from geometry_msgs.msg import Vector3, TransformStamped
from std_msgs.msg import Int32, String

from cv_bridge import CvBridge
from message_filters import Subscriber, ApproximateTimeSynchronizer
from tf2_ros import TransformBroadcaster
from ament_index_python.packages import get_package_share_directory

from ultralytics import YOLO

# RE-ID
from robot_human_tracker.person_reid import PersonReID


class DepthTracker(Node):
    def __init__(self):
        super().__init__("depth_tracker_node")

        # ============================================================
        # CONFIG
        # ============================================================
        self.rgb_topic = "/camera/camera/infra1/image_rect_raw"
        self.depth_topic = "/camera/camera/depth/image_rect_raw"
        self.info_topic = "/camera/camera/infra1/camera_info"
        self.output_topic = "/human_tracker/output"
        self.target_topic = "/human_tracker/target"
        self.lock_id_topic = "/human_tracker/lock_id"
        self.mode_topic = "/human_tracker/mode"
        self.conf = 0.40

        # ============================================================
        # CPU OPTIMIZATION PARAMS
        # ============================================================
        self.frame_skip = 2
        self.frame_counter = 0

        self.reid_update_counter = 0
        self.REID_UPDATE_EVERY = 10

        # ============================================================
        # STATE
        # ============================================================
        self.mode = "IDLE"
        self.locked_id = None
        self.target_found = False

        # ============================================================
        # RE-ID
        # ============================================================
        self.reid = PersonReID(device="cuda")
        self.target_embedding = None
        self.reid_threshold = 0.70
        self.reid_enabled = True

        self.imgsz = 320

        self.output_width = 640
        self.output_height = 360
        self.output_fps = 10.0

        # Camera intrinsics - chỉ set 1 lần
        self.fx = 600.0
        self.fy = 600.0
        self.cx = 640.0
        self.cy = 360.0
        self.intrinsics_set = False

        # Log
        self.last_log = time.perf_counter()
        self.frame_count = 0
        self.last_fps_time = time.perf_counter()

        # ROS
        self.bridge = CvBridge()
        self.tf_broadcaster = TransformBroadcaster(self)

        image_qos = QoSProfile(
            history=HistoryPolicy.KEEP_LAST,
            depth=1,
            reliability=ReliabilityPolicy.BEST_EFFORT,
        )

        self.pub_image = self.create_publisher(
            Image,
            self.output_topic,
            image_qos,
        )

        self.pub_target = self.create_publisher(
            Vector3,
            self.target_topic,
            10,
        )

        self.sub_lock_id = self.create_subscription(
            Int32, self.lock_id_topic, self.lock_id_callback, 10
        )
        self.sub_mode_state = self.create_subscription(
            String, self.mode_topic, self.mode_callback, 10
        )

        # ============================================================
        # YOLO  ← fp16
        # ============================================================
        pkg_share = get_package_share_directory("robot_human_tracker")
        model_dir = os.path.join(pkg_share, "models")
        model_path = os.path.join(model_dir, "yolov8n.pt")

        if not os.path.exists(model_path):
            raise FileNotFoundError(f"Model not found: {model_path}")

        self.get_logger().info(f"Loading: {model_path}")

        self.model = YOLO(model_path)

        try:
            if torch.cuda.is_available():
                self.model.to("cuda").half()
                self.get_logger().info("Model: CUDA fp16")
            else:
                self.model.to("cpu")
                self.get_logger().info("Model: CPU fp32 (no CUDA)")
        except Exception as e:
            self.get_logger().warn(f"fp16 failed, fallback fp32: {e}")

        # ============================================================
        # CAMERA SYNC
        # ============================================================
        self.rgb_sub = Subscriber(
            self,
            Image,
            self.rgb_topic,
            qos_profile=qos_profile_sensor_data,
        )

        self.depth_sub = Subscriber(
            self,
            Image,
            self.depth_topic,
            qos_profile=qos_profile_sensor_data,
        )

        self.info_sub = Subscriber(
            self,
            CameraInfo,
            self.info_topic,
            qos_profile=qos_profile_sensor_data,
        )

        self.sync = ApproximateTimeSynchronizer(
            [self.rgb_sub, self.depth_sub, self.info_sub],
            queue_size=10,
            slop=0.10,
        )

        self.sync.registerCallback(self.callback)

        # ============================================================
        # ASYNC IMAGE PUBLISH
        # ============================================================
        self.image_lock = threading.Lock()
        self.latest_image = None
        self.latest_header = None

        self.output_thread = threading.Thread(
            target=self.image_worker,
            daemon=True,
        )
        self.output_thread.start()

        self.get_logger().info("================================")
        self.get_logger().info("Human Tracker started (CPU-optimized)")
        self.get_logger().info(f"RGB   : {self.rgb_topic}")
        self.get_logger().info(f"Depth : {self.depth_topic}")
        self.get_logger().info(f"Output: {self.output_topic}")
        self.get_logger().info(f"Frame skip: {self.frame_skip}")
        self.get_logger().info(f"RE-ID update every: {self.REID_UPDATE_EVERY} frames")
        self.get_logger().info("================================")

    # ================================================================
    # CALLBACK
    # ================================================================
    def callback(self, rgb_msg, depth_msg, info_msg):

        # ------------------------------------------------------------
        # FRAME SKIP
        # ------------------------------------------------------------
        self.frame_counter += 1
        if self.frame_counter % self.frame_skip != 0:
            return

        # ------------------------------------------------------------
        # IDLE → KHÔNG CẦN DETECT HUMAN
        #
        # Không convert ảnh, không YOLO, không publish gì cả.
        # Mode callback đã publish stop target rồi.
        # ------------------------------------------------------------
        if self.mode == "IDLE":
            return

        start = time.perf_counter()

        # ------------------------------------------------------------
        # CameraInfo - chỉ đọc 1 lần
        # ------------------------------------------------------------
        if not self.intrinsics_set:
            self.fx = float(info_msg.k[0])
            self.fy = float(info_msg.k[4])
            self.cx = float(info_msg.k[2])
            self.cy = float(info_msg.k[5])
            self.intrinsics_set = True
            self.get_logger().info(
                f"Camera intrinsics: fx={self.fx:.1f} fy={self.fy:.1f} "
                f"cx={self.cx:.1f} cy={self.cy:.1f}"
            )

        # ------------------------------------------------------------
        # Convert images
        # ------------------------------------------------------------
        try:
            image = self.bridge.imgmsg_to_cv2(rgb_msg, "bgr8")
            depth = self.bridge.imgmsg_to_cv2(depth_msg, "passthrough")
        except Exception as e:
            self.get_logger().error(f"Image conversion error: {e}")
            return

        # ------------------------------------------------------------
        # YOLO track
        # ------------------------------------------------------------
        result = self.model.track(
            image,
            imgsz=self.imgsz,
            conf=self.conf,
            classes=[0],
            device=0 if torch.cuda.is_available() else "cpu",
            tracker="bytetrack.yaml",
            persist=True,
            verbose=False,
        )[0]

        person = self.find_person(result, depth, image)
        display = image.copy()

        # ------------------------------------------------------------
        # PERSON FOUND
        # ------------------------------------------------------------
        if person is not None:
            x1, y1, x2, y2 = person["box"]
            distance = person["depth"]
            center_x = person["cx"]
            track_id = person["track_id"]

            lateral = (center_x - self.cx) * distance / self.fx
            lateral = -lateral

            msg = Vector3()
            msg.x = float(distance)
            msg.y = float(lateral)
            msg.z = 1.0
            self.pub_target.publish(msg)

            self.publish_tf(rgb_msg.header, distance, lateral)

            cv2.rectangle(display, (x1, y1), (x2, y2), (0, 255, 0), 2)
            cv2.circle(display, (person["cx"], person["cy"]), 6, (0, 0, 255), -1)

            cv2.putText(
                display,
                f"ID {track_id} | Conf {person['conf']:.2f}",
                (x1, max(20, y1 - 10)),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.6,
                (0, 255, 0),
                2,
            )
            cv2.putText(
                display,
                f"MODE: {self.mode}",
                (20, 35),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.8,
                (255, 255, 0),
                2,
            )
            cv2.putText(
                display,
                f"D: {distance:.2f} m",
                (20, 70),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.8,
                (0, 0, 255),
                2,
            )
            cv2.putText(
                display,
                f"Y: {lateral:.2f} m",
                (20, 105),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.8,
                (0, 0, 255),
                2,
            )

            detected = True

        # ------------------------------------------------------------
        # NO PERSON
        # ------------------------------------------------------------
        else:
            msg = Vector3()
            msg.x = 0.0
            msg.y = 0.0
            msg.z = 0.0
            self.pub_target.publish(msg)

            cv2.putText(
                display,
                f"MODE: {self.mode}",
                (20, 35),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.8,
                (255, 255, 0),
                2,
            )

            distance = 0.0
            lateral = 0.0
            track_id = -1
            detected = False

        # ------------------------------------------------------------
        # Lưu frame cho worker
        # ------------------------------------------------------------
        with self.image_lock:
            self.latest_image = display
            self.latest_header = rgb_msg.header

        # ------------------------------------------------------------
        # LOG
        # ------------------------------------------------------------
        self.frame_count += 1
        now = time.perf_counter()

        if now - self.last_fps_time >= 1.0:
            fps = self.frame_count / (now - self.last_fps_time)
            self.frame_count = 0
            self.last_fps_time = now

            if detected:
                self.get_logger().info(
                    f"FPS: {fps:.1f} | ID: {track_id} | PERSON: YES | "
                    f"Conf: {person['conf']:.2f} | "
                    f"Distance: {distance:.2f} m | "
                    f"Lateral: {lateral:.2f} m | "
                    f"Process: {(now - start) * 1000:.1f} ms"
                )
            else:
                self.get_logger().info(
                    f"FPS: {fps:.1f} | ID: -- | PERSON: NO | "
                    f"Process: {(now - start) * 1000:.1f} ms"
                )

    # ================================================================
    # FIND PERSON
    # ================================================================
    def find_person(self, result, depth, image):
        if result.boxes is None:
            return None

        h, w = depth.shape[:2]
        candidates = []

        for box in result.boxes:
            if box.id is None:
                continue

            track_id = int(box.id[0].detach().cpu().item())
            conf = float(box.conf[0].detach().cpu().item())

            if conf < self.conf:
                continue

            xyxy = box.xyxy[0].detach().cpu().numpy().astype(int)
            x1, y1, x2, y2 = xyxy

            x1 = max(0, min(x1, w - 1))
            x2 = max(0, min(x2, w - 1))
            y1 = max(0, min(y1, h - 1))
            y2 = max(0, min(y2, h - 1))

            if x2 <= x1 or y2 <= y1:
                continue

            cx = (x1 + x2) // 2
            cy = (y1 + y2) // 2

            rx1 = int(x1 + (x2 - x1) * 0.35)
            rx2 = int(x2 - (x2 - x1) * 0.35)
            ry1 = int(y1 + (y2 - y1) * 0.25)
            ry2 = int(y2 - (y2 - y1) * 0.25)

            roi = depth[ry1:ry2, rx1:rx2]
            valid = roi[(roi > 100) & (roi < 5000)]

            if valid.size == 0:
                continue

            if valid.size > 500:
                valid = valid[::4]

            distance = float(np.median(valid)) / 1000.0

            if distance <= 0:
                continue

            candidates.append(
                {
                    "box": (x1, y1, x2, y2),
                    "cx": cx,
                    "cy": cy,
                    "depth": distance,
                    "conf": conf,
                    "track_id": track_id,
                }
            )

        if not candidates:
            return None

        if self.locked_id is None:
            return max(candidates, key=lambda p: p["conf"])

        locked_candidate = None
        for person in candidates:
            if person["track_id"] == self.locked_id:
                locked_candidate = person
                break

        if locked_candidate is not None:
            if self.target_embedding is None:
                embedding = self.reid.extract(image, locked_candidate["box"])
                if embedding is not None:
                    self.target_embedding = embedding.clone()
                    self.get_logger().info("RE-ID reference created")
            else:
                self.reid_update_counter += 1
                if self.reid_update_counter >= self.REID_UPDATE_EVERY:
                    self.reid_update_counter = 0
                    new_embedding = self.reid.extract(image, locked_candidate["box"])
                    if new_embedding is not None:
                        self.target_embedding = F.normalize(
                            0.8 * self.target_embedding + 0.2 * new_embedding,
                            p=2,
                            dim=1,
                        )

            locked_candidate["reid_score"] = 1.0
            return locked_candidate

        if self.reid_enabled and self.target_embedding is not None:
            best_candidate = None
            best_score = -1.0

            for person in candidates:
                score = self.reid.similarity(
                    self.target_embedding,
                    image,
                    person["box"],
                )
                person["reid_score"] = score

                if score > best_score:
                    best_score = score
                    best_candidate = person

            if best_candidate is not None and best_score >= self.reid_threshold:
                old_id = self.locked_id
                new_id = best_candidate["track_id"]

                best_candidate["track_id"] = old_id

                self.get_logger().info(
                    f"RE-ID REACQUIRED: {new_id} -> {old_id} (score={best_score:.3f})"
                )

                new_embedding = self.reid.extract(image, best_candidate["box"])
                if new_embedding is not None:
                    self.target_embedding = F.normalize(
                        0.8 * self.target_embedding + 0.2 * new_embedding,
                        p=2,
                        dim=1,
                    )

                self.reid_update_counter = 0
                return best_candidate

        return None

    # ================================================================
    # TF
    # ================================================================
    def publish_tf(self, header, depth, lateral):
        tf = TransformStamped()
        tf.header.stamp = header.stamp
        tf.header.frame_id = "camera_link"
        tf.child_frame_id = "human_target"

        tf.transform.translation.x = float(depth)
        tf.transform.translation.y = float(lateral)
        tf.transform.translation.z = 0.0

        tf.transform.rotation.x = 0.0
        tf.transform.rotation.y = 0.0
        tf.transform.rotation.z = 0.0
        tf.transform.rotation.w = 1.0

        self.tf_broadcaster.sendTransform(tf)

    # ================================================================
    # IMAGE WORKER
    # ================================================================
    def image_worker(self):
        period = 1.0 / self.output_fps

        while rclpy.ok():
            with self.image_lock:
                image = self.latest_image
                header = self.latest_header
                self.latest_image = None
                self.latest_header = None

            if image is None:
                time.sleep(0.01)
                continue

            try:
                self.publish_image(image, header)
            except Exception as e:
                self.get_logger().error(f"Image publish error: {e}")

            time.sleep(period)

    def publish_image(self, image, header):
        small = cv2.resize(
            image,
            (self.output_width, self.output_height),
            interpolation=cv2.INTER_AREA,
        )

        msg = Image()
        msg.header = header
        msg.height = small.shape[0]
        msg.width = small.shape[1]
        msg.encoding = "bgr8"
        msg.is_bigendian = 0
        msg.step = small.shape[1] * 3
        msg.data = small.tobytes()

        self.pub_image.publish(msg)

    # ================================================================
    # CALLBACKS
    # ================================================================
    def mode_callback(self, msg):
        mode = msg.data.strip().upper()

        if mode == "SEARCHING":
            self.mode = "SEARCHING"
            self.target_found = False
            self.get_logger().info("Mode: SEARCHING")
        elif mode == "IDLE":
            self.mode = "IDLE"
            self.target_found = False
            self.publish_stop_target()
            self.get_logger().info("Mode: IDLE (YOLO paused)")
        else:
            self.get_logger().warn(f"Unknown mode: {mode}")

    def lock_id_callback(self, msg):
        new_id = int(msg.data)

        if new_id <= 0:
            self.locked_id = None
            self.mode = "SEARCHING"
            self.target_found = False
            self.target_embedding = None
            self.reid_update_counter = 0
            self.publish_stop_target()
            self.get_logger().info("LOCK ID delete -> SEARCHING")
            return
        else:
            self.locked_id = new_id
            self.mode = "TRACKING"
            self.target_found = False
            self.target_embedding = None
            self.reid_update_counter = 0
            self.get_logger().info(f"LOCK TARGET ID = {self.locked_id}")

    def publish_stop_target(self):
        msg = Vector3()
        msg.x = 0.0
        msg.y = 0.0
        msg.z = 0.0
        self.pub_target.publish(msg)


def main(args=None):
    rclpy.init(args=args)
    node = None

    try:
        node = DepthTracker()
        rclpy.spin(node)
    except KeyboardInterrupt:
        pass
    except Exception as e:
        print(f"DepthTracker fatal error: {e}")
    finally:
        if node is not None:
            node.destroy_node()
        if rclpy.ok():
            rclpy.shutdown()


if __name__ == "__main__":
    main()
