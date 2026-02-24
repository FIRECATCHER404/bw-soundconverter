import argparse
import shutil
import subprocess
import sys
from pathlib import Path


SUPPORTED_EXTS = {".mp3", ".ogg", ".wav"}


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(
        description="Convert audio files (.ogg/.mp3/.wav) to Binary Waterfall-friendly raw .bin bytes."
    )
    p.add_argument(
        "inputs",
        nargs="+",
        help="Input files and/or directories. Directories are scanned recursively.",
    )
    p.add_argument(
        "-o",
        "--output-dir",
        default=".",
        help="Output directory for .bin files (default: current directory).",
    )
    p.add_argument(
        "--sample-rate",
        type=int,
        default=32000,
        help="Output sample rate in Hz (default: 45000). Lower if playback is too slow/low.",
    )
    p.add_argument(
        "--normalize",
        action="store_true",
        help="Peak-normalize audio before writing .bin.",
    )
    p.add_argument(
        "--suffix",
        default="",
        help="Optional suffix added before .bin (example: --suffix _bw).",
    )
    return p.parse_args()


def ensure_ffmpeg() -> None:
    if shutil.which("ffmpeg") is None:
        raise RuntimeError("ffmpeg not found in PATH. Install ffmpeg to convert mp3/ogg/wav.")


def find_input_files(items: list[str]) -> list[Path]:
    files: list[Path] = []
    for item in items:
        p = Path(item)
        if p.is_file() and p.suffix.lower() in SUPPORTED_EXTS:
            files.append(p)
            continue
        if p.is_dir():
            for f in p.rglob("*"):
                if f.is_file() and f.suffix.lower() in SUPPORTED_EXTS:
                    files.append(f)
    return sorted(set(files))


def decode_to_u8_mono(input_path: Path, sample_rate: int) -> bytes:
    cmd = [
        "ffmpeg",
        "-v",
        "error",
        "-i",
        str(input_path),
        "-vn",
        "-ac",
        "1",
        "-ar",
        str(sample_rate),
        "-f",
        "u8",
        "pipe:1",
    ]
    proc = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=False)
    if proc.returncode != 0:
        err = proc.stderr.decode("utf-8", errors="replace").strip()
        raise RuntimeError(f"ffmpeg failed for {input_path}: {err}")
    return proc.stdout


def normalize_u8(data: bytes) -> bytes:
    if not data:
        return data
    centered = [b - 128 for b in data]
    peak = max(abs(v) for v in centered)
    if peak == 0:
        return data
    target = 127.0
    scale = target / peak
    out = bytearray(len(centered))
    for i, v in enumerate(centered):
        y = int(round(v * scale)) + 128
        if y < 0:
            y = 0
        elif y > 255:
            y = 255
        out[i] = y
    return bytes(out)


def output_name_for(input_path: Path, suffix: str) -> str:
    return f"{input_path.stem}{suffix}.bin"


def convert_one(input_path: Path, output_path: Path, sample_rate: int, normalize: bool) -> None:
    raw = decode_to_u8_mono(input_path, sample_rate)
    if normalize:
        raw = normalize_u8(raw)
    output_path.write_bytes(raw)


def main() -> int:
    args = parse_args()
    ensure_ffmpeg()

    out_dir = Path(args.output_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    files = find_input_files(args.inputs)
    if not files:
        print("No supported input files found (.mp3/.ogg/.wav).", file=sys.stderr)
        return 1

    ok = 0
    failed = 0
    for f in files:
        out_path = out_dir / output_name_for(f, args.suffix)
        try:
            convert_one(f, out_path, args.sample_rate, args.normalize)
            size = out_path.stat().st_size
            print(f"[ok] {f} -> {out_path} ({size} bytes)")
            ok += 1
        except Exception as e:
            print(f"[error] {f}: {e}", file=sys.stderr)
            failed += 1

    print(f"Done. success={ok} failed={failed}")
    return 0 if failed == 0 else 2


if __name__ == "__main__":
    raise SystemExit(main())
