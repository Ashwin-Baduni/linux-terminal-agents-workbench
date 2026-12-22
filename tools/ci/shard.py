"""Split one unittest script's tests across parallel processes (tests/run.py --shards N). Standard library only.

A shard is a process that runs part of one script: `script.py Class.test_a Class.test_b ...`, as unittest takes test
names on its command line. The runner gives each shard a staged home, tmux folder and socket of its own, so tests that
are safe one after the other stay safe side by side, and adds up what the shards report; the totals must equal a serial
run's. This module holds the parts that need no runner: finding the tests a script has, dealing them out, and
reading several processes' output without mixing their lines.
"""
import os
import select
import sys
import time

TEST = 'TEST '     # what a listing line starts with
LISTED = 'LISTED '  # its last line: how many it printed, so that a listing cut short is seen


def iterate(suite):
    """The test cases in a unittest suite, in order, however deeply it nests."""
    for item in suite:
        if hasattr(item, '__iter__'):
            yield from iterate(item)
        else:
            yield item


def list_instead_of_run():
    """Make unittest.main() print a line `TEST <id>` for each test the script defines, and exit, instead of running
    them. Called by the runner's listing bootstrap, in the process that is about to run the script as __main__."""
    import unittest

    def listing(*args, **kwargs):
        loader = unittest.TestLoader()
        count = 0
        for case in iterate(loader.loadTestsFromModule(sys.modules['__main__'])):
            print(TEST + case.id().removeprefix('__main__.'), flush=True)
            count += 1
        print(f'{LISTED}{count}', flush=True)
        sys.exit(0)

    unittest.main = listing


def tests_in(output):
    """The test ids in a listing's output, in the order printed."""
    return [line[len(TEST):].strip() for line in output.splitlines() if line.startswith(TEST)]


def listed(output):
    """The number of tests a listing says it printed, at its end; None when it never got there."""
    counts = [line[len(LISTED):] for line in output.splitlines() if line.startswith(LISTED)]
    return int(counts[-1]) if counts and counts[-1].isdigit() else None


def split(tests, count):
    """Deal the tests out to at most count shards, as evenly as the list allows: test i goes to shard i % count, so
    tests that sit together in a script (often one slow class) spread over the shards. Every test goes to exactly one
    shard, in order, whatever count is; a shard that would be empty is left out."""
    count = max(1, count)
    shards = [tests[start::count] for start in range(count)]
    return [shard for shard in shards if shard]


def pump(streams, say, linger=2.0):
    """Read the output of several processes until each has ended, passing on whole lines only, each with its label.
    streams: {label: Popen with stdout a pipe}. say(label, line) is called for each line. A process left running by a
    shard may hold its pipe open: once its shard has ended, its output is read for linger seconds at most. The pipes
    stay open; the caller closes them after its own checks."""
    partial = {label: b'' for label in streams}
    ended = {}
    open_pipes = dict(streams)
    while open_pipes:
        for label, process in list(open_pipes.items()):
            if label not in ended and process.poll() is not None:
                ended[label] = time.monotonic()
            if label in ended and time.monotonic() > ended[label] + linger:
                del open_pipes[label]
        pipes = {process.stdout.fileno(): label for label, process in open_pipes.items()}
        if not pipes:
            break
        for fd in select.select(list(pipes), [], [], 0.5)[0]:
            label = pipes[fd]
            chunk = os.read(fd, 65536)
            if not chunk:
                del open_pipes[label]
                continue
            *lines, partial[label] = (partial[label] + chunk).split(b'\n')
            for line in lines:
                say(label, line.decode('utf-8', errors='replace'))
    for label, rest in partial.items():
        if rest:
            say(label, rest.decode('utf-8', errors='replace'))
