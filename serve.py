# Copyright 2026 Google LLC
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

"""Tool-calling harness for any OpenAI-compatible model endpoint.

Connects to `MODEL_BASE_URL` using `MODEL_API_KEY` and `MODEL_NAME`. The model
works in the task container through four built-in tools (`bash`, `read_file`,
`write_file`, `edit_file`) plus the task's own MCP tools, and finishes when it
provides a complete answer without calling a tool. That answer becomes the final
message. Calls go to the Chat Completions API, or to the Responses API for
OpenAI's GPT-6 models (`RESPONSES_MODELS`).

Optional environment variables: `MAX_OUTPUT_TOKENS` (default `32000`),
`COMPACT_AT_TOKENS` (default `150000`), `REASONING_EFFORT` (default `max`
for Claude, GLM, GPT-6 and DeepSeek-V4, `high` for other models), and
`AGENT_BUDGET_SEC` (default `16200`): the agent's own work budget. The
official per-task limit is 6 h, but an agent that works right up to it
risks being cut off mid-deliverable (and CI jobs may cap lower), so the
harness plans to finish inside its budget: an early skeleton-deliverable
checkpoint (~12% of the budget, capped at 15 min; harness-verified at
25%), graded reminders at 50/75/90%, wrap-up from 75%, and a graceful
finish at the budget instead of at the task deadline. `0` disables the
cap.
"""

from __future__ import annotations

import asyncio
import base64
import json
import os
import posixpath
import random
import re
import sys
import time
import types
from typing import Any

import openai
import taskbridge

MODEL = os.environ.get("MODEL_NAME", "")
# The model's highest reasoning level: max for Claude, GLM, GPT-6 and
# DeepSeek-V4, high for the others (Gemini refuses max). REASONING_EFFORT
# overrides it.
MAX_EFFORT_MODELS = ("claude", "glm", "gpt-6", "deepseek-v4")
EFFORT = os.environ.get("REASONING_EFFORT") or (
    "max" if any(m in MODEL.lower() for m in MAX_EFFORT_MODELS) else "high"
)
# OpenAI's GPT-6 models only support function tools combined with
# reasoning_effort on the Responses API. Other models also switch to
# /v1/responses if /v1/chat/completions returns a 400 directing them there.
RESPONSES_MODELS = ("gpt-6",)
RESPONSES_ONLY = re.compile(
    r"/v1/responses|not supported.{0,80} in /v1/chat/completions"
)
# Claude reuses a cached prompt prefix only where a request marks one
# (marked()); other models cache on their own.
CACHE_MARK = "claude" in MODEL.lower()
COMPACT_AT_TOKENS = int(os.environ.get("COMPACT_AT_TOKENS", "150000"))
TOOL_RESULT_CHARS = 16_000
# MCP tools are offered as functions up to this many characters of JSON in all
DIRECT_MCP_CHARS = 40_000
# functions one request may offer (OpenAI's limit), the built-in four included
MAX_TOOLS = 128
KEEP_RECENT_RESULTS = 8
FINISH_MARGIN_SEC = 600
# The agent's own work budget (see module docstring). 4.5 h against the
# official 6 h per-task limit leaves room for image builds before the
# agent starts, grading after it finishes, and lower CI job caps.
AGENT_BUDGET_SEC = float(os.environ.get("AGENT_BUDGET_SEC", "16200"))
# Seconds held back from the task deadline itself when the deadline, not
# the budget, is the binding constraint.
DEADLINE_RESERVE_SEC = 1800
# Graded time reminders, as (fraction of work budget, message). The 75%
# one is the soft deadline: stop exploring and finish the deliverables.
# The first (round 3, 2026-12-19) is the skeleton checkpoint: dev runs
# lost whole tasks when the model endpoint died before any deliverable
# file existed, and the finish-time hard gate cannot help a run that
# never reaches a voluntary finish. Its threshold is not purely
# fractional -- see skeleton_threshold().
SKELETON_FRACTION = 0.12
SKELETON_MAX_SEC = 900.0  # 15 min, however large the budget
SKELETON_CHECK_FRACTION = 0.25
SKELETON_REMINDER = (
    "Skeleton checkpoint: write a complete skeleton version of EVERY"
    " deliverable to its exact required path NOW -- correct format,"
    " full structure (headings, tables, sheets, sections), and your"
    " best current values or clearly-marked estimates where numbers"
    " are not yet final. It must be a valid, submittable file, not a"
    " placeholder or a script that would generate one. Then keep"
    " improving those same files in place. If the model endpoint or"
    " the run dies later, whatever is on disk is the submission, so"
    " an early skeleton is the difference between partial credit and"
    " zero. Verify each skeleton file with ls -l before continuing"
    " your analysis."
)
TIME_REMINDERS = (
    (SKELETON_FRACTION, SKELETON_REMINDER),
    (
        0.5,
        "Half your time budget is used. Make sure a complete, submittable"
        " version of every deliverable exists on disk now, then improve it"
        " in the remaining time.",
    ),
    (
        0.75,
        "Soft deadline: three quarters of your time budget is used. Stop"
        " exploring new approaches. Finish every deliverable, run your"
        " final checks, and prepare to submit; only fix defects from here."
        " List every deliverable file with ls -l at the exact path the"
        " task requires and confirm each one exists and is non-empty.",
    ),
    (
        0.9,
        "90% of your time budget is used. Final checks only: run ls -l on"
        " every deliverable at its required path, verify each exists, is"
        " non-empty and opens, then answer with your summary."
        " Do not start anything new.",
    ),
)


def work_budget(left: float | None, cap: float = AGENT_BUDGET_SEC) -> float:
  """Seconds the agent may spend working before it must finish.

  The binding constraint is whichever comes first: the agent's own budget
  cap, or the task deadline minus a reserve for finishing and grading.
  A cap of 0 (or negative) means no self-imposed budget.

  Args:
    left: Seconds until the task deadline, or `None` if unlimited.
    cap: Self-imposed budget in seconds.

  Returns:
    Work budget in seconds; at least 60 so a nearly-expired task still
    gets a chance to write its summary.
  """
  candidates = []
  if cap > 0:
    candidates.append(cap)
  if left is not None:
    candidates.append(left - DEADLINE_RESERVE_SEC)
  if not candidates:
    return float("inf")
  return max(60.0, min(candidates))


def skeleton_threshold(budget: float) -> float:
  """Elapsed seconds at which the skeleton checkpoint reminder fires.

  12% of the work budget, capped at 15 minutes so a large budget does
  not postpone the first on-disk deliverable; an unlimited budget
  still gets the 15-minute checkpoint. A non-positive budget (should
  not happen; `work_budget` floors at 60) fires immediately.

  Args:
    budget: Work budget in seconds (see `work_budget`).

  Returns:
    Threshold in elapsed seconds.
  """
  if budget == float("inf"):
    return SKELETON_MAX_SEC
  if budget <= 0:
    return 0.0
  return min(SKELETON_FRACTION * budget, SKELETON_MAX_SEC)


def skeleton_check_threshold(budget: float) -> float:
  """Elapsed seconds at which the harness verifies the skeleton on disk.

  25% of the work budget; 30 minutes for an unlimited budget, so the
  check still happens when no cap binds.

  Args:
    budget: Work budget in seconds (see `work_budget`).

  Returns:
    Threshold in elapsed seconds.
  """
  if budget == float("inf"):
    return 2 * SKELETON_MAX_SEC
  if budget <= 0:
    return 0.0
  return SKELETON_CHECK_FRACTION * budget


def reminders_due(
    elapsed: float, budget: float, sent: set[float]
) -> list[tuple[float, str]]:
  """Time reminders whose threshold has passed and not yet been sent.

  The skeleton reminder uses `skeleton_threshold` (fractional, capped
  at 15 min, fires even with an unlimited budget); the rest are plain
  fractions of a finite budget.

  Args:
    elapsed: Seconds since the agent started working.
    budget: Work budget in seconds (see `work_budget`).
    sent: Fractions already reminded; updated in place.

  Returns:
    `(fraction, message)` pairs to inject now, in order.
  """
  due = []
  for fraction, message in TIME_REMINDERS:
    if fraction in sent:
      continue
    if fraction == SKELETON_FRACTION:
      threshold = skeleton_threshold(budget)
    elif budget == float("inf") or budget <= 0:
      continue
    else:
      threshold = fraction * budget
    if elapsed >= threshold:
      sent.add(fraction)
      due.append((fraction, message))
  return due
# Injected once when the agent first tries to finish voluntarily: some
# graders read only files under the required output paths and never see
# the final summary, so an unverified finish can score zero with the
# work done but not on disk (seen in dev runs).
DELIVERABLE_GATE = (
    "Before finishing, verify your deliverables on disk. Run ls -l on"
    " every file the task requires, at the exact path, name and format"
    " it specifies, and open each one to confirm it is complete and"
    " readable. The grader may read only those files and never see your"
    " summary, so anything not written to the required path scores"
    " zero. If anything is missing, empty or in the wrong place, fix it"
    " now. Then answer with your final summary listing each delivered"
    " path."
)


def should_gate(gated: bool, budget_left: float) -> bool:
  """Whether to intercept a voluntary finish for deliverable checks.

  Args:
    gated: Whether the gate already fired this run.
    budget_left: Seconds of work budget remaining (inf if unlimited).

  Returns:
    True once, and only with at least 10 minutes left to act on it.
  """
  return not gated and budget_left >= 600


# --- Iteration round 2 (2026-12-19): harness-side deterministic deliverable
# hard check + input digest injection. Motivated by competitor research
# (input translation / conflict scan / deterministic checkers) and our own
# empty-delivery zero (seismic-diaphragm-shear) despite the soft gate above:
# the agent's self-report is not evidence, so the harness execs in the task
# container itself. Both features are env-switchable for A/B runs
# (PLE_HARD_GATE=0 / PLE_DIGEST=0) and degrade to the old behaviour on any
# failure.
HARD_GATE = os.environ.get("PLE_HARD_GATE", "1") not in ("0", "false", "False")
# Round 3: early skeleton checkpoint + harness verification at 25%.
SKELETON_ENABLED = os.environ.get("PLE_SKELETON", "1") not in (
    "0", "false", "False")
DIGEST_ENABLED = os.environ.get("PLE_DIGEST", "1") not in ("0", "false", "False")
DIGEST_MAX_CHARS = int(os.environ.get("PLE_DIGEST_MAX_CHARS", "40000"))
MAX_GATE_BOUNCES = 2
# IFC oracle (2026-12-21): harness-side deterministic parse/schema/clash
# check on .ifc deliverables with bounded repair rounds and monotone
# snapshot rollback. The checker source (ifc_oracle.py beside this file)
# is streamed into the container over exec stdin on every call, so the
# agent cannot edit the oracle it is graded by. PLE_IFC_ORACLE=0 ablates.
IFC_ORACLE_ENABLED = os.environ.get("PLE_IFC_ORACLE", "1") not in (
    "0", "false", "False")
IFC_MAX_ROUNDS = int(os.environ.get("PLE_IFC_ROUNDS", "3"))


def _ifc_oracle_source() -> str:
  try:
    with open(os.path.join(os.path.dirname(os.path.abspath(__file__)),
                           "ifc_oracle.py")) as fh:
      return fh.read()
  except OSError:
    return ""


IFC_ORACLE_SOURCE = _ifc_oracle_source() if IFC_ORACLE_ENABLED else ""

_DELIVERABLE_EXTS = (
    "pdf|docx|xlsx|xls|csv|tsv|zip|ifc|ifczip|dxf|dwg|json|md|txt|png|"
    "jpg|jpeg|py|pptx|xml|html|step|stp|iges|igs"
)
_PATH_RE = re.compile(
    r"(?<![\w@.-])("
    r"(?:/[\w.@+~-]+)+"
    r"|(?:[\w.@+~-]+/)+[\w.@+~-]+"
    r"|[\w][\w.@+~-]*\.(?:" + _DELIVERABLE_EXTS + r")"
    r")(?![\w-])",
    re.I,
)
# Words that mark a path in the instruction as something to produce (as
# opposed to an input file that merely gets mentioned). Input paths that
# slip through are harmless: they exist, so the hard check passes them.
_PRODUCE_RE = re.compile(
    r"deliver|output|submit|submission|save|write|create|produce|provide|"
    r"named|upload|export|generate|prepare|required|place|store|put\b|"
    r"file called|report to|memo to",
    re.I,
)
_MCP_CLAIM_RE = re.compile(
    r"\bMCP\b|app state|submitted (via|through|in) the|"
    r"entered (via|through|in) the|recorded in the (app|system|portal)",
    re.I,
)


def parse_deliverable_paths(
    text: str, *, keyword_only: bool = False, cap: int = 24
) -> list[str]:
  """Extracts plausible deliverable file paths from instruction/summary text.

  Args:
    text: Task instruction or the agent's finish summary.
    keyword_only: Keep only paths near produce/output wording (used for the
      instruction, which also names many input files).
    cap: Maximum paths returned.

  Returns:
    Deduplicated paths in order of appearance. Globs, placeholders, URLs
    and bare version-like tokens are excluded.
  """
  out: list[str] = []
  for m in _PATH_RE.finditer(text or ""):
    path = m.group(1).strip("`'\".,;:()[]")
    if (
        not path
        or path in out
        or any(c in path for c in "*{}<>$|")
        or path.lower().startswith(("http", "www."))
        or re.fullmatch(r"[\d.]+", path)
        or path.rsplit(".", 1)[-1].lower() in ("com", "org", "net", "io")
        or "://" in text[max(0, m.start() - 12):m.start() + 2]
        or any(seg.rsplit(".", 1)[-1].lower() in ("com", "org", "net", "io")
               for seg in path.split("/")[:-1])
    ):
      continue
    if keyword_only:
      window = text[max(0, m.start() - 200):m.start()]
      if not _PRODUCE_RE.search(window):
        continue
    out.append(path)
    if len(out) >= cap:
      break
  return out


# Run inside the task container (stdlib only) via `session.exec`. Reads a
# base64 JSON config {paths, since} from argv[1] and prints one JSON line:
# per-path existence/size/zip-CRC verdicts plus recently modified files.
HARD_CHECK_SCRIPT = r"""
import base64, json, os, sys, zipfile
cfg = json.loads(base64.b64decode(sys.argv[1]))
checked = []
for p in cfg["paths"]:
    info = {"path": p, "exists": False, "size": 0, "is_dir": False,
            "entries": 0, "zip_ok": None}
    try:
        st = os.stat(p)
        info["exists"] = True
        info["size"] = st.st_size
        info["is_dir"] = os.path.isdir(p)
        if info["is_dir"]:
            info["entries"] = len(os.listdir(p))
        elif p.lower().endswith((".zip", ".xlsx", ".docx", ".pptx")):
            try:
                with zipfile.ZipFile(p) as z:
                    info["zip_ok"] = z.testzip() is None
            except Exception:
                info["zip_ok"] = False
    except OSError:
        pass
    checked.append(info)
recent, seen = [], 0
for root, dirs, files in os.walk("."):
    dirs[:] = [d for d in dirs if d not in
               (".git", "__pycache__", "node_modules", ".venv")]
    if root.count(os.sep) > 7:
        dirs[:] = []
        continue
    for name in files:
        seen += 1
        if seen > 30000:
            break
        fp = os.path.join(root, name)
        try:
            st = os.stat(fp)
        except OSError:
            continue
        if st.st_size > 0 and st.st_mtime >= cfg["since"] - 120:
            recent.append({"path": fp[2:] if fp.startswith("./") else fp,
                           "size": st.st_size, "mtime": st.st_mtime})
recent.sort(key=lambda r: -r["mtime"])
print(json.dumps({"checked": checked, "recent": recent[:30]}))
"""


def evaluate_hard_check(
    data: dict[str, Any], named_paths: list[str], summary: str
) -> tuple[bool, str]:
  """Judges a hard-check result and formats the report for the agent.

  Args:
    data: Parsed JSON from HARD_CHECK_SCRIPT.
    named_paths: Paths the instruction/summary claim as deliverables.
    summary: The agent's finish summary (for MCP-delivery claims).

  Returns:
    (ok, report). ok is False when a named path is missing/empty/corrupt,
    or when nothing is named and no recent non-empty file exists (unless
    the summary credibly claims delivery through an MCP app, which leaves
    no file -- seen in dev runs scoring 0.955 with zero files).
  """
  problems: list[str] = []
  lines = ["Harness deliverable check (run by the harness itself in the "
           "container; this is measured, not your self-report):"]
  checked = {c["path"]: c for c in data.get("checked") or []}
  for path in named_paths:
    c = checked.get(path) or {}
    if not c.get("exists"):
      problems.append(f"MISSING: {path}")
      lines.append(f"- MISSING (does not exist): {path}")
    elif c.get("is_dir") and not c.get("entries"):
      problems.append(f"EMPTY DIR: {path}")
      lines.append(f"- EMPTY DIRECTORY: {path}")
    elif not c.get("is_dir") and not c.get("size"):
      problems.append(f"EMPTY: {path}")
      lines.append(f"- EMPTY FILE (0 bytes): {path}")
    elif c.get("zip_ok") is False:
      problems.append(f"CORRUPT ZIP: {path}")
      lines.append(f"- CORRUPT (zip CRC/open failed): {path}")
    else:
      lines.append(f"- OK: {path} ({c.get('size', 0)} bytes)")
  recent = data.get("recent") or []
  if recent:
    lines.append("Recently modified non-empty files:")
    lines += [f"- {r['path']} ({r['size']} bytes)" for r in recent[:10]]
  if not named_paths and not recent:
    if _MCP_CLAIM_RE.search(summary or ""):
      lines.append(
          "No deliverable files found, but your summary claims delivery "
          "through the task's app/MCP state; accepting that claim.")
    else:
      problems.append("no deliverable named and no recent files")
      lines.append(
          "- No deliverable path was named in your summary and no "
          "recently modified non-empty file exists in the working tree.")
  if problems:
    lines.append(
        "Do not finish yet. Create/fix the deliverable file(s) at the "
        "exact required path(s) above (or, if delivery is through the "
        "task's MCP app state rather than files, say so explicitly), "
        "verify with ls -l, then finish again with a summary naming "
        "each delivered path.")
  return not problems, "\n".join(lines)


# Files that are working notes, not deliverables: their existence does
# not satisfy the skeleton checkpoint.
_NON_DELIVERABLE_BASENAMES = frozenset({"constraint_register.md"})


def evaluate_skeleton_check(
    data: dict[str, Any], named_paths: list[str]
) -> tuple[bool, str]:
  """Judges whether an early skeleton deliverable exists on disk.

  Args:
    data: Parsed JSON from HARD_CHECK_SCRIPT.
    named_paths: Deliverable paths parsed from the instruction.

  Returns:
    (ok, message). ok when at least one named deliverable exists and
    is non-empty (or, with no named paths, any recently modified
    non-empty file that is not just the constraint register). When
    not ok, message is the urgent reminder to inject.
  """
  checked = {c["path"]: c for c in data.get("checked") or []}
  present = [
      p for p in named_paths
      if (checked.get(p) or {}).get("exists")
      and ((checked.get(p) or {}).get("size")
           or (checked.get(p) or {}).get("entries"))
  ]
  if present:
    return True, f"skeleton on disk: {', '.join(present)}"
  recent = [
      r for r in (data.get("recent") or [])
      if posixpath.basename(r["path"]) not in _NON_DELIVERABLE_BASENAMES
  ]
  if not named_paths and recent:
    return True, f"skeleton on disk (recent file): {recent[0]['path']}"
  missing = [p for p in named_paths if p not in present]
  lines = [
      "URGENT skeleton checkpoint failed: the harness checked the"
      " container itself and no deliverable file exists on disk yet."
      " If this run or the model endpoint dies now, the score is zero"
      " no matter how much analysis you have done.",
  ]
  if missing:
    lines.append(
        "Required deliverable path(s) not yet on disk: "
        + ", ".join(missing) + ".")
  if recent:
    lines.append(
        "Recently modified files (none at a required deliverable"
        " path): " + ", ".join(r["path"] for r in recent[:5]) + ".")
  lines.append(
      "Stop analysing. Right now, write a complete skeleton version"
      " of every deliverable at its exact required path -- correct"
      " format and full structure, best current values or"
      " clearly-marked estimates -- verify with ls -l, then resume"
      " improving those same files in place.")
  return False, "\n".join(lines)


def compose_final_message(
    base: str, data: dict[str, Any] | None, named_paths: list[str]
) -> str:
  """Builds a final message that states the deliverable paths on disk.

  Used when the run ends without a model-written summary (endpoint
  death, exhausted retries, time up): some graders read the final
  message, so it must name what is actually on disk, measured by the
  harness rather than claimed by the agent.

  Args:
    base: Existing summary text, or "" if none.
    data: Parsed JSON from HARD_CHECK_SCRIPT, or None if unavailable.
    named_paths: Deliverable paths parsed from the instruction.

  Returns:
    Final message text; `base` unchanged if the disk state is unknown
    and base is non-empty, else a measured listing (or an explicit
    statement that no deliverable file was found).
  """
  if data is None:
    return base or (
        "The run ended before a final summary could be written; any"
        " deliverables on disk are the submission.")
  checked = {c["path"]: c for c in data.get("checked") or []}
  on_disk = [
      f"{p} ({(checked.get(p) or {}).get('size', 0)} bytes)"
      for p in named_paths
      if (checked.get(p) or {}).get("exists")
      and ((checked.get(p) or {}).get("size")
           or (checked.get(p) or {}).get("entries"))
  ]
  recent = [
      f"{r['path']} ({r['size']} bytes)"
      for r in (data.get("recent") or [])
      if posixpath.basename(r["path"]) not in _NON_DELIVERABLE_BASENAMES
  ]
  listing = on_disk or recent[:10]
  if listing and all(p.split(" (")[0] in base for p in listing):
    return base
  if listing:
    note = "Deliverable file(s) on disk: " + "; ".join(listing) + "."
  else:
    note = ("No deliverable file was found on disk when the run ended;"
            " delivery, if any, is through the task's app/MCP state.")
  return f"{base}\n{note}".strip() if base else note


# Input digest: stdlib-only scan run in the container at task start. Gives
# the model the file census, small tables in full, verbatim conflict lines
# (superseded/RFI/record-set/...), rule lines (shall/must/limits), PDF first
# pages when pdftotext exists, DXF layer/label census and xlsx sheet names.
# Every section is capped and failure-isolated; the harness clips the total.
DIGEST_SCRIPT = r"""
import collections, os, re, shutil, subprocess, sys, zipfile

CONFLICT = re.compile(
    r"superseded|differ|record set|not for construction|\bvoid\b|addendum|"
    r"errata|governing|prevails|as[- ]built|erected|replaced by|do not use|"
    r"obsolete|\bRFI\b", re.I)
RULE = re.compile(
    r"\bshall\b|\bmust\b|required|minimum|maximum|not exceed|at least|"
    r"at most|\u2264|\u2265|tolerance|shall not", re.I)
SKIP_DIRS = {".git", "__pycache__", "node_modules", ".venv"}
files = []
for root, dirs, names in os.walk("."):
    dirs[:] = [d for d in dirs if d not in SKIP_DIRS and not d.startswith(".")]
    if root.count(os.sep) > 6:
        dirs[:] = []
        continue
    for n in names:
        fp = os.path.join(root, n)
        try:
            files.append((fp[2:] if fp.startswith("./") else fp,
                          os.path.getsize(fp)))
        except OSError:
            pass
        if len(files) >= 5000:
            break
files.sort()
out = []
counts = collections.Counter(
    os.path.splitext(f)[1].lower() or "(none)" for f, _ in files)
out.append("== File census: %d files, %.1f MB ==" % (
    len(files), sum(s for _, s in files) / 1e6))
out.append("by extension: " + ", ".join(
    "%s x%d" % kv for kv in counts.most_common(20)))
out.append("\n".join("%s (%d B)" % (f, s) for f, s in files[:120]))
if len(files) > 120:
    out.append("... and %d more files" % (len(files) - 120))

conflict, rule, seen_lines = [], [], set()
def scan(source, text):
    for i, line in enumerate(text.splitlines(), 1):
        line = line.strip()
        if not line or len(line) > 300 or line in seen_lines:
            continue
        if CONFLICT.search(line) and len(conflict) < 70:
            seen_lines.add(line)
            conflict.append("%s:%d: %s" % (source, i, line[:240]))
        elif RULE.search(line) and len(rule) < 70:
            seen_lines.add(line)
            rule.append("%s:%d: %s" % (source, i, line[:240]))

def read_text(path, limit):
    try:
        with open(path, "rb") as fh:
            data = fh.read(limit)
    except OSError:
        return ""
    if b"\0" in data[:4096]:
        return ""
    return data.decode("utf-8", "replace")

tables, table_chars = [], 0
for f, size in files:
    ext = os.path.splitext(f)[1].lower()
    if ext in (".md", ".txt", ".csv", ".tsv", ".json", ".xml") and size <= 300000:
        text = read_text(f, 300000)
        if text:
            scan(f, text)
            if ext in (".csv", ".tsv", ".md", ".txt") and size <= 16000 \
                    and table_chars < 12000:
                tables.append("--- %s ---\n%s" % (f, text[:4000]))
                table_chars += min(len(text), 4000)

pdf_texts = []
if shutil.which("pdftotext"):
    pdfs = [f for f, _ in files if f.lower().endswith(".pdf")][:6]
    total = 0
    for f in pdfs:
        try:
            r = subprocess.run(
                ["pdftotext", "-f", "1", "-l", "6", "-layout", f, "-"],
                capture_output=True, timeout=10)
            text = r.stdout.decode("utf-8", "replace")
        except Exception:
            text = ""
        if text.strip():
            scan(f + " (pdf)", text)
            if total < 8000:
                pdf_texts.append("--- %s (first pages) ---\n%s"
                                 % (f, text[:2000]))
                total += min(len(text), 2000)

dxf_notes = []
for f, size in [x for x in files if x[0].lower().endswith(".dxf")][:3]:
    if size > 5000000:
        continue
    text = read_text(f, 5000000)
    if not text:
        continue
    lines = text.splitlines()
    entities, layers, labels = collections.Counter(), collections.Counter(), []
    entity = ""
    for i in range(0, len(lines) - 1, 2):
        code, value = lines[i].strip(), lines[i + 1].strip()
        if code == "0":
            entity = value
            entities[value] += 1
        elif code == "8" and value:
            layers[value] += 1
        elif code == "1" and entity in ("TEXT", "MTEXT", "ATTRIB") \
                and value and len(labels) < 40:
            labels.append(value[:80])
    dxf_notes.append(
        "%s: entities %s; layers %s; labels %s" % (
            f, dict(entities.most_common(12)),
            dict(layers.most_common(20)), labels))

xlsx_notes = []
for f, _ in [x for x in files if x[0].lower().endswith(".xlsx")][:6]:
    try:
        with zipfile.ZipFile(f) as z:
            wb = z.read("xl/workbook.xml").decode("utf-8", "replace")
        sheets = re.findall(r'<sheet[^>]*name="([^"]+)"', wb)
        xlsx_notes.append("%s: sheets %s" % (f, sheets))
    except Exception:
        pass

if tables:
    out.append("\n== Small tables/text files (full or head) ==\n"
               + "\n".join(tables))
if pdf_texts:
    out.append("\n== PDF first pages (pdftotext) ==\n" + "\n".join(pdf_texts))
if conflict:
    out.append("\n== Conflict / supersession lines (verbatim) ==\n"
               + "\n".join(conflict))
if rule:
    out.append("\n== Rule / limit lines (verbatim) ==\n" + "\n".join(rule))
if dxf_notes:
    out.append("\n== DXF census ==\n" + "\n".join(dxf_notes))
if xlsx_notes:
    out.append("\n== Workbook sheets ==\n" + "\n".join(xlsx_notes))
sys.stdout.write("\n".join(out))
"""


# Retries with exponential backoff (+ jitter) for transient failures:
# dropped streams, connection errors, 408/409/429 and 5xx. Round 3
# (2026-12-19): dev runs lost whole tasks to endpoint outages that
# outlasted the old ~8-minute total window, so endpoint-unavailable
# failures (classify_failure) get a longer schedule totalling ~15
# minutes of waiting; other transient failures keep the old window.
# Both are capped by the time left before the reserve (next_retry_wait),
# so a long window never eats the finish margin.
RETRY_WAITS = (5, 15, 30, 60, 120, 240)
ENDPOINT_RETRY_WAITS = (5, 15, 30, 60, 120, 180, 240, 240)
# Hard caps on cumulative waiting within one complete() call, however
# Retry-After headers or jitter stretch individual waits.
RETRY_WAIT_CAPS = {"endpoint": 900.0, "transient": 470.0}
# Seconds of work-budget time to leave for the retry attempt itself
# when a wait is truncated by the deadline.
RETRY_ATTEMPT_MARGIN_SEC = 120.0
# How endpoints and proxies word a transient failure. Checked before the
# bad-request type/code: some routers label a dropped upstream stream
# `invalid_request_error` (seen in dev runs: "stream disconnected before
# completion: stream closed before response.completed"), and retrying the
# unchanged request is exactly right there.
TRANSIENT = re.compile(
    r"disconnect|connection|closed before|stream (closed|ended|error|cut)"
    r"|timed? ?out|reset by peer|broken pipe|eof|upstream|overloaded"
    r"|rate.?limit|too many requests|temporar|unavailable|bad gateway"
    r"|gateway timeout|internal (server )?error|server error|try again",
    re.I,
)
# The subset of transient wording that means the endpoint itself is
# unavailable (outage, dropped connection, upstream down), as opposed
# to a request-scoped transient (rate limit, generic 5xx wording).
# Only this class gets the long retry window: waiting out an outage
# is worthwhile, waiting 15 minutes on a rate limit is not. A genuine
# bad request matches neither TRANSIENT nor this and is never retried
# unchanged (remedy() gets first chance at 400s in complete()).
ENDPOINT_DOWN = re.compile(
    r"disconnect|connection|closed before|stream (closed|ended|error|cut)"
    r"|reset by peer|broken pipe|eof|upstream|overloaded|unavailable"
    r"|bad gateway|gateway timeout|service unavailable|no healthy"
    r"|connection (refused|reset|aborted|closed)|network is unreachable"
    r"|name resolution|temporary failure in name",
    re.I,
)
# HTTP statuses that mean the endpoint/gateway, not the request, failed.
_ENDPOINT_STATUSES = frozenset({408, 502, 503, 504})


def classify_failure(exc: BaseException) -> str:
  """Classifies a failed model call for retry-window selection.

  Args:
    exc: The failure from a model call (already known retryable, or
      being checked).

  Returns:
    "endpoint" for endpoint-unavailable failures (connection errors,
    dropped streams, 408/502/503/504, ENDPOINT_DOWN wording) -- these
    get ENDPOINT_RETRY_WAITS; "transient" for other retryable
    failures (429, other 5xx, TRANSIENT wording); "bad_request" for
    everything else, which must not be retried unchanged.
  """
  status = getattr(exc, "status_code", None)
  if status in _ENDPOINT_STATUSES:
    return "endpoint"
  # StreamCut is defined below; match by name to avoid a forward ref.
  if type(exc).__name__ in ("StreamCut", "APIConnectionError",
                            "APITimeoutError"):
    return "endpoint"
  message = str(exc)
  if ENDPOINT_DOWN.search(message):
    return "endpoint"
  if status == 429 or (isinstance(status, int) and status >= 500):
    return "transient"
  if TRANSIENT.search(message):
    return "transient"
  return "bad_request"


def next_retry_wait(
    kind: str,
    attempt: int,
    *,
    waited: float = 0.0,
    left: float | None = None,
    reserve: float = 0.0,
    retry_after: float = 0.0,
    jitter: float = 1.0,
) -> float | None:
  """Seconds to wait before the next retry, or None to give up.

  Deadline-aware: a wait never crosses into the reserve, and when the
  deadline truncates a wait it still leaves RETRY_ATTEMPT_MARGIN_SEC
  for the retry attempt itself -- sleeping right up to the reserve
  would leave no time to use the recovered endpoint. Cumulative
  waiting in one call is capped per failure class.

  Args:
    kind: classify_failure() result ("endpoint" / "transient").
    attempt: Retries already waited through (0 = first failure).
    waited: Cumulative seconds already waited in this call.
    left: Seconds until the task deadline, or None if unlimited.
    reserve: Seconds before the deadline to stop working by.
    retry_after: Endpoint's Retry-After hint in seconds (capped 600).
    jitter: Multiplier >= 1 applied to the scheduled wait.

  Returns:
    Wait in seconds (>= 1), or None when the schedule/cap is exhausted
    or the deadline leaves no room to wait and still attempt.
  """
  schedule = ENDPOINT_RETRY_WAITS if kind == "endpoint" else RETRY_WAITS
  if attempt >= len(schedule):
    return None
  wait = schedule[attempt] * jitter
  if retry_after:
    wait = max(wait, min(retry_after, 600.0))
  cap_left = RETRY_WAIT_CAPS.get(kind, RETRY_WAIT_CAPS["transient"]) - waited
  if cap_left < 1:
    return None
  wait = min(wait, cap_left)
  if left is not None:
    room = left - reserve - RETRY_ATTEMPT_MARGIN_SEC
    if room < 1:
      return None
    wait = min(wait, room)
  return max(1.0, wait)


# How endpoints word an error saying the conversation no longer fits (xAI's:
# "maximum prompt length is N but the request contains M tokens"). OpenAI's
# error for too many tools ("'tools': array too long") does not match.
CONTEXT_FULL = re.compile(
    r"context.?(length|window|size|limit)|maximum context|too many"
    r" tokens|prompt is too long|maximum prompt length"
    r"|(input|prompt|request|messages?)\b[^.]{0,40}(too long|exceed)"
    r"|exceed[^.]{0,40}(token|context)",
    re.I,
)
# The context window and the prompt's share of it, as vLLM, OpenAI, Anthropic,
# Gemini and xAI word them in such an error.
WINDOW_RE = re.compile(
    r"maximum context length (?:is |of )?(\d+)"
    r"|context (?:window|length|size)(?: limit)?(?: is| of)? (\d+)"
    r"|tokens? > (\d+) maximum|maximum number of tokens allowed \((\d+)\)"
    r"|maximum prompt length is (\d+)",
    re.I,
)
PROMPT_RE = re.compile(
    r"(\d+) input tokens|(\d+) in the messages|prompt is too long: (\d+)"
    r"|input token count \((\d+)\)|request contains (\d+) tokens",
    re.I,
)
MIN_OUTPUT = 1024  # the fewest output tokens to ask for
# characters an unread tool result keeps, however full the context
UNREAD_KEEP = 600
# tokens left free in the window, since tokenizers count a little differently
CONTEXT_MARGIN = 1024
# How endpoints word an error refusing a parameter or value outright, unlike one
# that names a smaller maximum.
UNSUPPORTED = re.compile(
    r"unsupported|unrecogni[sz]ed|unknown|not supported|does not support|not"
    r" (allowed|permitted)"
    r"|extra (inputs|fields)|unexpected",
    re.I,
)
# The standard fields of a streamed tool call, of its function, and of a reply's
# delta. Any other field an endpoint sends goes back with the message: Gemini
# refuses a tool call without its thought signature, which comes in the call's
# extra_content.
CALL_FIELDS = {"index", "id", "type", "function"}
FUNCTION_FIELDS = {"name", "arguments"}
DELTA_FIELDS = {
    "role",
    "content",
    "tool_calls",
    "function_call",
    "refusal",
    "audio",
    "annotations",
    "reasoning_content",
    "reasoning",
}

client = openai.AsyncOpenAI(
    base_url=os.environ.get("MODEL_BASE_URL"),
    api_key=os.environ.get("MODEL_API_KEY") or "none",
    max_retries=0,
    timeout=900,
)

SYSTEM = """You are an expert engineer working on a task in a Linux container. Your tools act inside it: bash (it \
starts in {workdir}), read_file, write_file and edit_file. The container has no internet access.{mcp}

How to work:
- Read the whole task, then look at the files you were given before choosing an approach.
- Work in small, verified steps. Compute numbers with code rather than by hand, and check units.
- Early on, write constraint_register.md in the working directory: one row per governing constraint with its \
value, source document and section/page, status (governing / superseded / conflicting) and how your \
deliverable satisfies it. Update it whenever you find a newer or conflicting source, and re-check the \
register against the finished deliverables before you finish. Never use a superseded value.
- When the task says how the result is checked (a time limit, a format, a test), check it that way yourself.
- Only files on disk are graded. Your final summary message may not be read by the grader at all, so a \
deliverable that exists only in your reply scores zero. Write each deliverable exactly where, under the name \
and in the format the task asks for. Write it early, then improve it. If the task names an output path, that \
exact path must hold the finished file; a copy elsewhere does not count.
- Skeleton first: within about the first 15 minutes (you will be reminded at ~12% of your budget, and the \
harness itself checks the disk at ~25%), write a complete skeleton version of EVERY deliverable at its exact \
required path -- correct format, full structure (headings, tables, sheets, sections), best current values or \
clearly-marked estimates. It must be a valid, submittable file, not a placeholder. Then iterate on those same \
files in place. Runs die without warning (endpoint outages, cutoffs); whatever is on disk is the submission, \
so an early skeleton earns partial credit where analysis alone earns zero. Never leave the only copy of your \
work in this conversation or in a script that has not been run.
- Produce office and binary formats (docx, xlsx, pdf, ...) with code, such as python3 and the libraries in the \
container, so they are real files of that format.
- Before you finish, run ls -l on every deliverable at its required path, confirm each exists and is \
non-empty, and open every deliverable again to check that it is complete and readable.
- You have a time budget of about {minutes} minutes; the budget left is shown after the results of your tools, \
and you will be reminded at the skeleton checkpoint and at 50%, 75% and 90%. Plan to have complete deliverables well before it runs out: a \
finished, checked result inside the budget beats a better one that is cut off.

When the work is done, answer without calling a tool: a short summary of what you delivered (the path of each file) \
and the key results. Remember the files, not this summary, are what is graded."""

MCP_DIRECT = """

The task also offers its own tools (the functions named <server>__<tool>)."""

MCP_CATALOG = """

The task also offers its own tools, listed below by server. Call mcp_find to see a tool's parameters, then mcp_call \
to run it.
{catalog}"""

SUMMARY_PROMPT = """The conversation is getting long, so the earlier turns will be removed. Write notes that let you \
continue without them: what the task requires (including every required deliverable path, verbatim), what you found \
in the files, the governing constraints and which sources are superseded (your constraint_register.md), every file \
you created or changed (with its path and state), the numbers and decisions so far, and what remains to do. Be specific."""


def tool(
    name: str, description: str, required: list[str], **properties: Any
) -> dict[str, Any]:
  """Builds an OpenAI function-tool definition dictionary.

  Args:
    name: Tool function name.
    description: Human-readable tool description.
    required: List of required parameter names.
    **properties: Parameter JSON Schema definitions keyed by parameter name.

  Returns:
    An OpenAI function-tool specification dictionary.
  """
  return {
      "type": "function",
      "function": {
          "name": name,
          "description": description,
          "parameters": {
              "type": "object",
              "properties": properties,
              "required": required,
          },
      },
  }


TOOLS = [
    tool(
        "bash",
        "Run a bash command in the task container and return its exit code and"
        " output. Each call starts a new shell in the working directory: only"
        " files persist between calls.",
        ["command"],
        command={"type": "string"},
        timeout_sec={
            "type": "integer",
            "description": (
                "Stop the command after this many seconds (default 120)."
            ),
        },
    ),
    tool(
        "read_file",
        "Read a text file from the task container.",
        ["path"],
        path={"type": "string"},
    ),
    tool(
        "write_file",
        "Create or overwrite a file in the task container; parent directories"
        " are created.",
        ["path", "content"],
        path={"type": "string"},
        content={"type": "string"},
        append={
            "type": "boolean",
            "description": (
                "Add to the end of the file instead (write a large file in"
                " parts)."
            ),
        },
    ),
    tool(
        "edit_file",
        "Replace exact text in a file. old_text must occur exactly once unless"
        " replace_all is true.",
        ["path", "old_text", "new_text"],
        path={"type": "string"},
        old_text={"type": "string"},
        new_text={"type": "string"},
        replace_all={"type": "boolean"},
    ),
]
MCP_TOOLS = [
    tool(
        "mcp_find",
        "Show the description and parameters of the task's own tools that match"
        " a query.",
        ["query"],
        query={
            "type": "string",
            "description": "A tool name, or words describing what you need.",
        },
    ),
    tool(
        "mcp_call",
        "Run one of the task's own tools.",
        ["tool", "arguments"],
        tool={"type": "string", "description": "The tool's name as listed."},
        arguments={"type": "object"},
    ),
]


def clip(text: str, limit: int = TOOL_RESULT_CHARS) -> str:
  """Truncates `text` in the middle if it exceeds `limit` characters.

  Args:
    text: String to clip.
    limit: Maximum character length before truncation.

  Returns:
    The original string if within `limit`, or a middle-truncated string.
  """
  if len(text) <= limit:
    return text
  head = limit * 2 // 3
  return (
      f"{text[:head]}\n[... {len(text) - limit} characters cut"
      f" ...]\n{text[-(limit - head):]}"
  )


def parse_arguments(call: dict[str, Any]) -> dict[str, Any] | str:
  """Parses a tool call's arguments into a dict or returns an error string.

  Rewrites `call["arguments"]` as canonical JSON (`"{}"` when invalid) because
  endpoints reject conversations containing malformed tool-call arguments.

  Args:
    call: Tool-call dictionary with an `arguments` JSON string field.

  Returns:
    The parsed arguments dictionary, or an error string for the model.
  """

  def reject(constant):
    raise ValueError(f"{constant} is not valid JSON")

  try:
    args = json.loads(call["arguments"] or "{}", parse_constant=reject)
    if not isinstance(args, dict):
      raise ValueError("the arguments must be a JSON object")
    call["arguments"] = (
        json.dumps(args, ensure_ascii=False)
        .encode("utf-8", "replace")
        .decode("utf-8")
    )
    return args
  except ValueError as exc:
    call["arguments"] = "{}"
    return (
        f"error: the arguments are not a valid JSON object ({exc}); send the"
        " call again"
    )


def unique_name(name: str, taken: Any) -> str:
  """Truncates `name` to 64 chars and appends `_2`, `_3`, ... if in `taken`.

  Args:
    name: Desired function name.
    taken: Collection or mapping of already-used function names.

  Returns:
    A unique function name of at most 64 characters.
  """
  candidate, n = name[:64], 1
  while candidate in taken:
    n += 1
    candidate = f"{name[:63 - len(str(n))]}_{n}"
  return candidate


def visible(text: str) -> str:
  """Strips `<think>...</think>` reasoning blocks from `text`.

  Args:
    text: Assistant response content string.

  Returns:
    The trimmed response text with inline `<think>` blocks removed.
  """
  return re.sub(r"<think>.*?(</think>|$)", "", text or "", flags=re.S).strip()


def extra_fields(part: Any, known: set[str]) -> dict[str, Any]:
  """Extracts non-null extra fields from a streamed SDK object `part`.

  The OpenAI SDK stores undeclared provider fields in `part.model_extra`.

  Args:
    part: Streamed Pydantic model object (delta, tool call, or function).
    known: Set of standard field names to exclude.

  Returns:
    Dictionary of extra fields not in `known` whose values are not `None`.
  """
  fields = dict(getattr(part, "model_extra", None) or {})
  # Some SDK/endpoint combinations surface these as declared attributes
  # instead of model_extra. Gemini rejects a replayed tool call whose
  # extra_content.thought_signature was dropped, so capture them either way.
  for key in ("extra_content", "thought_signature", "provider_specific_fields"):
    if key not in fields:
      value = getattr(part, key, None)
      if value is not None:
        fields[key] = value
  return {k: v for k, v in fields.items() if k not in known and v is not None}


def merged(old: Any, new: Any, key: str = "") -> Any:
  """Merges a single delta's extra field value `new` into `old`.

  Merges dictionaries key-by-key, concatenates lists, and replaces scalars.
  Delegates `thinking_blocks` lists to `thinking_blocks()`.

  Args:
    old: Accumulated field value so far.
    new: Incoming delta field value.
    key: Field name being merged.

  Returns:
    The merged field value.
  """
  if key == "thinking_blocks" and isinstance(new, list):
    return thinking_blocks(old if isinstance(old, list) else [], new)
  if isinstance(old, dict) and isinstance(new, dict):
    return {**old, **{k: merged(old.get(k), v, k) for k, v in new.items()}}
  if isinstance(old, list) and isinstance(new, list):
    return old + new
  return new


def thinking_blocks(
    blocks: list[dict[str, Any]], new: list[Any]
) -> list[dict[str, Any]]:
  """Accumulates streamed Claude `thinking_blocks` deltas.

  Joins consecutive deltas into the current block until a `signature` closes it;
  redacted blocks (containing `data`) arrive whole and are kept separate.

  Args:
    blocks: Existing list of accumulated thinking blocks.
    new: New list of thinking block deltas from the stream chunk.

  Returns:
    Updated list of thinking block dictionaries.
  """
  out = [dict(b) for b in blocks]
  for b in new:
    if not isinstance(b, dict):
      continue
    last = out[-1] if out else None
    if (
        last is None
        or last.get("signature")
        or last.get("data")
        or b.get("data")
        or last.get("type") != b.get("type")
    ):
      out.append(dict(b))
      continue
    last["thinking"] = (last.get("thinking") or "") + (b.get("thinking") or "")
    if b.get("signature"):
      last["signature"] = b["signature"]
  return out


def signed(block: Any) -> bool:
  """Returns whether `block` has a `signature` or redacted `data` field.

  Args:
    block: Candidate thinking block dictionary.

  Returns:
    `True` if Claude will accept `block` in a subsequent turn, else `False`.
  """
  return isinstance(block, dict) and bool(
      block.get("signature") or block.get("data")
  )


def drop_thinking(
    message: dict[str, Any], unless: Any = lambda block: False
) -> dict[str, Any]:
  """Filters `thinking_blocks` in `message`, keeping blocks matching `unless`.

  Args:
    message: Assistant message dictionary to modify in place.
    unless: Predicate `unless(block)` returning `True` for blocks to keep.

  Returns:
    The modified `message` dictionary.
  """
  if isinstance(message.get("thinking_blocks"), list):
    message["thinking_blocks"] = [
        b for b in message["thinking_blocks"] if unless(b)
    ]
  fields = message.get("provider_specific_fields")
  if isinstance(fields, dict) and isinstance(
      fields.get("thinking_blocks"), list
  ):
    message["provider_specific_fields"] = {
        **fields,
        "thinking_blocks": [b for b in fields["thinking_blocks"] if unless(b)],
    }
  return message


def marked(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
  """Returns the messages a Chat Completions call sends.

  For Claude, this is a copy whose system prompt and newest message carry
  `cache_control` (2 of Claude's 4 cache breakpoints), so every turn reads the
  conversation so far from the cache instead of paying for all of it again.
  The stored conversation stays as it is.

  Args:
    messages: The conversation so far.

  Returns:
    `messages` itself for other models, or the marked copy for Claude.
  """
  if not CACHE_MARK:
    return messages
  out = list(messages)
  for i in {0, len(out) - 1}:
    m, content = out[i], out[i].get("content")
    if isinstance(content, str) and content:
      out[i] = {
          **m,
          "content": [{
              "type": "text",
              "text": content,
              "cache_control": {"type": "ephemeral"},
          }],
      }
    else:
      out[i] = {**m, "cache_control": {"type": "ephemeral"}}
  return out


def response_input(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
  """Converts Chat Completions messages into Responses API input items.

  Assistant turns produced by the Responses API are replayed using their saved
  output items (including encrypted reasoning). Each function call takes its id
  and name from the turn's stored tool call, and its arguments as
  `parse_arguments` rewrote them.

  Args:
    messages: Conversation messages in Chat Completions format.

  Returns:
    The `input` list for a Responses API call.
  """
  items = []
  for m in messages:
    if m["role"] == "tool":
      items.append({
          "type": "function_call_output",
          "call_id": m["tool_call_id"],
          "output": m["content"],
      })
    elif m["role"] != "assistant":
      items.append({"role": m["role"], "content": m["content"]})
    elif "output_items" in m:
      calls = iter(m.get("tool_calls") or [])
      for item in m["output_items"]:
        call = None
        if item.get("type") == "function_call":
          call = next(calls, None)
        if call:
          item = {
              **item,
              "call_id": call["id"],
              "name": call["function"]["name"],
              "arguments": call["function"]["arguments"],
          }
        items.append(item)
    else:
      if m.get("content"):
        items.append({"role": "assistant", "content": m["content"]})
      items += [
          {
              # provider extras (e.g. Gemini extra_content/thought_signature)
              # ride along; the standard keys below win on collision
              **{k: v for k, v in c.items()
                 if k not in ("id", "type", "function")},
              "type": "function_call",
              "call_id": c["id"],
              "name": c["function"]["name"],
              "arguments": c["function"]["arguments"],
          }
          for c in m.get("tool_calls") or []
      ]
  return items


def chat_usage(usage: Any) -> Any:
  """Returns Responses API `usage` in the shape `record` and `report` read.

  Args:
    usage: A Responses API usage object, or None.

  Returns:
    An object with `prompt_tokens`, `completion_tokens` and
    `prompt_tokens_details.cached_tokens`, as Chat Completions reports them, or
    None.
  """
  if usage is None:
    return None
  details = getattr(usage, "input_tokens_details", None)
  return types.SimpleNamespace(
      prompt_tokens=usage.input_tokens or 0,
      completion_tokens=usage.output_tokens or 0,
      prompt_tokens_details=types.SimpleNamespace(
          cached_tokens=getattr(details, "cached_tokens", 0) or 0
      ),
  )


class MCPServer(taskbridge.MCPClient):
  """Client wrapper for a single task MCP server and its discovered tools."""

  def __init__(self, session: taskbridge.Session, spec: dict[str, Any]):
    super().__init__(session, spec["url"], client="custom-harness")
    self.name = spec["name"]
    self.tools: list[dict[str, Any]] = []

  async def start(self) -> None:
    """Initializes the MCP session and fetches the server's tool list."""
    await self.initialize()
    self.tools = await self.list_tools()

  async def call(self, name: str, arguments: dict[str, Any]) -> str:
    """Calls tool `name` on the MCP server and formats the result as text.

    Args:
      name: Unprefixed MCP tool name on this server.
      arguments: Tool input arguments dictionary.

    Returns:
      Formatted text output (prefixed with `error: ` if `isError` is set).
    """
    result = await self.call_tool(name, arguments)
    parts = []
    content = (
        result.get("content") if isinstance(result.get("content"), list) else []
    )
    for item in content:
      kind = item.get("type") if isinstance(item, dict) else None
      if kind == "text":
        parts.append(str(item.get("text", "")))
      elif kind == "resource":
        parts.append(json.dumps(item.get("resource"))[:TOOL_RESULT_CHARS])
      elif kind == "resource_link":  # its uri, name and mimeType
        parts.append(json.dumps(item)[:TOOL_RESULT_CHARS])
      else:
        parts.append(f"[{kind or 'unknown'} content not shown]")
    if not parts and result.get("structuredContent") is not None:
      parts.append(json.dumps(result["structuredContent"]))
    text = "\n".join(parts) or "(no content)"
    return f"error: {text}" if result.get("isError") else text


class Reply:
  """Accumulates a streamed chat-completion response and its tool calls."""

  def __init__(self):
    self.text, self.reasoning, self.calls, self.usage, self.finish = (
        "",
        "",
        {},
        None,
        None,
    )
    self.extra = {}  # fields beyond DELTA_FIELDS, sent back with the message
    self._by_index, self._by_id, self._last = {}, {}, None

  def add_call(self, part: Any) -> None:
    """Adds one streamed tool-call delta to the accumulated calls.

    Groups deltas by `index`, or by `id` when an endpoint omits or reuses
    `index`. Deltas with neither continue the most recent call unless
    `_another_call` detects a new call boundary. Preserves provider-specific
    extra fields on both the call and its `function`.

    Args:
      part: Streamed tool-call delta object from a completion chunk.
    """
    index, call_id = (
        getattr(part, "index", None),
        getattr(part, "id", None) or "",
    )
    function = getattr(part, "function", None)
    name = (getattr(function, "name", None) or "") if function else ""
    key = self._by_index.get(index) if index is not None else None
    if (
        key is not None
        and call_id
        and self.calls[key]["id"] not in ("", call_id)
    ):
      key = None
    if (
        key is not None
        and not call_id
        and name
        and self._another_call(self.calls[key], name)
    ):
      key = None
    if key is None and call_id:
      key = self._by_id.get(call_id)
    if (
        key is None
        and index is None
        and not call_id
        and self._last is not None
        and not (name and self._another_call(self.calls[self._last], name))
    ):
      key = self._last
    if key is None:
      key = len(self.calls)
      self.calls[key] = {
          "id": "",
          "name": "",
          "arguments": "",
          "extra": {},
          "function_extra": {},
      }
    if index is not None:
      self._by_index[index] = key
    if call_id:
      self._by_id[call_id] = key
    call = self.calls[key]
    call["id"] = call["id"] or call_id
    call["name"] = call["name"] or name
    call["arguments"] += (
        (getattr(function, "arguments", None) or "") if function else ""
    )
    call["extra"] = merged(call["extra"], extra_fields(part, CALL_FIELDS))
    if function:
      call["function_extra"] = merged(
          call["function_extra"], extra_fields(function, FUNCTION_FIELDS)
      )
    self._last = key

  @staticmethod
  def _another_call(call: dict[str, Any], name: str) -> bool:
    """Checks whether a nameless-ID delta for `name` starts a new tool call.

    Returns `True` when `call` already has a function name and either `name`
    differs or `call["arguments"]` is already a complete JSON object.

    Args:
      call: Currently accumulating tool-call dictionary.
      name: Function name on the incoming delta.

    Returns:
      `True` if the delta begins a separate tool call, else `False`.
    """
    if not call["name"]:
      return False
    if name != call["name"]:
      return True
    try:
      return isinstance(json.loads(call["arguments"]), dict)
    except ValueError:
      return False

  def message(self) -> dict[str, Any]:
    """Builds the assistant message dict for the conversation history.

    Preserves provider-specific fields while stripping unsigned thinking blocks
    that Claude would reject.

    Returns:
      The formatted assistant message dictionary.
    """
    message = {**self.extra, "role": "assistant", "content": self.text or None}
    if self.calls:
      message["tool_calls"] = [
          {
              **c["extra"],
              "id": c["id"],
              "type": "function",
              "function": {
                  **c["function_extra"],
                  "name": c["name"],
                  "arguments": c["arguments"],
              },
          }
          for c in self.calls.values()
      ]
    if self.reasoning:
      message["reasoning_content"] = self.reasoning
    return drop_thinking(message, unless=signed)


class OutOfTime(Exception):  # pylint: disable=g-bad-exception-name
  """Raised when retrying a failed model call would exceed the time budget."""


class CutOff(asyncio.TimeoutError):  # pylint: disable=g-bad-exception-name
  """Raised when a streamed reply is cut off by its per-call deadline."""


class StreamBadRequest(openai.OpenAIError):  # pylint: disable=g-bad-exception-name
  """Raised when an SSE stream reports a non-retryable bad request error.

  OpenAI streams report errors via `type` and `code` strings (such as
  `invalid_request_error` or `context_length_exceeded`) instead of an HTTP 400
  status. Treating them as 400-equivalent allows `remedy()` to adjust the
  request rather than retrying it unchanged.
  """


# `type` or `code` values of an in-stream error that mark a bad request
BAD_REQUEST = frozenset({
    "invalid_request_error",
    "context_length_exceeded",
    "invalid_value",
    "invalid_prompt",
})


def stream_error(error: Any) -> openai.OpenAIError:
  """Classifies an in-stream error object as a bad request or a truncated stream.

  Args:
    error: Error object or dict reported inside an SSE stream.

  Returns:
    `StreamBadRequest` if the error type, code, or message indicates an invalid
    request or context overflow; otherwise `StreamCut` so the call is retried.
  """
  def field(name: str) -> Any:
    if isinstance(error, dict):
      return error.get(name)
    return getattr(error, name, None)

  message = str(field("message") or "")
  named = {field("type"), field("code")} & BAD_REQUEST
  if CONTEXT_FULL.search(message):
    return StreamBadRequest(message)
  if TRANSIENT.search(message):
    return StreamCut(f"the stream reported an error: {message}")
  if named:
    return StreamBadRequest(message)
  return StreamCut(f"the stream reported an error: {message}")


class StreamCut(openai.OpenAIError):  # pylint: disable=g-bad-exception-name
  """Raised when an SSE stream ends before reporting a finish reason.

  Indicates a dropped connection, proxy timeout, or transient in-stream error.
  The partial response is discarded and the call is retried.
  """


class Agent:
  """Manages the conversation, tool execution, and context compaction loop."""

  def __init__(self, session: taskbridge.Session):
    self.session = session
    self.tools = list(TOOLS)
    self.mcp: dict[str, tuple[MCPServer, dict[str, Any]]] = {}
    self.messages: list[dict[str, Any]] = []
    self.prompt_tokens = 0
    # Each call asks for output_limit(): output_ceiling (MAX_OUTPUT_TOKENS,
    # lowered by shrink_output when the endpoint refuses that many), or less
    # when the context window has less room beside the prompt.
    self.output_ceiling = int(os.environ.get("MAX_OUTPUT_TOKENS", "32000"))
    self.context_window: int | None = None  # learned from a context-full error
    self.max_output = self.output_ceiling  # the limit the last call asked for
    # max_tokens once an endpoint refuses this one
    self.token_limit = "max_completion_tokens"
    # empty once an endpoint refuses it
    self.effort = {"reasoning_effort": EFFORT}
    # whether calls go to the Responses API rather than Chat Completions
    self.responses = MODEL.lower().startswith(RESPONSES_MODELS)
    self.finish_margin = FINISH_MARGIN_SEC
    # Set in run(): monotonic start, work budget, reminders already sent.
    self.started = 0.0
    self.budget = float("inf")
    self.reminded: set[float] = set()
    self.gated = False
    self.gate_bounces = 0
    self.skeleton_checked = False
    self.start_epoch = time.time()
    # IFC oracle state: repair rounds used, best score tuple seen, and
    # the in-container snapshot dir (path never disclosed to the agent).
    self.ifc_rounds = 0
    self.ifc_best: tuple | None = None
    self.ifc_snap = f"/tmp/.ple_ifc_{random.getrandbits(48):012x}"

  async def run(self) -> str:
    """Runs the agent tool-calling loop until the task is complete.

    Returns:
      The final summary message produced by the agent.
    """
    mcp = await self.connect_mcp()
    left = self.session.time_left()
    self.started = time.monotonic()
    self.budget = work_budget(left)
    # Pull the session deadline in to budget + finish margin so stream
    # cutoffs and retry waits also respect the budget, not just the loop.
    if self.budget != float("inf"):
      budget_deadline = self.started + self.budget + FINISH_MARGIN_SEC
      if self.session.deadline is None or budget_deadline < self.session.deadline:
        self.session.deadline = budget_deadline
      left = self.session.time_left()
    # time kept for the final summary: FINISH_MARGIN_SEC, or a quarter of a
    # short task's time
    self.finish_margin = (
        FINISH_MARGIN_SEC
        if left is None
        else min(FINISH_MARGIN_SEC, max(left, 0) / 4)
    )
    await self.session.log(
        f"time budget: work {self.budget / 60:.0f} min"
        f" (cap {AGENT_BUDGET_SEC / 60:.0f} min,"
        f" task left {left / 60:.0f} min)" if left else
        f"time budget: work {self.budget / 60:.0f} min (no task deadline)"
    )
    digest = await self.input_digest()
    instruction = self.session.instruction
    if digest:
      instruction += (
          "\n\n---\nAuto-generated input digest (harness scan of the "
          "working directory before you start; verify anything you rely "
          "on against the original files, and treat conflict/"
          "supersession lines as governing-document warnings):\n"
          + digest
      )
    self.messages = [
        {
            "role": "system",
            "content": SYSTEM.format(
                workdir=self.session.workdir,
                mcp=mcp,
                minutes=(
                    int(self.budget / 60)
                    if self.budget != float("inf")
                    else "unlimited"
                ),
            ),
        },
        {"role": "user", "content": instruction},
    ]
    # head: the text of an answer cut off at the output limit
    nudges, head = 0, ""
    while True:
      if time.monotonic() - self.started >= self.budget:
        return await self.finish("Your time budget is used up.")
      left = self.session.time_left()
      if left is not None and left < self.finish_margin:
        return await self.finish("Time is almost up.")
      for _fraction, message in reminders_due(
          time.monotonic() - self.started, self.budget, self.reminded
      ):
        self.messages.append({"role": "user", "content": message})
      if (
          SKELETON_ENABLED
          and not self.skeleton_checked
          and time.monotonic() - self.started
          >= skeleton_check_threshold(self.budget)
          and self.budget - (time.monotonic() - self.started) >= 600
      ):
        self.skeleton_checked = True
        urgent = await self.skeleton_check()
        if urgent:
          self.messages.append({"role": "user", "content": urgent})
      try:
        reply = await self.complete(head=head)
      except OutOfTime:
        return await self.finish(
            "Time is almost up, and the model is not answering."
        )
      # what it streamed is the answer if the summary call fails too
      except CutOff:
        return await self.finish("Time is almost up.")
      except openai.OpenAIError as exc:
        # Retries exhausted (or a genuinely non-retryable error). End the
        # task normally: the deliverables already on disk are what is
        # graded, and a harness error must not void them. Do not call
        # finish() here -- the endpoint just proved unavailable, and a
        # summary call would burn another retry window. Instead the
        # harness itself measures the disk and the final message names
        # the deliverable paths actually present.
        await self.session.log(
            f"model endpoint unavailable after retries ({str(exc)[:300]});"
            " finishing with the deliverables on disk"
        )
        return await self.disk_final_message(
            self.session.final_message
            or "The model endpoint became unavailable before a final"
            " summary could be written.")
      arguments = [parse_arguments(call) for call in reply.calls.values()]
      if reply.text or reply.calls:
        # A turn with neither (its output went to hidden reasoning, or a content
        # filter stopped it) is not sent back: endpoints refuse an assistant
        # message with null content and no tool calls.
        self.messages.append(reply.message())
      text = visible(head + reply.text)
      if text:
        self.session.final_message = text
      if not reply.calls:
        if visible(reply.text) and reply.finish == "length":
          # cut off at the output limit: ask for the rest, and reset the
          # empty-turn count
          nudges, head = 0, head + reply.text
          self.messages.append({
              "role": "user",
              "content": (
                  f"Your reply was cut off at the {self.max_output}-token"
                  " output limit. Continue where it stopped, and put long"
                  " content in files with write_file rather than in a reply."
              ),
          })
          continue
        if visible(reply.text) or nudges >= 2:
          budget_left = self.budget - (time.monotonic() - self.started)
          if (
              HARD_GATE
              and self.gate_bounces < MAX_GATE_BOUNCES
              and budget_left >= 600
          ):
            checked = await self.hard_check(text)
            if checked is not None:
              ok, report = checked
              await self.session.log(
                  f"deliverable hard check: {'ok' if ok else 'BOUNCE'}"
                  f" (bounce {self.gate_bounces}/{MAX_GATE_BOUNCES})"
              )
              if not ok:
                self.gate_bounces += 1
                self.gated = True
                self.messages.append({"role": "user", "content": report})
                continue
              bounce = await self.ifc_oracle_gate(text, budget_left)
              if bounce:
                self.messages.append({"role": "user", "content": bounce})
                continue
              return text or self.session.final_message
          if should_gate(self.gated, budget_left):
            self.gated = True
            self.messages.append(
                {"role": "user", "content": DELIVERABLE_GATE}
            )
            continue
          return text or self.session.final_message
        nudges += 1  # only consecutive empty turns end the run
        self.messages.append({
            "role": "user",
            "content": (
                "Continue the task; when it is done, answer with "
                "your summary of the deliverables."
            ),
        })
        continue
      nudges, head = 0, ""
      for call, args in zip(reply.calls.values(), arguments):
        result = (
            await self.run_tool(call["name"], args)
            if isinstance(args, dict)
            else args
        )
        if reply.finish == "length" and isinstance(args, str):
          result += (
              f" Your reply hit the {self.max_output}-token output limit; write"
              " large files in parts."
          )
        self.messages.append(
            {"role": "tool", "tool_call_id": call["id"], "content": result}
        )
      if self.budget != float("inf"):
        budget_left = self.budget - (time.monotonic() - self.started)
        self.messages[-1]["content"] += (
            f"\n[{max(0, int(budget_left // 60))} minutes of your"
            " time budget left]"
        )
      if self.prompt_tokens > self.compact_at():
        await self.compact()

  async def input_digest(self) -> str:
    """Scans the task container and returns a capped input digest.

    Runs DIGEST_SCRIPT (stdlib only) via session.exec. Any failure --
    no python3, timeout, non-zero exit, empty output -- returns "" and
    the task proceeds exactly as before this feature existed.
    """
    if not DIGEST_ENABLED:
      return ""
    try:
      result = await self.session.exec(
          "python3 - <<'PLE_DIGEST_EOF'\n" + DIGEST_SCRIPT
          + "\nPLE_DIGEST_EOF",
          timeout_sec=90,
      )
    except taskbridge.Cancelled:
      raise
    except Exception as exc:  # degrade gracefully, never block the task
      await self.session.log(f"input digest skipped: {exc}")
      return ""
    output = (result.get("output") or "").strip()
    if result.get("exit_code") != 0 or not output:
      await self.session.log(
          f"input digest skipped: exit {result.get('exit_code')}")
      return ""
    if len(output) > DIGEST_MAX_CHARS:
      output = output[:DIGEST_MAX_CHARS] + "\n[... digest truncated ...]"
    await self.session.log(f"input digest: {len(output)} chars")
    return output

  def named_deliverables(self, summary: str = "") -> list[str]:
    """Deliverable paths from the instruction plus an optional summary."""
    named = parse_deliverable_paths(
        self.session.instruction, keyword_only=True)
    for path in parse_deliverable_paths(summary):
      if path not in named:
        named.append(path)
    return named[:24]

  async def disk_state(
      self, named: list[str]
  ) -> dict[str, Any] | None:
    """Measures deliverable paths + recent files inside the container.

    Returns:
      Parsed HARD_CHECK_SCRIPT JSON, or None if the check itself could
      not run (callers degrade gracefully; a failed check must never
      void deliverables already on disk).
    """
    cfg = base64.b64encode(json.dumps(
        {"paths": named, "since": self.start_epoch}
    ).encode()).decode()
    try:
      result = await self.session.exec(
          f"python3 - {cfg} <<'PLE_CHECK_EOF'\n" + HARD_CHECK_SCRIPT
          + "\nPLE_CHECK_EOF",
          timeout_sec=60,
      )
      return json.loads((result.get("output") or "").strip().splitlines()[-1])
    except taskbridge.Cancelled:
      raise
    except Exception as exc:  # check failure must not void deliverables
      await self.session.log(f"disk state check unavailable: {exc}")
      return None

  async def hard_check(self, summary: str) -> tuple[bool, str] | None:
    """Deterministically verifies claimed deliverables inside the container.

    Paths come from the instruction (produce/output wording only) plus the
    agent's finish summary; the harness itself stats them (existence,
    non-empty, zip CRC) and lists recently modified files, instead of
    trusting the agent's self-report.

    Returns:
      (ok, report), or None if the check itself could not run (caller
      falls back to the soft deliverable gate).
    """
    named = self.named_deliverables(summary)
    data = await self.disk_state(named)
    if data is None:
      return None
    return evaluate_hard_check(data, named, summary)

  async def _ifc_exec(self, cfg: dict) -> dict | None:
    """Runs ifc_oracle.py inside the container; None on any failure."""
    if not IFC_ORACLE_SOURCE:
      return None
    encoded = base64.b64encode(json.dumps(cfg).encode()).decode()
    try:
      result = await self.session.exec(
          f"python3 - {encoded} <<'PLE_IFC_EOF'\n" + IFC_ORACLE_SOURCE
          + "\nPLE_IFC_EOF",
          timeout_sec=180,
      )
      return json.loads((result.get("output") or "").strip().splitlines()[-1])
    except taskbridge.Cancelled:
      raise
    except Exception as exc:  # oracle failure must not void deliverables
      await self.session.log(f"ifc oracle unavailable: {exc}")
      return None

  async def ifc_oracle_gate(
      self, summary: str, budget_left: float) -> str | None:
    """Deterministic IFC check + bounded repair + monotone rollback.

    Triggers only when a named deliverable is an .ifc/.ifczip file.
    Returns a structured repair report to inject (agent keeps working),
    or None to accept the finish. The first checked state is snapshotted
    (V0); a later state scoring worse than the best snapshot is rolled
    back before finishing, so repair rounds can never make the
    delivered IFC worse by the oracle's lexicographic score
    (missing, fatal, clashes, -products, no_body).
    """
    if not IFC_ORACLE_SOURCE:
      return None
    paths = [p for p in self.named_deliverables(summary)
             if p.lower().endswith((".ifc", ".ifczip"))]
    if not paths:
      return None
    report = await self._ifc_exec({"action": "check", "paths": paths})
    if report is None:
      return None
    score = tuple(report.get("score") or ())
    await self.session.log(
        f"ifc oracle: score={score} ok={report.get('ok')} "
        f"round={self.ifc_rounds}/{IFC_MAX_ROUNDS}")
    if self.ifc_best is None or score < self.ifc_best:
      await self._ifc_exec(
          {"action": "snapshot", "paths": paths, "snap": self.ifc_snap})
      self.ifc_best = score
    elif score > self.ifc_best:
      # Regression: restore the best snapshot and accept that delivery.
      await self._ifc_exec(
          {"action": "rollback", "paths": paths, "snap": self.ifc_snap})
      await self.session.log(
          f"ifc oracle: rolled back regression {score} -> {self.ifc_best}")
      return None
    if report.get("ok"):
      return None
    if self.ifc_rounds >= IFC_MAX_ROUNDS or budget_left < 600:
      return None
    self.ifc_rounds += 1
    # format_report lives in ifc_oracle.py (container side); replicate
    # its contract here from the JSON report to avoid importing it.
    lines = [
        "Harness IFC oracle check (deterministic, run by the harness on "
        "the deliverable file(s) -- not your self-report), repair round "
        f"{self.ifc_rounds}/{IFC_MAX_ROUNDS}:",
        f"- score (missing, fatal, clashes, -products, no_body) = "
        f"{score}; lower is better and the harness keeps the "
        "best-scoring snapshot, rolling back any regression.",
    ]
    for f in report.get("files") or []:
      lines.append(
          f"- {f.get('path')}: {f.get('entities', 0)} entities, "
          f"{f.get('products', 0)} products, "
          f"{f.get('clash_count', 0)} bounding-box clash(es), "
          f"{f.get('no_body_count', 0)} product(s) without solid Body.")
      lines += [f"  FATAL: {m}" for m in f.get("fatal") or []]
      lines += [f"  NO BODY: {m}" for m in (f.get("no_body") or [])[:10]]
      lines += [f"  CLASH: {a}  <->  {b}"
                for a, b in (f.get("clashes") or [])[:15]]
    lines.append(
        "Fix these in the deliverable IFC itself (reroute/offset "
        "clashing elements, add real solid Body representations, repair "
        "dangling references). Do not merge distinct segments/elements "
        "into one element to reduce the clash count -- product "
        "inventory is part of the score and a drop counts as a "
        "regression. Keep every required element; then finish again "
        "with a summary naming the delivered path.")
    return "\n".join(lines)

  async def skeleton_check(self) -> str | None:
    """Verifies the early skeleton deliverable exists; urgent text if not.

    Runs once at ~25% of the budget (see run()). Degrades to None --
    no injection -- when the check itself cannot run, so a broken
    exec path never spams or blocks the agent.

    Returns:
      Urgent reminder to inject, or None if a skeleton is on disk or
      the check was unavailable.
    """
    named = self.named_deliverables()
    data = await self.disk_state(named)
    if data is None:
      return None
    ok, message = evaluate_skeleton_check(data, named)
    await self.session.log(f"skeleton check: {message.splitlines()[0]}")
    return None if ok else message

  async def disk_final_message(self, base: str) -> str:
    """Final message naming the deliverables measured on disk.

    For endings without a model-written summary (endpoint death,
    exhausted retries): measures the container itself, no model call.
    """
    named = self.named_deliverables(base)
    data = await self.disk_state(named)
    return compose_final_message(base, data, named)

  async def finish(self, why: str) -> str:
    """Prompts the model for a final summary without tools when time is up.

    Args:
      why: Reason string prepended to the wrap-up prompt.

    Returns:
      The final summary text, falling back to `self.session.final_message`.
    """
    self.messages.append({
        "role": "user",
        "content": (
            f"{why} Stop working now and answer with your final "
            "summary: what you delivered, where, and the key results."
        ),
    })
    left = self.session.time_left()
    # the summary call gets taskbridge.time_share(left, 30) seconds, and at
    # least 5
    reserve = (
        0 if left is None else left - max(5, taskbridge.time_share(left, 30))
    )
    try:
      text = visible(
          (
              await self.complete(tool_choice="none", reserve=reserve, head="")
          ).text
      )
    except (CutOff, openai.OpenAIError, OutOfTime):
      text = ""
    if text:
      return text
    # No model summary (endpoint down / out of time): name what the
    # harness measures on disk instead of returning a bare fragment.
    return await self.disk_final_message(self.session.final_message)

  async def connect_mcp(self) -> str:
    """Connects to the task's MCP servers and registers their tools.

    Exposes a small set of MCP tools directly as OpenAI functions; for larger
    tool sets, lists their names in the system prompt and exposes `mcp_find`
    and `mcp_call`.

    Returns:
      The system-prompt section describing the available MCP tools.
    """
    for spec in self.session.mcp_servers:
      server = MCPServer(self.session, spec)
      try:
        await server.start()
      except (taskbridge.TaskError, RuntimeError, ValueError) as exc:
        await self.session.log(f"MCP server {server.name} unavailable: {exc}")
        continue
      for t in server.tools:
        name = re.sub(r"[^A-Za-z0-9_-]", "_", f"{server.name}__{t['name']}")
        self.mcp[unique_name(name, self.mcp)] = (server, t)
      await self.session.log(
          f"MCP server {server.name}: {len(server.tools)} tools"
      )
    if not self.mcp:
      return ""
    functions = [
        {
            "type": "function",
            "function": {
                "name": name,
                "description": (t.get("description") or t["name"])[:1024],
                "parameters": (
                    {
                        k: v
                        for k, v in (t.get("inputSchema") or {}).items()
                        if k != "$schema"
                    }
                    or {"type": "object", "properties": {}}
                ),
            },
        }
        for name, (_, t) in self.mcp.items()
    ]
    if (
        len(json.dumps(functions)) <= DIRECT_MCP_CHARS
        and len(self.tools) + len(functions) <= MAX_TOOLS
    ):
      self.tools += functions
      return MCP_DIRECT
    self.tools += MCP_TOOLS
    servers: dict[str, list[str]] = {}
    for name, (server, _) in self.mcp.items():
      servers.setdefault(server.name, []).append(name)
    return MCP_CATALOG.format(
        catalog="\n".join(
            f"{s}: {', '.join(names)}" for s, names in servers.items()
        )
    )

  def find_mcp(self, query: str) -> str:
    """Finds MCP tools matching `query` and formats their schemas.

    Returns as many matching tool schemas as fit within `TOOL_RESULT_CHARS`
    (always at least one, without truncating any individual schema).

    Args:
      query: Tool name or search keywords.

    Returns:
      Formatted descriptions and JSON parameter schemas of matching tools.
    """
    words = [w for w in re.split(r"[^a-z0-9]+", query.lower()) if w]

    def score(item):
      name, (_, t) = item
      text = f"{name} {t.get('description') or ''}".lower()
      return (
          (query == name) * 100
          + sum(w in name.lower() for w in words) * 3
          + sum(w in text for w in words)
      )

    best = [
        item
        for item in sorted(self.mcp.items(), key=score, reverse=True)[:8]
        if score(item) > 0
    ]
    if not best:
      return (
          f"no tool matches {query!r}; the names are listed in the system"
          " prompt"
      )
    found = [
        f"{name}: {(t.get('description') or '')[:400]}\nparameters:"
        f" {json.dumps(t.get('inputSchema') or {})}"
        for name, (_, t) in best
    ]
    while len(found) > 1 and len("\n\n".join(found)) > TOOL_RESULT_CHARS:
      found.pop()
    return "\n\n".join(found)

  async def complete(
      self,
      tool_choice: str = "auto",
      reserve: float | None = None,
      head: str | None = None,
  ) -> Reply:
    """Streams one model completion with retries and context-limit recovery.

    Stops streaming `reserve` seconds before the task deadline. Automatically
    adapts token limit parameters, shrinks output ceilings, or compacts the
    conversation when the endpoint reports a context-length error.

    Args:
      tool_choice: OpenAI `tool_choice` value (`"auto"` or `"none"`).
      reserve: Seconds before the task deadline at which to cut off the call.
      head: Prefix text from a prior length-truncated reply, if continuing.

    Returns:
      The completed `Reply` object.

    Raises:
      OutOfTime: If a transient error occurs and there is not enough time left
        to wait and retry.
      CutOff: If the response is still streaming when `reserve` is reached.
      openai.APIError: If a non-retryable API error occurs or retries are
        exhausted.
      StreamCut: If every stream, retries included, ends without a finish
        reason.
    """
    reserve = self.finish_margin if reserve is None else reserve
    attempt = 0  # retries already waited through in this call
    waited = 0.0  # cumulative seconds waited in this call
    while True:
      try:
        reply = await self.stream(self.messages, tool_choice, reserve, head)
        if reply.finish is None:
          raise StreamCut("the stream ended without a finish reason")
        await self.record(reply)
        return reply
      except openai.APIStatusError as exc:
        if exc.status_code == 400 and await self.remedy(str(exc)):
          continue
        if not (
            exc.status_code in (408, 409, 429)
            or exc.status_code >= 500
            or TRANSIENT.search(str(exc))
        ):
          raise
        failure = exc
      except StreamBadRequest as exc:
        if await self.remedy(str(exc)):
          continue
        if not TRANSIENT.search(str(exc)):
          raise
        failure = exc
      # a connection error, a timeout, or a stream that errored or ended early
      except (openai.APIError, StreamCut) as exc:
        failure = exc
      # Endpoint-unavailable failures get the long (~15 min) window;
      # other transient failures the shorter one. A bad request never
      # reaches here unchanged: 400s above either remedy() or raise.
      kind = classify_failure(failure)
      headers = getattr(getattr(failure, "response", None), "headers", {})
      try:
        retry_after = float(headers.get("retry-after", 0) or 0)
      except (TypeError, ValueError):
        retry_after = 0.0
      left = self.session.time_left()
      wait = next_retry_wait(
          kind, attempt, waited=waited, left=left, reserve=reserve,
          retry_after=retry_after,
          jitter=1 + random.random() / 4)  # jitter, avoid lockstep
      if wait is None:
        if left is not None and left - reserve < RETRY_ATTEMPT_MARGIN_SEC:
          await self.session.log(
              f"model call failed ({str(failure)[:300]}); no time left"
              " to wait and retry"
          )
          raise OutOfTime(str(failure)[:300]) from failure
        raise failure
      attempt += 1
      waited += wait
      await self.session.log(
          f"model call failed ({kind}: {str(failure)[:300]});"
          f" again in {wait:.0f}s (retry {attempt},"
          f" waited {waited:.0f}s in this call)"
      )
      await asyncio.sleep(wait)

  async def remedy(self, error: str) -> bool:
    """Adjusts request parameters for the next call after a bad request.

    Args:
      error: The error message returned by a 400 response or stream failure.

    Returns:
      True if the request parameters were adjusted and the call can be retried.
    """
    if CONTEXT_FULL.search(error):
      # The conversation does not fit. Try in this order:
      # 1. fewer output tokens, when the error shows that alone makes room
      #    (restored as the prompt shrinks);
      # 2. compact() what the model has already read;
      # 3. fewer output tokens anyway, when the error did not give the
      #    prompt's size;
      # 4. cut_unread(), the tool results the model has not read yet.
      sent, measured = self.max_output, self.learn_context(error)
      if (
          measured
          and self.room() >= MIN_OUTPUT
          and self.output_limit() < sent
      ):
        return True
      return bool(
          await self.compact(force=True)
          or (not measured and self.output_limit() < sent)
          or self.cut_unread()
      )
    return (
        self.use_responses(error)
        or self.use_max_tokens(error)
        or self.drop_effort(error)
        or self.shrink_output(error)
    )

  def use_responses(self, error: str) -> bool:
    """Switches to the Responses API if a Chat Completions 400 points there.

    Args:
      error: Error message string from a 400 `APIStatusError`.

    Returns:
      `True` if calls now go to the Responses API.
    """
    if self.responses or not RESPONSES_ONLY.search(error):
      return False
    self.responses = True
    return True

  def use_max_tokens(self, error: str) -> bool:
    """Switches to `max_tokens` if `error` rejects `max_completion_tokens`.

    Args:
      error: Error message string from a 400 `APIStatusError`.

    Returns:
      `True` if the token limit parameter was switched to `max_tokens`.
    """
    if (
        self.token_limit != "max_completion_tokens"
        or "max_completion_tokens" not in error
        or not UNSUPPORTED.search(error)
    ):
      return False
    self.token_limit = "max_tokens"
    return True

  def drop_effort(self, error: str) -> bool:
    """Stops sending `reasoning_effort` once an endpoint refuses it.

    A model without reasoning, or a server that does not know the parameter,
    answers `400` naming it (`reasoning.effort` on the Responses API).

    Args:
      error: Error message string from a 400 `APIStatusError`.

    Returns:
      `True` if `reasoning_effort` was being sent and is now dropped.
    """
    if not self.effort or not re.search(r"reasoning[._]effort", error):
      return False
    self.effort = {}
    return True

  def shrink_output(self, error: str) -> bool:
    """Lowers `output_ceiling` when `error` indicates a smaller output limit.

    Args:
      error: Error message string from a 400 `APIStatusError`.

    Returns:
      `True` if `output_ceiling` was reduced, else `False`.
    """
    if UNSUPPORTED.search(error):
      return False
    limit = re.search(r"(\d+)\s*\(exclusive\)", error)
    stated = re.search(
        r"at most (\d+)|(\d+), which is the maximum|maximum (?:allowed"
        r" )?(?:number of )?(?:output|"
        r"completion) tokens (?:is |of )?(\d+)",
        error,
        re.I,
    )
    if limit:
      new = int(limit.group(1)) - 1
    elif stated:
      new = int(next(g for g in stated.groups() if g))
    elif re.search(
        r"max_?(completion_)?tokens|maxOutputTokens|output tokens", error, re.I
    ):
      new = self.max_output // 2
    else:
      return False
    if new >= self.max_output or new < MIN_OUTPUT:
      return False
    self.output_ceiling = new
    return True

  def learn_context(self, error: str) -> bool:
    """Extracts context window and prompt token counts from `error`.

    Args:
      error: Error message string from a context-length `APIStatusError`.

    Returns:
      `True` if both `context_window` and `prompt_tokens` are now known.
    """
    window, prompt = WINDOW_RE.search(error), PROMPT_RE.search(error)
    if window:
      self.context_window = int(next(g for g in window.groups() if g))
    if prompt:
      self.prompt_tokens = int(next(g for g in prompt.groups() if g))
    return bool(prompt and self.context_window)

  def room(self) -> int | None:
    """Returns remaining output token capacity in the known context window.

    Returns:
      Available tokens beside the prompt, or `None` if the window size is
      unknown.
    """
    return (
        self.context_window - self.prompt_tokens - CONTEXT_MARGIN
        if self.context_window
        else None
    )

  def output_limit(self) -> int:
    """Computes the max output tokens to request on the next completion call.

    Returns:
      `output_ceiling`, clamped down to `room()` when known (never below
      `MIN_OUTPUT`).
    """
    room = self.room()
    return (
        self.output_ceiling
        if room is None
        else max(MIN_OUTPUT, min(self.output_ceiling, room))
    )

  def compact_at(self) -> int:
    """Returns the prompt token threshold at which to trigger compaction.

    Returns:
      `COMPACT_AT_TOKENS`, or a lower threshold when the known context window
      requires more room for output.
    """
    if not self.context_window:
      return COMPACT_AT_TOKENS
    room = min(self.output_ceiling, self.context_window // 2)
    return max(
        self.context_window // 4,
        min(COMPACT_AT_TOKENS, self.context_window - room - CONTEXT_MARGIN),
    )

  def estimate_prompt_tokens(self) -> int:
    """Estimates prompt token count at four JSON characters per token.

    Skips `output_items`, which repeat a Responses API turn's text and calls
    plus encrypted reasoning whose length does not track its token count.

    Returns:
      Estimated number of tokens in `self.messages`.
    """
    return (
        sum(
            len(json.dumps({k: v for k, v in m.items() if k != "output_items"}))
            for m in self.messages
        )
        // 4
    )

  async def stream(
      self,
      messages: list[dict[str, Any]],
      tool_choice: str,
      reserve: float,
      head: str | None = None,
  ) -> Reply:
    """Streams a single chat completion call up to `reserve` seconds before end.

    If `head` is provided and the stream is cut off or cancelled, updates
    `self.session.final_message` with `visible(head + reply.text)`.

    Args:
      messages: Conversation message list to send.
      tool_choice: OpenAI `tool_choice` setting (`"auto"` or `"none"`).
      reserve: Seconds to hold back before the session deadline.
      head: Prefix text from an earlier truncated response, or `None`.

    Returns:
      The accumulated `Reply` instance.

    Raises:
      CutOff: If the stream times out at `left - reserve`.
      asyncio.CancelledError: If the task is cancelled during streaming.
    """
    left = self.session.time_left()
    self.max_output = self.output_limit()
    reply = Reply()

    async def read():
      if self.responses:
        await self.respond(reply, messages, tool_choice)
        return
      stream = await client.chat.completions.create(
          model=MODEL,
          messages=marked(messages),
          tools=self.tools,
          tool_choice=tool_choice,
          stream=True,
          stream_options={"include_usage": True},
          **self.effort,
          **{self.token_limit: self.max_output},
      )
      async for chunk in stream:
        reply.usage = chunk.usage or reply.usage
        if not chunk.choices:
          continue
        delta = chunk.choices[0].delta
        reply.finish = chunk.choices[0].finish_reason or reply.finish
        reply.text += delta.content or ""
        reply.reasoning += (
            getattr(delta, "reasoning_content", None)
            or getattr(delta, "reasoning", None)
            or ""
        )
        reply.extra = merged(reply.extra, extra_fields(delta, DELTA_FIELDS))
        for part in delta.tool_calls or []:
          reply.add_call(part)

    try:
      await asyncio.wait_for(read(), None if left is None else left - reserve)
    except (asyncio.TimeoutError, asyncio.CancelledError) as exc:
      if head is not None:
        self.session.final_message = (
            visible(head + reply.text) or self.session.final_message
        )
      if isinstance(exc, asyncio.CancelledError):
        raise
      raise CutOff() from None
    except openai.APIError as exc:
      # the SDK raises an error sent inside a chat stream as an APIError
      said = {
          "message": getattr(exc, "message", None) or str(exc),
          "type": getattr(exc, "type", None),
          "code": getattr(exc, "code", None),
      }
      if isinstance(exc, openai.APIStatusError) or isinstance(
          stream_error(said), StreamCut
      ):
        raise
      raise StreamBadRequest(said["message"]) from exc
    for n, call in reply.calls.items():
      call["id"] = call["id"] or f"call_{n}_{len(self.messages)}"
      # some open models leak chat-template tokens into it
      call["name"] = call["name"].split("<|")[0].strip()
    return reply

  async def respond(
      self, reply: Reply, messages: list[dict[str, Any]], tool_choice: str
  ) -> None:
    """Streams a single Responses API call into `reply`.

    Keeps the conversation in Chat Completions format and converts it on each
    call via `response_input`. Because `store=False`, each response's output
    items (including encrypted reasoning) are saved and echoed back on
    subsequent turns. If the stream ends before `response.completed` or
    `response.incomplete`, `reply.finish` remains `None` so the call is retried.

    Args:
      reply: The `Reply` to populate as events arrive.
      messages: Conversation message list to send.
      tool_choice: `"auto"` or `"none"`.

    Raises:
      StreamCut: If the stream reports a transient error.
      StreamBadRequest: If the stream reports a non-retryable bad request.
    """
    effort = self.effort.get("reasoning_effort")
    stream = await client.responses.create(
        model=MODEL,
        input=response_input(messages),
        tools=[
            {"type": "function", **t["function"], "strict": False}
            for t in self.tools
        ],
        tool_choice=tool_choice,
        stream=True,
        store=False,
        include=["reasoning.encrypted_content"],
        max_output_tokens=self.max_output,
        **({"reasoning": {"effort": effort}} if effort else {}),
    )
    async for event in stream:
      kind = getattr(event, "type", "")
      if kind == "response.output_text.delta":
        reply.text += event.delta or ""
      elif kind in ("error", "response.failed"):
        raise stream_error(
            getattr(getattr(event, "response", None), "error", None) or event
        )
      elif kind in ("response.completed", "response.incomplete"):
        done = event.response
        items = [i.model_dump(exclude_none=True) for i in done.output or []]
        reply.extra = {"output_items": items}
        reply.text = "".join(
            part.get("text", "")
            for item in items
            if item.get("type") == "message"
            for part in item.get("content") or []
            if part.get("type") == "output_text"
        )
        for item in items:
          if item.get("type") == "function_call":
            reply.calls[len(reply.calls)] = {
                "id": item.get("call_id") or "",
                "name": item.get("name") or "",
                "arguments": item.get("arguments") or "",
                "extra": {},
                "function_extra": {},
            }
        reply.usage = chat_usage(done.usage)
        reason = getattr(done.incomplete_details, "reason", None)
        if kind == "response.completed":
          reply.finish = "tool_calls" if reply.calls else "stop"
        else:
          reply.finish = reason if reason == "content_filter" else "length"

  async def record(self, reply: Reply) -> None:
    """Updates `prompt_tokens` from `reply` and reports token usage.

    Args:
      reply: Completed `Reply` from `stream()`.
    """
    if reply.usage is None:
      self.prompt_tokens = self.estimate_prompt_tokens()
      return
    self.prompt_tokens = reply.usage.prompt_tokens or 0
    await self.report(reply)

  async def report(self, reply: Reply) -> None:
    """Reports token usage from `reply` to the evaluator session if present.

    Args:
      reply: Completed `Reply` whose `usage` should be reported.
    """
    usage = reply.usage
    if usage is None:
      return
    cached = (
        getattr(
            getattr(usage, "prompt_tokens_details", None), "cached_tokens", 0
        )
        or 0
    )
    await self.session.usage(
        MODEL, usage.prompt_tokens or 0, usage.completion_tokens or 0, cached
    )

  async def run_tool(self, name: str, args: dict[str, Any]) -> str:
    """Dispatches a tool call by `name` and returns its clipped text output.

    Args:
      name: Tool function name (`bash`, `read_file`, `write_file`, `edit_file`,
        `mcp_find`, `mcp_call`, or a direct MCP tool name).
      args: Parsed tool arguments dictionary.

    Returns:
      The tool output or error string.
    """
    await self.session.log(f"{name} {json.dumps(args)[:400]}")
    try:
      if name == "mcp_call":
        name, args = str(args.get("tool", "")), args.get("arguments") or {}
        args = json.loads(args) if isinstance(args, str) else args
        if name not in self.mcp:
          return f"error: no tool named {name!r}; use mcp_find"
      if name in self.mcp:
        server, t = self.mcp[name]
        return clip(await server.call(t["name"], args))
      if name == "mcp_find":
        return self.find_mcp(str(args.get("query", "")))
      handler = {
          "bash": self.bash,
          "read_file": self.read_file,
          "write_file": self.write_file,
          "edit_file": self.edit_file,
      }.get(name)
      return (
          clip(await handler(**args))
          if handler
          else f"error: there is no tool named {name}"
      )
    except taskbridge.TaskError as exc:
      return f"error: {exc}"
    except (
        AttributeError,
        KeyError,
        TypeError,
        ValueError,
        RuntimeError,
    ) as exc:
      return f"error: {type(exc).__name__}: {exc}"

  def path(self, path: str) -> str:
    """Resolves `path` relative to `self.session.workdir` if not absolute.

    Args:
      path: Absolute or workdir-relative file path.

    Returns:
      The resolved container path string.
    """
    return (
        path
        if path.startswith("/")
        else posixpath.join(self.session.workdir, path)
    )

  async def bash(self, command: str, timeout_sec: int = 120) -> str:
    """Executes `command` with bash in the task container.

    Args:
      command: Shell command string to run.
      timeout_sec: Timeout in seconds, cut to end before the time kept for the
        final summary.

    Returns:
      Formatted exit code and command output string.
    """
    cap = int(self.session.limits.get("exec_timeout_sec") or 600)
    left = self.session.time_left()
    if left is not None:
      cap = min(cap, max(1, int(left - self.finish_margin)))
    result = await self.session.exec(
        command, taskbridge.positive_int(timeout_sec, 120, cap)
    )
    note = " (timed out)" if result.get("timed_out") else ""
    return (
        "exit code"
        f" {result['exit_code']}{note}\n{result['output'] or '(no output)'}"
    )

  async def read_file(self, path: str) -> str:
    """Reads a UTF-8 text file from `path` in the task container.

    Args:
      path: File path inside the task container.

    Returns:
      Decoded file contents, or a notice if the file is binary or empty.
    """
    data = await self.session.read_file(self.path(path))
    if b"\0" in data[:8192]:
      return (
          f"{path} is a binary file ({len(data)} bytes); inspect it with bash"
          " (python3, unzip -l, ...)"
      )
    return data.decode("utf-8", "replace") or "(empty file)"

  async def write_file(
      self, path: str, content: str, append: bool = False
  ) -> str:
    """Writes or appends `content` to `path` in the task container.

    Args:
      path: Destination file path inside the task container.
      content: Text content to write.
      append: Whether to append to the file instead of overwriting.

    Returns:
      Confirmation string with the resulting file size in bytes.
    """
    size = await self.session.write_file(
        self.path(path), content, append=bool(append)
    )
    return f"{path} now holds {size} bytes"

  async def edit_file(
      self, path: str, old_text: str, new_text: str, replace_all: bool = False
  ) -> str:
    """Replaces `old_text` with `new_text` in `path` inside the task container.

    Args:
      path: Target file path inside the task container.
      old_text: Substring to search for.
      new_text: Replacement string.
      replace_all: Whether to replace all occurrences instead of requiring one.

    Returns:
      Confirmation string or an error message if `old_text` is missing or
      ambiguous.
    """
    text = (await self.session.read_file(self.path(path))).decode("utf-8")
    count = text.count(old_text) if old_text else 0
    if count == 0:
      return f"error: old_text was not found in {path}"
    if count > 1 and not replace_all:
      return (
          f"error: old_text occurs {count} times in {path}; add context to make"
          " it unique, or set replace_all"
      )
    await self.session.write_file(
        self.path(path),
        text.replace(old_text, new_text, -1 if replace_all else 1),
    )
    return f"replaced {count if replace_all else 1} occurrence(s) in {path}"

  def unread(self) -> list[dict[str, Any]]:
    """Returns tool result messages appended after the last assistant turn.

    Returns:
      List of unread `"tool"` role message dictionaries.
    """
    last = max(
        (n for n, m in enumerate(self.messages) if m["role"] == "assistant"),
        default=0,
    )
    return [m for m in self.messages[last:] if m["role"] == "tool"]

  async def compact(self, force: bool = False) -> bool:
    """Compacts conversation history without modifying unread tool results.

    First truncates older read tool outputs (keeping `KEEP_RECENT_RESULTS`
    unless `force` is `True`). If that is insufficient, summarizes older turns
    via a model call. Claude's thinking blocks stay on the kept turns: a block's
    signature does not depend on the turns before it, and Claude refuses a tool
    loop whose newest turn lost its block.

    Args:
      force: Whether compaction was triggered by a context-full error.

    Returns:
      `True` if any tool results were truncated or turns were summarized.
    """
    unread = {id(m) for m in self.unread()}
    results = [
        (n, m) for n, m in enumerate(self.messages) if m["role"] == "tool"
    ]
    # with `force`, the endpoint's own count of the prompt wins when it is
    # larger: the estimate can run low
    cuts, size = [], max(
        self.estimate_prompt_tokens(), self.prompt_tokens if force else 0
    )
    for n, m in results if force else results[:-KEEP_RECENT_RESULTS]:
      if force and self.context_window and size <= self.compact_at():
        break
      if len(m["content"]) > 600 and id(m) not in unread:
        size -= (len(m["content"]) - 400) // 4
        m["content"] = (
            m["content"][:400]
            + "\n[... removed to save context; run the tool again if needed"
            " ...]"
        )
        cuts.append(n)
    if cuts:
      await self.session.log(f"context: cut {len(cuts)} old tool results")
      self.prompt_tokens = self.estimate_prompt_tokens()
      if (
          not force
          or not self.context_window
          or self.prompt_tokens <= self.compact_at()
      ):
        return True
    cut = len(self.messages) - 6
    # the kept turns must not start with tool results whose call was replaced by
    # the notes
    while cut > 3 and self.messages[cut]["role"] == "tool":
      cut -= 1
    if cut < 10:  # too few turns to be worth a notes call
      return bool(cuts)
    try:
      notes = await self.stream(
          self.messages[:cut] + [{"role": "user", "content": SUMMARY_PROMPT}],
          "none",
          self.finish_margin,
      )
    except (openai.APIError, StreamCut, asyncio.TimeoutError) as exc:
      await self.session.log(
          f"context: notes failed ({str(exc)[:200] or 'out of time'})"
      )
      return bool(cuts)
    await self.report(notes)
    if notes.finish is None:
      await self.session.log(
          "context: the notes were cut short, so the turns are kept"
      )
      return bool(cuts)
    text = visible(notes.text)
    if not text:
      await self.session.log(
          "context: the notes came back empty, so the turns are kept"
      )
      return bool(cuts)
    if notes.finish == "length":
      text += "\n[the notes were cut off at the output limit]"
    self.messages = (
        self.messages[:2]
        + [{
            "role": "user",
            "content": (
                "Your notes on the work so far (earlier "
                "turns were removed to save context):\n"
                + text
            ),
        }]
        + self.messages[cut:]
    )
    await self.session.log(f"context: replaced {cut - 2} messages with notes")
    self.prompt_tokens = self.estimate_prompt_tokens()
    return True

  def cut_unread(self) -> bool:
    """Truncates unread tool results as a last resort when context is full.

    Clips each unread tool output exceeding `2 * UNREAD_KEEP` to an equal share
    of the remaining context window (or halves it when the window size is
    unknown).

    Returns:
      `True` if at least one unread tool result was shortened, else `False`.
    """
    unread = [m for m in self.unread() if len(m["content"]) > 2 * UNREAD_KEEP]
    if not unread:
      return False
    share = None
    if self.context_window:
      rest = (
          self.estimate_prompt_tokens()
          - sum(len(m["content"]) for m in unread) // 4
      )
      share = (self.compact_at() - rest) * 4 // len(unread)
    for m in unread:
      size = len(m["content"])
      # a share within 100 characters of the size would barely shrink it
      keep = size // 2 if share is None or share >= size - 100 else share
      m["content"] = clip(m["content"], max(UNREAD_KEEP, keep))
    self.prompt_tokens = self.estimate_prompt_tokens()
    return True


async def solve(session: taskbridge.Session) -> str:
  """Runs `Agent` on `session` and returns the final answer.

  Args:
    session: Active task session.

  Returns:
    The final summary string returned by the agent.
  """
  print(
      f"task: workdir {session.workdir}, model {MODEL},"
      f" {len(session.mcp_servers)} MCP server(s)",
      file=sys.stderr,
  )
  return await Agent(session).run()


if __name__ == "__main__":
  taskbridge.run(solve)
