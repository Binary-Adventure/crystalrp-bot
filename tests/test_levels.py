from bot import levels


def test_curve_boundaries():
    assert levels.level_for_xp(0) == 0
    assert levels.level_for_xp(levels.xp_for_level(0) - 1) == 0
    assert levels.level_for_xp(levels.xp_for_level(0)) == 1


def test_curve_is_monotonic():
    previous = 0
    for xp in range(0, 5000, 25):
        current = levels.level_for_xp(xp)
        assert current >= previous
        previous = current


def test_progress_inside_level():
    xp = levels.xp_for_total_level(2) + 50
    level, inside, needed = levels.level_progress(xp)
    assert level == 2
    assert inside == 50
    assert needed == levels.xp_for_level(2)


def test_total_level_matches_walk():
    assert levels.xp_for_total_level(0) == 0
    assert levels.xp_for_total_level(1) == levels.xp_for_level(0)
    assert levels.xp_for_total_level(3) == sum(levels.xp_for_level(i) for i in range(3))
