# Each agent job gets its own memory wall, with room to grow, and the tool learns sizes

- Status: accepted
- Date: 2026-12-20
- Follows: [jobs-in-a-measured-pool](jobs-in-a-measured-pool.md), whose next step (a ceiling on the whole pool, after a gate of evidence) this replaces with a narrower one: a wall on each job's own scope.
- Applies to: `payload/agents/bin/agent-budget`, `templates/memory/rules/heavy-and-long-jobs.md`
- Enforced by: `tests/agents/test_agent_budget_walls.py`, `tests/agents/test_agent_budget_pool.py` (measure mode), `tests/agents/test_budget_contract.py` (both modes), review

## Decision

In the default mode, `enforce`, `agent-budget run` gives each job's scope its own memory wall: its claim plus a quarter, and at least half a GiB more. For a claim C that is `C + max(0.5 GiB, C/4)`, rounded up to whole MiB by one function, which both the booking and systemd use. Below 2 GiB the half GiB is more than a quarter. The scope also gets a swap allowance of a tenth of the claim, and the kernel ends the whole job when it runs out of memory inside its wall (`OOMPolicy=kill`). There is no `MemoryHigh`, no `MemoryLow` and no wall on the pool.

- **One lock.** Reading the mode and the learned size, reconciling the reservations, every check, and publishing the reservation with the claim all happen inside one lock. Placement comes after.
- **Admission by walls.**
  - The walls of every starting and running job, plus what earlier jobs left charged to the pool, plus a slack of 1.25 GiB (provisional), must fit the 20 GiB budget.
  - Available memory, less this job's wall and less what every running job may still grow into up to its wall, must leave 4 GiB.
  - The swap allowances must fit 2 GiB.
  - The GPU is checked as before.
- **No start without the wall.** In enforce, the wall, the swap allowance, the group kill and the absence of a throttle are read back from the live group before the job is let go. A failure there refuses the job with exit 3. Nothing falls back.
- **The end line** says only what the evidence supports, at one of three levels (below).
- **Learning.** The tool learns from the job's last five good runs (the median, rounded up to the next half GiB) and books more than the request when they took more. The job is still told its own request.
- **The other mode, `measure`,** keeps v4.1.5's behaviour. Switching to it is an operator's step between jobs, never an answer to a refusal.

## Why

These are the owner's three decisions:

- Never end other jobs because one grew.
- Let a job grow somewhat past its claim before anything happens.
- Have the tool remember sizes.

A wall on the pool would end whichever job the kernel picks when the sum is reached, often not the one that grew. A wall on each job puts the cost of an overrun on the job that overran. Because each wall is booked in full against the budget, the walls cannot add up to more than the pool can hold.

## Options considered

- **Chosen:** a wall on each job's own scope at claim + max(0.5 GiB, claim/4), booked in full, with learned sizes.
- **Rejected:** a wall on the pool (the next step of jobs-in-a-measured-pool). It ends a job that may not be the one that grew.
- **Rejected:** a soft limit (`MemoryHigh`) at or above the claim. Experiments showed a throttled group stalls for tens of seconds rather than finishing or failing.
- **Rejected:** a floor (`MemoryLow`) for jobs or the desktop. It protects nothing the group is not already using, and it only counts with matching protection on the units above it.
- **Rejected:** raising a job's claim automatically after it hit its wall. The next unchanged attempt is warned instead, and nothing is raised for it.
- **Rejected:** learning from file cache, from a run that was killed, from a run outside the pool, or from `sh -c` / `python -c` launches nobody named. None of these says what the job needs.

## Consequences

**The end line has three levels:**

1. "The job hit its own memory wall". This needs the unit's `oom-kill` result together with the scope's own out-of-memory event. If the scope has already gone, an event below the pool with the unit's peak at its wall counts instead.
2. "The kernel ended this job for memory; which limit is not known". This is the unit's result alone.
3. Otherwise, the job's own exit or signal, with no guess.

A plain exit 137 is not evidence. Event counts are not process counts. The tool reads no journal and needs no root. The exit code stays the job's own.

**A reservation** sits beside the claim (`~/.local/state/agent-budget-reservations/`, mode 0700). It holds the unit, the boot, the wrapper's pid and start time, the mode, the requested and booked size, the wall and the swap allowance. `release`, a `claim --pid` and `prune` never free it. A scope whose wrapper has gone keeps its whole wall until it is empty. A job scope in the pool that no reservation covers, such as a v4.1.5 run, is counted and shown as unprotected.

**What a clean pool takes:** one claim of 15 GiB, or three of 5 GiB. Ten claims of 1.5 GiB do not fit, because each wall is 2 GiB.

**The wall's reach:**
- It covers everything charged to the scope, file cache included. A job that reads much more than its wall makes the kernel reclaim cache inside it.
- A loader near its wall can stall, fail or be ended. Crossing the wall does not always end the job at once.
- Only jobs started with `agent-budget run` have a wall. GNOME's low-memory notice is the desktop's, not this tool's.

**Learning** keeps hashes and numbers only (`~/.local/state/agent-budget-history.json`, mode 0600). `agent-budget forget` removes a job's history.

**The rule line** for agents says: on STOP, start nothing new, tell the person, and stop only your own job if you know it causes the pressure, never another agent's.

## How to check

Run `tests/run.py budget`. It covers:
- the formula at zero, a tiny claim, the 2 GiB turn and the worked case 5 → 5.2 → 5.5 → wall 6.875;
- two synchronised callers with one place left, proved with `/proc/locks` and no sleeps;
- the read-back refusals, the orphan reservation, a failed reservation write and cancellation;
- the end line at each level, learning and its exclusions, a damaged history, the advice wording, the watcher's cost with walls on, and the relay readers of v4.1.1 and v4.1.3 in both modes.

The real-systemd rehearsal of the release is recorded in `docs/verification.md`.

## Update (2026-12-21, with v4.2.0): what ended jobs leave is booked less its estimated cache; the tool reclaims nothing

**Provisional until the owner confirms.**

On a night with two relays working, the status said a new job could claim 0 GB while the machine had 23 GiB available and no memory pressure. Ended jobs had left 6.0 GB charged to the pool, mostly clean file cache, and admission booked all of it. The tool's one remedy, a reclaim of the pool, ran only when no job was live, which two relays seldom allow. No refusal was on record.

**The credit.** The estimated disposable file cache in what ended jobs left is no longer booked against the 20 GiB; everything else they left stays booked in full. With `R` the pool's charge outside its subgroups and each field the pool's `memory.stat` less its subgroups':

`credit = max(0, min(inactive_file, file - shmem, R - anon - shmem - kernel) - file_mapped - file_dirty - file_writeback)`

Shared memory, anonymous memory, all kernel memory (also its reclaimable part), and mapped, dirty and writeback file pages are never credited. No credit is given when a field is missing, a residual figure is negative, the listing failed, or the subgroups changed between the two listings of a reading (after one fresh reading). An ended scope that is still visible and a subgroup that is not a job scope stay booked in full. A pool whose own charge cannot be read refuses every start in enforce mode: missing accounting is not zero. Status, the largest claim, the refusal, `check` and `run` read one snapshot with four values: what jobs book, what ended jobs left, the credit, and what of it stays booked.

It is an estimate. The counters cannot show which pages are unused, pinned or about to be read again. A rehearsal on the real kernel, in a scratch slice of its own, had one child write a 256 MiB file and exit while a second mapped it. The credit fell by exactly what the second child had mapped (64 MiB, then all 256), never covered a mapped page, and never fell back to no credit.

**No reclaim by the tool.** The idle reclaim is removed: with the credit it could not be relied on to free booked capacity, since dropping credited cache lowers the charge and the credit together; it blocked under the shared lock; and "no live job" is true only at the instant it is read. A refusal for threads, GPU memory or STOP no longer drops the idle pool's cache either. Reclaim across live jobs stays rejected, because a page charged to an ended job can serve a live one. The trade-off: what stays booked (shared memory files, kernel memory, mapped pages of ended jobs) is not cleared by the tool, so a claim that needs the whole budget waits until the kernel lets go of it, and the refusal says so.

**Unchanged:** every job's full wall, the slack, the swap checks, the pressure checks, the 4 GiB reserve against available memory, the GPU and thread checks, measure mode. The credit is never added to available memory.

**Why provisional.** The 20 GiB changes in meaning: it no longer includes estimated disposable cache of ended jobs, so the jobs slice can show more than 20 GiB for a while, cache included. It was installed switched on because the worst case of anonymous memory the walls allow is the same with and without the credit, cache read by anything outside the pool was never counted, and one small release undoes it.

**The way back:** a release that sets the credit to zero. There is no setting and no second code path, and measure mode is not offered as a switch for it.

Enforced by `Credit`, `Readings` and the walls tests `test_the_staged_night_both_outcomes`, `test_an_unreadable_pool_charge_starts_nothing`, `test_a_reservation_whose_processes_cannot_be_read_is_kept` and `test_no_command_writes_to_memory_reclaim` in `tests/agents/test_agent_budget_walls.py`; failure rows R192 and R193.
