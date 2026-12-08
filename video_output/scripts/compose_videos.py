"""Zero-drift video + voiceover + ASS subtitle compositor for DTHub tutorials.

Reads audio_manifest.json and per-variant raw_timestamps.json, maps each
voiceover cue to its trimmed sync_anchor without overlap, mixes WAV tracks
via FFmpeg adelay+amix, generates UTF-8-BOM ASS banners and dynamic colored
subtitles, and renders 1920x1080 landscape and 1080x1920 portrait MP4s.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import wave
from dataclasses import dataclass
from pathlib import Path
from typing import Any


VIDEO_OUTPUT_DIR = Path(__file__).resolve().parent.parent
REPO_ROOT = VIDEO_OUTPUT_DIR.parent
AUDIO_MANIFEST_PATH = VIDEO_OUTPUT_DIR / "audio" / "audio_manifest.json"

ASS_TAG_RE = re.compile(r"\{[^}]*\}")


@dataclass(frozen=True)
class VariantConfig:
    """Configuration for a landscape or portrait output render."""

    name: str
    raw_dir: Path
    default_raw_candidates: tuple[str, ...]
    output_mp4: Path
    output_ass: Path
    output_json: Path
    play_res_x: int
    play_res_y: int
    banner_margin_v: int
    banner_font_size: int
    sub_margin_v: int
    sub_margin_l: int
    sub_margin_r: int
    sub_font_size: int
    max_chars_per_line: int
    is_portrait: bool


VARIANTS: dict[str, VariantConfig] = {
    "landscape": VariantConfig(
        name="landscape",
        raw_dir=VIDEO_OUTPUT_DIR / "raw_landscape",
        default_raw_candidates=("raw_1920x1080.webm", "raw_1920x1080.mp4"),
        output_mp4=VIDEO_OUTPUT_DIR / "dth206_huong_dan_voice_text.mp4",
        output_ass=VIDEO_OUTPUT_DIR / "dth206_huong_dan_voice_text.ass",
        output_json=VIDEO_OUTPUT_DIR / "step_timestamps.json",
        play_res_x=1920,
        play_res_y=1080,
        banner_margin_v=22,
        banner_font_size=34,
        sub_margin_v=52,
        sub_margin_l=140,
        sub_margin_r=140,
        sub_font_size=52,
        max_chars_per_line=52,
        is_portrait=False,
    ),
    "portrait": VariantConfig(
        name="portrait",
        raw_dir=VIDEO_OUTPUT_DIR / "raw_portrait",
        default_raw_candidates=("raw_portrait.webm", "raw_portrait.mp4"),
        output_mp4=VIDEO_OUTPUT_DIR / "dth206_huong_dan_voice_text_doc.mp4",
        output_ass=VIDEO_OUTPUT_DIR / "dth206_huong_dan_voice_text_doc.ass",
        output_json=VIDEO_OUTPUT_DIR / "step_timestamps_doc.json",
        play_res_x=1080,
        play_res_y=1920,
        banner_margin_v=115,
        banner_font_size=36,
        sub_margin_v=290,
        sub_margin_l=56,
        sub_margin_r=110,
        sub_font_size=50,
        max_chars_per_line=34,
        is_portrait=True,
    ),
}


def load_json(path: Path) -> dict[str, Any]:
    """Load UTF-8 (with or without BOM) JSON file."""
    return json.loads(path.read_text(encoding="utf-8-sig"))


def resolve_binary(manifest: dict[str, Any], key: str, exe_name: str) -> str:
    """Resolve ffmpeg or ffprobe executable path from manifest, bin/, or PATH."""
    candidate = manifest.get(key)
    if candidate and Path(candidate).exists():
        return str(Path(candidate))

    local_bin = VIDEO_OUTPUT_DIR / "bin" / f"{exe_name}.exe"
    if local_bin.exists():
        return str(local_bin)

    found = shutil.which(exe_name)
    if found:
        return found

    raise FileNotFoundError(f"Could not locate {exe_name} executable.")


def resolve_path(raw_path: str | Path, base_dirs: list[Path]) -> Path:
    """Resolve a possibly-relative path across candidate base directories."""
    p = Path(raw_path)
    if p.is_absolute() and p.exists():
        return p
    for base in base_dirs:
        candidate = (base / p).resolve()
        if candidate.exists():
            return candidate
    raise FileNotFoundError(f"Path not found: {raw_path} (searched {base_dirs})")


def probe_media(ffprobe: str, media_path: Path) -> dict[str, Any]:
    """Run ffprobe and return parsed format + stream metadata."""
    cmd = [
        ffprobe,
        "-v",
        "quiet",
        "-print_format",
        "json",
        "-show_format",
        "-show_streams",
        str(media_path),
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, check=True)
    return json.loads(res.stdout)


def parse_duration(val: Any) -> float | None:
    """Safely parse a duration value (ignoring None or 'N/A')."""
    if val is None or val == "N/A":
        return None
    try:
        parsed = float(val)
        return parsed if parsed > 0 else None
    except (TypeError, ValueError):
        return None


def get_wav_duration(ffprobe: str, wav_path: Path) -> float:
    """Return exact WAV duration in seconds using wave stdlib with ffprobe fallback."""
    try:
        with wave.open(str(wav_path), "rb") as wf:
            frames = wf.getnframes()
            rate = wf.getframerate()
            if rate > 0:
                return frames / float(rate)
    except wave.Error:
        pass
    info = probe_media(ffprobe, wav_path)
    dur = parse_duration(info.get("format", {}).get("duration"))
    if dur is None:
        raise RuntimeError(f"Could not determine WAV duration for {wav_path}")
    return dur


def parse_fps(stream: dict[str, Any]) -> float:
    """Parse rational frame rate string such as '30/1'."""
    rate_str = stream.get("avg_frame_rate") or stream.get("r_frame_rate") or "0/1"
    if "/" in rate_str:
        num, den = rate_str.split("/", 1)
        den_f = float(den)
        return float(num) / den_f if den_f else 0.0
    return float(rate_str)


def format_ass_time(seconds: float) -> str:
    """Format seconds to ASS timestamp H:MM:SS.cc."""
    total_cs = max(0, round(seconds * 100))
    hours, rem = divmod(total_cs, 360000)
    minutes, rem = divmod(rem, 6000)
    secs, cs = divmod(rem, 100)
    return f"{hours}:{minutes:02d}:{secs:02d}.{cs:02d}"


def escape_filter_path(path_str: str) -> str:
    """Escape a path for FFmpeg libavfilter option strings."""
    return path_str.replace("\\", "/").replace(":", "\\:").replace("'", "\\'")


def extract_manifest_scenes_and_cues(
    manifest: dict[str, Any], ffprobe: str
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Normalize scene and cue lists from audio_manifest.json."""
    scenes: list[dict[str, Any]] = []
    cues: list[dict[str, Any]] = []

    raw_scenes = manifest.get("scenes", [])
    raw_cues = manifest.get("cues", [])

    if raw_scenes and not raw_cues:
        for idx, sc in enumerate(raw_scenes):
            scene_id = sc.get("scene_id") or sc.get("id") or f"scene_{idx + 1}"
            banner_text = sc.get("banner_text", "")
            scene_cues = sc.get("cues", [])
            anchor_names = [
                c.get("sync_anchor") for c in scene_cues if c.get("sync_anchor")
            ]
            scenes.append(
                {
                    "step_index": idx + 1,
                    "scene_id": scene_id,
                    "banner_text": banner_text,
                    "first_anchor": sc.get("first_anchor")
                    or (anchor_names[0] if anchor_names else None),
                }
            )
            for c in scene_cues:
                cues.append({**c, "scene_id": scene_id})
    else:
        for idx, sc in enumerate(raw_scenes):
            scene_id = sc.get("scene_id") or sc.get("id") or f"scene_{idx + 1}"
            scenes.append(
                {
                    "step_index": idx + 1,
                    "scene_id": scene_id,
                    "banner_text": sc.get("banner_text", ""),
                    "first_anchor": sc.get("first_anchor"),
                }
            )
        cues = [dict(c) for c in raw_cues]

    audio_dir = VIDEO_OUTPUT_DIR / "audio"
    for idx, cue in enumerate(cues):
        raw_wav = (
            cue.get("wav_path")
            or cue.get("file")
            or cue.get("audio_path")
            or cue.get("path")
        )
        if not raw_wav:
            raise KeyError(f"Cue #{idx + 1} missing audio file path: {cue}")
        wav_path = resolve_path(
            raw_wav, [REPO_ROOT, VIDEO_OUTPUT_DIR, audio_dir]
        )
        cue["wav_path"] = wav_path
        cue["duration_sec"] = get_wav_duration(ffprobe, wav_path)
        cue["pause_after_sec"] = float(cue.get("pause_after_sec", 0.3))
        cue["cue_index"] = idx + 1

    return scenes, cues


def normalize_anchors(raw_ts: dict[str, Any]) -> dict[str, dict[str, float]]:
    """Normalize anchor dictionary to {anchor_id: {start_sec, end_sec}}."""
    raw_anchors = raw_ts.get("anchors", {})
    anchors: dict[str, dict[str, float]] = {}

    if isinstance(raw_anchors, list):
        for item in raw_anchors:
            aid = item.get("id") or item.get("anchor") or item.get("name")
            if aid:
                anchors[aid] = {
                    "start_sec": float(item.get("start_sec", item.get("start", 0.0))),
                    "end_sec": float(item.get("end_sec", item.get("end", 0.0))),
                }
    elif isinstance(raw_anchors, dict):
        for aid, val in raw_anchors.items():
            if isinstance(val, (int, float)):
                anchors[aid] = {"start_sec": float(val), "end_sec": float(val)}
            else:
                anchors[aid] = {
                    "start_sec": float(val.get("start_sec", val.get("start", 0.0))),
                    "end_sec": float(val.get("end_sec", val.get("end", 0.0))),
                }
    return anchors


def normalize_raw_scenes(raw_ts: dict[str, Any]) -> dict[str, dict[str, float]]:
    """Extract optional scene start/end times from raw_timestamps.json."""
    raw_scenes = raw_ts.get("scenes", {})
    result: dict[str, dict[str, float]] = {}

    if isinstance(raw_scenes, list):
        for idx, sc in enumerate(raw_scenes):
            sid = sc.get("scene_id") or sc.get("id") or f"scene_{idx + 1}"
            result[sid] = {
                "start_sec": float(sc.get("start_sec", sc.get("start", 0.0))),
                "end_sec": float(sc.get("end_sec", sc.get("end", 0.0))),
            }
    elif isinstance(raw_scenes, dict):
        for sid, val in raw_scenes.items():
            if isinstance(val, dict):
                result[sid] = {
                    "start_sec": float(val.get("start_sec", val.get("start", 0.0))),
                    "end_sec": float(val.get("end_sec", val.get("end", 0.0))),
                }
    return result


def compute_zero_drift_schedule(
    cues: list[dict[str, Any]],
    anchors: dict[str, dict[str, float]],
    trim_start_sec: float,
) -> list[dict[str, Any]]:
    """Map every cue onto its trimmed sync_anchor without overlap."""
    scheduled: list[dict[str, Any]] = []
    prev_end = 0.0
    prev_pause = 0.0
    last_anchor_id: str | None = None

    for idx, cue in enumerate(cues):
        anchor_id = cue.get("sync_anchor") or last_anchor_id
        if not anchor_id or anchor_id not in anchors:
            raise KeyError(
                f"Cue #{idx + 1} references unknown sync_anchor={anchor_id!r}. "
                f"Available: {sorted(anchors)}"
            )
        last_anchor_id = anchor_id
        anchor_start_raw = anchors[anchor_id]["start_sec"]
        anchor_start_trimmed = max(0.0, anchor_start_raw - trim_start_sec)

        if idx == 0:
            cue_start = anchor_start_trimmed
        else:
            cue_start = max(anchor_start_trimmed, prev_end + prev_pause)

        cue_dur = float(cue["duration_sec"])
        cue_end = cue_start + cue_dur
        pause_after = float(cue["pause_after_sec"])

        scheduled.append(
            {
                "cue_index": cue["cue_index"],
                "scene_id": cue.get("scene_id", ""),
                "sync_anchor": anchor_id,
                "anchor_start_raw_sec": round(anchor_start_raw, 4),
                "anchor_start_trimmed_sec": round(anchor_start_trimmed, 4),
                "start_sec": round(cue_start, 4),
                "end_sec": round(cue_end, 4),
                "duration_sec": round(cue_dur, 4),
                "pause_after_sec": round(pause_after, 4),
                "display_text": cue.get("display_text") or cue.get("text") or "",
                "ass_styled_text": cue.get("ass_styled_text")
                or cue.get("ass_text")
                or cue.get("display_text")
                or cue.get("text")
                or "",
                "wav_path": str(cue["wav_path"]),
            }
        )
        prev_end = cue_end
        prev_pause = pause_after

    return scheduled


def build_step_timeline(
    scenes: list[dict[str, Any]],
    scheduled_cues: list[dict[str, Any]],
    raw_scenes: dict[str, dict[str, float]],
    anchors: dict[str, dict[str, float]],
    trim_start_sec: float,
    target_duration: float,
) -> list[dict[str, Any]]:
    """Build contiguous step banner timestamps spanning [0.0, target_duration]."""
    cues_by_scene: dict[str, list[dict[str, Any]]] = {}
    for c in scheduled_cues:
        cues_by_scene.setdefault(c["scene_id"], []).append(c)

    starts: list[float] = []
    for idx, sc in enumerate(scenes):
        sid = sc["scene_id"]
        if idx == 0:
            starts.append(0.0)
            continue

        sc_cues = cues_by_scene.get(sid, [])
        first_anchor = sc.get("first_anchor") or (
            sc_cues[0]["sync_anchor"] if sc_cues else None
        )
        if sid in raw_scenes:
            raw_start = max(0.0, raw_scenes[sid]["start_sec"] - trim_start_sec)
        elif first_anchor and first_anchor in anchors:
            raw_start = max(0.0, anchors[first_anchor]["start_sec"] - trim_start_sec)
        elif sc_cues:
            raw_start = sc_cues[0]["start_sec"]
        else:
            raw_start = starts[-1]

        # Ensure banner never lags behind the scene's first narration cue
        if sc_cues:
            raw_start = min(raw_start, sc_cues[0]["start_sec"])

        starts.append(max(starts[-1], raw_start))

    steps: list[dict[str, Any]] = []
    for idx, sc in enumerate(scenes):
        start_sec = starts[idx]
        end_sec = starts[idx + 1] if idx + 1 < len(starts) else target_duration
        end_sec = max(start_sec, end_sec)
        steps.append(
            {
                "step_index": sc["step_index"],
                "scene_id": sc["scene_id"],
                "banner_text": sc["banner_text"],
                "start_sec": round(start_sec, 4),
                "end_sec": round(end_sec, 4),
                "duration_sec": round(end_sec - start_sec, 4),
            }
        )
    return steps


def visible_text(ass_text: str) -> str:
    """Strip ASS override blocks and linebreaks to measure visible characters."""
    return ASS_TAG_RE.sub("", ass_text).replace("\\N", " ").replace("\n", " ").strip()


def split_ass_two_lines(ass_text: str, max_chars_per_line: int) -> str:
    """Insert a balanced \\N outside ASS {...} tags when text exceeds one line."""
    clean = ass_text.replace("\n", " ").strip()
    if "\\N" in clean:
        return clean

    vis_len = len(visible_text(clean))
    if vis_len <= max_chars_per_line:
        return clean

    # Map each space outside {...} tags to its visible character index
    candidates: list[tuple[int, int]] = []
    in_tag = False
    vis_idx = 0
    for i, ch in enumerate(clean):
        if ch == "{":
            in_tag = True
            continue
        if ch == "}":
            in_tag = False
            continue
        if in_tag:
            continue
        if ch == " ":
            candidates.append((i, vis_idx))
        vis_idx += 1

    if not candidates:
        return clean

    mid = vis_len / 2.0
    split_pos, _ = min(candidates, key=lambda item: abs(item[1] - mid))
    return clean[:split_pos] + "\\N" + clean[split_pos + 1 :]


def format_subtitle_ass(ass_text: str, cfg: VariantConfig) -> str:
    """Format subtitle line with safe two-line wrap and portrait font fit."""
    formatted = split_ass_two_lines(ass_text, cfg.max_chars_per_line)
    if cfg.is_portrait:
        vis_len = len(visible_text(formatted))
        if vis_len > 84:
            formatted = "{\\fs42}" + formatted
        elif vis_len > 68:
            formatted = "{\\fs46}" + formatted
    return formatted


def write_ass_file(
    cfg: VariantConfig,
    font_name: str,
    steps: list[dict[str, Any]],
    scheduled_cues: list[dict[str, Any]],
) -> None:
    """Write UTF-8-BOM ASS subtitle file with top step banner and lower cues."""
    header = "\n".join(
        [
            "[Script Info]",
            f"Title: DTHub Tutorial ({cfg.name})",
            "ScriptType: v4.00+",
            "WrapStyle: 0",
            "ScaledBorderAndShadow: yes",
            f"PlayResX: {cfg.play_res_x}",
            f"PlayResY: {cfg.play_res_y}",
            "YCbCr Matrix: TV.709",
            "",
            "[V4+ Styles]",
            (
                "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, "
                "OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, "
                "ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, "
                "Alignment, MarginL, MarginR, MarginV, Encoding"
            ),
            (
                f"Style: Banner,{font_name},{cfg.banner_font_size},"
                "&H00FFFFFF,&H000000FF,&H4514100C,&H4514100C,"
                "-1,0,0,0,100,100,0.4,0,3,10,0,"
                f"8,40,40,{cfg.banner_margin_v},1"
            ),
            (
                f"Style: Subtitle,{font_name},{cfg.sub_font_size},"
                "&H00FFFFFF,&H000000FF,&H00000000,&H80000000,"
                "-1,0,0,0,100,100,0,0,1,4,2,"
                f"2,{cfg.sub_margin_l},{cfg.sub_margin_r},{cfg.sub_margin_v},1"
            ),
            "",
            "[Events]",
            "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text",
        ]
    )

    events: list[str] = []
    for step in steps:
        if step["banner_text"] and step["end_sec"] > step["start_sec"]:
            start_str = format_ass_time(step["start_sec"])
            end_str = format_ass_time(step["end_sec"])
            events.append(
                f"Dialogue: 1,{start_str},{end_str},Banner,,0,0,0,,{step['banner_text']}"
            )

    for cue in scheduled_cues:
        start_str = format_ass_time(cue["start_sec"])
        end_str = format_ass_time(cue["end_sec"])
        sub_text = format_subtitle_ass(cue["ass_styled_text"], cfg)
        events.append(
            f"Dialogue: 0,{start_str},{end_str},Subtitle,,0,0,0,,{sub_text}"
        )

    content = header + "\n" + "\n".join(events) + "\n"
    cfg.output_ass.write_text(content, encoding="utf-8-sig")


def find_raw_video(cfg: VariantConfig, raw_ts: dict[str, Any]) -> Path:
    """Locate the raw recorded video for the given variant."""
    ts_video = raw_ts.get("video_path") or raw_ts.get("webm_path") or raw_ts.get("file")
    candidates: list[str | Path] = []
    if ts_video:
        candidates.append(ts_video)
    candidates.extend(cfg.default_raw_candidates)

    for cand in candidates:
        try:
            return resolve_path(cand, [REPO_ROOT, VIDEO_OUTPUT_DIR, cfg.raw_dir])
        except FileNotFoundError:
            continue
    raise FileNotFoundError(f"No raw video found in {cfg.raw_dir} for {cfg.name}")


def verify_output(ffprobe: str, cfg: VariantConfig) -> dict[str, Any]:
    """Run ffprobe verification on the rendered MP4 and return summary metrics."""
    info = probe_media(ffprobe, cfg.output_mp4)
    streams = info.get("streams", [])
    v_stream = next((s for s in streams if s.get("codec_type") == "video"), None)
    a_stream = next((s for s in streams if s.get("codec_type") == "audio"), None)
    if not v_stream or not a_stream:
        raise RuntimeError(f"Missing video or audio stream in {cfg.output_mp4}")

    width = int(v_stream["width"])
    height = int(v_stream["height"])
    if (width, height) != (cfg.play_res_x, cfg.play_res_y):
        raise RuntimeError(
            f"{cfg.output_mp4.name} resolution {width}x{height} != "
            f"{cfg.play_res_x}x{cfg.play_res_y}"
        )
    if v_stream.get("codec_name") != "h264":
        raise RuntimeError(f"Unexpected video codec: {v_stream.get('codec_name')}")
    if v_stream.get("pix_fmt") != "yuv420p":
        raise RuntimeError(f"Unexpected pix_fmt: {v_stream.get('pix_fmt')}")
    if a_stream.get("codec_name") != "aac":
        raise RuntimeError(f"Unexpected audio codec: {a_stream.get('codec_name')}")

    v_dur = (
        parse_duration(v_stream.get("duration"))
        or parse_duration(info.get("format", {}).get("duration"))
        or 0.0
    )
    a_dur = (
        parse_duration(a_stream.get("duration"))
        or parse_duration(info.get("format", {}).get("duration"))
        or 0.0
    )
    fmt_dur = parse_duration(info.get("format", {}).get("duration")) or v_dur
    fps = parse_fps(v_stream)
    if abs(fps - 30.0) > 0.2:
        raise RuntimeError(f"Expected 30fps CFR, got {fps:.3f}")
    if v_dur <= 0 or a_dur <= 0:
        raise RuntimeError(f"Invalid output durations: video={v_dur}s audio={a_dur}s")
    if abs(v_dur - a_dur) >= 1.0:
        raise RuntimeError(
            f"Audio-video duration mismatch: video={v_dur:.3f}s vs audio={a_dur:.3f}s"
        )

    return {
        "file": str(cfg.output_mp4),
        "width": width,
        "height": height,
        "fps": round(fps, 3),
        "video_codec": v_stream["codec_name"],
        "pix_fmt": v_stream["pix_fmt"],
        "audio_codec": a_stream["codec_name"],
        "audio_sample_rate": int(a_stream.get("sample_rate", 0)),
        "video_duration_sec": round(v_dur, 3),
        "audio_duration_sec": round(a_dur, 3),
        "format_duration_sec": round(fmt_dur, 3),
        "size_bytes": cfg.output_mp4.stat().st_size,
    }


def compose_variant(
    cfg: VariantConfig,
    manifest: dict[str, Any],
    scenes: list[dict[str, Any]],
    cues: list[dict[str, Any]],
    ffmpeg: str,
    ffprobe: str,
) -> dict[str, Any]:
    """Compose, burn ASS subtitles, encode MP4, and write timestamps JSON."""
    raw_ts_path = cfg.raw_dir / "raw_timestamps.json"
    raw_ts = load_json(raw_ts_path)
    raw_video = find_raw_video(cfg, raw_ts)

    v_info = probe_media(ffprobe, raw_video)
    v_stream = next(s for s in v_info["streams"] if s["codec_type"] == "video")
    src_w = int(v_stream["width"])
    src_h = int(v_stream["height"])
    raw_video_dur = (
        parse_duration(v_stream.get("duration"))
        or parse_duration(v_info.get("format", {}).get("duration"))
        or parse_duration(raw_ts.get("webm_duration_sec"))
        or parse_duration(raw_ts.get("wall_total_sec"))
    )
    if raw_video_dur is None:
        raise RuntimeError(f"Could not determine raw video duration for {raw_video}")

    trim_start_sec = float(raw_ts.get("trim_start_sec", 0.0))
    trimmed_video_dur = max(0.1, raw_video_dur - trim_start_sec)

    anchors = normalize_anchors(raw_ts)
    raw_scenes = normalize_raw_scenes(raw_ts)
    scheduled_cues = compute_zero_drift_schedule(cues, anchors, trim_start_sec)

    last_cue_end = scheduled_cues[-1]["end_sec"] if scheduled_cues else 0.0
    target_duration = max(trimmed_video_dur, last_cue_end + 0.4)

    steps = build_step_timeline(
        scenes=scenes,
        scheduled_cues=scheduled_cues,
        raw_scenes=raw_scenes,
        anchors=anchors,
        trim_start_sec=trim_start_sec,
        target_duration=target_duration,
    )

    font_name = manifest.get("font_name") or "Segoe UI"
    raw_font_dir = manifest.get("font_dir")
    fonts_dir_opt = ""
    if raw_font_dir:
        font_dir_path = resolve_path(
            raw_font_dir, [REPO_ROOT, VIDEO_OUTPUT_DIR, VIDEO_OUTPUT_DIR / "fonts"]
        )
        try:
            rel_fonts = font_dir_path.relative_to(VIDEO_OUTPUT_DIR).as_posix()
            fonts_dir_opt = f":fontsdir={rel_fonts}"
        except ValueError:
            fonts_dir_opt = f":fontsdir={escape_filter_path(str(font_dir_path))}"

    write_ass_file(cfg, font_name, steps, scheduled_cues)

    ass_rel = cfg.output_ass.relative_to(VIDEO_OUTPUT_DIR).as_posix()
    raw_video_rel = os.path.relpath(raw_video, VIDEO_OUTPUT_DIR).replace("\\", "/")

    # Video filter chain: CFR 30fps BEFORE trim prevents sparse-VFR PTS-STARTPTS drift
    v_filters = [
        "fps=30",
        f"trim=start={trim_start_sec:.6f}",
        "setpts=PTS-STARTPTS",
    ]
    if (src_w, src_h) != (cfg.play_res_x, cfg.play_res_y):
        v_filters.append(
            f"scale={cfg.play_res_x}:{cfg.play_res_y}:flags=lanczos"
        )
    v_filters.append("setsar=1")
    if target_duration > trimmed_video_dur + 0.02:
        pad_dur = target_duration - trimmed_video_dur
        v_filters.append(f"tpad=stop_mode=clone:stop_duration={pad_dur:.6f}")
    v_filters.append(f"ass={ass_rel}{fonts_dir_opt}")
    v_chain = "[0:v]" + ",".join(v_filters) + "[vout]"

    # Audio filter chain: resample -> stereo -> exact ms adelay -> amix(normalize=0) -> pad to video length
    a_chains: list[str] = []
    a_labels: list[str] = []
    ffmpeg_inputs: list[str] = ["-i", raw_video_rel]

    for i, cue in enumerate(scheduled_cues, start=1):
        wav_rel = os.path.relpath(cue["wav_path"], VIDEO_OUTPUT_DIR).replace("\\", "/")
        ffmpeg_inputs.extend(["-i", wav_rel])
        delay_ms = max(0, round(cue["start_sec"] * 1000))
        lbl = f"a{i}"
        a_labels.append(f"[{lbl}]")
        a_chains.append(
            f"[{i}:a]aresample=48000,aformat=channel_layouts=stereo,"
            f"adelay={delay_ms}:all=1[{lbl}]"
        )

    amix_str = (
        "".join(a_labels)
        + f"amix=inputs={len(scheduled_cues)}:duration=longest:normalize=0,"
        + f"apad=whole_dur={target_duration:.6f},atrim=0:{target_duration:.6f}[aout]"
    )

    filter_complex = ";".join([v_chain, *a_chains, amix_str])
    out_mp4_rel = cfg.output_mp4.relative_to(VIDEO_OUTPUT_DIR).as_posix()

    cmd = [
        ffmpeg,
        "-y",
        *ffmpeg_inputs,
        "-filter_complex",
        filter_complex,
        "-map",
        "[vout]",
        "-map",
        "[aout]",
        "-c:v",
        "libx264",
        "-preset",
        "medium",
        "-crf",
        "18",
        "-pix_fmt",
        "yuv420p",
        "-r",
        "30",
        "-c:a",
        "aac",
        "-b:a",
        "192k",
        "-ar",
        "48000",
        "-movflags",
        "+faststart",
        out_mp4_rel,
    ]

    subprocess.run(cmd, cwd=str(VIDEO_OUTPUT_DIR), check=True)
    probe_summary = verify_output(ffprobe, cfg)

    metadata = {
        "variant": cfg.name,
        "output_video": cfg.output_mp4.name,
        "ass_file": cfg.output_ass.name,
        "source_video": raw_video_rel,
        "source_resolution": f"{src_w}x{src_h}",
        "target_resolution": f"{cfg.play_res_x}x{cfg.play_res_y}",
        "trim_start_sec": round(trim_start_sec, 4),
        "tts_engine": manifest.get("tts_engine", ""),
        "font_name": font_name,
        "font_dir": raw_font_dir,
        "created_order_code": raw_ts.get("created_order_code", ""),
        "maintenance_notes": raw_ts.get("maintenance_notes", ""),
        "ffprobe": probe_summary,
        "steps": steps,
        "cues": scheduled_cues,
    }
    cfg.output_json.write_text(
        json.dumps(metadata, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return probe_summary


def main() -> None:
    parser = argparse.ArgumentParser(description="Compose DTHub tutorial videos.")
    parser.add_argument(
        "--variant",
        choices=("landscape", "portrait", "all"),
        default="all",
        help="Which video variant to render.",
    )
    args = parser.parse_args()

    manifest = load_json(AUDIO_MANIFEST_PATH)
    ffmpeg = resolve_binary(manifest, "ffmpeg_path", "ffmpeg")
    ffprobe = resolve_binary(manifest, "ffprobe_path", "ffprobe")
    scenes, cues = extract_manifest_scenes_and_cues(manifest, ffprobe)

    targets = ["landscape", "portrait"] if args.variant == "all" else [args.variant]
    results = {}
    for name in targets:
        results[name] = compose_variant(
            VARIANTS[name], manifest, scenes, cues, ffmpeg, ffprobe
        )

    print(json.dumps(results, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
