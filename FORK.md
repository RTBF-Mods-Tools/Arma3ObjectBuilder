# RTBF fork of Arma 3 Object Builder (Blender 5.x)

This is a fork of [MrClock's Arma 3 Object Builder](https://github.com/MrClock8163/Arma3ObjectBuilder) that runs on
Blender 5 as well as 4.x. Tested on Blender 4.4, 5.0 and 5.3 (other versions not run; the fixes check for the
Blender feature, not the version number). All credit for the add-on goes to MrClock and the original ArmaToolbox
authors. The license stays GPL-3.0-or-later (see LICENSE): if you share a build, share its source too.

- Base: upstream `master` at `9f2b8bc` (= release v2.5.1 plus GitHub issue templates).
- Branch: `blender-5.3`. Version: `2.5.1-rtbf.2` (released: `2.5.1-rtbf.1`). The extension id stays `Arma3ObjectBuilder`, so it replaces an
  installed 2.5.1 and every script or add-on that calls `bpy.ops.a3ob.*` keeps working.

## What changed (one commit each)

| Problem | Blender | Fix |
|---|---|---|
| RTM import failed: `Action.fcurves` was removed in Blender 5.0 (upstream #114) | 5.x | `utilities/compat.py` `action_fcurve_new`: the old call on 4.x, the action slot's channelbag on 5.x |
| An imported RTM did not play: the armature was left without an action slot, so an RTM export of it gave the rest pose | 4.4+ | `compat.action_assign_slot` after the keys are made |
| Move Bone up on the first bone (or down on the last) raised an error | 5.x | moving past either end is a no-op, as on 4.x |
| SyntaxWarnings about invalid escape sequences when the add-on loads | 5.x (Python 3.13) | raw strings; the values are unchanged |
| Normalize Weights failed (division by zero) on vertices whose bone weights are all 0 (upstream #119) | all | such vertices are skipped |
| RTM export failed (AttributeError) when the armature had no action, e.g. a pose set by hand without keyframes | all | `io/export_rtm.py`: frame properties are only read from an action that exists |
| Paths LOD validation never warned about missing position points (`pos#`): it checked for `in#` entry points twice | all | `utilities/validator.py` `has_position` looks for `pos#` |
| P3D export wrote proxy points with no flags; Object Builder and Bohemia's character models give them the hidden vertex flag, and proxy triangles without it have shown up in game (RTBF gear audit) | all | `io/export_p3d.py`: proxy points get `0x01000000`; export option "Hide Proxy Points" (default on) turns it off. Changed in 2.5.1-rtbf.2 |

Nothing else in the add-on was changed. The proxy-flag change was checked on 4.4 and 5.3: exporting Bohemia's vest and
the T223 with the option on and off differs only in the proxy points' flags; the compat run on 4.4 is identical before
and after except point flags; binarize accepts both, gives identical output for identical input, and keeps the flag
(the binarized files differ). Its in-game effect was not re-tested here.

## How it was tested

`tests/compat` drives the add-on's operators and every importer / exporter on upstream's test models, Bohemia's
Arma 3 Samples and some RTBF models (IBS boat, T223 rifle), and fingerprints everything each one touched, plus the
files it exported. It was run on unmodified upstream and on this fork, in Blender 4.4, 5.0 and 5.3 (23 Nov 2026):

| | Blender 4.4 | Blender 5.0 | Blender 5.3 |
|---|---|---|---|
| Upstream 2.5.1: tests that fail | 1 (Normalize Weights, #119) | not run | 9 (RTM import and everything after it, Move Bone, #119) |
| This fork: tests that fail | 0 | 0 | 0 |

**Not tested** (same on every version):
- 17 operators whose poll refused them in the test's setup, so they never ran: the vertex and face flag group tools
  (assign / select / deselect / clear / remove), Remove LOD Copy, Mass From Density, Paste Common Material and
  Procedural, Replace Path, Generate Material Templates, Align To Object. The fork does not touch their code.
- 4 operators not driven (they only touch preferences, the registry or a web page): Open Changelog, the two flag
  preference editors, Find Arma 3 Tools.
- The user interface: no panel was drawn and nothing was clicked in Blender's window (all runs are headless).

- **This fork, 4.4 vs 5.3:** RTM import, RTM export (static, sampled, frame list), model.cfg export / import, ASC,
  Terrain Builder positions, PAA, proxies, mass, flags, selections, validation and the rest give identical results;
  RTM, ASC, model.cfg and Terrain Builder files are byte-identical.
- **Upstream vs this fork, both on 4.4:** identical except where a fix applies (imported animations now play; RTM
  frame-list export of an imported animation now exports the animation instead of the rest pose).
- **This fork, 4.4 vs 5.0:** identical except the hit point cloud (5.0 makes 24 points on the crate where 4.4 and 5.3
  make 20; Blender 5.0 itself, not investigated) and the vest's normals, which 4.4 does not export the same way twice.
- **Known Blender-version difference, not a fork bug:** P3D custom normals (from Blender 5.1 or later; 5.0 matches
  4.4). Blender 4.4 and 5.3 store imported split normals slightly differently, so a few exported normals differ on some models (Bohemia's `A3_vest_example`, the
  T223). Compared with the original files both versions are about equally faithful; on the T223 the only corners 5.3
  turns are on zero-area faces, which the game never draws. Neither version is fully consistent with itself on these
  models: 4.4 changes the vest's normal count between runs, and 5.3 changes some custom normals on the vest and the
  T223 between runs, on import as well as export (seen in later runs on 23 Nov). With Validate Meshes on, Blender's own mesh clean-up also
  differs slightly between the versions on the vest (a few faces / UVs in two LODs). Upstream's crate and character
  samples and the IBS boat are identical in every LOD on both versions.

**Checked against the file formats** (23 Nov 2026, Bohemia community wiki pages: P3D MLOD, RTM, binarised RTM, LOD,
Named Properties, P3D Model Info, Geometric Occluders, Procedural Textures):
- The P3D reader reads all 34 Arma 3 Samples models (261 LODs); every LOD resolution value decodes to a known LOD type
  and is written back unchanged. The RTM readers read all 5,870 animations in the game data (5,831 binarised, all
  version 5; 39 plain).
- Binarised RTMs converted to plain RTM match Bohemia's plain copies of the same four sample poses to about 1 mm and
  0.003 in rotation, except the camera bone of the kneeling pose, where the sample file appears to be an older version.
  Only still poses were compared, so moving animations and the motion vector are not verified this way.
- Arma 3 Tools' `binarize_x64` accepts the fork's exports (ODOL v75 written).
- The fork writes no `#UVSet#` for geometry, memory and other non-visual LODs, although Bohemia's own files have one in
  every LOD; binarize calls a geometry UV set "useless", so this is left as upstream has it.
- Not verified: frame properties in version 4 binarised RTMs (the wiki says they exist from version 4; the reader only
  reads them in version 5, and no version 3 or 4 files ship with Arma 3); occluder names (the validator recognises
  `occluder01`, the wiki names them `occluder_1`; no sample model uses occluders).

Run it yourself: copy `tests\compat\paths.example.json` to `tests\compat\paths.json` (git ignores it), set the two
Blenders, your Arma 3 Samples folder and any models of your own, then:

    powershell -File tests\compat\run_compat.ps1

Tests whose input files are not set are skipped (without the Samples folder: the Bohemia vest, rigging and RTM tests).

## Installing

Build the package (or use the one in `dist\`), then in Blender: Edit > Preferences > Get Extensions > the menu at the
top right > Install from Disk, and pick the .zip. It replaces an installed Object Builder 2.5.1.

    "<blender 5.x>\blender.exe" --factory-startup --command extension build --source-dir Arma3ObjectBuilder --output-dir dist

## Taking upstream changes

    git fetch origin
    git merge origin/master        # on blender-5.3, then re-run tests\compat
