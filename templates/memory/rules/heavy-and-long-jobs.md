---
name: heavy-and-long-jobs
description: Start every heavy job through agent-budget, which refuses what does not fit; watch every long job with check-ins and a failure path that wakes you, never with a timer that kills it
metadata:
  type: feedback
---

Every agent starts every heavy job through `agent-budget run`, and never works around a refusal. Every long job, heavy or not, gets a way to tell you when it ends or fails, and a time when you look at it again.

**Why:** several agents share one machine. Jobs that each fit alone can together fill the memory, push the machine into swap and freeze the desktop for everyone; the budget is how agents see each other's jobs before they start. A background job that nobody watches can die, hang or loop for hours unnoticed, and a timeout that kills a working download or build throws its progress away.

**How to apply, heavy jobs:**
- Heavy means training, embedding, loading a model, a big script: anything that needs more than about 1 GB of RAM, the GPU, or more than two CPU threads for more than a minute. A quick inline check on a big array counts too.
- Measure first: run a small sample and note its real peak RAM and GPU memory (loading often peaks above the steady state). Ask for that, not for everything that is left.
- Start it as `agent-budget run --agent <you> --ram <GB> --vram <GB> --threads <N> --what "<a few words>" -- <command>`. `agent-budget check ...` asks without starting anything; `agent-budget claim --pid <N> ...` claims a program that already runs. `--what` names the job in a few words the person would recognise; `agent-budget` adds which agent started it.
- Keep the job inside its claim: use the thread and memory variables `agent-budget` sets for it (batch size, chunking, worker counts).
- Refused: shrink the job, wait for another one to end, or tell the person. Never start it another way, even when you were told to run it.
- This machine's limits are the ones its `agent-budget` holds: run `agent-budget` to see them and what is left. Never carry numbers over from another machine.
- No `agent-budget` on this machine (`command -v agent-budget` prints nothing, as after an install of the memory alone): the rule still holds, by hand. Before a heavy job look at what is free (`free -h`; `nvidia-smi` where there is a GPU; `ps` or `top` for other agents' jobs), size the job to leave room for the person and the other agents, cap its threads yourself (`OMP_NUM_THREADS` and the like), and ask the person before a job that needs a large share of the machine. The workbench's `agents` component installs `agent-budget`.

**How to apply, long jobs:**
- Before you move on, know three things: the progress signal (a log or counter that grows, the process alive), what wakes you when the job ends or fails, and when you look again.
- Claude Code: start it with `run_in_background`, which tells you when it ends; a monitor's filter must match errors and exits too, because silence is not success. Codex: nothing wakes you once your turn has ended, so stay in the turn and check between waits; start the job with `setsid nohup ... &` (a plain `&` can die with its command) and confirm it runs before you wait.
- At each check-in, look for progress or a loop and run `agent-budget`. On CAUTION, follow the advice for your own job. On STOP, start nothing new and tell the person. Stop only your own job if you know it is causing the pressure. Never stop another agent's job. Without `agent-budget`, check `free -h`, `nvidia-smi` where available and `ps` or `top`, and follow the same rule.
- Use a hard timeout only where a hang is the likely failure. Inspect a stalled job before restarting it, and say what you restarted.
- In a relay, end your turn with `PAIR-WAIT` and the time the job needs. The relay's check-in is the backup, not the plan; each report says what runs and what watches it.
- Clean up your own monitors, check-ins and claims when the job is done.
