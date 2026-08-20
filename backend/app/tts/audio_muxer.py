import logging
from pathlib import Path
from typing import TYPE_CHECKING, Literal

from app.core.config import get_settings
from app.core.media_probe import probe_video_metadata
from app.video.ffmpeg_runner import run_ffmpeg

if TYPE_CHECKING:
    from app.tts.sync_adjuster import LineSyncResult

logger = logging.getLogger(__name__)

MIN_INTER_SENTENCE_GAP = 0.0   # allow back-to-back (no forced gap)
FADE_OUT_DURATION = 0.08       # 80ms micro-fade to avoid hard digital click
HARD_TRIM_MARGIN = 0.30        # only trim if TTS runs >300ms past next line start


def resolve_collisions(
    sync_results: list["LineSyncResult"], speed_factor: float = 1.0
) -> list["LineSyncResult"]:
    """Only hard-trim when TTS runs more than HARD_TRIM_MARGIN past the next line's start.

    Small overlaps are acceptable — finishing a sentence naturally sounds better
    than a mid-word cutoff. Only trim when overlap is severe (> 300ms).
    """
    if len(sync_results) <= 1:
        return sync_results
    ordered = sorted(sync_results, key=lambda r: r.actual_start)
    for i in range(len(ordered) - 1):
        curr = ordered[i]
        nxt = ordered[i + 1]
        curr_adjusted_start = curr.actual_start / speed_factor
        nxt_adjusted_start = nxt.actual_start / speed_factor
        curr_end = curr_adjusted_start + curr.duration_seconds
        # Only trim when TTS extends >300ms past the next line's start
        hard_cutoff = nxt_adjusted_start + HARD_TRIM_MARGIN
        if curr_end > hard_cutoff:
            trimmed_dur = max(0.3, nxt_adjusted_start - curr_adjusted_start)
            curr.duration_seconds = trimmed_dur
    return ordered


def build_narration_filter_complex(
    sync_results: list["LineSyncResult"], speed_factor: float = 1.0
) -> str:
    """Build filter_complex for narration track placement.

    Adjusts adelay by speed_factor so narration syncs with slowed video.
    """
    n = len(sync_results)
    parts = []
    for i, r in enumerate(sync_results):
        adjusted_start = r.actual_start / speed_factor
        delay_ms = int(adjusted_start * 1000)
        fade_start = max(0, r.duration_seconds - FADE_OUT_DURATION)
        parts.append(
            f"[{i}:a]atrim=end={r.duration_seconds:.3f},"
            f"afade=t=out:st={fade_start:.3f}:d={FADE_OUT_DURATION},"
            f"adelay={delay_ms}|{delay_ms}[a{i}]"
        )
    mix_inputs = "".join(f"[a{i}]" for i in range(n))
    parts.append(
        f"{mix_inputs}amix=inputs={n}:duration=longest:dropout_transition=0:normalize=0,"
        f"dynaudnorm=f=500:g=15:p=0.9:m=10,"
        f"asoftclip=type=hard:threshold=0.95[narration]"
    )
    return ";".join(parts)


def build_narration_track(
    sync_results: list["LineSyncResult"],
    total_duration_seconds: float,
    dest_path: Path,
    speed_factor: float = 1.0,
) -> Path:
    """Combine all synced audio lines into one narration track.

    total_duration_seconds should be the ADJUSTED duration (original / speed_factor).
    """
    inputs: list[str] = []
    for r in sync_results:
        inputs += ["-i", str(r.audio_path)]
    filter_complex = build_narration_filter_complex(sync_results, speed_factor)
    adjusted_duration = total_duration_seconds / speed_factor
    cmd = [
        *inputs,
        "-filter_complex", filter_complex,
        "-map", "[narration]",
        "-t", str(adjusted_duration),
        "-acodec", "pcm_f32le",
        str(dest_path),
    ]
    run_ffmpeg(cmd, total_duration_seconds=adjusted_duration)
    return dest_path


def _demucs_remove_vocals(audio_path: Path, output_path: Path) -> None:
    """Remove vocals from audio using Demucs htdemucs model."""
    import torch
    import torchaudio
    from demucs.apply import apply_model as demucs_apply
    from demucs.pretrained import get_model

    logger.info("Demucs: loading htdemucs model...")
    model = get_model("htdemucs")
    model.eval()

    wav, sr = torchaudio.load(str(audio_path))
    if sr != model.samplerate:
        wav = torchaudio.functional.resample(wav, sr, model.samplerate)
    if wav.shape[0] == 1:
        wav = wav.expand(2, -1).clone()
    elif wav.shape[0] > 2:
        wav = wav[:2]

    ref = wav.mean(0)
    wav = wav - ref.mean()
    wav = wav / (ref.std() + 1e-8)

    duration = wav.shape[1] / model.samplerate
    logger.info(f"Demucs: separating {audio_path.name} ({duration:.1f}s)...")
    with torch.no_grad():
        sources = demucs_apply(model, wav.unsqueeze(0), device="cpu", progress=True)[0]

    sources = sources * (ref.std() + 1e-8) + ref.mean()

    vocals_idx = list(model.sources).index("vocals")
    no_vocals = torch.stack(
        [sources[i] for i in range(len(model.sources)) if i != vocals_idx]
    ).sum(0)

    torchaudio.save(str(output_path), no_vocals, model.samplerate)
    logger.info(f"Demucs: background saved to {output_path.name}")


def mix_with_background(
    video_path: Path,
    narration_path: Path,
    mode: Literal["keep_low", "mute", "vocal_remove"],
    dest_path: Path,
    video_speed_factor: float = 1.0,
) -> Path:
    """Mix narration with video, applying video speed adjustment if needed.

    video_speed_factor < 1.0 means video plays slower (more time for narration).
    Background audio (game sounds) is also slowed to match."""
    total_duration = probe_video_metadata(video_path).duration_seconds
    new_duration = total_duration / video_speed_factor if video_speed_factor < 1.0 else total_duration

    # Build video filter for speed adjustment
    vf_parts = []
    af_speed_parts = []
    if video_speed_factor < 1.0:
        pts_factor = 1.0 / video_speed_factor
        vf_parts.append(f"setpts={pts_factor:.4f}*PTS")
        af_speed_parts.append(f"atempo={video_speed_factor:.4f}")

    if mode == "mute":
        cmd = [
            "-i", str(video_path), "-i", str(narration_path),
            "-map", "0:v", "-map", "1:a",
        ]
        if vf_parts:
            cmd += ["-vf", ",".join(vf_parts)]
        cmd += ["-c:v", "copy" if not vf_parts else "libx264", str(dest_path)]
        run_ffmpeg(cmd, total_duration_seconds=new_duration)

    elif mode == "vocal_remove":
        raw_audio = dest_path.parent / "_tmp_demucs_in.wav"
        bg_audio = dest_path.parent / "_tmp_demucs_bg.wav"
        try:
            run_ffmpeg(
                ["-i", str(video_path), "-vn", "-ar", "44100", "-ac", "2", str(raw_audio)],
                total_duration_seconds=total_duration,
            )
            _demucs_remove_vocals(raw_audio, bg_audio)

            # Build filter: slow bg if needed, then mix with narration
            bg_filter = "[1:a]"
            if af_speed_parts:
                bg_filter = f"[1:a]{','.join(af_speed_parts)}[bg_slowed];[bg_slowed]"
                filter_complex = (
                    f"[1:a]{','.join(af_speed_parts)}[bg_slowed];"
                    f"[bg_slowed]volume=1.0[bg];"
                    f"[2:a]aresample=44100,pan=stereo|c0=c0|c1=c0[narr];"
                    f"[bg][narr]amix=inputs=2:duration=shortest:dropout_transition=2:normalize=0[premix];"
                    f"[premix]asoftclip=type=hard:threshold=0.8[aout]"
                )
            else:
                filter_complex = (
                    "[1:a]volume=1.0[bg];"
                    "[2:a]aresample=44100,pan=stereo|c0=c0|c1=c0[narr];"
                    "[bg][narr]amix=inputs=2:duration=shortest:dropout_transition=2:normalize=0[premix];"
                    "[premix]asoftclip=type=hard:threshold=0.8[aout]"
                )

            cmd = [
                "-i", str(video_path),
                "-i", str(bg_audio),
                "-i", str(narration_path),
                "-filter_complex", filter_complex,
                "-map", "0:v", "-map", "[aout]",
            ]
            if vf_parts:
                cmd += ["-vf", ",".join(vf_parts)]
                cmd += ["-c:v", "libx264", "-preset", "medium"]
            else:
                cmd += ["-c:v", "copy"]
            cmd += ["-b:a", "192k", str(dest_path)]
            run_ffmpeg(cmd, total_duration_seconds=new_duration)
        finally:
            raw_audio.unlink(missing_ok=True)
            bg_audio.unlink(missing_ok=True)

    else:  # keep_low
        bg_volume = get_settings().narration_background_volume
        bg_af = f"[0:a]volume={bg_volume}"
        if af_speed_parts:
            bg_af += f",{','.join(af_speed_parts)}"
        filter_complex = (
            f"{bg_af},aresample=44100[bg];"
            f"[1:a]aresample=44100,pan=stereo|c0=c0|c1=c0[narr];"
            f"[bg][narr]amix=inputs=2:duration=shortest:dropout_transition=2:normalize=0[premix];"
            f"[premix]asoftclip=type=hard:threshold=0.8[aout]"
        )
        cmd = [
            "-i", str(video_path), "-i", str(narration_path),
            "-filter_complex", filter_complex,
            "-map", "0:v", "-map", "[aout]",
        ]
        if vf_parts:
            cmd += ["-vf", ",".join(vf_parts)]
            cmd += ["-c:v", "libx264", "-preset", "medium"]
        else:
            cmd += ["-c:v", "copy"]
        cmd += ["-b:a", "192k", str(dest_path)]
        run_ffmpeg(cmd, total_duration_seconds=new_duration)

    return dest_path
