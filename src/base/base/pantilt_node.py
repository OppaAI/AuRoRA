"""Pan-tilt look-around. Never opens the UART itself.

Publishes servo JSON on esp32_cmd; motor_bridge (sole /dev/ttyTHS1
owner, ERIC lesson) forwards allowed commands. Subscribes:
  pantilt_cmd  geometry_msgs/Vector3  x=pan deg, y=tilt deg
  look_around  std_msgs/Bool          true starts sweep
  joy          sensor_msgs/Joy        right stick + R3 centre
Publishes pantilt_state Vector3 (x=pan, y=tilt) so reasoner frames
can be labelled with look direction.
Joy indices are parameters, TODO verify on Jetson (ros2 topic echo /joy).
"""
import time

from .pantilt_core import CENTRE, clamp_pantilt, joy_step, pantilt_command, sweep_sequence

try:
    import rclpy
    from rclpy.node import Node
    from geometry_msgs.msg import Vector3
    from sensor_msgs.msg import Joy
    from std_msgs.msg import Bool, String
except ImportError:
    rclpy = None

if rclpy:
    class PantiltNode(Node):
        def __init__(self):
            super().__init__("pantilt_node")
            self.declare_parameter("sweep_pan_deg", 60)
            self.declare_parameter("sweep_tilt_deg", 0)
            self.declare_parameter("sweep_dwell_s", 1.5)
            self.declare_parameter("joy_axis_pan", 2)    # TODO verify
            self.declare_parameter("joy_axis_tilt", 3)   # TODO verify
            self.declare_parameter("joy_button_centre", 2)  # R3, TODO verify
            self.pan, self.tilt = CENTRE
            self._sweep = []          # [(pan, tilt, dwell), ...]
            self._sweep_until = 0.0
            self.pub_cmd = self.create_publisher(String, "esp32_cmd", 10)
            self.pub_state = self.create_publisher(Vector3, "pantilt_state", 10)
            self.create_subscription(Vector3, "pantilt_cmd", self.on_cmd, 10)
            self.create_subscription(Bool, "look_around", self.on_look, 10)
            self.create_subscription(Joy, "joy", self.on_joy, 10)
            self.create_timer(0.1, self.tick)
            self._publish_state()

        def _move(self, pan, tilt):
            self.pan, self.tilt = clamp_pantilt(pan, tilt)
            cmd = pantilt_command(self.pan, self.tilt).decode().strip()
            self.pub_cmd.publish(String(data=cmd))
            self._publish_state()

        def _publish_state(self):
            self.pub_state.publish(Vector3(x=float(self.pan),
                                           y=float(self.tilt), z=0.0))

        def on_cmd(self, msg):
            self._sweep = []
            self._move(msg.x, msg.y)

        def on_look(self, msg):
            if msg.data:
                self._sweep = sweep_sequence(
                    self.get_parameter("sweep_pan_deg").value,
                    self.get_parameter("sweep_tilt_deg").value,
                    self.get_parameter("sweep_dwell_s").value)
                self._sweep_until = 0.0

        def on_joy(self, msg):
            btn = self.get_parameter("joy_button_centre").value
            if btn < len(msg.buttons) and msg.buttons[btn]:
                self._sweep = []
                self._move(*CENTRE)
                return
            ax = self.get_parameter("joy_axis_pan").value
            ay = self.get_parameter("joy_axis_tilt").value
            if ax < len(msg.axes) and ay < len(msg.axes):
                pan, tilt = joy_step(self.pan, self.tilt,
                                     msg.axes[ax], msg.axes[ay])
                if (pan, tilt) != (self.pan, self.tilt):
                    self._sweep = []
                    self._move(pan, tilt)

        def tick(self):
            if self._sweep and time.monotonic() >= self._sweep_until:
                pan, tilt, dwell = self._sweep.pop(0)
                self._move(pan, tilt)
                self._sweep_until = time.monotonic() + dwell


def main():
    rclpy.init()
    rclpy.spin(PantiltNode())
    rclpy.shutdown()
