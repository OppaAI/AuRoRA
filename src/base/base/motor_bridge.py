"""cmd_vel_safe -> ERIC UART JSON to ESP32, plus wheel-feedback odometry.

One process owns /dev/ttyTHS1. It writes motor commands (the only path
through safety_node) and reads ESP32 T=1001 wheel-speed feedback from
the same serial port. Feedback is integrated with OdomIntegrator and
published as nav_msgs/Odometry on /odom with the odom -> base_link TF
needed by SLAM Toolbox and Nav2. Simulation mode when the port is
missing: logs commands, publishes a stationary odometry pose, and
drives nothing.
"""
import logging
import math
import threading
import time

try:
    import rclpy
    from rclpy.node import Node
    from geometry_msgs.msg import TransformStamped, Twist
    from nav_msgs.msg import Odometry
    from std_msgs.msg import String
    from tf2_ros import TransformBroadcaster
except ImportError:
    rclpy = None

from .motor_core import (STOP_COMMAND, forwardable_esp32_cmd,
                         motor_command, track_speeds)
from .odom import ODOM_SIGN, WHEEL_BASE_M, OdomIntegrator, parse_odom

log = logging.getLogger("aurora.motor_bridge")
SERIAL_PORT = "/dev/ttyTHS1"
SERIAL_BAUD = 115200


class MotorLink:
    def __init__(self, port=SERIAL_PORT, baud=SERIAL_BAUD,
                 on_feedback=None):
        self.ser = None
        self.on_feedback = on_feedback
        self._write_lock = threading.Lock()
        self._stop_event = threading.Event()
        self._reader_thread = None
        try:
            import serial
            self.ser = serial.Serial(port, baud, timeout=1)
            self._reader_thread = threading.Thread(
                target=self._reader_loop, daemon=True,
                name="esp32-feedback-reader")
            self._reader_thread.start()
        except PermissionError as e:
            log.warning(
                "motors unavailable (%s), simulation mode. Fix: "
                "sudo usermod -aG dialout $USER, then log out/in "
                "(or reboot); check with: groups; ls -l %s", e, port)
        except Exception as e:
            log.warning("motors unavailable (%s), simulation mode", e)

    def _reader_loop(self):
        while not self._stop_event.is_set() and self.ser is not None:
            try:
                line = self.ser.readline()
            except Exception as e:
                log.debug("ESP32 feedback read error: %s", e)
                break
            if not line:
                continue
            feedback = parse_odom(line)
            if feedback is not None and self.on_feedback is not None:
                self.on_feedback(feedback)

    def send(self, data: bytes):
        if self.ser is None:
            log.info("sim motor: %s", data.decode().strip())
            return
        with self._write_lock:
            # ERIC: byte-by-byte with 1ms delay, JetPack UART workaround.
            for b in data:
                self.ser.write(bytes([b]))
                time.sleep(0.001)

    def drive(self, linear_x, angular_z):
        left, right = track_speeds(linear_x, angular_z)
        self.send(motor_command(left, right))

    def stop(self):
        self.send(STOP_COMMAND)

    def close(self):
        self._stop_event.set()
        if self.ser is not None:
            try:
                self.ser.close()
            except Exception:
                pass
            self.ser = None


if rclpy:

    class MotorBridge(Node):
        def __init__(self):
            super().__init__("motor_bridge")
            self.declare_parameter("port", SERIAL_PORT)
            self.declare_parameter("baud", SERIAL_BAUD)
            self.declare_parameter("wheel_base_m", float(WHEEL_BASE_M))
            self.declare_parameter("odom_sign", float(ODOM_SIGN))
            self.declare_parameter("odom_frame", "odom")
            self.declare_parameter("base_frame", "base_link")
            p = lambda name: self.get_parameter(name).value
            self.odom_frame = str(p("odom_frame"))
            self.base_frame = str(p("base_frame"))
            self.integrator = OdomIntegrator(
                wheel_base_m=float(p("wheel_base_m")),
                odom_sign=float(p("odom_sign")))
            self.pose_lock = threading.Lock()
            self.pub_odom = self.create_publisher(Odometry, "/odom", 10)
            self.tf_broadcaster = TransformBroadcaster(self)
            self.link = MotorLink(str(p("port")), int(p("baud")),
                                  on_feedback=self._on_feedback)
            self.create_subscription(Twist, "cmd_vel_safe",
                                     self.on_cmd, 10)
            # Pan-tilt servo etc: this node is the only UART opener,
            # other nodes ask here instead of opening /dev/ttyTHS1.
            self.create_subscription(String, "esp32_cmd",
                                     self.on_esp32_cmd, 10)
            self.create_timer(0.05, self._publish_odom)

        def _on_feedback(self, feedback):
            with self.pose_lock:
                self.integrator.update(
                    feedback.left_m_s, feedback.right_m_s)

        def _publish_odom(self):
            with self.pose_lock:
                pose = self.integrator.pose
                x, y, theta = pose.x, pose.y, pose.theta
                linear, angular = pose.linear, pose.angular
            stamp = self.get_clock().now().to_msg()
            qz = math.sin(theta / 2.0)
            qw = math.cos(theta / 2.0)
            msg = Odometry()
            msg.header.stamp = stamp
            msg.header.frame_id = self.odom_frame
            msg.child_frame_id = self.base_frame
            msg.pose.pose.position.x = x
            msg.pose.pose.position.y = y
            msg.pose.pose.orientation.z = qz
            msg.pose.pose.orientation.w = qw
            msg.twist.twist.linear.x = linear
            msg.twist.twist.angular.z = angular
            self.pub_odom.publish(msg)

            transform = TransformStamped()
            transform.header.stamp = stamp
            transform.header.frame_id = self.odom_frame
            transform.child_frame_id = self.base_frame
            transform.transform.translation.x = x
            transform.transform.translation.y = y
            transform.transform.rotation.z = qz
            transform.transform.rotation.w = qw
            self.tf_broadcaster.sendTransform(transform)

        def on_cmd(self, msg):
            self.link.drive(msg.linear.x, msg.angular.z)

        def on_esp32_cmd(self, msg):
            data = forwardable_esp32_cmd(msg.data)
            if data is None:
                self.get_logger().warning(
                    f"esp32_cmd rejected (not forwardable): {msg.data[:80]}")
                return
            self.link.send(data)

        def destroy_node(self):
            self.link.close()
            return super().destroy_node()


def main():
    rclpy.init()
    node = MotorBridge()
    try:
        rclpy.spin(node)
    except KeyboardInterrupt:
        pass
    finally:
        node.destroy_node()
        if rclpy.ok():
            rclpy.shutdown()
