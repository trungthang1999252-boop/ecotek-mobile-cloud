"""Subprocess-isolated CCCD OCR worker so ONNX memory is freed immediately after scanning."""

from __future__ import annotations

import argparse
import asyncio
import base64
import json
import os
import re
import shutil
import sys
import tempfile
from pathlib import Path
from typing import Any

_PROJECT_ROOT = Path(__file__).resolve().parent.parent


def _safe_filename(name: str, idx: int) -> str:
    stem = Path(str(name or f"image_{idx}.jpg")).name
    cleaned = re.sub(r"[^A-Za-z0-9._-]+", "_", stem).strip("._")
    if not cleaned:
        cleaned = f"image_{idx}.jpg"
    if "." not in cleaned:
        cleaned += ".jpg"
    return f"{idx:02d}_{cleaned}"


def scan_paths_to_dict(
    paths: list[str | Path],
    low_mem: bool = False,
) -> dict[str, Any]:
    """Run dual/single-engine CCCD OCR synchronously on local image paths."""
    from src.cccd_scanner import scan_cccd_images

    try:
        res = scan_cccd_images([Path(p) for p in paths], low_mem=low_mem)
    except TypeError:
        res = scan_cccd_images([Path(p) for p in paths])
    entries_out: list[dict[str, Any]] = []
    for item in res.entries:
        crop_b64 = (
            base64.b64encode(item.crop_png).decode("ascii")
            if item.crop_png
            else ""
        )
        entries_out.append(
            {
                "cccd": item.cccd,
                "name": item.name,
                "status": item.status,
                "confidence": round(float(item.confidence), 4),
                "rapid_read": item.rapid_read,
                "winrt_read": item.winrt_read,
                "valid_vn": bool(item.valid_vn),
                "crop_b64": crop_b64,
                "source_file": item.source_file,
                "row_y": round(float(item.row_y), 2),
            }
        )
    return {
        "ok": True,
        "entries": entries_out,
        "duplicates_removed": int(res.duplicates_removed),
        "warnings": list(res.warnings),
        "engines_used": list(res.engines_used),
    }


def _empty_ocr_error(error: str, message: str = "") -> dict[str, Any]:
    return {
        "ok": False,
        "error": error,
        "message": message or error,
        "entries": [],
        "duplicates_removed": 0,
        "warnings": [],
        "engines_used": [],
    }


def _parse_json_output_fallback(stdout_text: str) -> Optional[dict[str, Any]]:
    if not stdout_text:
        return None
    for line in reversed([ln.strip() for ln in stdout_text.splitlines() if ln.strip()]):
        try:
            parsed = json.loads(line)
            if isinstance(parsed, dict):
                return parsed
        except json.JSONDecodeError:
            continue
    return None


async def scan_image_bytes_subprocess(
    images: list[tuple[str, bytes]],
    timeout: float = 90.0,
    low_mem: bool = False,
) -> dict[str, Any]:
    """Scan uploaded image bytes inside a short-lived subprocess and free OCR RAM on exit."""
    if not images:
        return {
            "ok": True,
            "entries": [],
            "duplicates_removed": 0,
            "warnings": [],
            "engines_used": [],
        }

    tmp_dir = Path(tempfile.mkdtemp(prefix="ecotek_ocr_"))
    out_json_path = tmp_dir / "result.json"
    file_paths: list[str] = []
    try:
        for idx, (raw_name, raw_bytes) in enumerate(images, start=1):
            if not raw_bytes:
                continue
            target = tmp_dir / _safe_filename(raw_name, idx)
            target.write_bytes(raw_bytes)
            file_paths.append(str(target))

        if not file_paths:
            return _empty_ocr_error(
                "invalid_image_data",
                "Không có dữ liệu ảnh hợp lệ để quét.",
            )

        thread_str = "1" if low_mem else str(max(2, min(4, os.cpu_count() or 2)))
        env = os.environ.copy()
        env["PYTHONIOENCODING"] = "utf-8"
        env["PYTHONUTF8"] = "1"
        env["OMP_NUM_THREADS"] = thread_str
        env["OPENBLAS_NUM_THREADS"] = thread_str
        env["MKL_NUM_THREADS"] = thread_str
        env["NUMEXPR_NUM_THREADS"] = thread_str
        env["MALLOC_ARENA_MAX"] = "2"
        env["ORT_DISABLE_ALL_LOGGING"] = "1"
        existing_pp = env.get("PYTHONPATH", "")
        env["PYTHONPATH"] = (
            f"{_PROJECT_ROOT}{os.pathsep}{existing_pp}"
            if existing_pp
            else str(_PROJECT_ROOT)
        )

        cmd = [
            sys.executable,
            "-m",
            "cloud.ocr_worker",
            "--out",
            str(out_json_path),
        ]
        if low_mem:
            cmd.append("--low-mem")
        cmd.extend(file_paths)

        proc = await asyncio.create_subprocess_exec(
            *cmd,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            cwd=str(_PROJECT_ROOT),
            env=env,
        )
        try:
            stdout_b, stderr_b = await asyncio.wait_for(
                proc.communicate(), timeout=timeout
            )
        except asyncio.TimeoutError:
            try:
                proc.kill()
                await proc.communicate()
            except Exception:
                pass
            return _empty_ocr_error(
                "ocr_timeout",
                "Quá thời gian quét OCR ảnh CCCD (máy chủ đang bận). Hãy thử từng ảnh gọn hơn.",
            )

        if out_json_path.exists():
            try:
                parsed_file = json.loads(out_json_path.read_text(encoding="utf-8"))
                if isinstance(parsed_file, dict):
                    if not parsed_file.get("ok") and not parsed_file.get("message"):
                        parsed_file["message"] = str(parsed_file.get("error") or "Quét ảnh thất bại.")
                    return parsed_file
            except Exception:
                pass

        stdout_text = stdout_b.decode("utf-8", errors="replace").strip()
        stderr_text = stderr_b.decode("utf-8", errors="replace").strip()

        parsed_stdout = _parse_json_output_fallback(stdout_text)
        if parsed_stdout is not None:
            if not parsed_stdout.get("ok") and not parsed_stdout.get("message"):
                parsed_stdout["message"] = str(parsed_stdout.get("error") or "Quét ảnh thất bại.")
            return parsed_stdout

        if proc.returncode in (-9, 137):
            return _empty_ocr_error(
                "ocr_oom_killed",
                "Máy chủ Cloud hết RAM khi quét ảnh (gói Free 512 MB). Hãy ngủ sâu bớt tab hoặc cắt ảnh gọn hơn rồi thử lại.",
            )

        if proc.returncode != 0 or not stdout_text:
            err_msg = stderr_text or f"OCR worker exited with code {proc.returncode}"
            return _empty_ocr_error(
                err_msg,
                f"Lỗi xử lý OCR trên Cloud (mã {proc.returncode}).",
            )

        return _empty_ocr_error(
            "invalid_ocr_output",
            "Đầu ra OCR không hợp lệ.",
        )
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


def _write_worker_payload(payload: dict[str, Any], out_path: str | None) -> None:
    text = json.dumps(payload, ensure_ascii=False)
    if out_path:
        Path(out_path).write_text(text, encoding="utf-8")
    else:
        print(text)


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        try:
            sys.stdout.reconfigure(encoding="utf-8")
        except Exception:
            pass

    parser = argparse.ArgumentParser(description="EcoTek CCCD OCR worker")
    parser.add_argument("--low-mem", action="store_true", help="Use low-memory tiled OCR")
    parser.add_argument("--out", default="", help="Optional output JSON file path")
    parser.add_argument("paths", nargs="*", help="Image paths to scan")
    ns = parser.parse_args(list(sys.argv[1:] if argv is None else argv))

    out_path = str(ns.out or "").strip() or None
    if not ns.paths:
        _write_worker_payload(
            _empty_ocr_error("Missing image paths", "Thiếu đường dẫn ảnh để quét."),
            out_path,
        )
        return 1

    if not ns.low_mem:
        thread_str = str(max(2, min(4, os.cpu_count() or 2)))
        os.environ["OMP_NUM_THREADS"] = thread_str
        os.environ["OPENBLAS_NUM_THREADS"] = thread_str
        os.environ["MKL_NUM_THREADS"] = thread_str
        os.environ["NUMEXPR_NUM_THREADS"] = thread_str

    try:
        payload = scan_paths_to_dict(ns.paths, low_mem=bool(ns.low_mem))
        _write_worker_payload(payload, out_path)
        return 0
    except Exception as exc:
        _write_worker_payload(
            _empty_ocr_error(str(exc), f"Lỗi quét OCR: {exc}"),
            out_path,
        )
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
