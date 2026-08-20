from app.models.blur_region import BlurRegion


def _piecewise_expr(keyframes: list[dict], field: str) -> str:
    """Sinh biểu thức ffmpeg dạng nested if(lt(t,T), value, ...) cho nội suy tuyến tính, clamp 2 đầu.
    field chỉ dùng cho 'x' hoặc 'y' (w/h lấy cố định từ keyframe đầu — xem lưu ý #2, phase-4 doc)."""
    kfs = sorted(keyframes, key=lambda k: k["timestamp"])
    if len(kfs) == 1:
        return str(kfs[0][field])

    expr = str(kfs[-1][field])
    for a, b in zip(reversed(kfs[:-1]), reversed(kfs[1:])):
        t0, t1, v0, v1 = a["timestamp"], b["timestamp"], a[field], b[field]
        lerp = f"({v0}+({v1}-{v0})*(t-{t0})/{t1 - t0})"
        expr = f"if(lt(t,{t1}),{lerp},{expr})"
    return f"if(lt(t,{kfs[0]['timestamp']}),{kfs[0][field]},{expr})"


def build_blur_filter_complex(regions: list[BlurRegion], blur_strength: int = 20) -> str:
    """regions: list các BlurRegion model (đã có keyframes_json, start/end_time_seconds).
    Trả về chuỗi filter_complex dùng cho `ffmpeg -filter_complex "<...>" -map "[vout]"`."""
    if not regions:
        return ""

    parts = []
    current_label = "0:v"
    for i, region in enumerate(regions):
        kfs = sorted(region.keyframes_json, key=lambda k: k["timestamp"])
        w0, h0 = kfs[0]["w"], kfs[0]["h"]
        x_expr = _piecewise_expr(kfs, "x")
        y_expr = _piecewise_expr(kfs, "y")
        main_label, branch_label = f"main{i}", f"branch{i}"
        blurred_label, out_label = f"blurred{i}", f"out{i}"

        parts.append(f"[{current_label}]split=2[{main_label}][{branch_label}]")
        # boxblur radius must be < min(w,h)/2; cap to avoid ffmpeg error on small regions
        safe_blur = max(1, min(blur_strength, min(w0, h0) // 2 - 1))
        parts.append(
            f"[{branch_label}]crop=w={w0}:h={h0}:x='{x_expr}':y='{y_expr}',"
            f"boxblur={safe_blur}:2[{blurred_label}]"
        )
        parts.append(
            f"[{main_label}][{blurred_label}]overlay=x='{x_expr}':y='{y_expr}':"
            f"enable='between(t,{region.start_time_seconds},{region.end_time_seconds})'[{out_label}]"
        )
        current_label = out_label

    parts[-1] = parts[-1].replace(f"[{current_label}]", "[vout]")
    return ";".join(parts)
