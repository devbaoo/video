from dataclasses import dataclass


@dataclass
class BoxRegion:
    x: float
    y: float
    w: float
    h: float


def interpolate_region(keyframes: list[dict], t: float) -> BoxRegion | None:
    """Nội suy tuyến tính vị trí (x, y) tại thời điểm t giữa các keyframe, clamp 2 đầu.
    w/h KHÔNG nội suy — lấy cố định từ keyframe đầu tiên (xem lưu ý kỹ thuật #2, phase-4 doc)."""
    if not keyframes:
        return None

    kfs = sorted(keyframes, key=lambda k: k["timestamp"])
    if t <= kfs[0]["timestamp"]:
        k = kfs[0]
        return BoxRegion(k["x"], k["y"], k["w"], k["h"])
    if t >= kfs[-1]["timestamp"]:
        k = kfs[-1]
        return BoxRegion(k["x"], k["y"], k["w"], k["h"])

    for a, b in zip(kfs, kfs[1:]):
        if a["timestamp"] <= t <= b["timestamp"]:
            ratio = (t - a["timestamp"]) / (b["timestamp"] - a["timestamp"])
            return BoxRegion(
                x=a["x"] + (b["x"] - a["x"]) * ratio,
                y=a["y"] + (b["y"] - a["y"]) * ratio,
                w=a["w"],
                h=a["h"],
            )

    raise AssertionError("unreachable — kfs đã sort và t đã check trong range")
