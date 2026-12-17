"""Read-only Blender structural QA for generated meshes (not a physics verifier)."""
import argparse
from itertools import combinations
import json
from pathlib import Path
import sys
import bpy
import bmesh
from mathutils.bvhtree import BVHTree

def inspect(manifest):
    parts = manifest["parts"]
    graph = bpy.context.evaluated_depsgraph_get()
    items, findings, bounds = {}, [], {}
    for row in parts:
        name = row["id"]
        obj = bpy.data.objects.get(name)
        if obj is None or obj.type != "MESH":
            findings.append({"type": "missing_mesh", "part": name})
            continue
        mesh = bmesh.new()
        evaluated = obj.evaluated_get(graph)
        evaluated_mesh = evaluated.to_mesh()
        try:
            mesh.from_mesh(evaluated_mesh)
            if not mesh.faces:
                findings.append({"type": "empty_mesh", "part": name})
                continue
            boundary = sum(not edge.is_manifold for edge in mesh.edges)
            if boundary:
                findings.append({"type": "non_manifold_edges", "part": name, "count": boundary})
            degenerate = sum(face.calc_area() <= 1e-12 for face in mesh.faces)
            if degenerate:
                findings.append({"type": "degenerate_faces", "part": name, "count": degenerate})
            mesh.transform(obj.matrix_world)
            coords = [tuple(vertex.co) for vertex in mesh.verts]
            bounds[name] = [(min(p[i] for p in coords), max(p[i] for p in coords))
                            for i in range(3)]
            items[name] = BVHTree.FromBMesh(mesh, epsilon=0)
        finally:
            mesh.free()
            evaluated.to_mesh_clear()
    overlaps = []
    for a, b in combinations(items, 2):
        if not all(max(u[0], v[0]) < min(u[1], v[1])
                   for u, v in zip(bounds[a], bounds[b])):
            continue
        # Contacts and intentional weld/assembly overlap need a scientific reviewer.
        if items[a].overlap(items[b]):
            overlaps.append([a, b])
    return {
        "parts_expected": len(parts), "parts_checked": len(items),
        "findings": findings, "surface_overlap_candidates": overlaps,
        "status": "fail" if findings else "pending" if overlaps else "pass",
        "limits": "Checks manifest meshes, edge topology and candidate surface intersections. "
                  "Does not prove CAD fit, visibility, coincident surfaces or containment without intersection."
    }

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    a = parser.parse_args(sys.argv[sys.argv.index("--") + 1:])
    result = inspect(json.loads(a.manifest.read_text(encoding="utf-8")))
    with a.out.open("x", encoding="utf-8") as f:
        json.dump(result, f, indent=2, ensure_ascii=False)
        f.write("\n")

if __name__ == "__main__":
    main()
