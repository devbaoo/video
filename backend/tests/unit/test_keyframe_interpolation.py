from app.video.keyframe import BoxRegion, interpolate_region


def test_two_keyframes_midpoint_linear():
    keyframes = [
        {"timestamp": 1.0, "x": 100.0, "y": 0.0, "w": 50.0, "h": 50.0},
        {"timestamp": 3.0, "x": 300.0, "y": 0.0, "w": 50.0, "h": 50.0},
    ]

    result = interpolate_region(keyframes, 2.0)

    assert result == BoxRegion(x=200.0, y=0.0, w=50.0, h=50.0)


def test_before_first_keyframe_clamps_to_first():
    keyframes = [
        {"timestamp": 1.0, "x": 100.0, "y": 0.0, "w": 50.0, "h": 50.0},
        {"timestamp": 3.0, "x": 300.0, "y": 0.0, "w": 50.0, "h": 50.0},
    ]

    result = interpolate_region(keyframes, 0.5)

    assert result == BoxRegion(x=100.0, y=0.0, w=50.0, h=50.0)


def test_after_last_keyframe_clamps_to_last():
    keyframes = [
        {"timestamp": 1.0, "x": 100.0, "y": 0.0, "w": 50.0, "h": 50.0},
        {"timestamp": 3.0, "x": 300.0, "y": 0.0, "w": 50.0, "h": 50.0},
    ]

    result = interpolate_region(keyframes, 5.0)

    assert result == BoxRegion(x=300.0, y=0.0, w=50.0, h=50.0)


def test_three_keyframes_picks_correct_segment():
    keyframes = [
        {"timestamp": 0.0, "x": 0.0, "y": 0.0, "w": 10.0, "h": 10.0},
        {"timestamp": 2.0, "x": 100.0, "y": 0.0, "w": 10.0, "h": 10.0},
        {"timestamp": 4.0, "x": 300.0, "y": 0.0, "w": 10.0, "h": 10.0},
    ]

    # t=3.0 nằm giữa đoạn [2.0, 4.0] — phải nội suy giữa keyframe 2 và 3, không lọt sang đoạn [0.0, 2.0]
    result = interpolate_region(keyframes, 3.0)

    assert result == BoxRegion(x=200.0, y=0.0, w=10.0, h=10.0)


def test_empty_keyframes_returns_none():
    assert interpolate_region([], 1.0) is None
