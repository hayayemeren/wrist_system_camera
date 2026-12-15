import rclpy
from rclpy.node import Node
from sensor_msgs.msg import Image, CompressedImage
from rclpy.qos import QoSProfile, QoSReliabilityPolicy, QoSHistoryPolicy
from cv_bridge import CvBridge
import pyrealsense2 as rs
import numpy as np
import cv2
import array
import threading

class RealSenseNode(Node):
    def __init__(self):
        super().__init__('custom_realsense_node')

        # Declare parameters
        self.declare_parameter('publish_compressed', True)
        self.declare_parameter('publish_raw', False)
        self.declare_parameter('compressed_topic', '/camera/color/image_raw/compressed')
        self.declare_parameter('raw_topic', '/camera/color/image_raw')
        self.declare_parameter('jpeg_quality', 80)
        self.declare_parameter('width', 1280)
        self.declare_parameter('height', 720)
        self.declare_parameter('fps', 30)
        self.declare_parameter('resize_width', 0)
        self.declare_parameter('resize_height', 0)

        self.publish_compressed = self.get_parameter('publish_compressed').get_parameter_value().bool_value
        self.publish_raw = self.get_parameter('publish_raw').get_parameter_value().bool_value
        self.compressed_topic = self.get_parameter('compressed_topic').get_parameter_value().string_value
        self.raw_topic = self.get_parameter('raw_topic').get_parameter_value().string_value
        self.jpeg_quality = self.get_parameter('jpeg_quality').get_parameter_value().integer_value
        self.width = self.get_parameter('width').get_parameter_value().integer_value
        self.height = self.get_parameter('height').get_parameter_value().integer_value
        self.fps = self.get_parameter('fps').get_parameter_value().integer_value
        self.resize_width = self.get_parameter('resize_width').get_parameter_value().integer_value
        self.resize_height = self.get_parameter('resize_height').get_parameter_value().integer_value

        # QoS profile with Best Effort to prevent thread blocking and minimize latency
        qos_profile = QoSProfile(
            reliability=QoSReliabilityPolicy.BEST_EFFORT,
            history=QoSHistoryPolicy.KEEP_LAST,
            depth=1
        )

        self.compressed_publisher_ = None
        if self.publish_compressed:
            self.compressed_publisher_ = self.create_publisher(
                CompressedImage, self.compressed_topic, qos_profile
            )
            self.get_logger().info(
                f"Publishing compressed image on '{self.compressed_topic}' (JPEG quality: {self.jpeg_quality})"
            )

        self.raw_publisher_ = None
        if self.publish_raw:
            self.raw_publisher_ = self.create_publisher(
                Image, self.raw_topic, qos_profile
            )
            self.get_logger().info(f"Publishing raw image on '{self.raw_topic}'")

        self.bridge = CvBridge()
        
        # Configure depth and color streams
        self.pipeline = rs.pipeline()
        config = rs.config()

        # Get device product line for setting a supporting resolution
        pipeline_wrapper = rs.pipeline_wrapper(self.pipeline)
        pipeline_profile = config.resolve(pipeline_wrapper)
        device = pipeline_profile.get_device()

        # For Wrist System Camera, configure stream resolution and framerate
        config.disable_all_streams()
        config.enable_stream(rs.stream.color, self.width, self.height, rs.format.yuyv, self.fps)

        # Start streaming with asynchronous callback (fastest method on Pi)
        self.get_logger().info("Starting RealSense pipeline...")
        profile = self.pipeline.start(config, self.frame_callback)

        # Disable Auto-Exposure Priority to enforce a constant 30 FPS.
        # Otherwise, RealSense drops the framerate in low-light environments.
        try:
            device = profile.get_device()
            
            # Check and log USB type (RealSense is very picky about USB 3.0 vs 2.1)
            if device.supports(rs.camera_info.usb_type_descriptor):
                usb_type = device.get_info(rs.camera_info.usb_type_descriptor)
                self.get_logger().info(f"RealSense connected via USB: {usb_type}")
                if "2." in usb_type:
                    self.get_logger().warn(
                        f"WARNING: Camera is on USB 2.x! {self.width}x{self.height} @ {self.fps}FPS requires USB 3.0. You will get massive frame drops."
                    )

            for sensor in device.query_sensors():
                if sensor.supports(rs.option.auto_exposure_priority):
                    sensor.set_option(rs.option.auto_exposure_priority, 0)
                    self.get_logger().info("Disabled auto-exposure priority.")
        except Exception as e:
            self.get_logger().warn(f"Could not configure device: {e}")

        # FPS tracking
        self.frame_count = 0
        self.start_time = self.get_clock().now()

    def frame_callback(self, frame):
        try:
            t_start = self.get_clock().now()
            
            if frame.is_frameset():
                frameset = frame.as_frameset()
                color_frame = frameset.get_color_frame()
            else:
                color_frame = frame.as_video_frame()
                
            if not color_frame:
                return

            # Get raw YUYV buffer from RealSense
            raw_data = np.asanyarray(color_frame.get_data())
            raw_data_bytes = raw_data.view(np.uint8)
            yuyv_image = raw_data_bytes.reshape((self.height, self.width, 2))
            
            # Convert to BGR
            bgr_image = cv2.cvtColor(yuyv_image, cv2.COLOR_YUV2BGR_YUYV)

            # Optional resizing before publishing
            if self.resize_width > 0 and self.resize_height > 0:
                bgr_image = cv2.resize(
                    bgr_image, (self.resize_width, self.resize_height), interpolation=cv2.INTER_LINEAR
                )

            stamp_msg = t_start.to_msg()
            frame_id = "camera_color_optical_frame"

            # 1. Publish Compressed Image (JPEG)
            if self.publish_compressed and self.compressed_publisher_ is not None:
                encode_param = [int(cv2.IMWRITE_JPEG_QUALITY), self.jpeg_quality]
                success, encoded_img = cv2.imencode('.jpg', bgr_image, encode_param)
                if success:
                    comp_msg = CompressedImage()
                    comp_msg.header.stamp = stamp_msg
                    comp_msg.header.frame_id = frame_id
                    comp_msg.format = "jpeg"
                    # Use array.array to bypass ROS 2 Python setter loops
                    comp_msg.data = array.array('B', encoded_img.tobytes())
                    self.compressed_publisher_.publish(comp_msg)

            # 2. Publish Raw Image (only if enabled and there are active subscribers)
            if self.publish_raw and self.raw_publisher_ is not None:
                if self.raw_publisher_.get_subscription_count() > 0:
                    h, w = bgr_image.shape[:2]
                    raw_msg = Image()
                    raw_msg.header.stamp = stamp_msg
                    raw_msg.header.frame_id = frame_id
                    raw_msg.height = h
                    raw_msg.width = w
                    raw_msg.encoding = "bgr8"
                    raw_msg.is_bigendian = 0
                    raw_msg.step = w * 3
                    
                    # Use array.array to bypass ROS 2 Python's horrible 'assert all()' setter loop!
                    raw_msg.data = array.array('B', bgr_image.tobytes())
                    self.raw_publisher_.publish(raw_msg)
            
            # Calculate and log internal FPS every 30 frames
            self.frame_count += 1
            if self.frame_count % 30 == 0:
                now = self.get_clock().now()
                elapsed = (now - self.start_time).nanoseconds / 1e9
                self.get_logger().info(f"Internal capture rate: {30 / elapsed:.2f} FPS")
                self.start_time = now
                
        except Exception as e:
            import traceback
            self.get_logger().error(f"Error reading frame: {e}")
            self.get_logger().error(traceback.format_exc())

    def destroy_node(self):
        self.get_logger().info("Stopping RealSense pipeline...")
        self.pipeline.stop()
        super().destroy_node()

def main(args=None):
    rclpy.init(args=args)
    realsense_node = RealSenseNode()
    
    try:
        rclpy.spin(realsense_node)
    except KeyboardInterrupt:
        pass
    finally:
        realsense_node.destroy_node()
        if rclpy.ok():
            rclpy.shutdown()

if __name__ == '__main__':
    main()
