import rclpy
from rclpy.node import Node
from sensor_msgs.msg import Image, CompressedImage
from rclpy.qos import QoSProfile, QoSReliabilityPolicy, QoSHistoryPolicy
import numpy as np
import cv2
import array

class ImageDecoderNode(Node):
    """
    Subscribes to CompressedImage topic, decodes JPEG frames, and republishes raw Image.
    Useful when running on a host/client workstation to convert the compressed stream
    received over WiFi into a standard raw ROS 2 Image for tools like RViz or image processing.
    """
    def __init__(self):
        super().__init__('image_decoder_node')

        self.declare_parameter('compressed_topic', '/camera/color/image_raw/compressed')
        self.declare_parameter('raw_topic', '/camera/color/image_raw')

        self.compressed_topic = self.get_parameter('compressed_topic').get_parameter_value().string_value
        self.raw_topic = self.get_parameter('raw_topic').get_parameter_value().string_value

        # Subscriber QoS: BEST_EFFORT ensures compatibility with best-effort camera publishers
        sub_qos = QoSProfile(
            reliability=QoSReliabilityPolicy.BEST_EFFORT,
            history=QoSHistoryPolicy.KEEP_LAST,
            depth=1
        )

        # Publisher QoS: RELIABLE ensures compatibility with all local subscribers (Reliable and Best Effort)
        pub_qos = QoSProfile(
            reliability=QoSReliabilityPolicy.RELIABLE,
            history=QoSHistoryPolicy.KEEP_LAST,
            depth=1
        )

        self.publisher_ = self.create_publisher(Image, self.raw_topic, pub_qos)
        self.subscription_ = self.create_subscription(
            CompressedImage,
            self.compressed_topic,
            self.image_callback,
            sub_qos
        )

        self.frame_count = 0
        self.start_time = self.get_clock().now()
        self.get_logger().info(f"Subscribed to compressed topic: '{self.compressed_topic}'")
        self.get_logger().info(f"Republishing raw images to: '{self.raw_topic}'")

    def image_callback(self, msg: CompressedImage):
        try:
            # Decode JPEG buffer to BGR OpenCV image
            np_arr = np.frombuffer(msg.data, np.uint8)
            bgr_image = cv2.imdecode(np_arr, cv2.IMREAD_COLOR)
            if bgr_image is None:
                self.get_logger().warn("Failed to decode compressed image frame.")
                return

            h, w = bgr_image.shape[:2]
            raw_msg = Image()
            raw_msg.header = msg.header
            raw_msg.height = h
            raw_msg.width = w
            raw_msg.encoding = "bgr8"
            raw_msg.is_bigendian = 0
            raw_msg.step = w * 3

            # Use array.array to bypass ROS 2 Python setter performance bottleneck
            raw_msg.data = array.array('B', bgr_image.tobytes())

            self.publisher_.publish(raw_msg)

            self.frame_count += 1
            if self.frame_count % 30 == 0:
                now = self.get_clock().now()
                elapsed = (now - self.start_time).nanoseconds / 1e9
                self.get_logger().info(f"Decoding rate: {30 / elapsed:.2f} FPS")
                self.start_time = now

        except Exception as e:
            self.get_logger().error(f"Error in decoder callback: {e}")

def main(args=None):
    rclpy.init(args=args)
    node = ImageDecoderNode()
    try:
        rclpy.spin(node)
    except KeyboardInterrupt:
        pass
    finally:
        node.destroy_node()
        if rclpy.ok():
            rclpy.shutdown()

if __name__ == '__main__':
    main()
