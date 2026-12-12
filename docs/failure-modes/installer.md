# The installer: what can go wrong

`./install.sh` plans every change first, then installs packages and agent CLIs, writes files through confined operations, merges settings, applies GNOME settings and enables user services. It journals each step to `~/.local/state/workbench/backups/<time>/` before making it. `--rollback` undoes an install, and `--target-home` stages into a scratch folder. Docs: [install.md](../install.md).

Tests are in `tests/installer/test_installer.py`.

| ID | What can go wrong | How it would show | Caught by | Fallback | Status |
|---|---|---|---|---|---|
| I1 | An install overwrites a person's own configuration | Lost settings, hooks or shell lines | Merges keep unrelated settings (`test_existing_settings_stay`, `test_merging_twice_changes_nothing`) | Backup and `--rollback` | covered |
| I2 | An install fails halfway | A half-applied setup | `test_failure_midway_undoes_everything`, `test_a_setting_changed_by_a_failing_step_is_undone` | Automatic undo, including the step that failed | covered |
| I3 | An install is killed | The next run would build on a broken state | `test_interrupted_run_must_be_rolled_back_first` | The next run refuses until `--rollback` | covered |
| I4 | A rollback would undo an edit made after the install | Lost work | `test_rollback_refuses_after_a_later_edit`, `test_rollback_refuses_a_setting_changed_later` | Refuses and lists the edits; `--keep-changed` keeps them | covered |
| I5 | A symlink leads a write outside the home | Files changed outside the home | `test_install_refuses_a_folder_symlink_leading_outside`, `test_leaf_symlink_is_replaced_not_followed` | Confined writes with `O_NOFOLLOW`; refuses | covered |
| I6 | Staging writes into the real home | A test changes the real setup | `test_target_home_never_means_the_real_home` | `--target-home` refuses the account's home and its parents | covered |
| I7 | A vendor's install script changed what it does | An agent CLI installed from an unreviewed script | `test_a_changed_installer_is_not_run`; online `test_the_official_installers_still_fit` | Not run; points to the vendor's instructions | covered |
| I8 | An agent CLI is broken after installing | Agents fail to start later | `test_an_installer_that_leaves_a_broken_cli_is_not_successful`, `test_version_timeout_reports_repair_instructions` | Stops with the path and repair steps | covered |
| I9 | A masked unit is unmasked or started | A service the person disabled runs again | `test_a_user_masked_unit_stays_masked`, `test_masked_units_are_not_enabled_or_started` | Masked units are left alone and named | covered |
| I10 | An install while a relay runs gives the running relay's hooks new rules | Wrong routing or a pause right after an install (see relay R3) | Review only: the commit's `Relay-compatible:` line, read before installing; the installer does not look for running relays | Wait for the relay to finish; `--rollback last` | gap |
| I11 | An installed file is edited by hand and drifts from the repository | A later install silently reverts the edit, or the machine runs code no commit holds | `./install.sh --check` on the machine reports the difference | Move the edit into the repository | covered |
| I12 | A file a running program reads is replaced mid-write | A hook or the monitor reads half a file | Files are written to a temporary name and renamed | Re-run; the next event reads the whole file | covered by design, no dedicated test |
| I13 | The manifest misses a shipped file, or ships one twice | A component installs without a file it needs | `tests/repo/test_repo.py` (`test_every_entry_landed`, manifest soundness) | Add the file to `manifests/files.toml` | covered |
| I14 | Something private is shipped | A public commit holds a name, path or secret | `scripts/check-public.py --history` with private patterns outside the repository; reading the diff | Remove it, rewrite history before pushing, rotate any secret | partial: a pattern scan cannot see every secret |
| I15 | Package repositories or vendor releases change between runs | The same revision installs different versions | Versions are recorded in `installed.json`, not pinned | Documented in `docs/maintenance.md` | accepted |
