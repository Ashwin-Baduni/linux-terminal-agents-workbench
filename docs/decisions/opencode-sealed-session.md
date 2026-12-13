# An OpenCode member of a version 4 relay runs sealed: public reference files and a hook socket, never the relay folder

- Status: accepted
- Date: 2026-12-13
- Applies to: `payload/opencode/bin/opencode-sandbox` (`sealed_session`, `controls_refusal`, `HookServer`, `hook_shim`, `sandbox_command`), `selection.project_controls`, `payload/agents/lib/wb_relay/session_files.py`, `Route4.write_sealed`
- Enforced by: `tests/run.py opencode` (`SealedSession` and `HookServer` in `tests/agents/test_opencode.py`); `tests/run.py selection` (`ReferenceFilesFirst` in `tests/relay/selection/test_configs.py`, `test_session_files.py`); `tests/relay/runtime/test_route4.py`

## Decision

For a relay of protocol 4 or later, the OpenCode sandbox gives a member only:

- `<relay>/controls`, read-only, at `config['controls']`, the shape folder the member's brief names;
- a hook socket. Inside, `AGENT_PAIR_BIN` is `/opt/sandbox/agent-pair-hook`, which hands each event to the host. There the real `agent-pair hook` runs with `AGENT_PAIR_DIR` and `AGENT_PAIR_ROLE` fixed at launch, and no `TMUX`.

The relay folder is not mounted, and no other `AGENT_PAIR_*` variable reaches the sandbox. A damaged config beside `journal-v4.db` or `controls/` counts as sealed too. The sandbox refuses to start, and says why, when the role, the controls path or `<relay>/controls` is missing, or when the path would cover a system folder, the sandbox's own folders or a project or dataset folder. It never falls back to binding the relay folder. A legacy session gets a bwrap command line byte for byte as before.

## Why

The relay folder holds the journal and every role's events. An OpenCode member runs a third-party model with shell access, so it must not read the journal or another role's events. It still needs its reference files at the path its brief names, and its hook events must reach the relay as its own role and no other.

## Options considered

- **Chosen:** the session's public copy, read-only, plus a hook socket whose role the host fixed.
- **Rejected:** binding the relay folder with a mask over the journal. Other roles' events would stay readable.
- **Rejected:** a relay subfolder per role. The runtime would then have to read events from each of them.

## Consequences

- `<relay>/controls/` (files mode 0444) must exist before any member starts. The start writes it before any member or the relay, the reopen writes it again, and `Route4` makes sure of it at start ([v4-selection](v4-selection.md), [route4-over-shared-runtime](route4-over-shared-runtime.md)).
- A hook event is at most 4 MiB and its answer at most 64 KiB. At most 4 hooks run at once, each cut off after 4 seconds, and the socket is private (0600).
- A version 4 brief tells an OpenCode member its limits and the `NEED:` lines, and tells the roles linked to it that a `NEED:` line asks them for something. Nobody else is told. The network is described as its model gateway and the hosts the human allowed.
- Known and left open: `~/.local/state/agent-pair/briefs` is still bound read-only in a sealed sandbox, as for a legacy session. It holds every OpenCode member's brief on the machine. It stays for now, because changing legacy behaviour is out of scope (relay failure R67).

## How to check

`tests/run.py opencode selection relay-runtime`. The sandbox tests skip without bubblewrap.

## Update, release v3.0.6, after the first review

The seal never fails open. These rules are added; where they differ from the text above, they replace it.

- **The protocol is read as the relay reads it.** A protocol written as digits (`"4"`) counts as its number, so it is sealed, never bound writable. A four with no protocol is version 2, as the relay's dispatch has it.
- **Missing or inconsistent metadata refuses the launch.** Version 4's files in the relay folder (`journal-v4.db`, `controls`, `attachments`) beside a config that is missing, damaged or names an earlier protocol stop the sandbox, and so does a protocol no relay runs. This replaces the rule above that a damaged config beside such files counts as sealed. A folder with no config and none of those files is still an earlier pair's, bound as before.
- **The bridge passes only what an OpenCode member has.** It accepts only the events the plugin sends (`SessionStart`, `UserPromptSubmit`, `PostToolUse`, `Stop`, `StopFailure`, `Interrupt`). From each it passes the text fields as strings, plus three more with their types checked: `turn_id` and `prompt_id` as strings of 1 to 200 characters, and `heartbeat` as a boolean. A host file path (`transcript_path`), a helper's mark (`agent_id`), any other field and any event only the relay writes never reach the host's hook.
- **Long messages.** A delivery too long to type goes to `<relay>/attachments/<role>/<message id>.md`, file mode 0444. Only that role's sandbox mounts that folder, read-only, at the same path. The sandbox makes the role's folder (mode 0700) when it is missing, and refuses to start when it is a link, is not a folder, or would cover a system folder or anything the sandbox binds from the home folder.
- **`.scratch` is masked in every sandbox**, legacy sessions included. An empty read-only folder covers each project folder's `.scratch`, and the folder a `.scratch` link leads to when that lies inside a project folder. That is where private working files and the trial evidence are kept, ignored by Git but not by a bind. So a legacy session's bwrap command line is no longer the same byte for byte when the project has a `.scratch` folder: exactly four arguments are added. Without one it is unchanged.
- The reference files' path may no longer overlap anything the sandbox binds from the home folder, or a masked folder.

Checked by `SealedSession`, `HookServer` and the `.scratch` tests in `tests/agents/test_opencode.py`, and by `OpenCodeTranscript` and `LongToOpenCode` in `tests/relay/runtime/test_review.py`.

