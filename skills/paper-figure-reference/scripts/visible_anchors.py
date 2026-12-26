"""Orthographic studio framing and conservative visible-surface callouts (Blender)."""
from math import hypot
from mathutils import Vector
from mathutils.bvhtree import BVHTree


def frame_camera(cam, points, w, h, margin=1.105):
    """Frame actual vertices, including off-centre layouts. Account for portrait sensor fit."""
    inv = cam.matrix_world.inverted()
    coords = [inv @ point for point in points]
    xmin, xmax = min(p.x for p in coords), max(p.x for p in coords)
    ymin, ymax = min(p.y for p in coords), max(p.y for p in coords)
    cam.location += cam.matrix_world.to_3x3() @ Vector(((xmin+xmax)/2, (ymin+ymax)/2, 0))
    cam.data.ortho_scale = max((xmax-xmin)*max(1., h/w), (ymax-ymin)*max(1., w/h), 1e-6) * margin


def project_parts(cfg, objects, cam, graph, w, h):
    """Use evaluated mesh triangles including bevels. Transparent walls count as occluders.

    A visible hit means that the first triangle along the viewing ray belongs to
    the specified component. It does not establish the physical identity of that
    component. Explicit anchors are tested at the requested pixel, never moved.
    """
    origin = cam.matrix_world.translation.copy()
    basis = cam.matrix_world.to_3x3()
    right, up, forward = (basis @ Vector(axis) for axis in ((1,0,0), (0,1,0), (0,0,-1)))
    zoom = max(w, h)/cam.data.ortho_scale

    def pixel(point):
        offset = point - origin
        return (w*.5 + zoom * right.dot(offset), h*.5 - zoom * up.dot(offset))

    vertices, triangles, owners, boxes = [], [], [], []
    for i, obj in enumerate(objects):
        evaluated = obj.evaluated_get(graph)
        data = evaluated.data
        start = len(vertices)
        coords = [evaluated.matrix_world @ v.co for v in data.vertices]
        vertices.extend(coords)
        data.calc_loop_triangles()
        for face in data.loop_triangles:
            triangles.append(tuple(start+j for j in face.vertices))
            owners.append(i)
        xy = [pixel(v) for v in coords]
        xs, ys = zip(*xy)
        boxes.append((min(xs), min(ys), max(xs), max(ys)))
    tree = BVHTree.FromPolygons(vertices, triangles, all_triangles=True)

    def hit(i, x, y):
        if not (0 <= x < w and 0 <= y < h):
            return None
        start = origin + right*((x-w*.5)/zoom) - up*((y-h*.5)/zoom)
        pt, _, index, _ = tree.ray_cast(start, forward)
        if index is not None and owners[index] == i:
            return pt
        return None

    parts = []
    for i, (part, obj) in enumerate(zip(cfg["parts"], objects)):
        explicit = "anchor_local" in part
        at = obj.matrix_world @ Vector(part.get("anchor_local", [0,0,0]))
        x, y = pixel(at)
        a, b, c, d = boxes[i]
        ww, hh = c-a, d-b
        best, score, radius = None, -1e6, 0
        sides = {}
        if explicit:
            best = hit(i, x, y)
        elif part.get("opacity", 1) > 0:
            # Rank points by available clearance. A deterministic sample near
            # the centre of a visible patch avoids bores, silhouettes and seams.
            steps = 19
            candidates = []
            for col in range(steps):
                u = (col+.5)/steps
                for row in range(steps):
                    v = (row+.5)/steps
                    px, py = a + ww*u, b + hh*v
                    loc = hit(i, px, py)
                    if loc is not None:
                        candidates.append((hypot(u-.5,v-.5), px, py, loc))
            r0 = min(w,h)/320
            directions = ((1,0), (0,1), (-1,0), (0,-1), (.707,.707), (-.707,.707), (.707,-.707), (-.707,-.707))
            for off, px, py, loc in sorted(candidates, key=lambda t: t[0]):
                level = 0
                for k in (.5, 1, 2, 3, 5, 8):
                    if not all(hit(i, px+ex*k*r0, py+ey*k*r0) is not None for ex, ey in directions):
                        break
                    level = k
                gain = level - 2*off
                if gain > score:
                    best, x, y, radius, score = loc, px, py, level*r0, gain
                if part.get("role") == "shell":
                    for side, edge in (("left", a), ("right", c)):
                        # Prefer the exposed outer wall, away from the rear of a cut vessel.
                        merit = min(3,level) - 12*abs(px-edge)/ww - 3*abs(py-(b+d)*.5)/hh
                        if side not in sides or merit > sides[side][0]:
                            sides[side] = merit,[round(px,2), round(py,2)]
                elif level == 8:
                    break
            if best is not None:
                at = best
        ok = best is not None and part.get("opacity", 1) > 0
        parts.append({
            "id": part["id"], "label": part["label"], "material": part["material"],
            "role": part.get("role", "structure"),
            "in_frame": bool(0 <= x < w and 0 <= y < h and forward.dot(at-origin) > 0),
            "visibility": "visible" if ok else "unconfirmed",
            "anchor_source": "explicit" if explicit else "mesh_first_hit" if ok else "projected_center",
            "side_anchors_px": {side: pair[1] for side,pair in sides.items()},
            "anchor_world": [round(v, 7) for v in at], "anchor_px": [round(x, 2), round(y, 2)],
            "sampled_clearance_px": round(radius, 2) if ok and not explicit else None
        })
    return parts
