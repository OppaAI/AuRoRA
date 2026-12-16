from aurora_robot.sensors_core import SensorState, person_or_cat
def test_scan_nearest_and_stale():
    s=SensorState(); s.update_scan([2.0,float('inf'),0.4,0.0],now=100.0)
    assert s.nearest_m==0.4 and s.fresh(now=100.4) and not s.fresh(now=101.0)
def test_person_cat():
    d=[{"label":"person","confidence":0.9},{"label":"chair","confidence":0.99},{"label":"cat","confidence":0.4}]
    assert len(person_or_cat(d))==1
