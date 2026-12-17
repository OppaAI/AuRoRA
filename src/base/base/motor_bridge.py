"""cmd_vel_safe -> ERIC UART JSON to ESP32. Stub, TODO bench verify.

One process owns /dev/ttyTHS1 (ERIC lesson). Simulation mode when
the port is missing: logs commands, drives nothing.
"""
import logging

try:
    import rclpy
    from rclpy.node import Node
    from geometry_msgs.msg import Twist
    from std_msgs.msg import String
except ImportError:
    rclpy = None

from .motor_core import (STOP_COMMAND, forwardable_esp32_cmd,
                         motor_command, track_speeds)

log = logging.getLogger("aurora.motor_bridge")
SERIAL_PORT = "/dev/ttyTHS1"
SERIAL_BAUD = 115200


class MotorLink:
    def __init__(self, port=SERIAL_PORT, baud=SERIAL_BAUD):
        self.ser = None
        try:
            import serial
            self.ser = serial.Serial(port, baud, timeout=1)
        except PermissionError as e:
            log.warning(
                "motors unavailable (%s), simulation mode. Fix: "
                "sudo usermod -aG dialout $USER, then log out/in "
                "(or reboot); check with: groups; ls -l %s", e, port)
        except Exception as e:
            log.warning("motors unavailable (%s), simulation mode", e)

    def send(self, data: bytes):
        if self.ser is None:
            log.info("sim motor: %s", data.decode().strip())
            return
        # ERIC: byte-by-byte with 1ms delay, JetPack UART workaround.
        # TODO verify still needed on current JetPack.
        import time
        for b in data:
            self.ser.write(bytes([b]))
            time.sleep(0.001)

    def drive(self, linear_x, angular_z):
        left, right = track_speeds(linear_x, angular_z)
        self.send(motor_command(left, right))

    def stop(self):
        self.send(STOP_COMMAND)


if rclpy:

    class MotorBridge(Node):
        def __init__(self):
            super().__init__("motor_bridge")
            self.link = MotorLink()
            self.create_subscription(Twist, "cmd_vel_safe",
                                     self.on_cmd, 10)
            # Pan-tilt servo etc: this node is the only UART opener,
            # other nodes ask here instead of opening /dev/ttyTHS1.
            self.create_subscription(String, "esp32_cmd",
                                     self.on_esp32_cmd, 10)

        def on_cmd(self, msg):
            self.link.drive(msg.linear.x, msg.angular.z)

        def on_esp32_cmd(self, msg):
            data = forwardable_esp32_cmd(msg.data)
            if data is None:
                self.get_logger().warning(
                    f"esp32_cmd rejected (not forwardable): {msg.data[:80]}")
                return
            self.link.send(data)


def main():
    rclpy.init()
    rclpy.spin(MotorBridge())
    rclpy.shutdown()
