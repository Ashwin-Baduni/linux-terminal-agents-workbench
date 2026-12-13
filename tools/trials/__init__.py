"""The qualification harness for the relay: live trials, their evidence checker, the zero-cost pre-flight and the
restore drill.

  tools/trials/check.py EVIDENCE        judge a trial's evidence folder against the trace written before it ran
  tools/trials/run.py --script pair     run one trial script (pair or four) on a private tmux socket
  tools/trials/preflight.py             the free check before any paid turn: fake agents on the trial's launch line
  tools/trials/restore_drill.py         install, save, upgrade, reopen and roll back in a scratch home

Every run lives in its own folder (by default .scratch/trials/<run>/ in the main checkout): a staged home, the
agents' project folder, the private tmux socket, the traps and the evidence. Nothing here reaches the owner's
Workspace socket, the default tmux server or a screen. Read the owner's state only to fingerprint it (stat and hash).
"""
