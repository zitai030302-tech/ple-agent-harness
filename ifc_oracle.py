# Copyright 2026 Zitai Li
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.

"""Deterministic IFC oracle run by the harness, never by the model.

Stdlib-only STEP/IFC text analysis: entity/reference integrity, required
schema entities, product Body-representation presence, and bounding-box
clash counting. The harness streams this file's source into the task
container over `session.exec` stdin on every invocation, so the agent
cannot edit the checker it is graded by, and no ifcopenshell install is
assumed in the container.

CLI (inside the container): `python3 - <base64-json-config>` where the
config is {"action": "check"|"snapshot"|"rollback", "paths": [...],
"snap": "<dir>"}. Prints exactly one JSON line. Fail-closed: an
unreadable/unparseable deliverable is a fatal finding, never a pass.
"""

from __future__ import annotations

import base64
import collections
import hashlib
import json
import os
import re
import shutil
import sys

# Representation item types that count as a real solid body. A product
# whose representations contain none of these is the "no_body" failure
# mode seen from the official verifier.
SOLID_TYPES = frozenset({
    "IFCEXTRUDEDAREASOLID", "IFCFACETEDBREP", "IFCADVANCEDBREP",
    "IFCSWEPTDISKSOLID", "IFCREVOLVEDAREASOLID", "IFCCSGSOLID",
    "IFCBOOLEANCLIPPINGRESULT", "IFCMAPPEDITEM", "IFCTRIANGULATEDFACESET",
    "IFCPOLYGONALFACESET", "IFCSURFACECURVESWEPTAREASOLID",
    "IFCFIXEDREFERENCESWEPTAREASOLID", "IFCEXTRUDEDAREASOLIDTAPERED",
})
# Schema entities every deliverable IFC is expected to carry.
REQUIRED_TYPES = ("IFCPROJECT", "IFCSIUNIT", "IFCSHAPEREPRESENTATION")
SPATIAL_TYPES = ("IFCSITE", "IFCBUILDING", "IFCBUILDINGSTOREY",
                 "IFCSPACE", "IFCFACILITY", "IFCBRIDGE")
MAX_ISSUES = 25          # per class, in the report fed back to the agent
MAX_CLASH_PAIRS = 25
MAX_PRODUCTS = 6000      # clash pair enumeration cap (grid-accelerated)
EPS = 1e-6               # touching faces are not clashes

_ENTITY_RE = re.compile(r"#(\d+)\s*=\s*([A-Za-z0-9_]+)\s*\(")
_REF_RE = re.compile(r"#(\d+)")
_NUM_RE = re.compile(r"[-+]?(?:\d+\.?\d*|\.\d+)(?:[Ee][-+]?\d+)?")


def _strip_strings(text: str) -> str:
  """Blanks STEP string literals so refs/parens inside them don't count."""
  out, i, n = [], 0, len(text)
  while i < n:
    if text[i] == "'":
      j = i + 1
      while j < n:
        if text[j] == "'":
          if j + 1 < n and text[j + 1] == "'":  # escaped quote
            j += 2
            continue
          break
        j += 1
      out.append("'" + " " * max(0, j - i - 1) + "'")
      i = j + 1
    else:
      out.append(text[i])
      i += 1
  return "".join(out)


def _split_args(argstr: str) -> list[str]:
  """Splits a STEP argument list on top-level commas."""
  parts, depth, cur, in_str = [], 0, [], False
  i = 0
  while i < len(argstr):
    c = argstr[i]
    if in_str:
      cur.append(c)
      if c == "'":
        if i + 1 < len(argstr) and argstr[i + 1] == "'":
          cur.append("'")
          i += 1
        else:
          in_str = False
    elif c == "'":
      in_str = True
      cur.append(c)
    elif c == "(":
      depth += 1
      cur.append(c)
    elif c == ")":
      depth -= 1
      cur.append(c)
    elif c == "," and depth == 0:
      parts.append("".join(cur).strip())
      cur = []
    else:
      cur.append(c)
    i += 1
  if cur or argstr.strip():
    parts.append("".join(cur).strip())
  return parts


class Entity:
  __slots__ = ("eid", "etype", "args", "refs", "raw")

  def __init__(self, eid: int, etype: str, raw_args: str):
    self.eid = eid
    self.etype = etype.upper()
    self.raw = raw_args
    self.args = _split_args(raw_args)
    self.refs = [int(r) for r in _REF_RE.findall(_strip_strings(raw_args))]

  def string_arg(self, idx: int) -> str:
    if idx < len(self.args):
      a = self.args[idx].strip()
      if len(a) >= 2 and a[0] == "'" and a[-1] == "'":
        return a[1:-1].replace("''", "'")
    return ""


def parse_step(text: str) -> tuple[dict[int, Entity], list[str]]:
  """Parses STEP Part 21 text into entities; returns (entities, errors)."""
  errors: list[str] = []
  if "ISO-10303-21" not in text[:2000].upper():
    errors.append("missing ISO-10303-21 header")
  upper = text.upper()
  if "DATA;" not in upper:
    errors.append("missing DATA section")
  if "END-ISO-10303-21" not in upper:
    errors.append("missing END-ISO-10303-21 terminator (truncated file?)")
  entities: dict[int, Entity] = {}
  # Entity statements end at ';' outside strings; scan the raw text so
  # multi-line entities and string content survive intact.
  pos, n = 0, len(text)
  while pos < n:
    m = _ENTITY_RE.search(text, pos)
    if not m:
      break
    eid, etype = int(m.group(1)), m.group(2)
    depth, in_str, i = 1, False, m.end()
    while i < n and depth > 0:
      c = text[i]
      if in_str:
        if c == "'":
          if i + 1 < n and text[i + 1] == "'":
            i += 1
          else:
            in_str = False
      elif c == "'":
        in_str = True
      elif c == "(":
        depth += 1
      elif c == ")":
        depth -= 1
      i += 1
    if depth != 0:
      errors.append(f"entity #{eid} {etype}: unbalanced parentheses")
      break
    if i >= n or text[i] != ";":
      errors.append(f"entity #{eid} {etype}: missing terminating ';'")
    if eid in entities:
      errors.append(f"duplicate entity id #{eid}")
    else:
      entities[eid] = Entity(eid, etype, text[m.end():i - 1])
    pos = i
  if not entities:
    errors.append("no entities parsed")
  return entities, errors


# Subtrees whose points must not pollute a product bbox: the shared
# representation context (world origin) and placement chains (transforms
# are not composed; including their location points only inflates boxes).
_BBOX_SKIP = frozenset({
    "IFCGEOMETRICREPRESENTATIONCONTEXT",
    "IFCGEOMETRICREPRESENTATIONSUBCONTEXT",
    "IFCLOCALPLACEMENT", "IFCOBJECTPLACEMENT", "IFCGRIDPLACEMENT",
})


def _reachable(entities: dict[int, Entity], roots: list[int],
               cap: int = 4000, skip: frozenset = frozenset()) -> set[int]:
  seen: set[int] = set()
  stack = list(roots)
  while stack and len(seen) < cap:
    eid = stack.pop()
    if eid in seen or eid not in entities:
      continue
    if entities[eid].etype in skip:
      continue
    seen.add(eid)
    stack.extend(entities[eid].refs)
  return seen


def _points(entities: dict[int, Entity], eids: set[int]) -> list[tuple]:
  pts = []
  for eid in eids:
    e = entities[eid]
    if e.etype == "IFCCARTESIANPOINT" and e.args:
      nums = [float(x) for x in _NUM_RE.findall(e.args[0])]
      if len(nums) >= 2:
        pts.append(tuple((nums + [0.0, 0.0, 0.0])[:3]))
  return pts


def _bbox(entities: dict[int, Entity], product: Entity):
  """Approximate world bbox from a product's representation points.

  Placement transforms are not composed (documented limitation): points
  are taken as written, which is exact for the common generated-IFC
  style where geometry coordinates are already in world space, and a
  conservative over-estimate otherwise. IfcBoundingBox items give an
  exact box and take precedence.
  """
  shape_refs = [r for r in product.refs
                if r in entities
                and entities[r].etype == "IFCPRODUCTDEFINITIONSHAPE"]
  reach = _reachable(entities, shape_refs, skip=_BBOX_SKIP)
  for eid in reach:
    e = entities[eid]
    if e.etype == "IFCBOUNDINGBOX" and len(e.args) >= 4:
      corner = _points(entities, set(e.refs[:1]))
      dims = []
      for a in e.args[1:4]:
        m = _NUM_RE.search(a)
        dims.append(float(m.group()) if m else 0.0)
      if corner:
        lo = corner[0]
        return (lo, tuple(lo[k] + abs(dims[k]) for k in range(3)))
  pts = _points(entities, reach)
  if len(pts) < 2:
    return None
  lo = tuple(min(p[k] for p in pts) for k in range(3))
  hi = tuple(max(p[k] for p in pts) for k in range(3))
  if all(hi[k] - lo[k] <= EPS for k in range(3)):
    return None
  return lo, hi


def _overlap(a, b) -> bool:
  return all(a[0][k] < b[1][k] - EPS and b[0][k] < a[1][k] - EPS
             for k in range(3))


def count_clashes(boxes: list[tuple]) -> list[tuple[int, int]]:
  """Pairwise bbox overlaps via a uniform grid (near-linear in practice)."""
  if len(boxes) < 2:
    return []
  spans = [max(b[1][k] - b[0][k] for k in range(3)) for _, b in boxes]
  cell = sorted(spans)[len(spans) // 2] or 1.0
  cell = max(cell, 1e-9)
  grid: dict[tuple, list[int]] = collections.defaultdict(list)
  for idx, (_, (lo, hi)) in enumerate(boxes):
    for cx in range(int(lo[0] // cell), int(hi[0] // cell) + 1):
      for cy in range(int(lo[1] // cell), int(hi[1] // cell) + 1):
        for cz in range(int(lo[2] // cell), int(hi[2] // cell) + 1):
          grid[(cx, cy, cz)].append(idx)
  pairs: set[tuple[int, int]] = set()
  for members in grid.values():
    for i in range(len(members)):
      for j in range(i + 1, len(members)):
        a, b = members[i], members[j]
        if a != b and (min(a, b), max(a, b)) not in pairs:
          if _overlap(boxes[a][1], boxes[b][1]):
            pairs.add((min(a, b), max(a, b)))
  return sorted(pairs)


def check_text(text: str, path: str = "<ifc>") -> dict:
  """Runs all oracle checks on one IFC file's text. Fail-closed."""
  entities, parse_errors = parse_step(text)
  by_type: dict[str, list[Entity]] = collections.defaultdict(list)
  for e in entities.values():
    by_type[e.etype].append(e)

  dangling = sorted({
      r for e in entities.values() for r in e.refs if r not in entities})
  fatal: list[str] = list(parse_errors)
  if dangling:
    fatal.append(
        f"{len(dangling)} dangling reference(s), e.g. "
        + ", ".join(f"#{d}" for d in dangling[:10]))
  for t in REQUIRED_TYPES:
    if t not in by_type:
      fatal.append(f"required entity type missing: {t.title()}")
  if not any(t in by_type for t in SPATIAL_TYPES):
    fatal.append("no spatial structure entity (IfcSite/IfcBuilding/"
                 "IfcBuildingStorey/...)")

  # Products: anything carrying an IfcProductDefinitionShape.
  products = [e for e in entities.values()
              if any(r in entities
                     and entities[r].etype == "IFCPRODUCTDEFINITIONSHAPE"
                     for r in e.refs)]
  no_body, weak_body, boxes = [], [], []
  for p in products:
    shape_refs = [r for r in p.refs
                  if r in entities
                  and entities[r].etype == "IFCPRODUCTDEFINITIONSHAPE"]
    reach = _reachable(entities, shape_refs)
    item_types = {entities[r].etype for r in reach}
    if not (item_types & SOLID_TYPES):
      if "IFCBOUNDINGBOX" in item_types:
        weak_body.append(p)
      else:
        no_body.append(p)
    box = _bbox(entities, p)
    if box:
      boxes.append((p, box))
  if products and len(no_body) == len(products):
    fatal.append(f"all {len(products)} product(s) lack a solid Body "
                 "representation (no_body)")
  elif no_body:
    fatal.append(f"{len(no_body)}/{len(products)} product(s) lack a "
                 "solid Body representation")

  clash_pairs = count_clashes(boxes[:MAX_PRODUCTS])
  label = lambda p: (f"#{p.eid} {p.etype.title()}"
                     + (f" '{p.string_arg(2)}'" if p.string_arg(2) else ""))
  return {
      "path": path,
      "entities": len(entities),
      "products": len(products),
      "product_types": dict(collections.Counter(
          p.etype for p in products).most_common(12)),
      "fatal": fatal[:MAX_ISSUES],
      "fatal_count": len(fatal),
      "no_body": [label(p) for p in no_body[:MAX_ISSUES]],
      "no_body_count": len(no_body),
      "weak_body_count": len(weak_body),
      "clash_count": len(clash_pairs),
      "clashes": [[label(boxes[a][0]), label(boxes[b][0])]
                  for a, b in clash_pairs[:MAX_CLASH_PAIRS]],
      "boxed_products": len(boxes),
  }


def score_key(report: dict) -> tuple:
  """Lexicographic oracle score; smaller is better (monotone rollback).

  (missing deliverables, fatal schema/parse errors, clash total,
   -product inventory, products without body). The inventory term makes
  merging segments into one element to game the clash count a
  regression, not an improvement.
  """
  return (
      report.get("missing", 0),
      report.get("fatal_count", 0),
      report.get("clash_count", 0),
      -report.get("products", 0),
      report.get("no_body_count", 0),
  )


def check_paths(paths: list[str]) -> dict:
  """Aggregated oracle report over the named deliverable IFC paths only.

  Only the exact deliverable paths are read -- never a directory scan
  that might pick up a starter/input IFC instead of the deliverable.
  """
  files, missing = [], 0
  for path in paths:
    try:
      with open(path, "rb") as fh:
        raw = fh.read()
    except OSError as exc:
      missing += 1
      files.append({"path": path, "fatal": [f"unreadable: {exc}"],
                    "fatal_count": 1, "products": 0, "clash_count": 0,
                    "no_body_count": 0, "clashes": [], "no_body": []})
      continue
    if path.lower().endswith(".ifczip"):
      import io
      import zipfile
      try:
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
          names = [n for n in z.namelist() if n.lower().endswith(".ifc")]
          raw = z.read(names[0]) if names else b""
      except Exception as exc:  # fail-closed
        raw = b""
        files.append({"path": path, "fatal": [f"bad ifczip: {exc}"],
                      "fatal_count": 1, "products": 0, "clash_count": 0,
                      "no_body_count": 0, "clashes": [], "no_body": []})
        continue
    files.append(check_text(raw.decode("utf-8", "replace"), path))
  agg = {
      "files": files,
      "missing": missing,
      "fatal_count": sum(f["fatal_count"] for f in files),
      "clash_count": sum(f["clash_count"] for f in files),
      "products": sum(f["products"] for f in files),
      "no_body_count": sum(f["no_body_count"] for f in files),
  }
  agg["score"] = list(score_key(agg))
  agg["ok"] = (missing == 0 and agg["fatal_count"] == 0
               and agg["clash_count"] == 0)
  return agg


def format_report(report: dict, round_no: int, max_rounds: int) -> str:
  """Structured failure list fed back to the agent for bounded repair."""
  lines = [
      f"Harness IFC oracle check (deterministic, run by the harness on "
      f"the deliverable file(s) -- not your self-report), repair round "
      f"{round_no}/{max_rounds}:",
      f"- score (missing, fatal, clashes, -products, no_body) = "
      f"{tuple(report['score'])}; lower is better and the harness keeps "
      f"the best-scoring snapshot, rolling back any regression.",
  ]
  for f in report["files"]:
    lines.append(f"- {f['path']}: {f.get('entities', 0)} entities, "
                 f"{f.get('products', 0)} products, "
                 f"{f.get('clash_count', 0)} bounding-box clash(es), "
                 f"{f.get('no_body_count', 0)} product(s) without solid "
                 f"Body.")
    for msg in f.get("fatal", []):
      lines.append(f"  FATAL: {msg}")
    for name in f.get("no_body", [])[:10]:
      lines.append(f"  NO BODY: {name}")
    for a, b in f.get("clashes", [])[:15]:
      lines.append(f"  CLASH: {a}  <->  {b}")
  lines.append(
      "Fix these in the deliverable IFC itself (reroute/offset clashing "
      "elements, add real solid Body representations, repair dangling "
      "references). Do not merge distinct segments/elements into one "
      "element to reduce the clash count -- product inventory is part "
      "of the score and a drop counts as a regression. Keep every "
      "required element; then finish again with a summary naming the "
      "delivered path.")
  return "\n".join(lines)


def _snap_name(path: str) -> str:
  return hashlib.sha256(os.path.abspath(path).encode()).hexdigest()[:16]


def snapshot(paths: list[str], snap_dir: str) -> dict:
  os.makedirs(snap_dir, exist_ok=True)
  saved = []
  for path in paths:
    if os.path.isfile(path):
      shutil.copyfile(path, os.path.join(snap_dir, _snap_name(path)))
      saved.append(path)
  return {"saved": saved}


def rollback(paths: list[str], snap_dir: str) -> dict:
  restored = []
  for path in paths:
    src = os.path.join(snap_dir, _snap_name(path))
    if os.path.isfile(src):
      parent = os.path.dirname(os.path.abspath(path))
      os.makedirs(parent, exist_ok=True)
      shutil.copyfile(src, path)
      restored.append(path)
  return {"restored": restored}


def main(argv: list[str]) -> int:
  cfg = json.loads(base64.b64decode(argv[1])) if len(argv) > 1 else {}
  action = cfg.get("action", "check")
  paths = cfg.get("paths") or []
  if action == "snapshot":
    out = snapshot(paths, cfg["snap"])
  elif action == "rollback":
    out = rollback(paths, cfg["snap"])
  else:
    out = check_paths(paths)
  print(json.dumps(out))
  return 0


if __name__ == "__main__":
  sys.exit(main(sys.argv))
