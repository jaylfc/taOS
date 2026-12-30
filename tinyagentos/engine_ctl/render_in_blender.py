"""Runs inside Blender, started by blender_ctl.py with the scene already open.

Refuses a scene that needs files from outside itself, then renders the asked
frames one by one into ``<job>/out``. A frame gets its final name only when it
is whole. Scripts inside the file stay switched off (``--disable-autoexec``).
"""
from __future__ import annotations

import argparse
import os
import sys

try:
    import bpy
except ImportError:  # outside Blender: the updater loads every module once to check it
    bpy = None

REFUSED = "REFUSED:"


def outside_files() -> list[str]:
    """Everything the scene would read from a file of its own. All of it must be packed."""
    data, out = bpy.data, []
    out += [f"linked library {x.name}" for x in data.libraries]
    for image in data.images:
        if image.source in ("FILE", "SEQUENCE", "MOVIE", "TILED") and image.filepath and not image.packed_file:
            out.append(f"image {image.name}")
    out += [f"sound {x.name}" for x in data.sounds if x.filepath and not x.packed_file]
    out += [f"font {x.name}" for x in data.fonts if x.filepath != "<builtin>" and not x.packed_file]
    for group in ("movieclips", "cache_files", "volumes"):
        out += [f"{group[:-1].replace('_', ' ')} {x.name}" for x in getattr(data, group, [])
                if getattr(x, "filepath", "") and not getattr(x, "packed_file", None)]
    return out


def use_card(scene, device: str = "auto") -> str:
    """Cycles on the broker-assigned graphics card when requested, auto on card-or-CPU, or forced CPU."""
    if scene.render.engine != "CYCLES":
        return scene.render.engine
    if device == "cpu":
        scene.cycles.device = "CPU"
        return "CPU"
    preferences = bpy.context.preferences.addons["cycles"].preferences
    for kind in ("OPTIX", "CUDA", "HIP", "ONEAPI", "METAL"):
        try:
            preferences.compute_device_type = kind
        except TypeError:
            continue
        preferences.get_devices()
        cards = [d for d in preferences.devices if d.type == kind]
        if cards:
            assigned = cards[0]
            for dev in preferences.devices:
                dev.use = dev is assigned
            scene.cycles.device = "GPU"
            return kind
    if device == "gpu":
        raise RuntimeError("assigned GPU not available in Cycles")
    scene.cycles.device = "CPU"
    return "CPU"


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--job", required=True)
    for name in ("width", "height", "samples"):
        p.add_argument(f"--{name}", type=int, required=True)
    p.add_argument("--format", choices=("png", "exr"), required=True)
    p.add_argument("--device", choices=("auto", "cpu", "gpu"), default="auto")
    a = p.parse_args(sys.argv[sys.argv.index("--") + 1:])

    needed = outside_files()
    if needed:
        print(f"{REFUSED} pack these into the file first: {', '.join(needed[:5])}", flush=True)
        sys.exit(3)
    scene = bpy.context.scene
    if scene.camera is None:
        print(f"{REFUSED} the scene has no camera", flush=True)
        sys.exit(3)
    render = scene.render
    render.resolution_x, render.resolution_y, render.resolution_percentage = a.width, a.height, 100
    if render.engine == "CYCLES":
        scene.cycles.samples = a.samples
    elif hasattr(scene, "eevee"):
        scene.eevee.taa_render_samples = a.samples
    settings = render.image_settings
    if hasattr(settings, "media_type"):  # 5.0 on: a scene set to video output is set back to pictures
        settings.media_type = "IMAGE"
    settings.file_format = "PNG" if a.format == "png" else "OPEN_EXR"
    render.use_file_extension = True
    render.use_sequencer = False
    try:
        used = use_card(scene, a.device)
    except RuntimeError as exc:
        print(f"{REFUSED} {exc}", flush=True)
        sys.exit(3)
    print(f"rendering with {used}", flush=True)
    for number in (int(n) for n in sys.stdin.read().split(",") if n):  # the frames to make
        part = os.path.join(a.job, "out", f"part_{number:04d}.{a.format}")
        scene.frame_set(number)
        render.filepath = part
        bpy.ops.render.render(write_still=True)
        os.replace(part, os.path.join(a.job, "out", f"frame_{number:04d}.{a.format}"))


if __name__ == "__main__":  # Blender runs a --python file as __main__
    main()
