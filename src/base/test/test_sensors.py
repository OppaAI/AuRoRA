from base.sensors_core import SensorState, person_or_cat
def test_scan_nearest_and_stale():
    s=SensorState(); s.update_scan([2.0,float('inf'),0.4,0.0],now=100.0)
    assert s.nearest_m==0.4 and s.fresh(now=100.4) and not s.fresh(now=101.0)
def test_person_cat():
    d=[{"label":"person","confidence":0.9},{"label":"chair","confidence":0.99},{"label":"cat","confidence":0.4}]
    assert len(person_or_cat(d))==1
def test_sensors_yaml_is_ros_params():
    import os
    import yaml
    here = os.path.dirname(os.path.abspath(__file__))
    path = os.path.join(here, "..", "config", "sensors.yaml")
    with open(path) as f:
        cfg = yaml.safe_load(f)
    params = cfg["sensors_node"]["ros__parameters"]
    assert params["scan_topic"] == "/scan"
    assert params["max_sensor_age_s"] == 0.5
