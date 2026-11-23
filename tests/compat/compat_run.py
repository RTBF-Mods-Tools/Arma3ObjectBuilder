"""Blender-version compatibility run for Arma 3 Object Builder (RTBF fork).

Drives every operator and every importer / exporter on sample files and records, per test, whether it ran and a
fingerprint of everything it touched (Object Builder properties, meshes, vertex groups, armatures, actions, images,
exported files). Run the same script in two Blender versions and compare the reports with compat_compare.py.

    set BLENDER_USER_SCRIPTS=<folder with addons\\Arma3ObjectBuilder -> this repo's Arma3ObjectBuilder>
    blender --background --factory-startup --python tests/compat/compat_run.py -- <out dir>

--factory-startup keeps the installed copy of the add-on out; the run enables the repo's copy as a plain add-on and
refuses to run against any other copy. Input files on your machine (Arma 3 Samples, your own models) are set in
tests/compat/paths.json; copy paths.example.json to start. run_compat.ps1 does all of the above for two Blenders.
"""
import hashlib
import json
import math
import os
import sys
import traceback

import addon_utils
import bpy

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
OUT = sys.argv[sys.argv.index("--") + 1] if "--" in sys.argv else os.path.join(REPO, "tests", "outputs", "compat")
os.makedirs(OUT, exist_ok=True)
FILES = os.path.join(OUT, "files")
os.makedirs(FILES, exist_ok=True)

# Machine-specific inputs come from tests/compat/paths.json (not in git; see paths.example.json): the Arma 3 Samples
# folder (Steam: Arma 3 Samples\Addons), extra P3D models, extra PAA textures. Whatever is not configured is skipped.
_CFG_FILE = os.path.join(HERE, "paths.json")
CFG = json.load(open(_CFG_FILE, encoding="utf-8")) if os.path.isfile(_CFG_FILE) else {}
SAMPLES = CFG.get("samples") or os.environ.get("A3OB_SAMPLES", "")
INPUT_P3D = {
    "crate": os.path.join(REPO, "tests", "inputs", "p3d", "sample_2_crate.p3d"),
    "character": os.path.join(REPO, "tests", "inputs", "p3d", "sample_1_character.p3d"),
}
if SAMPLES:
    INPUT_P3D["bi_vest"] = os.path.join(SAMPLES, "Test_Character_01", "A3_vest_example.p3d")
INPUT_P3D.update(CFG.get("extra_p3d", {}))
PROXY_MODEL = CFG.get("proxy_model", "")      # an INPUT_P3D key of a model with proxies, for the proxy tools
PIVOTS = os.path.join(SAMPLES, "TemplateRTM", "ManSkeleton_Pivots.p3d") if SAMPLES else ""
RTMS = [os.path.join(SAMPLES, "Test_Anims", "AmovPercMstpSrasWrflDnon.rtm"),
        os.path.join(SAMPLES, "Test_Anims", "AmovPpneMstpSrasWrflDnon.rtm"),
        os.path.join(SAMPLES, "Test_FFV_Poses_F", "Anim", "ffv_01_die.rtm")] if SAMPLES else []
PAAS = list(CFG.get("extra_paa", []))
if SAMPLES:
    PAAS.append(os.path.join(SAMPLES, "Test_Fonts", "Fonts", "Arial", "Arial10-01.paa"))
MCFG = os.path.join(REPO, "tests", "inputs", "model.cfg")

REPORT = {"blender": bpy.app.version_string, "tests": {}}


# ---------------------------------------------------------------------------------------------- add-on
def enable_fork():
    # default_set: register() reads the add-on's preferences entry (with --factory-startup nothing is saved)
    mod = addon_utils.enable("Arma3ObjectBuilder", default_set=True, handle_error=None)
    path = os.path.normcase(os.path.realpath(os.path.dirname(mod.__file__)))
    want = os.path.normcase(os.path.realpath(os.path.join(REPO, "Arma3ObjectBuilder")))
    if path != want:
        raise SystemExit("compat_run: loaded %s, not this repo's add-on (%s)" % (path, want))
    REPORT["addon"] = path
    REPORT["version"] = ".".join(str(v) for v in getattr(mod, "bl_info", {}).get("version", ()))


# ---------------------------------------------------------------------------------------------- fingerprints
def hsh(x):
    return hashlib.sha1(json.dumps(x, sort_keys=True, default=str).encode()).hexdigest()[:12]


def rnd(v):
    if isinstance(v, float):
        return None if math.isnan(v) else round(v, 5)
    if isinstance(v, (list, tuple)):
        return [rnd(x) for x in v]
    return v


def dump_rna(ptr, depth=0):
    out = {}
    for p in ptr.bl_rna.properties:
        k = p.identifier
        if k == "rna_type":
            continue
        try:
            v = getattr(ptr, k)
        except Exception:
            continue
        if p.type == 'POINTER':
            if v is None:
                out[k] = None
            elif isinstance(v, bpy.types.ID):
                out[k] = "ID:" + v.name
            elif depth < 4:
                out[k] = dump_rna(v, depth + 1)
        elif p.type == 'COLLECTION':
            if depth < 4:
                out[k] = [dump_rna(i, depth + 1) for i in v]
        elif p.type == 'FLOAT':
            out[k] = rnd(list(v)) if getattr(p, "array_length", 0) else rnd(v)
        elif p.type in ('INT', 'BOOLEAN'):
            out[k] = list(v) if getattr(p, "array_length", 0) else v
        elif p.type == 'ENUM':
            out[k] = sorted(v) if p.is_enum_flag else v
        else:
            out[k] = v
    return out


def attr_values(a):
    if not len(a.data):
        return []
    d0 = a.data[0]
    for field in ("value", "vector", "color"):
        if hasattr(d0, field):
            vals = []
            for d in a.data:
                x = getattr(d, field)
                vals.append(rnd(list(x)) if hasattr(x, "__len__") and not isinstance(x, str) else rnd(x))
            return vals
    return "?"


def mesh_fp(me):
    out = {"v": len(me.vertices), "e": len(me.edges), "f": len(me.polygons),
           "co": hsh([rnd(c) for v in me.vertices for c in v.co]),
           "polys": hsh([tuple(p.vertices) for p in me.polygons]),
           "uv": {u.name: hsh([rnd(c) for d in u.data for c in d.uv]) for u in me.uv_layers},
           "mats": [m.name if m else None for m in me.materials],
           "attrs": {a.name: [a.domain, a.data_type, hsh(attr_values(a))] for a in me.attributes
                     if not a.name.startswith(".")}}
    return out


def object_fp(o):
    out = {"type": o.type, "parent": o.parent.name if o.parent else None,
           "matrix": hsh([rnd(c) for row in o.matrix_world for c in row]),
           "collections": sorted(c.name for c in o.users_collection),
           "modifiers": [m.type for m in o.modifiers],
           "a3ob": {k: dump_rna(getattr(o, k)) for k in ("a3ob_properties_object", "a3ob_properties_object_flags",
                                                         "a3ob_properties_object_proxy", "a3ob_properties_object_dtm")
                    if hasattr(o, k)},
           "selection_mass": rnd(getattr(o, "a3ob_selection_mass", None))}
    if o.vertex_groups:
        names = {g.index: g.name for g in o.vertex_groups}
        w = {}
        if o.type == 'MESH':
            for v in o.data.vertices:
                for g in v.groups:
                    w.setdefault(names[g.group], []).append((v.index, round(g.weight, 4)))
        out["vgroups"] = {n: hsh(w.get(n, [])) for n in names.values()}
    if o.type == 'MESH':
        out["mesh"] = mesh_fp(o.data)
    elif o.type == 'ARMATURE':
        out["bones"] = hsh([(b.name, b.parent.name if b.parent else None, rnd(list(b.head_local)), rnd(list(b.tail_local)))
                            for b in o.data.bones])
        out["pose"] = hsh([(b.name, rnd([c for row in b.matrix_basis for c in row])) for b in o.pose.bones])
        ad = o.animation_data
        out["action"] = ad.action.name if ad and ad.action else None
    return out


def action_curves(act):
    if "fcurves" in bpy.types.Action.bl_rna.properties:
        return list(act.fcurves)
    out = []
    for layer in act.layers:
        for strip in layer.strips:
            for bag in strip.channelbags:
                out.extend(bag.fcurves)
    return out


def action_fp(act):
    curves = sorted(action_curves(act), key=lambda f: (f.data_path, f.array_index))
    return {"curves": len(curves),
            "keys": hsh([(f.data_path, f.array_index, f.group.name if f.group else None,
                          [rnd(list(k.co)) + [k.interpolation] for k in f.keyframe_points]) for f in curves]),
            "a3ob": dump_rna(act.a3ob_properties_action) if hasattr(act, "a3ob_properties_action") else None}


def scene_fp():
    sc = bpy.context.scene
    out = {"scene_a3ob": {k: hsh(dump_rna(getattr(sc, k))) for k in dir(sc) if k.startswith("a3ob_")},
           "objects": {o.name: object_fp(o) for o in sorted(sc.objects, key=lambda o: o.name)},
           "actions": {a.name: action_fp(a) for a in bpy.data.actions},
           "materials": {m.name: hsh(dump_rna(m.a3ob_properties_material)) if hasattr(m, "a3ob_properties_material")
                         else None for m in bpy.data.materials},
           "images": {}}
    for im in bpy.data.images:
        if im.size[0]:
            px = list(im.pixels[:4096])
            out["images"][im.name] = [list(im.size), im.colorspace_settings.name, hsh(rnd(px))]
    return out


def file_sha(path):
    return hashlib.sha1(open(path, "rb").read()).hexdigest()[:12] if os.path.isfile(path) else None


# ---------------------------------------------------------------------------------------------- test plumbing
def reset():
    if bpy.context.object and bpy.context.object.mode != 'OBJECT':
        try:
            bpy.ops.object.mode_set(mode='OBJECT')
        except Exception:
            pass
    bpy.ops.wm.read_homefile(use_empty=True)


def error_text(e):
    """the exception line of an error (operator errors wrap the add-on's traceback in the message)"""
    lines = [l.strip() for l in str(e).strip().splitlines() if l.strip()]
    found = [l for l in lines if l.split(":")[0].endswith(("Error", "Exception", "Warning"))]
    return "%s: %s" % (type(e).__name__, (found or lines or [""])[-1][:200])


def run_test(name, fn):
    entry = {"status": "ok"}
    try:
        extra = fn()
        if isinstance(extra, dict):
            entry.update(extra)
            results = [x for k, v in extra.items() if k in ("result", "steps") for x in
                       (v.values() if isinstance(v, dict) else [v])]
            flat = [str(x) for x in results]
            if any("CANCELLED" in x for x in flat):
                entry["status"] = "ok (cancelled by the operator)"
            if any("poll() failed" in x for x in flat):
                entry["status"] = "ok, some steps not run (poll)"
    except NotRun as e:
        entry["status"] = "not run: %s" % e
    except Exception as e:
        entry["status"] = "error: " + error_text(e)
        entry["where"] = [l.strip() for l in traceback.format_exc().splitlines() if "Arma3ObjectBuilder" in l][-1:]
    try:
        entry["fp"] = scene_fp()
    except Exception as e:
        entry["fp_error"] = repr(e)
    REPORT["tests"][name] = entry
    print("COMPAT %-48s %s" % (name, entry["status"]))


def activate(o, mode='OBJECT'):
    if bpy.context.object and bpy.context.object.mode != 'OBJECT':
        bpy.ops.object.mode_set(mode='OBJECT')
    for x in bpy.context.view_layer.objects:
        x.select_set(False)
    bpy.context.view_layer.objects.active = o
    o.select_set(True)
    if mode != 'OBJECT':
        bpy.ops.object.mode_set(mode=mode)
        if o.type == 'MESH':
            bpy.ops.mesh.select_all(action='SELECT')


def lods(lod=None):
    out = [o for o in bpy.context.scene.objects if o.type == 'MESH' and o.a3ob_properties_object.is_a3_lod]
    if lod is not None:
        out = [o for o in out if o.a3ob_properties_object.lod == lod]
    return sorted(out, key=lambda o: o.name)


def call(op, **kw):
    """run an operator in object mode, or in edit mode when object mode fails its poll"""
    o = bpy.context.object
    try:
        r = op(**kw)
        return {"mode": "OBJECT", "result": sorted(r)}
    except RuntimeError as e:
        if "poll" not in str(e) or o is None or o.type != 'MESH':
            raise
    activate(o, 'EDIT')
    try:
        r = op(**kw)
    except RuntimeError as e:
        if "poll" in str(e):
            raise NotRun("poll failed in object and edit mode")
        raise
    bpy.ops.object.mode_set(mode='OBJECT')
    return {"mode": "EDIT", "result": sorted(r)}


class NotRun(Exception):
    """the operator could not be run in this setup (its poll refused it): reported as 'not run', not as a pass"""


def import_p3d(key, **kw):
    reset()
    return bpy.ops.a3ob.import_p3d(filepath=INPUT_P3D[key], **kw)


# ---------------------------------------------------------------------------------------------- tests
def t_p3d(key):
    def imp_default():
        import_p3d(key)

    def imp_all():
        import_p3d(key, enclose=True, groupby='TYPE', additional_data_allowed=True,
                   additional_data={'NORMALS', 'PROPS', 'MASS', 'SELECTIONS', 'UV', 'MATERIALS', 'FLAGS'},
                   proxy_action='SEPARATE', validate_meshes=True)

    def export():
        import_p3d(key)
        path = os.path.join(FILES, "p3d_%s.p3d" % key)
        r = bpy.ops.a3ob.export_p3d(filepath=path)
        return {"result": sorted(r), "file": file_sha(path)}

    def export_options():
        import_p3d(key, proxy_action='SEPARATE')
        path = os.path.join(FILES, "p3d_%s_opts.p3d" % key)
        r = bpy.ops.a3ob.export_p3d(filepath=path, relative_paths=True, preserve_normals=True, validate_meshes=True,
                                    apply_modifiers=True, sort_sections=True, validate_lods=True,
                                    validate_lods_warning_errors=False, renumber_components=True,
                                    force_lowercase=True, generate_components=True)
        return {"result": sorted(r), "file": file_sha(path)}

    def roundtrip():
        src = os.path.join(FILES, "p3d_%s.p3d" % key)
        reset()
        bpy.ops.a3ob.import_p3d(filepath=src)
        path = os.path.join(FILES, "p3d_%s_rt.p3d" % key)
        bpy.ops.a3ob.export_p3d(filepath=path)
        return {"file": file_sha(path)}

    return [("p3d_import_default_" + key, imp_default), ("p3d_import_all_" + key, imp_all),
            ("p3d_export_" + key, export), ("p3d_export_options_" + key, export_options),
            ("p3d_roundtrip_" + key, roundtrip)]


MESH_OPS = ["find_components", "component_convex_hull", "convex_hull", "find_non_closed", "find_non_convexities",
            "recalculate_normals", "validate_for_lod", "identify_lod", "lod_copy_add", "lod_copy_remove",
            "namedprops_add", "namedprops_remove", "vertex_groups_cleanup", "vertex_groups_translate",
            "vertex_group_redefine", "flags_vertex_add", "flags_vertex_assign", "flags_vertex_select",
            "flags_vertex_deselect", "flags_vertex_clear", "flags_vertex_remove", "flags_face_add", "flags_face_assign",
            "flags_face_select", "flags_face_deselect", "flags_face_clear", "flags_face_remove", "vertex_mass_set",
            "vertex_mass_set_density", "vertex_mass_distribute", "vertex_mass_center", "vertex_mass_visualize",
            "vertex_mass_selection_clear", "vertex_mass_clear", "paste_common_namedprop", "paste_common_material",
            "paste_common_procedural", "move_top", "move_bottom", "rename_list_refresh", "rename_path_root",
            "rename_path_item", "rename_vertex_groups", "materials_templates_reload", "materials_templates_generate"]


def t_mesh_op(op, key, lod):
    def fn():
        import_p3d(key)
        targets = lods(lod) or lods()
        activate(targets[0])
        sc = bpy.context.scene
        sc.a3ob_mass_editor.value = 2.5
        sc.a3ob_renaming.root_old, sc.a3ob_renaming.root_new = "a3", "a3x"
        sc.a3ob_renaming.vgroup_old, sc.a3ob_renaming.vgroup_new = "component01", "component99"
        sc.a3ob_renaming.new_path = r"a3\data_f\renamed.paa"
        return call(getattr(bpy.ops.a3ob, op))
    return fn


def t_hitpoints():
    import_p3d("crate")
    geo = (lods("6") or lods())[0]
    sc = bpy.context.scene
    sc.a3ob_hitpoint_generator.source = geo
    sc.a3ob_hitpoint_generator.spacing = (0.2, 0.2, 0.2)
    activate(geo)
    return call(bpy.ops.a3ob.hitpoints_generate)


WEIGHT_OPS = ["rigging_weights_select_unnormalized", "rigging_weights_select_overdetermined", "rigging_weights_normalize",
              "rigging_weights_prune_overdetermined", "rigging_weights_prune", "rigging_weights_cleanup"]


def t_weights(op):
    def fn():
        import_p3d("character")
        res = [o for o in lods("0")] or lods()
        bpy.ops.a3ob.rigging_skeletons_ofp2manskeleton()
        activate(res[0])
        return call(getattr(bpy.ops.a3ob, op))
    return fn


PROXY_OPS = ["proxy_align", "proxy_align_object", "proxy_realign_ocs", "proxy_copy", "proxy_copy_all", "proxy_transfer",
             "proxy_remove", "proxy_extract", "paste_common_proxy"]
# Not driven (preferences / registry / web browser, no Blender data involved): open_changelog, prefs_edit_flag_face,
# prefs_edit_flag_vertex, prefs_find_a3_tools.
NOT_DRIVEN = ["open_changelog", "prefs_edit_flag_face", "prefs_edit_flag_vertex", "prefs_find_a3_tools"]


def t_proxy(op):
    def fn():
        import_p3d(PROXY_MODEL, proxy_action='SEPARATE')
        proxies = sorted((o for o in bpy.context.scene.objects if o.a3ob_properties_object_proxy.is_a3_proxy),
                         key=lambda o: o.name)
        res = lods("0")
        if op in ("proxy_copy_all", "proxy_transfer"):
            activate(res[0])
            for o in res[1:2]:
                o.select_set(True)
            bpy.context.view_layer.objects.active = res[0]
        elif op == "proxy_align_object":
            activate(proxies[0])
            res[0].select_set(True)
        else:
            activate(proxies[0])
            if op == "proxy_align":
                res[0].select_set(True)
                bpy.context.view_layer.objects.active = proxies[0]
        kw = {}
        if op in ("proxy_remove", "paste_common_proxy"):
            kw = {"obj": proxies[0].name}
        if op == "proxy_extract":       # proxies in real models often point at binarized (ODOL) game files
            proxies[0].a3ob_properties_object_proxy.proxy_path = INPUT_P3D["crate"]
        return call(getattr(bpy.ops.a3ob, op), **kw)
    return fn


def t_proxy_add():
    import_p3d(PROXY_MODEL, proxy_action='SEPARATE')
    activate(lods("0")[0])
    return call(bpy.ops.a3ob.proxy_add, parent=lods("0")[0].name, path=r"\a3\data_f\proxies\weapon_slots\top.p3d")


def t_rig_skeleton():
    reset()
    a = bpy.ops.a3ob
    out = {}
    for name, fn in (("ofp2", lambda: a.rigging_skeletons_ofp2manskeleton()), ("add", lambda: a.rigging_skeletons_add()),
                     ("bones_add", lambda: a.rigging_skeletons_bones_add()),
                     ("bones_add2", lambda: a.rigging_skeletons_bones_add()),
                     ("bones_lower", lambda: a.rigging_skeletons_bones_lowercase()),
                     ("bones_move_up", lambda: a.rigging_skeletons_bones_move(direction='UP')),
                     ("bones_move_up_at_top", lambda: a.rigging_skeletons_bones_move(direction='UP')),
                     ("bones_move_down", lambda: a.rigging_skeletons_bones_move(direction='DOWN')),
                     ("bones_remove", lambda: a.rigging_skeletons_bones_remove()),
                     ("validate", lambda: a.rigging_skeletons_validate(for_rtm=True)),
                     ("bones_clear", lambda: a.rigging_skeletons_bones_clear()),
                     ("remove", lambda: a.rigging_skeletons_remove()),
                     ("clear", lambda: a.rigging_skeletons_clear())):
        try:
            out[name] = sorted(fn())
        except Exception as e:
            out[name] = "error: " + error_text(e)
    return {"steps": out}


def build_rig():
    reset()
    bpy.ops.a3ob.rigging_skeletons_ofp2manskeleton()
    bpy.ops.a3ob.import_armature(filepath=PIVOTS, skeleton_index=0, ignore_without_pivot=False)
    arm = next(o for o in bpy.context.scene.objects if o.type == 'ARMATURE')
    activate(arm)
    return arm


def t_rig_armature():
    arm = build_rig()
    r1 = bpy.ops.a3ob.rigging_skeletons_from_armature()
    r2 = bpy.ops.a3ob.rigging_pivots_from_armature()
    return {"from_armature": sorted(r1), "pivots": sorted(r2)}


def t_mcfg():
    reset()
    bpy.ops.a3ob.rigging_skeletons_ofp2manskeleton()
    path = os.path.join(FILES, "mcfg_ofp2.cfg")
    r = bpy.ops.a3ob.export_mcfg(filepath=path, skeleton_index=0)
    r2 = bpy.ops.a3ob.import_mcfg(filepath=MCFG)
    return {"export": sorted(r), "import": sorted(r2), "file": file_sha(path)}


def t_rtm_import(path, **kw):
    def fn():
        build_rig()
        r = bpy.ops.a3ob.import_rtm(filepath=path, **kw)
        return {"result": sorted(r)}
    return fn


def t_rtm_export():
    arm = build_rig()
    bpy.ops.a3ob.import_rtm(filepath=RTMS[0])
    ad = arm.animation_data
    if ad and ad.action and getattr(ad, "action_slot", 1) is None and len(ad.action.slots):
        ad.action_slot = ad.action.slots[0]
    out = {}
    p1 = os.path.join(FILES, "rtm_static.rtm")
    out["static"] = sorted(bpy.ops.a3ob.export_rtm(filepath=p1, static_pose=True, skeleton_index=0))
    p2 = os.path.join(FILES, "rtm_anim.rtm")
    fr = [int(round(k.co[0])) for f in action_curves(ad.action) for k in f.keyframe_points]
    out["anim"] = sorted(bpy.ops.a3ob.export_rtm(filepath=p2, frame_start=min(fr), frame_end=max(fr), frame_step=1,
                                                 frame_source='SAMPLE_STEP', skeleton_index=0))
    out["files"] = {"static": file_sha(p1), "anim": file_sha(p2)}
    return out


def t_rtm_lists():
    arm = build_rig()
    bpy.ops.a3ob.import_rtm(filepath=RTMS[0])
    out = {}
    for name, fn in (("frames_add", lambda: bpy.ops.a3ob.rtm_frames_add()),
                     ("frames_add_range", lambda: bpy.ops.a3ob.rtm_frames_add_range(clear=True, start=1, step=2, end=9)),
                     ("frames_remove", lambda: bpy.ops.a3ob.rtm_frames_remove()),
                     ("props_add", lambda: bpy.ops.a3ob.rtm_props_add()),
                     ("props_add2", lambda: bpy.ops.a3ob.rtm_props_add()),
                     ("props_move", lambda: bpy.ops.a3ob.rtm_props_move()),
                     ("props_remove", lambda: bpy.ops.a3ob.rtm_props_remove()),
                     ("export_list", lambda: bpy.ops.a3ob.export_rtm(filepath=os.path.join(FILES, "rtm_list.rtm"),
                                                                     frame_source='LIST', skeleton_index=0)),
                     ("props_clear", lambda: bpy.ops.a3ob.rtm_props_clear()),
                     ("frames_clear", lambda: bpy.ops.a3ob.rtm_frames_clear())):
        try:
            out[name] = sorted(fn())
        except Exception as e:
            out[name] = "error: " + error_text(e)
    out["file"] = file_sha(os.path.join(FILES, "rtm_list.rtm"))
    return {"steps": out}


def t_asc():
    reset()
    path_in = os.path.join(FILES, "asc_in.asc")
    rows = [[round(0.5 * i + 0.25 * j + (i * j) % 3 * 0.1, 3) for j in range(6)] for i in range(6)]
    with open(path_in, "w") as f:                       # Terrain Builder heightmaps are square
        f.write("ncols 6\nnrows 6\nxllcorner 200000\nyllcorner 0\ncellsize 2\nNODATA_value -9999\n")
        for r in rows:
            f.write(" ".join(str(v) for v in r) + "\n")
    r1 = bpy.ops.a3ob.import_asc(filepath=path_in)
    obj = next(o for o in bpy.context.scene.objects if o.type == 'MESH')
    activate(obj)
    path_out = os.path.join(FILES, "asc_out.asc")
    r2 = bpy.ops.a3ob.export_asc(filepath=path_out)
    return {"import": sorted(r1), "export": sorted(r2), "file": file_sha(path_out)}


def t_tbcsv():
    import_p3d("crate")
    coll = bpy.data.collections.new("tb_objects")
    bpy.context.scene.collection.children.link(coll)
    base = lods()[0]
    for i, (x, y, rz) in enumerate(((10.0, 20.0, 0.3), (15.5, -4.0, 1.2), (-3.0, 7.25, 2.9))):
        o = base.copy()
        o.name = "tb_item_%d" % i
        o.location = (x, y, 0.5)
        o.rotation_euler = (0, 0, rz)
        coll.objects.link(o)
    path = os.path.join(FILES, "tb_positions.txt")
    r1 = bpy.ops.a3ob.export_tbcsv(filepath=path, collection=coll.name)
    r2 = bpy.ops.a3ob.import_tbcsv(filepath=path)
    return {"export": sorted(r1), "import": sorted(r2), "file": file_sha(path)}


def t_paa(path):
    def fn():
        reset()
        return {"result": sorted(bpy.ops.a3ob.import_paa(filepath=path))}
    return fn


def t_select_object():
    import_p3d("crate")
    name = lods()[-1].name
    return call(bpy.ops.a3ob.select_object, object_name=name, identify_lod=True)


# ---------------------------------------------------------------------------------------------- main
def main():
    enable_fork()
    tests = []
    for key, path in INPUT_P3D.items():
        if os.path.isfile(path):
            tests += t_p3d(key)
        else:
            REPORT["tests"]["p3d_missing_" + key] = {"status": "skipped: %s not found" % path}
    for op in MESH_OPS:
        tests.append(("op_%s_geometry" % op, t_mesh_op(op, "crate", "6")))
    for op in ("find_components", "convex_hull", "validate_for_lod", "recalculate_normals", "vertex_mass_set"):
        tests.append(("op_%s_visual" % op, t_mesh_op(op, "crate", "0")))
    tests.append(("op_hitpoints_generate", t_hitpoints))
    tests.append(("op_select_object", t_select_object))
    for op in WEIGHT_OPS:
        tests.append(("op_%s" % op, t_weights(op)))
    if PROXY_MODEL in INPUT_P3D and os.path.isfile(INPUT_P3D[PROXY_MODEL]):
        tests.append(("op_proxy_add", t_proxy_add))
        for op in PROXY_OPS:
            tests.append(("op_%s" % op, t_proxy(op)))
    else:
        REPORT["tests"]["op_proxy_tools"] = {"status": "skipped: no proxy_model in paths.json"}
    tests += [("rig_skeleton_ops", t_rig_skeleton), ("mcfg_export_import", t_mcfg)]
    if os.path.isfile(PIVOTS):
        tests += [("rig_import_armature", build_rig), ("rig_from_armature", t_rig_armature)]
        for p in RTMS:
            n = os.path.splitext(os.path.basename(p))[0]
            tests.append(("rtm_import_%s" % n, t_rtm_import(p)))
            tests.append(("rtm_import_direct_%s" % n, t_rtm_import(p, mapping_mode='DIRECT', apply_motion=True)))
        tests += [("rtm_export", t_rtm_export), ("rtm_lists", t_rtm_lists)]
    else:
        REPORT["tests"]["rig_and_rtm"] = {"status": "skipped: no Arma 3 Samples folder (samples in paths.json)"}
    tests += [("asc_import_export", t_asc), ("tbcsv_export_import", t_tbcsv)]
    for p in [p for p in PAAS if os.path.isfile(p)]:
        tests.append(("paa_import_" + os.path.splitext(os.path.basename(p))[0].replace(".", "").lower(), t_paa(p)))
    for name, fn in tests:
        run_test(name, fn)
    for op in NOT_DRIVEN:
        REPORT["tests"]["op_" + op] = {"status": "not run: not driven (preferences / registry / web browser)"}
    import re
    # calls written as bpy.ops.a3ob.<op> or through the alias a = bpy.ops.a3ob (skeleton steps)
    called = set(re.findall(r"(?:a3ob|\ba)\.(\w+)", open(os.path.abspath(__file__), encoding="utf-8-sig").read()))
    called |= set(MESH_OPS) | set(WEIGHT_OPS) | set(PROXY_OPS) | set(NOT_DRIVEN)
    REPORT["operators_without_a_test"] = sorted(n for n in dir(bpy.ops.a3ob) if n not in called)
    with open(os.path.join(OUT, "report.json"), "w") as f:
        json.dump(REPORT, f, indent=1, sort_keys=True, default=str)
    st = [t["status"] for t in REPORT["tests"].values()]
    bad = [s for s in st if s.startswith("error")]
    notrun = [n for n, t in REPORT["tests"].items() if t["status"].startswith("not run")]
    partial = [n for n, t in REPORT["tests"].items() if t["status"].startswith("ok") and t["status"] != "ok"]
    print("COMPAT DONE %s: %d tests, %d errors, %d not run %s, %d partly run / cancelled %s, operators without a test: %s"
          % (REPORT["blender"], len(st), len(bad), len(notrun), notrun, len(partial), partial,
             REPORT["operators_without_a_test"]))


main()
