#!/usr/bin/env python3

import math
import os
import subprocess
import tkinter as tk
from tkinter import filedialog, messagebox

from PIL import Image, ImageTk


# ============================================================
# Pillow compatibility
# Pillow >= 9.1:
#     Image.Resampling.NEAREST
#
# Pillow cũ:
#     Image.NEAREST
# ============================================================

try:
    RESAMPLE_NEAREST = Image.Resampling.NEAREST
except AttributeError:
    RESAMPLE_NEAREST = Image.NEAREST


# ============================================================
# COLORS
# ============================================================

BG = "#111827"
PANEL = "#1f2937"
PANEL2 = "#374151"
TEXT = "#f9fafb"
TEXT2 = "#9ca3af"

GREEN = "#22c55e"
RED = "#ef4444"
YELLOW = "#f59e0b"
BLUE = "#3b82f6"
CYAN = "#06b6d4"


class NavigationTab:
    def __init__(self, parent, controller, gui):

        self.parent = parent
        self.controller = controller
        self.gui = gui

        # ====================================================
        # IMPORTANT:
        # NavigationTab phải có frame riêng.
        # RobotGUI sẽ dùng:
        #
        # self.navigation.frame.pack(...)
        # self.navigation.frame.pack_forget()
        # ====================================================

        self.frame = tk.Frame(parent, bg=BG)

        self.frame.pack(fill="both", expand=True)

        # ====================================================
        # STATE
        # ====================================================

        self.map_msg = None
        self.map_image = None
        self.map_photo = None

        self.map_display_x = 0
        self.map_display_y = 0
        self.map_scale = 1.0

        self.map_width = 0
        self.map_height = 0
        self.map_resolution = 0.05
        self.map_origin_x = 0.0
        self.map_origin_y = 0.0

        self.robot_canvas_x = None
        self.robot_canvas_y = None

        self.goal_x = None
        self.goal_y = None

        self.mapping_process = None
        self.nav2_process = None

        self.last_map_draw_width = 0
        self.last_map_draw_height = 0

        # ====================================================
        # HEADER
        # ====================================================

        header = tk.Frame(self.frame, bg=BG)
        header.pack(fill="x", padx=15, pady=(10, 5))

        tk.Label(
            header, text="NAVIGATION", font=("Arial", 20, "bold"), fg=TEXT, bg=BG
        ).pack(side="left")

        self.status = tk.Label(
            header, text="READY", font=("Arial", 11, "bold"), fg=GREEN, bg=BG
        )
        self.status.pack(side="right")

        # ====================================================
        # MAIN AREA
        # ====================================================

        main = tk.Frame(self.frame, bg=BG)
        main.pack(fill="both", expand=True, padx=15, pady=10)

        # ====================================================
        # LEFT MAP PANEL
        # ====================================================

        map_panel = tk.Frame(main, bg=PANEL, bd=0, highlightthickness=0)
        map_panel.pack(side="left", fill="both", expand=True)

        map_title = tk.Frame(map_panel, bg=PANEL)
        map_title.pack(fill="x", padx=10, pady=8)

        tk.Label(
            map_title, text="MAP", font=("Arial", 12, "bold"), fg=TEXT, bg=PANEL
        ).pack(side="left")

        self.map_info = tk.Label(
            map_title, text="No map", font=("Arial", 9), fg=TEXT2, bg=PANEL
        )
        self.map_info.pack(side="right")

        # ====================================================
        # CANVAS
        # ====================================================

        self.canvas = tk.Canvas(map_panel, bg="#000000", highlightthickness=0)

        self.canvas.pack(fill="both", expand=True, padx=10, pady=(0, 10))

        self.canvas.bind("<Button-1>", self.on_map_click)

        self.canvas.bind("<Configure>", self.on_canvas_resize)

        # ====================================================
        # RIGHT CONTROL PANEL
        # ====================================================

        control = tk.Frame(main, bg=PANEL, width=250)

        control.pack(side="right", fill="y", padx=(10, 0))

        control.pack_propagate(False)

        # ====================================================
        # ROBOT POSE
        # ====================================================

        tk.Label(
            control, text="ROBOT POSE", font=("Arial", 12, "bold"), fg=TEXT, bg=PANEL
        ).pack(anchor="w", padx=15, pady=(15, 8))

        self.x_label = tk.Label(
            control, text="X: 0.00 m", font=("Arial", 11), fg=TEXT, bg=PANEL
        )
        self.x_label.pack(anchor="w", padx=15, pady=2)

        self.y_label = tk.Label(
            control, text="Y: 0.00 m", font=("Arial", 11), fg=TEXT, bg=PANEL
        )
        self.y_label.pack(anchor="w", padx=15, pady=2)

        self.yaw_label = tk.Label(
            control, text="Yaw: 0.00°", font=("Arial", 11), fg=TEXT, bg=PANEL
        )
        self.yaw_label.pack(anchor="w", padx=15, pady=2)

        # ====================================================
        # GOAL
        # ====================================================

        tk.Label(
            control,
            text="NAVIGATION GOAL",
            font=("Arial", 12, "bold"),
            fg=TEXT,
            bg=PANEL,
        ).pack(anchor="w", padx=15, pady=(20, 8))

        self.goal_label = tk.Label(
            control,
            text="Goal: None",
            font=("Arial", 10),
            fg=TEXT2,
            bg=PANEL,
            justify="left",
        )
        self.goal_label.pack(anchor="w", padx=15)

        # ====================================================
        # BUTTONS
        # ====================================================

        button_frame = tk.Frame(control, bg=PANEL)
        button_frame.pack(fill="x", padx=15, pady=20)

        self.start_mapping_button = tk.Button(
            button_frame,
            text="START MAPPING",
            command=self.start_mapping,
            bg=GREEN,
            fg="white",
            activebackground=GREEN,
            activeforeground="white",
            relief="flat",
            font=("Arial", 10, "bold"),
            padx=10,
            pady=8,
        )
        self.start_mapping_button.pack(fill="x", pady=4)

        self.stop_mapping_button = tk.Button(
            button_frame,
            text="STOP MAPPING",
            command=self.stop_mapping,
            bg=RED,
            fg="white",
            activebackground=RED,
            activeforeground="white",
            relief="flat",
            font=("Arial", 10, "bold"),
            padx=10,
            pady=8,
        )
        self.stop_mapping_button.pack(fill="x", pady=4)

        self.save_map_button = tk.Button(
            button_frame,
            text="SAVE MAP",
            command=self.save_map,
            bg=BLUE,
            fg="white",
            activebackground=BLUE,
            activeforeground="white",
            relief="flat",
            font=("Arial", 10, "bold"),
            padx=10,
            pady=8,
        )
        self.save_map_button.pack(fill="x", pady=4)

        self.load_map_button = tk.Button(
            button_frame,
            text="LOAD MAP",
            command=self.load_map,
            bg=CYAN,
            fg="white",
            activebackground=CYAN,
            activeforeground="white",
            relief="flat",
            font=("Arial", 10, "bold"),
            padx=10,
            pady=8,
        )
        self.load_map_button.pack(fill="x", pady=4)

        self.cancel_goal_button = tk.Button(
            button_frame,
            text="CANCEL GOAL",
            command=self.cancel_goal,
            bg=YELLOW,
            fg="black",
            activebackground=YELLOW,
            activeforeground="black",
            relief="flat",
            font=("Arial", 10, "bold"),
            padx=10,
            pady=8,
        )
        self.cancel_goal_button.pack(fill="x", pady=4)

        # ====================================================
        # INSTRUCTION
        # ====================================================

        tk.Label(
            control,
            text=("Click on the map\nto send a navigation goal."),
            font=("Arial", 9),
            fg=TEXT2,
            bg=PANEL,
            justify="left",
        ).pack(anchor="w", padx=15, pady=(10, 0))

    # ========================================================
    # UPDATE
    # ========================================================

    def update(self):

        # ----------------------------------------------------
        # Robot pose
        # ----------------------------------------------------

        try:
            x = float(getattr(self.controller, "robot_x", 0.0))

            y = float(getattr(self.controller, "robot_y", 0.0))

            yaw = float(getattr(self.controller, "robot_yaw", 0.0))

            self.x_label.config(text=f"X: {x:.2f} m")

            self.y_label.config(text=f"Y: {y:.2f} m")

            self.yaw_label.config(text=f"Yaw: {math.degrees(yaw):.2f}°")

        except Exception:
            pass

        # ----------------------------------------------------
        # Draw robot if map exists
        # ----------------------------------------------------

        if self.map_msg is not None:
            try:
                self.draw_robot()

            except Exception:
                pass

    # ========================================================
    # MAP CALLBACK
    # ========================================================

    def update_map(self, msg):

        self.map_msg = msg

        try:
            self.map_width = int(msg.info.width)

            self.map_height = int(msg.info.height)

            self.map_resolution = float(msg.info.resolution)

            self.map_origin_x = float(msg.info.origin.position.x)

            self.map_origin_y = float(msg.info.origin.position.y)

            # ------------------------------------------------
            # Convert OccupancyGrid -> grayscale image
            #
            # Occupancy:
            #   0   = free
            #   100 = occupied
            #   -1  = unknown
            # ------------------------------------------------

            data = list(msg.data)

            image = Image.new("L", (self.map_width, self.map_height), 127)

            pixels = image.load()

            for y in range(self.map_height):
                for x in range(self.map_width):
                    index = y * self.map_width + x

                    value = data[index]

                    if value == -1:
                        color = 127

                    elif value >= 65:
                        color = 0

                    else:
                        color = 255

                    # OccupancyGrid origin is bottom-left.
                    # PIL image is top-left.
                    pixels[x, self.map_height - 1 - y] = color

            self.map_image = image

            self.map_info.config(
                text=(
                    f"{self.map_width} x "
                    f"{self.map_height} | "
                    f"{self.map_resolution:.3f} m"
                )
            )

            self.draw_map()

        except Exception as e:
            self.status.config(text="MAP ERROR", fg=RED)

            print(f"[NavigationTab] map error: {e}")

    # ========================================================
    # CANVAS RESIZE
    # ========================================================

    def on_canvas_resize(self, event):

        if self.map_image is not None:
            self.draw_map()

    # ========================================================
    # DRAW MAP
    # ========================================================

    def draw_map(self):

        if self.map_image is None:
            return

        try:
            canvas_w = self.canvas.winfo_width()
            canvas_h = self.canvas.winfo_height()

            if canvas_w <= 1 or canvas_h <= 1:
                return

            image_w = self.map_image.width
            image_h = self.map_image.height

            # ------------------------------------------------
            # Keep aspect ratio
            # ------------------------------------------------

            scale_x = canvas_w / image_w
            scale_y = canvas_h / image_h

            self.map_scale = min(scale_x, scale_y)

            display_w = max(1, int(image_w * self.map_scale))

            display_h = max(1, int(image_h * self.map_scale))

            self.last_map_draw_width = display_w
            self.last_map_draw_height = display_h

            # ------------------------------------------------
            # Resize
            #
            # IMPORTANT:
            # Compatible Pillow old/new.
            # ------------------------------------------------

            resized = self.map_image.resize((display_w, display_h), RESAMPLE_NEAREST)

            self.map_photo = ImageTk.PhotoImage(resized)

            self.map_display_x = (canvas_w - display_w) / 2

            self.map_display_y = (canvas_h - display_h) / 2

            self.canvas.delete("all")

            # ------------------------------------------------
            # Draw map
            # ------------------------------------------------

            self.canvas.create_image(
                self.map_display_x,
                self.map_display_y,
                anchor="nw",
                image=self.map_photo,
            )

            # ------------------------------------------------
            # Draw robot
            # ------------------------------------------------

            self.draw_robot()

            # ------------------------------------------------
            # Draw goal
            # ------------------------------------------------

            self.draw_goal()

            self.status.config(text="MAP READY", fg=GREEN)

        except Exception as e:
            print(f"[NavigationTab] draw_map error: {e}")

            self.status.config(text="MAP DRAW ERROR", fg=RED)

    # ========================================================
    # WORLD -> CANVAS
    # ========================================================

    def world_to_canvas(self, world_x, world_y):

        if self.map_image is None:
            return None, None

        # World -> map pixel
        pixel_x = (world_x - self.map_origin_x) / self.map_resolution

        pixel_y = (world_y - self.map_origin_y) / self.map_resolution

        # OccupancyGrid Y is bottom-up.
        # Canvas/image is top-down.
        pixel_y = self.map_height - pixel_y

        canvas_x = self.map_display_x + pixel_x * self.map_scale

        canvas_y = self.map_display_y + pixel_y * self.map_scale

        return (canvas_x, canvas_y)

    # ========================================================
    # CANVAS -> WORLD
    # ========================================================

    def canvas_to_world(self, canvas_x, canvas_y):

        if self.map_image is None:
            return None, None

        pixel_x = (canvas_x - self.map_display_x) / self.map_scale

        pixel_y = (canvas_y - self.map_display_y) / self.map_scale

        # Convert image top-down
        # back to OccupancyGrid bottom-up.

        map_y = self.map_height - pixel_y

        world_x = self.map_origin_x + pixel_x * self.map_resolution

        world_y = self.map_origin_y + map_y * self.map_resolution

        return (world_x, world_y)

    # ========================================================
    # DRAW ROBOT
    # ========================================================

    def draw_robot(self):

        if self.map_image is None:
            return

        try:
            robot_x = float(getattr(self.controller, "robot_x", 0.0))

            robot_y = float(getattr(self.controller, "robot_y", 0.0))

            robot_yaw = float(getattr(self.controller, "robot_yaw", 0.0))

            cx, cy = self.world_to_canvas(robot_x, robot_y)

            if cx is None:
                return

            self.robot_canvas_x = cx
            self.robot_canvas_y = cy

            # ------------------------------------------------
            # Robot circle
            # ------------------------------------------------

            radius = 7

            self.canvas.create_oval(
                cx - radius,
                cy - radius,
                cx + radius,
                cy + radius,
                fill=RED,
                outline="white",
                width=2,
                tags="robot",
            )

            # ------------------------------------------------
            # Robot direction arrow
            # ------------------------------------------------

            arrow_length = 25

            # Canvas Y is inverted relative to world Y.
            end_x = cx + math.cos(robot_yaw) * arrow_length

            end_y = cy - math.sin(robot_yaw) * arrow_length

            self.canvas.create_line(
                cx, cy, end_x, end_y, fill=RED, width=3, arrow=tk.LAST, tags="robot"
            )

        except Exception as e:
            print(f"[NavigationTab] draw_robot error: {e}")

    # ========================================================
    # MAP CLICK
    # ========================================================

    def on_map_click(self, event):

        if self.map_image is None:
            return

        # Check click inside actual map image

        if not (
            self.map_display_x
            <= event.x
            <= (self.map_display_x + self.last_map_draw_width)
        ):
            return

        if not (
            self.map_display_y
            <= event.y
            <= (self.map_display_y + self.last_map_draw_height)
        ):
            return

        world_x, world_y = self.canvas_to_world(event.x, event.y)

        if world_x is None:
            return

        self.goal_x = world_x
        self.goal_y = world_y

        self.goal_label.config(
            text=(f"Goal:\nX = {world_x:.2f} m\nY = {world_y:.2f} m")
        )

        self.draw_map()

        # ----------------------------------------------------
        # Send Nav2 goal
        # ----------------------------------------------------

        try:
            if hasattr(self.controller, "send_navigation_goal"):
                self.controller.send_navigation_goal(world_x, world_y)

                self.status.config(text="GOAL SENT", fg=GREEN)

            else:
                self.status.config(text="NAV2 NOT AVAILABLE", fg=RED)

        except Exception as e:
            print(f"[NavigationTab] goal error: {e}")

            self.status.config(text="GOAL ERROR", fg=RED)

    # ========================================================
    # DRAW GOAL
    # ========================================================

    def draw_goal(self):

        if self.goal_x is None or self.goal_y is None:
            return

        try:
            gx, gy = self.world_to_canvas(self.goal_x, self.goal_y)

            if gx is None:
                return

            radius = 8

            self.canvas.create_oval(
                gx - radius,
                gy - radius,
                gx + radius,
                gy + radius,
                outline=GREEN,
                width=3,
                tags="goal",
            )

            # Cross

            self.canvas.create_line(
                gx - 12, gy, gx + 12, gy, fill=GREEN, width=2, tags="goal"
            )

            self.canvas.create_line(
                gx, gy - 12, gx, gy + 12, fill=GREEN, width=2, tags="goal"
            )

        except Exception:
            pass

    # ========================================================
    # START MAPPING
    # ========================================================

    def start_mapping(self):

        # ----------------------------------------------------
        # Already running?
        # ----------------------------------------------------

        if self.mapping_process is not None:
            if self.mapping_process.poll() is None:
                self.status.config(text="SLAM ALREADY RUNNING", fg=YELLOW)

                return

            self.mapping_process = None

        try:
            self.status.config(text="STARTING SLAM...", fg=YELLOW)

            self.frame.update_idletasks()

            # ------------------------------------------------
            # Launch SLAM
            # ------------------------------------------------

            self.mapping_process = subprocess.Popen(
                ["ros2", "launch", "robot_slam", "slam.launch.py"],
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
            )

            # ------------------------------------------------
            # Check after 1.5 sec
            # ------------------------------------------------

            self.frame.after(1500, self._check_mapping_alive)

        except Exception as e:
            self.mapping_process = None

            self.status.config(text="SLAM ERROR", fg=RED)

            print(f"[NavigationTab] SLAM start error: {e}")

    # ========================================================
    # CHECK SLAM PROCESS
    # ========================================================

    def _check_mapping_alive(self):

        if self.mapping_process is None:
            return

        # Process died

        if self.mapping_process.poll() is not None:
            return_code = self.mapping_process.returncode

            self.mapping_process = None

            self.status.config(text="SLAM FAILED", fg=RED)

            print(f"[NavigationTab] SLAM process exited with code {return_code}")

            return

        # Process is alive

        self.status.config(text="MAPPING", fg=GREEN)

    # ========================================================
    # STOP MAPPING
    # ========================================================

    def stop_mapping(self):

        if self.mapping_process is None:
            self.status.config(text="SLAM NOT RUNNING", fg=YELLOW)

            return

        try:
            if self.mapping_process.poll() is None:
                self.mapping_process.terminate()

                try:
                    self.mapping_process.wait(timeout=3)

                except subprocess.TimeoutExpired:
                    self.mapping_process.kill()

            self.mapping_process = None

            self.status.config(text="SLAM STOPPED", fg=YELLOW)

        except Exception as e:
            print(f"[NavigationTab] SLAM stop error: {e}")

            self.mapping_process = None

            self.status.config(text="SLAM STOP ERROR", fg=RED)

    # ========================================================
    # SAVE MAP
    # ========================================================

    def save_map(self):

        if self.map_msg is None:
            messagebox.showwarning("Save Map", "No map available.")

            return

        # ----------------------------------------------------
        # Choose output directory/name
        # ----------------------------------------------------

        filename = filedialog.asksaveasfilename(
            title="Save Map",
            defaultextension=".yaml",
            filetypes=[("Map YAML", "*.yaml"), ("All files", "*.*")],
        )

        if not filename:
            return

        # ----------------------------------------------------
        # map_saver_cli expects prefix
        #
        # Example:
        #
        # /home/user/map.yaml
        #
        # becomes:
        #
        # /home/user/map.yaml
        # /home/user/map.pgm
        #
        # Better pass prefix without extension.
        # ----------------------------------------------------

        if filename.endswith(".yaml"):
            prefix = filename[:-5]

        else:
            prefix = filename

        try:
            self.status.config(text="SAVING MAP...", fg=YELLOW)

            result = subprocess.run(
                ["ros2", "run", "nav2_map_server", "map_saver_cli", "-f", prefix],
                capture_output=True,
                text=True,
            )

            print(result.stdout)

            if result.stderr:
                print(result.stderr)

            if result.returncode == 0:
                self.status.config(text="MAP SAVED", fg=GREEN)

                messagebox.showinfo("Save Map", "Map saved successfully.")

            else:
                self.status.config(text="SAVE MAP FAILED", fg=RED)

                messagebox.showerror(
                    "Save Map", result.stderr or "map_saver_cli failed."
                )

        except Exception as e:
            self.status.config(text="SAVE ERROR", fg=RED)

            messagebox.showerror("Save Map", str(e))

    # ========================================================
    # LOAD MAP
    # ========================================================

    def load_map(self):

        filename = filedialog.askopenfilename(
            title="Load Map",
            filetypes=[("Map YAML", "*.yaml"), ("YAML", "*.yml"), ("All files", "*.*")],
        )

        if not filename:
            return

        if not os.path.isfile(filename):
            messagebox.showerror("Load Map", "Map file does not exist.")

            return

        # ----------------------------------------------------
        # If an old Nav2 process exists, stop it.
        # ----------------------------------------------------

        if self.nav2_process is not None:
            if self.nav2_process.poll() is None:
                try:
                    self.nav2_process.terminate()
                except Exception:
                    pass

            self.nav2_process = None

        try:
            self.status.config(text="LOADING MAP...", fg=YELLOW)

            self.frame.update_idletasks()

            # ------------------------------------------------
            # Launch Nav2
            # ------------------------------------------------

            self.nav2_process = subprocess.Popen(
                ["ros2", "launch", "robot_nav2", "nav2.launch.py", f"map:={filename}"],
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
            )

            self.frame.after(2000, self._check_nav2_alive)

        except Exception as e:
            self.nav2_process = None

            self.status.config(text="NAV2 ERROR", fg=RED)

            messagebox.showerror("Load Map", str(e))

    # ========================================================
    # CHECK NAV2
    # ========================================================

    def _check_nav2_alive(self):

        if self.nav2_process is None:
            return

        if self.nav2_process.poll() is not None:
            return_code = self.nav2_process.returncode

            self.nav2_process = None

            self.status.config(text="NAV2 FAILED", fg=RED)

            print(f"[NavigationTab] Nav2 exited with code {return_code}")

            return

        self.status.config(text="NAV2 RUNNING", fg=GREEN)

    # ========================================================
    # CANCEL GOAL
    # ========================================================

    def cancel_goal(self):

        try:
            if hasattr(self.controller, "cancel_navigation_goal"):
                self.controller.cancel_navigation_goal()

            elif hasattr(self.controller, "stop"):
                self.controller.stop()

            self.goal_x = None
            self.goal_y = None

            self.goal_label.config(text="Goal: None")

            self.status.config(text="GOAL CANCELLED", fg=YELLOW)

            self.draw_map()

        except Exception as e:
            print(f"[NavigationTab] cancel goal error: {e}")

    # ========================================================
    # CLEANUP
    # ========================================================

    def cleanup(self):

        # ----------------------------------------------------
        # Stop SLAM
        # ----------------------------------------------------

        if self.mapping_process is not None:
            try:
                if self.mapping_process.poll() is None:
                    self.mapping_process.terminate()

                    try:
                        self.mapping_process.wait(timeout=2)

                    except subprocess.TimeoutExpired:
                        self.mapping_process.kill()

            except Exception:
                pass

            self.mapping_process = None

        # ----------------------------------------------------
        # Stop Nav2 launched by this tab
        # ----------------------------------------------------

        if self.nav2_process is not None:
            try:
                if self.nav2_process.poll() is None:
                    self.nav2_process.terminate()

                    try:
                        self.nav2_process.wait(timeout=2)

                    except subprocess.TimeoutExpired:
                        self.nav2_process.kill()

            except Exception:
                pass

            self.nav2_process = None
