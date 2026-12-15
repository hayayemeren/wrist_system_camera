# Wrist System Camera camera streaming

This repository contains two different approaches to stream a RealSense camera in real-time in ROS 2, specifically optimized for Vision-Language-Action (Wrist System Camera) research. 

You can test both and see which one performs best on your Raspberry Pi 4.

## 1. Option 1: `wrist_system_camera_custom` (Custom Python Node)

This package uses a raw Python script (`pyrealsense2` and `cv_bridge`) to fetch the frames from the camera and publish them to a ROS 2 topic.

**Pros:** 
- Extremely easy to modify.
- You can resize, crop, or process the image with OpenCV inside the Python code *before* it's published to ROS, saving bandwidth.
- You can even integrate the Wrist System Camera inference model directly in this node later.

### Streaming Modes:
- **Compressed Stream (Default)**: Publishes `sensor_msgs/msg/CompressedImage` (JPEG) to `/camera/color/image_raw/compressed`. This reduces bandwidth by ~98% (from ~80 MB/s to ~1.5 MB/s) and enables stable 30 FPS over Wi-Fi without dropped frames.
- **Raw Stream**: Publishes uncompressed `sensor_msgs/msg/Image` to `/camera/color/image_raw`. Can be enabled via parameter `publish_raw:=true` (only sends when active subscribers are present).

**How to run it:**
1. Install dependencies:
   ```bash
   pip3 install pyrealsense2 opencv-python
   ```
2. Build the package:
   ```bash
   cd ~/ros2_ws
   colcon build --packages-select wrist_system_camera_custom
   source install/setup.bash
   ```
3. Run the camera node:
   ```bash
   ros2 run wrist_system_camera_custom camera_node
   ```
   By default, this publishes compressed JPEG images to `/camera/color/image_raw/compressed`.

### Node Parameters:
You can customize parameters via `--ros-args -p <name>:=<value>`:
- `publish_compressed` (*bool*, default: `true`): Publish compressed JPEG images.
- `publish_raw` (*bool*, default: `false`): Publish raw uncompressed images.
- `jpeg_quality` (*int*, default: `80`): JPEG quality factor from 1 to 100.
- `compressed_topic` (*string*, default: `'/camera/color/image_raw/compressed'`): Output compressed topic.
- `raw_topic` (*string*, default: `'/camera/color/image_raw'`): Output raw topic.
- `width` (*int*, default: `1280`): Camera stream width.
- `height` (*int*, default: `720`): Camera stream height.
- `fps` (*int*, default: `30`): Camera stream framerate.
- `resize_width` (*int*, default: `0`): Optional image downscaling width before compression (0 = keep camera resolution).
- `resize_height` (*int*, default: `0`): Optional image downscaling height before compression (0 = keep camera resolution).

Example running with both compressed and raw streams, or custom quality:
```bash
ros2 run wrist_system_camera_custom camera_node --ros-args -p publish_raw:=true -p jpeg_quality:=85
```

---

## 2. Decompressing / Receiving Images on Workstation

### Option A: Run `decoder_node` (converts compressed stream back to raw ROS Image)
If you have tools, GUIs, or RViz on your desktop expecting raw `/camera/color/image_raw`:
```bash
ros2 run wrist_system_camera_custom decoder_node
```
This receives the compressed stream over Wi-Fi and republishes raw images locally.

### Option B: Subscribe directly in Python
```python
import cv2
import numpy as np
import rclpy
from rclpy.node import Node
from sensor_msgs.msg import CompressedImage
from rclpy.qos import QoSProfile, QoSReliabilityPolicy, QoSHistoryPolicy

class ImageSubscriber(Node):
    def __init__(self):
        super().__init__('compressed_image_subscriber')
        qos = QoSProfile(reliability=QoSReliabilityPolicy.BEST_EFFORT, history=QoSHistoryPolicy.KEEP_LAST, depth=1)
        self.sub = self.create_subscription(CompressedImage, '/camera/color/image_raw/compressed', self.callback, qos)

    def callback(self, msg: CompressedImage):
        np_arr = np.frombuffer(msg.data, np.uint8)
        bgr_image = cv2.imdecode(np_arr, cv2.IMREAD_COLOR)
        # bgr_image is a standard OpenCV image ready for inference or processing
```


