# Helper functions to handle API compatibility issues between different versions of Blender


import bpy


bl_version = bpy.app.version


def call_operator_ctx(op, ctx = None, **kwargs):
    if not ctx:
        op(**kwargs)
        return
    
    op(ctx, **kwargs)


def mesh_auto_smooth(mesh):
    mesh.use_auto_smooth = True
    mesh.auto_smooth_angle = 3.141592654


def mesh_static_normals_iterator(mesh):
    mesh.calc_normals_split()
    for i, loop in enumerate(mesh.loops):
        yield i, loop.normal.copy().freeze()


# Blender 4.0.0 removed the traditional bpy.ops.xyz.xyz(ctx, **kwargs) type operator calling,
# and since the new temp_override method was only introduced late in the 3.x.x versions,
# to maintain compatibility with older releases, the operator call has to be version dependent
# https://developer.blender.org/docs/release_notes/4.0/python_api/#blender-operators-bpyops
if bl_version > (3, 6, 0):
    def call_operator_ctx(op, ctx = None, **kwargs):
        if not ctx:
            op(**kwargs)
            return

        with bpy.context.temp_override(**ctx):
            op(**kwargs)


# https://developer.blender.org/docs/release_notes/4.1/python_api/#breaking-changes
if bl_version >= (4, 1, 0):
    def mesh_auto_smooth(mesh):
        pass

    def mesh_static_normals_iterator(mesh):
        for i, normal_value in enumerate(mesh.corner_normals):
            yield i, normal_value.vector.copy().freeze()


# Actions. Blender 4.4 introduced slotted (layered) actions and kept the legacy Action.fcurves as a proxy to the
# first slot; Blender 5.0 removed Action.fcurves (and Action.groups). F-curves now live in the channelbag of a slot
# (layer 0, strip 0). On versions that still have Action.fcurves the legacy calls are used unchanged.
action_has_legacy_fcurves = "fcurves" in bpy.types.Action.bl_rna.properties


def action_slot_for(action, owner):
    """The action's slot for owner: the slot assigned on owner, else the first slot (None if it has none yet)"""
    anim = getattr(owner, "animation_data", None)
    if anim and anim.action == action and getattr(anim, "action_slot", None) is not None:
        return anim.action_slot

    slots = getattr(action, "slots", None)
    if slots is not None and len(slots):
        return slots[0]

    return None


def action_channelbag(action, owner):
    """Blender 5.x: the F-curve container of owner's slot in the action, created (slot, layer, strip) if missing"""
    slot = action_slot_for(action, owner)
    if slot is None:
        slot = action.slots.new(id_type=owner.id_type, name=owner.name)

    if not len(action.layers):
        action.layers.new("Layer")

    layer = action.layers[0]
    if not len(layer.strips):
        layer.strips.new(type='KEYFRAME')

    return layer.strips[0].channelbag(slot, ensure=True)


def action_fcurve_new(action, owner, data_path, index, group_name):
    return action.fcurves.new(data_path, index=index, action_group=group_name)


def action_fcurves(action, owner=None):
    return list(action.fcurves)


if not action_has_legacy_fcurves:
    def action_fcurve_new(action, owner, data_path, index, group_name):
        return action_channelbag(action, owner).fcurves.new(data_path, index=index, group_name=group_name)

    def action_fcurves(action, owner=None):
        curves = []
        for layer in action.layers:
            for strip in layer.strips:
                for channelbag in strip.channelbags:
                    curves.extend(channelbag.fcurves)

        return curves


def action_assign_slot(owner, action):
    """Blender 4.4+: an action assigned before it had any slot leaves owner with no slot, and nothing plays.
    Assign the action's slot for owner once the F-curves exist."""
    anim = getattr(owner, "animation_data", None)
    if not anim or anim.action != action or not hasattr(anim, "action_slot") or anim.action_slot is not None:
        return

    slot = action_slot_for(action, owner)
    if slot is not None:
        anim.action_slot = slot
