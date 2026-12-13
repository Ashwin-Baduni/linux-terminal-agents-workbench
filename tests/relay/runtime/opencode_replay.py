"""OpenCode's own events replayed through the real plugin and the real hook bridge.

The staged plugin (agent-pair.js) runs under node, as OpenCode loads it, and is handed OpenCode's events one at a
time, in the order a test gives. Each hook event it sends travels as inside a sealed sandbox: the hook shim
(opencode-sandbox's hook_shim) writes it to the socket of the sandbox's own HookServer, whose filter (bridge_event)
passes what the host may see to the real `agent-pair hook`, run as the role the launch fixed, on the relay's folder.
So a test reads the events the relay is given, then lets the relay apply them and reads who got the reply, its text
and the turn's id. Nothing is drawn, no tmux is used, and the node process ends with the test."""
import importlib.machinery
import importlib.util
import json
import os
from pathlib import Path
import select
import shutil
import subprocess
import sys
import tempfile

import support

NODE = shutil.which('node')
WHY_NOT = None if NODE else 'node is not installed, so the OpenCode plugin cannot run'
PLUGIN = '.local/share/agent-pair/opencode-plugin/agent-pair.js'
SANDBOX = '.local/bin/opencode-sandbox'

# Feeds the plugin one event per input line, and answers each once the hook events it caused are through.
DRIVER = r'''
import { createInterface } from "node:readline"
const { AgentPair } = await import(process.argv[2])
const hooks = await AgentPair()
for await (const line of createInterface({ input: process.stdin })) {
  const step = JSON.parse(line)
  if (step.tool) await hooks["tool.execute.after"]({ tool: "bash", sessionID: step.session, callID: step.tool }, { output: "" })
  else await hooks.event({ event: step })
  process.stdout.write("done\n")
}
'''

# What AGENT_PAIR_BIN names inside a sealed sandbox, pointed at the socket this test serves.
SHIM = '''#!{python}
import importlib.machinery, importlib.util, os, sys
loader = importlib.machinery.SourceFileLoader('opencode_sandbox_shim', {sandbox!r})
spec = importlib.util.spec_from_loader(loader.name, loader)
box = importlib.util.module_from_spec(spec)
loader.exec_module(box)
box.HOOK_SOCKET = os.environ['REPLAY_HOOK_SOCKET']
sys.exit(box.hook_shim(sys.argv[1:]))
'''


def sandbox_module():
    loader = importlib.machinery.SourceFileLoader('opencode_sandbox_replay', str(support.home() / SANDBOX))
    spec = importlib.util.spec_from_loader(loader.name, loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


class Plugin:
    """One OpenCode member's plugin, its session created, sending to the relay folder `directory` as `role`."""

    def __init__(self, test, directory, role, session):
        home = support.home()
        self.session, self.at = session, 0
        scratch = Path(tempfile.mkdtemp(prefix='oc-replay-'))
        test.addCleanup(shutil.rmtree, scratch, True)
        box = sandbox_module()
        socket_path = scratch / 'hook.sock'
        self.server = box.HookServer(socket_path, str(home / '.local/bin/agent-pair'), str(directory), role)
        self.server.start()
        test.addCleanup(self.server.stop)
        shim = scratch / 'agent-pair-hook'
        shim.write_text(SHIM.format(python=sys.executable, sandbox=str(home / SANDBOX)))
        shim.chmod(0o755)
        (scratch / 'driver.mjs').write_text(DRIVER)
        plugin = scratch / 'agent-pair.mjs'   # the same bytes, named so node reads it as the module it is
        shutil.copyfile(home / PLUGIN, plugin)
        env = {**os.environ, 'AGENT_PAIR_BIN': str(shim), 'REPLAY_HOOK_SOCKET': str(socket_path)}
        self.process = subprocess.Popen([NODE, str(scratch / 'driver.mjs'), plugin.as_uri()], stdin=subprocess.PIPE,
                                        stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, env=env)
        test.addCleanup(self.close)
        self.feed({'type': 'session.created', 'properties': {'info': {'id': session}}})

    def feed(self, *steps):
        for step in steps:
            self.process.stdin.write(json.dumps(step) + '\n')
            self.process.stdin.flush()
            ready, _, _ = select.select([self.process.stdout], [], [], 60)
            if not ready or self.process.stdout.readline().strip() != 'done':
                raise AssertionError(f'the plugin did not take {step}')

    def close(self):
        if self.process.poll() is None:
            self.process.stdin.close()
            try:
                self.process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                self.process.kill()
                self.process.wait()
        self.process.stdout.close()

    # --- OpenCode's events ------------------------------------------------------------------------------------------
    def message(self, ident, role, parent=None):
        """A message's metadata: a user message, or an assistant message answering user message `parent`."""
        self.at += 1
        info = {'id': ident, 'role': role, 'sessionID': self.session, 'time': {'created': self.at}}
        if parent:
            info.update(parentID=parent, modelID='model-1')
        return {'type': 'message.updated', 'properties': {'info': info}}

    def text(self, message, text):
        return {'type': 'message.part.updated', 'properties': {'part': {
            'id': f'{message}-text', 'messageID': message, 'sessionID': self.session, 'type': 'text', 'text': text}}}

    def tool_part(self, message, call):
        return {'type': 'message.part.updated', 'properties': {'part': {
            'id': f'{message}-{call}', 'messageID': message, 'sessionID': self.session, 'type': 'tool', 'callID': call,
            'tool': 'bash'}}}

    def user(self, ident, text):
        return [self.message(ident, 'user'), self.text(ident, text)]

    def answer(self, ident, parent, text=None, call=None):
        """An assistant message answering `parent`, with its text and, or, a tool part."""
        return ([self.message(ident, 'assistant', parent)] + ([self.text(ident, text)] if text is not None else [])
                + ([self.tool_part(ident, call)] if call else []))

    def status(self, kind):
        return {'type': 'session.status', 'properties': {'sessionID': self.session, 'status': {'type': kind}}}

    def idle(self):
        return {'type': 'session.idle', 'properties': {'sessionID': self.session}}

    def aborted(self):
        return {'type': 'session.error', 'properties': {'sessionID': self.session, 'error': {'name': 'MessageAbortedError'}}}

    def tool(self, call):
        """A tool call that finished (OpenCode's tool.execute.after)."""
        return {'tool': call, 'session': self.session}


def waiting(directory):
    """The events the real hook wrote into the relay's folder and the relay has not applied yet, in order."""
    return [json.loads(path.read_text()) for path in sorted((Path(directory) / 'events').glob('*.json'))]


def said(event):
    """What an event says: a start its prompt, an end its reply (None for an interrupt)."""
    return event.get('prompt') if event['hook_event_name'] == 'UserPromptSubmit' else event.get('last_assistant_message')
