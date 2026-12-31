#!/usr/bin/env python3
"""JOANNA × Krea 2 服装棚拍：本地 ComfyUI 批量转换器（API 模式）。

依赖：requests、Pillow（ComfyUI 自带 Python 已具备）。
用法：用 ComfyUI 自带 python.exe 运行本脚本。先用 --dry-run 检查文件清单。
"""
from __future__ import annotations

import argparse
import copy
import hashlib
import io
import json
import os
import re
import sys
import time
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any

try:
    import requests
    from PIL import Image, ImageCms, ImageOps
except ImportError as exc:  # pragma: no cover
    print("缺少依赖：" + str(exc))
    print("请使用 ComfyUI 自带的 python.exe 启动本脚本。")
    raise SystemExit(2)


KIT_ROOT = Path(__file__).resolve().parent
SUPPORTED_EXT = {".jpg", ".jpeg", ".png", ".webp", ".bmp", ".tif", ".tiff"}
LOCAL_TS = datetime.now().astimezone().isoformat(timespec="seconds")


def log(message: str) -> None:
    print(f"[{time.strftime('%H:%M:%S')}] {message}", flush=True)


def load_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8-sig"))


def write_json_atomic(path: Path, data: dict[str, Any]) -> None:
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, path)


def collect_inputs(folder: Path, recursive: bool) -> list[Path]:
    iterator = folder.rglob("*") if recursive else folder.iterdir()
    files = [
        p
        for p in iterator
        if p.is_file()
        and p.suffix.lower() in SUPPORTED_EXT
        and not p.name.startswith(".")
    ]
    return sorted(files, key=lambda p: str(p.relative_to(folder)).lower())


def prepare_upload(src: Path, max_side: int) -> tuple[bytes, tuple[int, int]]:
    """EXIF-transpose, convert to sRGB-like RGB and bound input size (Krea likes ~1MP)."""
    with Image.open(src) as opened:
        opened.load()
        image = ImageOps.exif_transpose(opened).convert("RGB")
        if max(image.size) > max_side:
            scale = max_side / max(image.size)
            image = image.resize(
                (max(1, round(image.width * scale)), max(1, round(image.height * scale))),
                Image.Resampling.LANCZOS,
            )
        buf = io.BytesIO()
        image.save(buf, format="PNG", optimize=False)
        return buf.getvalue(), image.size


def upload_input(
    session: requests.Session, server: str, raw: bytes, digest: str, index: int
) -> str:
    name = f"joanna_batch_{digest[:12]}_{index:03d}.png"
    response = session.post(
        server + "/upload/image",
        files={"image": (name, raw, "image/png")},
        data={"type": "input", "subfolder": "", "overwrite": "true"},
        timeout=60,
    )
    response.raise_for_status()
    result = response.json()
    # ComfyUI returns {name, subfolder, type}. LoadImage accepts subfolder/name.
    subfolder = result.get("subfolder") or ""
    uploaded_name = result.get("name") or name
    return f"{subfolder}/{uploaded_name}" if subfolder else uploaded_name


def build_workflow(
    template: dict[str, Any],
    preset: dict[str, Any],
    uploaded_name: str,
    seed: int,
    item: str | None,
    output_prefix: str,
) -> dict[str, Any]:
    wf = copy.deepcopy(template)
    prompt = preset["prompt"].replace("{item}", item or preset.get("item", "garment"))
    for node in wf.values():
        if not isinstance(node, dict) or "class_type" not in node:
            continue
        ct, inp = node["class_type"], node["inputs"]
        if ct == "UNETLoader":
            inp["unet_name"] = preset.get("unet", "krea2_turbo_fp8_scaled.safetensors")
        elif ct == "CLIPLoader":
            inp["clip_name"] = preset.get("clip", "qwen3vl_4b_fp8_scaled.safetensors")
            inp["type"] = "krea2"
            inp["device"] = "default"
        elif ct == "VAELoader":
            inp["vae_name"] = preset.get("vae", "qwen_image_vae.safetensors")
        elif ct == "LoraLoaderModelOnly":
            inp["lora_name"] = preset["lora"]
            inp["strength_model"] = 1.0
        elif ct == "LoadImage":
            inp["image"] = uploaded_name
        elif ct == "EmptySD3LatentImage":
            inp["width"] = int(preset["width"])
            inp["height"] = int(preset["height"])
            inp["batch_size"] = 1
        elif ct == "Krea2EditModelPatch":
            inp["ref_boost"] = float(preset.get("ref_boost", 4.0))
            inp["ref_boost_a"] = float(preset.get("ref_boost_a", 1.0))
            inp["fit_mode"] = preset.get("fit_mode", "fit")
            inp["ref_position"] = preset.get("ref_position", "aligned (trained)")
            inp["ref_position_a"] = preset.get("ref_position_a", "aligned (trained)")
        elif ct == "Krea2EditGroundedEncode":
            # The template's positive encoder has a non-empty prompt; the negative is empty.
            if str(inp.get("prompt", "")).strip():
                inp["prompt"] = prompt
            inp["grounding_px"] = int(preset.get("grounding_px", 768))
        elif ct == "KSampler":
            inp["seed"] = int(seed)
            inp["steps"] = int(preset.get("steps", 8))
            inp["cfg"] = float(preset.get("cfg", 1.0))
            inp["sampler_name"] = preset.get("sampler", "euler")
            inp["scheduler"] = preset.get("scheduler", "simple")
            inp["denoise"] = 1.0
        elif ct == "SaveImage":
            inp["filename_prefix"] = output_prefix
    return wf


def queue_progress_text(queue: dict[str, Any], prompt_id: str) -> str:
    pending = len(queue.get("queue_pending", []))
    running = None
    for row in queue.get("queue_running", []):
        if isinstance(row, list) and len(row) > 1:
            running = row[1]
            break
    if running == prompt_id:
        return f"正在生成（队列中等待 {pending}）"
    if running:
        return f"排队中（当前其他任务 {str(running)[:8]}…，等待 {pending}）"
    return f"排队中（等待 {pending}）"


def extract_error(item: dict[str, Any]) -> str:
    status = item.get("status", {})
    messages = status.get("messages", [])
    if messages:
        try:
            return json.dumps(messages, ensure_ascii=False)[:3000]
        except Exception:
            pass
    return json.dumps(status, ensure_ascii=False)[:3000]


def wait_for_result(
    session: requests.Session,
    server: str,
    prompt_id: str,
    timeout: int,
    poll_seconds: float,
) -> dict[str, Any]:
    started = time.time()
    last_report = 0.0
    while True:
        elapsed = time.time() - started
        if elapsed > timeout:
            raise TimeoutError(f"等待超时（{timeout}s）；prompt_id={prompt_id}，可在 ComfyUI 队列中查看。")
        try:
            history = session.get(f"{server}/history/{prompt_id}", timeout=15).json()
        except Exception as exc:
            log(f"  查询历史暂时失败，将重试：{exc}")
            time.sleep(max(1.0, poll_seconds))
            continue
        if prompt_id in history:
            item = history[prompt_id]
            status = item.get("status", {})
            if status.get("status_str") == "error":
                raise RuntimeError("ComfyUI 执行失败：" + extract_error(item))
            images: list[dict[str, Any]] = []
            for output in item.get("outputs", {}).values():
                if isinstance(output, dict):
                    images.extend(output.get("images", []))
            images = [im for im in images if im.get("type") == "output"] or images
            if images:
                return images[0]
        if elapsed - last_report >= 20:
            try:
                q = session.get(server + "/queue", timeout=10).json()
                detail = queue_progress_text(q, prompt_id)
            except Exception:
                detail = "轮询中"
            log(f"  {detail}｜已用时 {elapsed:.0f}s")
            last_report = elapsed
        time.sleep(max(0.5, poll_seconds))


def fetch_image(session: requests.Session, server: str, info: dict[str, Any]) -> bytes:
    response = session.get(
        server + "/view",
        params={
            "filename": info["filename"],
            "subfolder": info.get("subfolder", ""),
            "type": info.get("type", "output"),
        },
        timeout=120,
    )
    response.raise_for_status()
    content = response.content
    if not content:
        raise RuntimeError("ComfyUI 返回了空图片。")
    return content


def save_exports(
    png_bytes: bytes,
    out_dir: Path,
    stem: str,
    export_mode: str,
    output_size: list[int] | None,
    quality: int,
    suffix: str,
    keep_raw: bool,
) -> list[Path]:
    written: list[Path] = []
    srgb_profile = ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB")).tobytes()
    with Image.open(io.BytesIO(png_bytes)) as opened:
        opened.load()
        image = ImageOps.exif_transpose(opened).convert("RGB")
        if output_size and list(image.size) != list(output_size):
            # Scale to cover the target and center-crop the tiny excess instead of stretching.
            image = ImageOps.fit(
                image, (int(output_size[0]), int(output_size[1])),
                method=Image.Resampling.LANCZOS, centering=(0.5, 0.5),
            )
        if keep_raw:
            raw_path = out_dir / f"{stem}_original_output.png"
            image.save(raw_path, format="PNG", optimize=True)
            written.append(raw_path)
        if export_mode in ("jpg", "both"):
            p = out_dir / f"{stem}{suffix}.jpg"
            image.save(
                p, format="JPEG", quality=int(quality), subsampling=0, optimize=True,
                progressive=True, icc_profile=srgb_profile,
            )
            written.append(p)
        if export_mode in ("png", "both"):
            p = out_dir / f"{stem}{suffix}.png"
            image.save(p, format="PNG", optimize=True, icc_profile=srgb_profile)
            written.append(p)
    return written


def preflight(
    session: requests.Session,
    server: str,
    preset: dict[str, Any],
    template: dict[str, Any],
) -> None:
    try:
        r = session.get(server + "/system_stats", timeout=8)
        r.raise_for_status()
    except Exception as exc:
        raise RuntimeError(
            f"无法连接 ComfyUI：{server}\n"
            "请先用启动器启动 ComfyUI，并确认端口与 --server 一致（默认 8188）。\n"
            f"原始错误：{exc}"
        )
    needed = sorted({n["class_type"] for n in template.values() if isinstance(n, dict) and "class_type" in n})
    object_info = session.get(server + "/object_info", timeout=40).json()
    missing = [name for name in needed if name not in object_info]
    if missing:
        raise RuntimeError("ComfyUI 缺少节点：" + ", ".join(missing) + "。请按 README 安装 comfyui-krea2edit v2。")
    loras = object_info.get("LoraLoaderModelOnly", {}).get("input", {}).get("required", {}).get("lora_name", [[]])[0]
    if isinstance(loras, list) and preset["lora"] not in loras and preset["lora"].replace("\\", "/") not in loras:
        raise RuntimeError(
            f"找不到 LoRA：{preset['lora']}。请确认文件在 models/loras/Krea2/ 下并重启 ComfyUI。"
        )


def main() -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="backslashreplace")
        sys.stderr.reconfigure(encoding="utf-8", errors="backslashreplace")
    except Exception:
        pass

    parser = argparse.ArgumentParser(
        description="Krea2 服装棚拍批量转换器：本地 ComfyUI API，自动上传→排队→导出平台 JPG。",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    parser.add_argument("--input", type=Path, default=KIT_ROOT / "input_clothes", help="原始服装图片目录")
    parser.add_argument("--output", type=Path, default=KIT_ROOT / "output_clothes", help="成片输出目录")
    parser.add_argument("--preset", default=None, help="presets.json 中的预设名；默认取 default_preset")
    parser.add_argument("--presets-file", type=Path, default=KIT_ROOT / "presets.json")
    parser.add_argument("--workflow", type=Path, default=KIT_ROOT / "workflows" / "api_workflow.json")
    parser.add_argument("--server", default=os.environ.get("COMFYUI_SERVER", "http://127.0.0.1:8188"))
    parser.add_argument("--seed", type=int, default=None, help="覆盖预设 base seed")
    parser.add_argument("--same-seed", action="store_true", help="所有图片使用同一个 seed；默认按顺序 +1")
    parser.add_argument("--item", default=None, help="通用预设的 {item} 描述，例如 'charcoal wool-blend coat'")
    parser.add_argument("--export", choices=["jpg", "png", "both"], default="jpg", help="最终导出格式")
    parser.add_argument("--export-size", default="auto", help="auto=预设 output_size；'1200x1600'；'native' 保持模型输出")
    parser.add_argument("--suffix", default="_棚拍", help="输出文件名后缀")
    parser.add_argument("--quality", type=int, default=None, help="JPG 质量（预设默认 95）")
    parser.add_argument("--keep-raw", action="store_true", help="另存未经缩放/转码的模型原始 PNG")
    parser.add_argument("--recursive", action="store_true", help="递归扫描子目录")
    parser.add_argument("--limit", type=int, default=0, help="只处理前 N 张（0=全部）")
    parser.add_argument("--force", action="store_true", help="覆盖已有输出并重新生成")
    parser.add_argument("--timeout", type=int, default=1200, help="单张最长等待秒数")
    parser.add_argument("--retries", type=int, default=1, help="单张失败后的额外重试次数")
    parser.add_argument("--poll", type=float, default=2.0, help="轮询间隔秒数")
    parser.add_argument("--dry-run", action="store_true", help="只展示准备处理的任务，不连接、不上传、不生成")
    parser.add_argument("--no-preflight", action="store_true", help="跳过 API/节点/模型预检")
    args = parser.parse_args()
    server = args.server.rstrip("/")

    all_presets = load_json(args.presets_file)
    preset_name = args.preset or all_presets.get("default_preset", "knit_cardigan_ivory")
    if preset_name not in all_presets["presets"]:
        raise SystemExit(f"未知预设：{preset_name}。可选：{', '.join(all_presets['presets'])}")
    preset = all_presets["presets"][preset_name]
    template = load_json(args.workflow)

    args.input = args.input.expanduser().resolve()
    args.output = args.output.expanduser().resolve()
    if not args.input.is_dir():
        print(f"输入目录不存在：{args.input}")
        print("请新建 input_clothes 文件夹并放入服装原图（jpg / png / webp 等）。")
        return 2
    files = collect_inputs(args.input, args.recursive)
    if args.limit > 0:
        files = files[: args.limit]
    if not files:
        print(f"输入目录里没有支持的图片：{args.input}")
        return 2
    args.output.mkdir(parents=True, exist_ok=True)

    if args.export_size.lower() == "native":
        export_size = None
    elif args.export_size.lower() == "auto":
        export_size = preset.get("output_size")
    else:
        m = re.fullmatch(r"(\d+)\s*[xX×]\s*(\d+)", args.export_size)
        if not m:
            raise SystemExit("--export-size 格式应为 1200x1600、auto 或 native")
        export_size = [int(m.group(1)), int(m.group(2))]
    quality = args.quality or int(preset.get("jpg_quality", 95))
    base_seed = args.seed if args.seed is not None else int(preset.get("seed", 20261222))

    log(f"JOANNA × Krea2 服装棚拍批量转换｜预设：{preset_name}（{preset.get('label', '')}）")
    log(f"输入 {len(files)} 张：{args.input}")
    log(f"输出目录：{args.output}")
    log(
        f"模型输出 {preset['width']}×{preset['height']} → 成片 "
        f"{'模型原始尺寸' if export_size is None else f'{export_size[0]}×{export_size[1]}'} / {args.export}"
    )
    if args.dry_run:
        for i, path in enumerate(files):
            rel = path.relative_to(args.input)
            expected = path.stem + args.suffix + (".jpg" if args.export in ("jpg", "both") else ".png")
            skip = (args.output / expected).exists() and not args.force
            log(f"  [{i + 1:03d}] {rel} → {expected}｜seed={base_seed + (0 if args.same_seed else i)}｜{'已存在，将跳过' if skip else '待生成'}")
        log("DRY-RUN 完成：没有连接 ComfyUI，也没有修改文件。")
        return 0

    session = requests.Session()
    session.headers.update({"User-Agent": "JOANNA-Krea2-Clothing-Studio/1.0"})
    client_id = "joanna-batch-" + uuid.uuid4().hex[:12]
    try:
        if not args.no_preflight:
            log("预检：检查 ComfyUI、节点与 LoRA …")
            preflight(session, server, preset, template)
            log("预检通过。")
    except Exception as exc:
        log("预检失败：" + str(exc))
        return 3

    manifest_path = args.output / "batch_manifest.json"
    manifest: dict[str, Any] = (
        load_json(manifest_path)
        if manifest_path.exists()
        else {"schema_version": 1, "updated_at": "", "preset": preset_name, "jobs": {}}
    )
    manifest["preset"] = preset_name
    manifest["server"] = server
    manifest["updated_at"] = datetime.now().astimezone().isoformat(timespec="seconds")
    counts = {"success": 0, "failed": 0, "skipped": 0}

    for i, src in enumerate(files):
        rel = str(src.relative_to(args.input))
        stem = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", src.stem).strip(" .") or f"image_{i + 1:03d}"
        seed = base_seed + (0 if args.same_seed else i)
        primary_ext = ".jpg" if args.export in ("jpg", "both") else ".png"
        primary_out = args.output / f"{stem}{args.suffix}{primary_ext}"
        existing_ok = primary_out.exists() and primary_out.stat().st_size > 0
        if existing_ok and not args.force:
            log(f"[{i + 1}/{len(files)}] 跳过（已存在）：{primary_out.name}")
            counts["skipped"] += 1
            # Keep the original successful run's provenance (seed / prompt_id / timing).
            if manifest["jobs"].get(rel, {}).get("status") != "success":
                manifest["jobs"][rel] = {
                    **manifest["jobs"].get(rel, {}),
                    "source": rel,
                    "status": "skipped_existing",
                    "outputs": [str(primary_out.name)],
                    "preset": preset_name,
                }
            continue

        log(f"[{i + 1}/{len(files)}] {rel}｜seed={seed}")
        started = time.time()
        record: dict[str, Any] = {
            "source": rel,
            "status": "processing",
            "preset": preset_name,
            "seed": seed,
            "started_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        }
        success = False
        last_error = ""
        for attempt in range(1, args.retries + 2):
            try:
                raw, prepared_size = prepare_upload(src, int(preset.get("input_max_side", 1280)))
                digest = hashlib.sha1(raw).hexdigest()
                uploaded = upload_input(session, server, raw, digest, i)
                wf = build_workflow(
                    template,
                    preset,
                    uploaded,
                    seed,
                    args.item,
                    f"JOANNA_batch/job_{i + 1:03d}_{digest[:8]}",
                )
                response = session.post(
                    server + "/prompt",
                    json={"prompt": wf, "client_id": client_id},
                    timeout=60,
                )
                if response.status_code != 200:
                    raise RuntimeError(f"提交失败 HTTP {response.status_code}：{response.text[:1600]}")
                payload = response.json()
                if "prompt_id" not in payload:
                    raise RuntimeError("提交返回异常：" + json.dumps(payload, ensure_ascii=False)[:1600])
                prompt_id = payload["prompt_id"]
                log(f"  已进入 ComfyUI 队列：{prompt_id[:8]}…（原始图 {prepared_size[0]}×{prepared_size[1]}）")
                record.update({"prompt_id": prompt_id, "attempt": attempt, "source_size": prepared_size})
                info = wait_for_result(session, server, prompt_id, args.timeout, args.poll)
                png = fetch_image(session, server, info)
                outputs = save_exports(
                    png, args.output, stem, args.export, export_size, quality, args.suffix, args.keep_raw
                )
                with Image.open(outputs[0]) as check:
                    final_size = list(check.size)
                record.update(
                    {
                        "status": "success",
                        "finished_at": datetime.now().astimezone().isoformat(timespec="seconds"),
                        "duration_sec": round(time.time() - started, 1),
                        "outputs": [p.name for p in outputs],
                        "output_size": final_size,
                        "workflow_sha256": hashlib.sha256(json.dumps(wf, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest(),
                    }
                )
                success = True
                counts["success"] += 1
                log(f"  完成：{', '.join(p.name for p in outputs)}｜{final_size[0]}×{final_size[1]}｜{record['duration_sec']}s")
                break
            except KeyboardInterrupt:
                log("收到中断。已完成文件与 manifest 保留；可在 ComfyUI 队列中取消当前任务。")
                record.update({"status": "interrupted", "finished_at": datetime.now().astimezone().isoformat(timespec="seconds")})
                manifest["jobs"][rel] = record
                manifest["updated_at"] = datetime.now().astimezone().isoformat(timespec="seconds")
                write_json_atomic(manifest_path, manifest)
                return 130
            except Exception as exc:
                last_error = str(exc)
                record["last_error"] = last_error[:4000]
                log(f"  第 {attempt} 次执行未成功：{last_error[:500]}")
                if attempt <= args.retries:
                    log("  5 秒后重试…")
                    time.sleep(5)
        if not success:
            counts["failed"] += 1
            record.update(
                {
                    "status": "failed",
                    "finished_at": datetime.now().astimezone().isoformat(timespec="seconds"),
                    "duration_sec": round(time.time() - started, 1),
                }
            )
            log(f"  最终失败，已记录 manifest；继续下一张。")
        manifest["jobs"][rel] = record
        manifest["updated_at"] = datetime.now().astimezone().isoformat(timespec="seconds")
        write_json_atomic(manifest_path, manifest)

    manifest["updated_at"] = datetime.now().astimezone().isoformat(timespec="seconds")
    write_json_atomic(manifest_path, manifest)
    log(f"全部结束：成功 {counts['success']}，跳过 {counts['skipped']}，失败 {counts['failed']}。")
    log(f"成片目录：{args.output}")
    log(f"批次记录：{manifest_path.name}（包含 seed、prompt_id、耗时、错误等）")
    return 0 if counts["failed"] == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
