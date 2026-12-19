# OpenSQV Orchestrator

**A framework for multi-agent development and cross-verification**

[中文](README.md) · [Beta release](https://github.com/Ww-Cooooo/opensqv-orchestrator/releases/tag/v0.1.0-beta.4) · [Skill](skills/opensqv-orchestrator/SKILL.md) · [MIT license](LICENSE)

Have one AI record how the software could fail before it sees the implementation. Let the author and tester review each other's work and rerun the original counterexample against the build you intend to ship.

OpenSQV Orchestrator is an Agent Skill. The host or operator supplies model access, permissions and isolation. No particular provider or background service is required. The detailed instructions in this beta are in Chinese.

## Install and invoke

Download `opensqv-orchestrator-v0.1.0-beta.4.zip` from the release page or copy the complete [skill directory](skills/opensqv-orchestrator/). Place the extracted `opensqv-orchestrator` folder in your host's skill directory. Keep `SKILL.md`, `references/` and `scripts/` together. Reload skills or start a new session, then invoke the skill by name.

In Codex, place the skill directory under `~/.agents/skills/`. Start a new session and try:

> Use $opensqv-orchestrator to set up collaboration. I have a Gemini subscription, use the web app and want to stay within my plan.

The host can reuse an approved provider or connect to Gemini on a personal plan through the official Antigravity CLI. Automatic lookup only checks `PATH`. If a connection is unavailable, copy a prompt from chat to the web app and bring back its reply, or keep the work local. Installation does not scan accounts or call models.

If you usually use Codex, setup asks which other AIs you can use before starting another assistant. Ask explicitly to save a preferred Gemini model and effort level for this project, change it or forget it. Preferences stay outside the repository and grant no permissions. Keep the original connection script and its checksum together.

[Setup and recovery](skills/opensqv-orchestrator/references/setup.md) · [Connection checks and preferences](skills/opensqv-orchestrator/references/connection.md)

Web handoffs work without Python. Optional local helpers use Python 3.10+ and the standard library. Offline tests make no model requests. A separately authorized live palette exercise checks one response. It cannot certify access isolation, the identity of a model or the quality of your project.

> Use OpenSQV Orchestrator to review my palette exporter. Find a case the current tests could miss. Run it and identify the specific version you checked.

Routine, low-risk changes can stay with one author. For substantial work, compare independent readings of the requirements. Have a different model family check critical results it did not design or implement.

## Development under a quality covenant

Opt in explicitly through the project rules or your request.

> Use OpenSQV Orchestrator for this plugin under the quality verification covenant. Have a second AI independently record test inputs and expected outcomes before seeing the code. Exchange reviews and repeat affected checks on the final build.

For new work in scope, involve two or three AIs from the requirements stage. One can implement the feature while another writes tests. Share only the agreed behavior, permitted inputs, observable results and operating constraints with the test designer. Store their original cases before revealing the implementation. Review the code and the tests, then rerun the failing case and adjacent normal cases after a fix.

If both designed a critical interface, ask an uninvolved reviewer from another model family to check that interface. If the host cannot delegate, pass the brief manually to another authorized AI. When isolation is uncertain, say so. With only one AI, record the self-tests and the incomplete collaboration separately.

## Try a failure and a correction

With Python 3.10 or later, run these commands from the repository root. Only the standard library is needed.

```sh
python -B examples/palette/check.py
python -B -m unittest discover -s tests -v
```

The synthetic control incorrectly replaces zero opacity with 255. The exercise succeeds only when the test catches the control and the corrected example passes. To try independent test design, share just the [brief](examples/palette/brief.md) in an environment with no access to the repository or its answers.

## Compare reviewed files

```sh
python -B skills/opensqv-orchestrator/scripts/review_set.py freeze review.json code=examples/palette/palette.py cases=examples/palette/check.py
python -B skills/opensqv-orchestrator/scripts/review_set.py check review.json code=examples/palette/palette.py cases=examples/palette/check.py
```

The optional helper records labels and SHA-256 digests. It refuses to overwrite a snapshot. Keep an independent copy of the expected snapshot. A comparison exits with 0 for a match, 1 for changed or missing labels or contents, and 2 for invalid inputs or errors. It checks only the supplied files. A match cannot prove test execution, authorship, isolation or certification.

When reporting issues, include a minimal synthetic example, the version, steps, expected outcome and actual output. Remove credentials, personal data, private paths and chat history.
