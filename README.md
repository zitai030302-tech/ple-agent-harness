# ple-agent-harness

Agent harness entry for Google's **Physical-Engineering's Last Exam (PLE)**
competition on Kaggle (deadline 2027-01-05 23:59 UTC).

The harness drives a Google-sponsored model through 85 real engineering tasks
(structural, civil, electrical, mechanical): 29 public dev tasks and 56 hidden
test tasks. Each task runs in an isolated container; the harness works through
a WebSocket protocol (`taskbridge.py`), running shell commands, reading and
writing files, and calling the task's local MCP servers (documents,
spreadsheets, email, CAD).

## Design

- Base: the official `custom-openai` reference harness from
  [google-research/ple](https://github.com/google-research/ple) — MCP tool
  discovery, streaming with deadline-aware retries, context compaction, and
  Claude prompt-cache markers.
- Direction: plan-and-verify outer loop (planner / worker / verifier with a
  time budget), hard-constraint-first verification, explicit unit and
  code-clause checks, reproducible calculation scripts.
- Declared model: `google-cloud/claude-opus-5-5` (see `submission.yaml`).
  During official evaluation Google supplies the model key and the egress
  proxy only allows that model's API host; no keys live in this repository.

## Local runs and artifacts

Dev-set `artifacts/` are generated with the official kit
(`uv run python eval/run.py <entry>`) against a local model proxy routing the
declared model name to our own API key, per `docs/models.md` in the official
repository. Cheaper models are used for iteration only; submitted artifacts
are produced with the declared `google-cloud` model and are never hand-edited.

CI (GitHub Actions) runs static validation (`kit validate`), a Docker
build + WebSocket smoke test, and — manually dispatched, when the required
secrets are configured — batched dev-set evaluation that uploads `artifacts/`
as workflow artifacts.

## License

Apache-2.0. Based on the Apache-2.0 licensed reference harness in
google-research/ple.
