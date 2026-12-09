from app.services.xp import level_from_xp


def test_level_curve():
    assert level_from_xp(0)["level"] == 1
    assert level_from_xp(99)["level"] == 1
    assert level_from_xp(100)["level"] == 2
    assert level_from_xp(224)["level"] == 2
    assert level_from_xp(225)["level"] == 3
    info = level_from_xp(150)
    assert info["level_floor_xp"] == 100 and info["next_level_xp"] == 225
    assert 0 < info["progress"] < 1


def test_custom_curve():
    assert level_from_xp(50, base=50, growth=1.0)["level"] == 2
    assert level_from_xp(500, base=50, growth=1.0)["level"] == 11
