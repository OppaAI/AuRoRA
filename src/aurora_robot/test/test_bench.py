from aurora_robot.bench import CHECKLIST, run
from aurora_robot.motor_core import STOP_COMMAND
from aurora_robot.odom import parse_odom

def test_odom_parse():
    o = parse_odom('{"T":1001,"L":0.1,"R":-0.2}')
    assert (o.left_m_s, o.right_m_s) == (0.1, -0.2)
    assert parse_odom('{"T":1}') is None
    assert parse_odom(b'junk') is None

def test_bench_sim_estop_first_and_last():
    sent = run(None, live=False, sleep=lambda s: None)
    assert sent[0] == STOP_COMMAND and sent[-1] == STOP_COMMAND
    assert len(sent) == 9

def test_checklist_wheels_off_ground():
    assert any("off ground" in c for c in CHECKLIST)
