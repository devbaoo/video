from app.models.blur_region import BlurRegion
from app.video.blur_filter_builder import _piecewise_expr, build_blur_filter_complex


def test_piecewise_expr_matches_exact_expected_string():
    keyframes = [
        {"timestamp": 1.0, "x": 100.0},
        {"timestamp": 2.0, "x": 150.0},
        {"timestamp": 3.0, "x": 300.0},
    ]

    expr = _piecewise_expr(keyframes, "x")

    expected = (
        "if(lt(t,1.0),100.0,"
        "if(lt(t,2.0),(100.0+(150.0-100.0)*(t-1.0)/1.0),"
        "if(lt(t,3.0),(150.0+(300.0-150.0)*(t-2.0)/1.0),300.0)))"
    )
    assert expr == expected


def test_piecewise_expr_single_keyframe_returns_constant():
    keyframes = [{"timestamp": 1.0, "x": 42.0}]

    assert _piecewise_expr(keyframes, "x") == "42.0"


def test_single_region_two_keyframes_filter_shape():
    region = BlurRegion(
        keyframes_json=[
            {"timestamp": 0.0, "x": 10.0, "y": 20.0, "w": 50.0, "h": 60.0},
            {"timestamp": 2.0, "x": 30.0, "y": 40.0, "w": 50.0, "h": 60.0},
        ],
        start_time_seconds=0.0,
        end_time_seconds=2.0,
    )

    result = build_blur_filter_complex([region])

    assert "crop=w=50.0:h=60.0:x=" in result
    assert "boxblur=20:2" in result
    assert "overlay=x=" in result
    assert "enable='between(t,0.0,2.0)'" in result
    assert result.endswith("[vout]")


def test_two_regions_chain_via_intermediate_label():
    region_a = BlurRegion(
        keyframes_json=[
            {"timestamp": 0.0, "x": 10.0, "y": 20.0, "w": 50.0, "h": 60.0},
            {"timestamp": 2.0, "x": 30.0, "y": 40.0, "w": 50.0, "h": 60.0},
        ],
        start_time_seconds=0.0,
        end_time_seconds=2.0,
    )
    region_b = BlurRegion(
        keyframes_json=[
            {"timestamp": 1.0, "x": 5.0, "y": 5.0, "w": 20.0, "h": 20.0},
            {"timestamp": 3.0, "x": 15.0, "y": 15.0, "w": 20.0, "h": 20.0},
        ],
        start_time_seconds=1.0,
        end_time_seconds=3.0,
    )

    result = build_blur_filter_complex([region_a, region_b])

    assert result.count("split=2") == 2
    assert "[0:v]split=2[main0][branch0]" in result
    assert "[out0]split=2[main1][branch1]" in result
    assert result.endswith("[vout]")


def test_empty_regions_returns_empty_string():
    assert build_blur_filter_complex([]) == ""
