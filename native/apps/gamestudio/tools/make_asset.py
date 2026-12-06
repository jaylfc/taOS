# SPDX-License-Identifier: AGPL-3.0-or-later
# Run by Blender, never by taOS itself:
#   blender --background --factory-startup --python make_asset.py -- --name N --shape S --out DIR
#           [--turntable K] [--lods L]
# Builds one simple prop from primitives, exports it as GLB, renders K pictures around it and writes L smaller
# versions (fewer triangles). Writes result.json last, so a caller that finds it knows everything before it exists.
import argparse
import json
import math
import os
import re
import sys

import bpy


def parse():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    p = argparse.ArgumentParser()
    p.add_argument("--name", required=True)
    p.add_argument("--shape", default="crate")
    p.add_argument("--out", required=True)
    p.add_argument("--turntable", type=int, default=8)
    p.add_argument("--lods", type=int, default=2)
    return p.parse_args(argv)


def slug(name):
    s = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
    return s or "asset"


def build(shape):
    bpy.ops.object.select_all(action="SELECT")
    bpy.ops.object.delete()
    if shape == "barrel":
        bpy.ops.mesh.primitive_cylinder_add(vertices=24, radius=0.45, depth=1.2, location=(0, 0, 0.6))
        body = bpy.context.object
        for z in (0.25, 0.95):
            bpy.ops.mesh.primitive_torus_add(major_radius=0.46, minor_radius=0.03, location=(0, 0, z))
            bpy.context.object.select_set(True)
        body.select_set(True)
        bpy.context.view_layer.objects.active = body
        bpy.ops.object.join()
    elif shape == "pillar":
        bpy.ops.mesh.primitive_cylinder_add(vertices=16, radius=0.3, depth=2.4, location=(0, 0, 1.2))
        body = bpy.context.object
        for z in (0.1, 2.3):
            bpy.ops.mesh.primitive_cube_add(size=1, location=(0, 0, z), scale=(0.8, 0.8, 0.2))
            bpy.context.object.select_set(True)
        body.select_set(True)
        bpy.context.view_layer.objects.active = body
        bpy.ops.object.join()
    elif shape == "ramp":
        verts = [(-1, -0.6, 0), (1, -0.6, 0), (1, 0.6, 0), (-1, 0.6, 0), (1, -0.6, 0.8), (1, 0.6, 0.8)]
        faces = [(0, 1, 2, 3), (0, 4, 1), (3, 2, 5), (1, 4, 5, 2), (0, 3, 5, 4)]
        mesh = bpy.data.meshes.new("ramp")
        mesh.from_pydata(verts, [], faces)
        obj = bpy.data.objects.new("ramp", mesh)
        bpy.context.collection.objects.link(obj)
        bpy.context.view_layer.objects.active = obj
    else:
        bpy.ops.mesh.primitive_cube_add(size=1, location=(0, 0, 0.5))
        bpy.ops.object.modifier_add(type="BEVEL")
        bpy.context.object.modifiers["Bevel"].width = 0.04
        bpy.ops.object.modifier_apply(modifier="Bevel")
    obj = bpy.context.view_layer.objects.active
    mat = bpy.data.materials.new("base")
    mat.diffuse_color = (0.62, 0.60, 0.56, 1.0)
    obj.data.materials.append(mat)
    return obj


def triangles(obj):
    obj.data.calc_loop_triangles()
    return len(obj.data.loop_triangles)


def export(obj, path):
    bpy.ops.object.select_all(action="DESELECT")
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj
    bpy.ops.export_scene.gltf(filepath=path, export_format="GLB", use_selection=True)


def turntable(obj, out, count):
    scene = bpy.context.scene
    scene.render.engine = "BLENDER_WORKBENCH"
    scene.render.resolution_x = 512
    scene.render.resolution_y = 512
    scene.render.film_transparent = False
    cam_data = bpy.data.cameras.new("cam")
    cam = bpy.data.objects.new("cam", cam_data)
    scene.collection.objects.link(cam)
    scene.camera = cam
    target = bpy.data.objects.new("target", None)
    target.location = (0, 0, obj.dimensions.z / 2)
    scene.collection.objects.link(target)
    track = cam.constraints.new(type="TRACK_TO")
    track.target = target
    radius = max(obj.dimensions) * 2.4 + 1.0
    paths = []
    for i in range(count):
        a = 2 * math.pi * i / max(count, 1)
        cam.location = (radius * math.cos(a), radius * math.sin(a), obj.dimensions.z * 0.9 + 0.6)
        scene.render.filepath = os.path.join(out, "turntable-%d.png" % i)
        bpy.ops.render.render(write_still=True)
        paths.append(scene.render.filepath)
    return paths


def main():
    a = parse()
    os.makedirs(a.out, exist_ok=True)
    name = slug(a.name)
    obj = build(a.shape)
    model = os.path.join(a.out, name + ".glb")
    export(obj, model)
    tris = triangles(obj)
    pictures = turntable(obj, a.out, a.turntable)
    lods = []
    for i in range(1, a.lods + 1):
        mod = obj.modifiers.new("lod", "DECIMATE")
        mod.ratio = 0.5 ** i
        bpy.ops.object.modifier_apply(modifier=mod.name)
        path = os.path.join(a.out, "%s-lod%d.glb" % (name, i))
        export(obj, path)
        lods.append(path)
    with open(os.path.join(a.out, "result.json"), "w") as f:
        json.dump({"ok": True, "model": model, "turntable": pictures, "lods": lods,
                   "toolVersion": bpy.app.version_string, "triangles": tris}, f)


main()
