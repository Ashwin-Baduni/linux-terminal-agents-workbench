#!/usr/bin/env python3
"""The banner sender (wb_relay/banner_helper.py) against a stand-in notification service on a private bus of each
test's own, with no service files, so nothing can be started by name. A bus or stand-in that does not come up fails the
test: the sender is never given any other bus. What the stand-in does as the desktop does is built from documentation
and source, not seen live (decision: the-question-banner).
Run: tests/run.py relay-runtime (or run this file directly)."""
import json
import os
import select
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import support  # noqa: E402

HOME = support.home()
HELPER = HOME / '.local/share/workbench/lib/current/wb_relay/banner_helper.py'
FAKE = Path(__file__).with_name('fake_notifications.py')
# No service directories: a name nobody owns starts nothing.
BUS_CONFIG = """<!DOCTYPE busconfig PUBLIC "-//freedesktop//DTD D-Bus Bus Configuration 1.0//EN"
 "http://www.freedesktop.org/standards/dbus/1.0/busconfig.dtd">
<busconfig><type>session</type><listen>unix:dir={folder}</listen><auth>EXTERNAL</auth>
<policy context="default"><allow send_destination="*" eavesdrop="true"/><allow eavesdrop="true"/><allow own="*"/></policy>
</busconfig>
"""


class Lines:
    """A process's JSON lines, read with a deadline."""

    def __init__(self, process):
        self.process, self.buffer, self.seen = process, b'', []

    def next(self, timeout=5):
        end = time.monotonic() + timeout
        while b'\n' not in self.buffer:
            left = end - time.monotonic()
            if left <= 0 or not select.select([self.process.stdout], [], [], left)[0]:
                return None
            chunk = os.read(self.process.stdout.fileno(), 65536)
            if not chunk:
                return None
            self.buffer += chunk
        line, _, self.buffer = self.buffer.partition(b'\n')
        found = json.loads(line)
        self.seen.append(found)
        return found

    def expect(self, event, timeout=5):
        """The next line, which must be this event."""
        found = self.next(timeout)
        if not found or found.get('ev') != event:
            raise AssertionError(f'expected {event!r}, got {found!r} after {self.seen!r}')
        return found

    def until(self, event, timeout=5):
        end = time.monotonic() + timeout
        while True:
            found = self.next(max(0, end - time.monotonic()))
            if found is None:
                raise AssertionError(f'no {event!r} in {self.seen!r}')
            if found.get('ev') == event:
                return found

    def quiet(self, seconds=0.5):
        found = self.next(seconds)
        if found is not None:
            raise AssertionError(f'expected nothing, got {found!r}')

    def write(self, **message):
        self.process.stdin.write((json.dumps(message) + '\n').encode())
        self.process.stdin.flush()


@unittest.skipUnless(shutil.which('dbus-daemon'), 'needs dbus-daemon')
class Helper(unittest.TestCase):
    def setUp(self):
        self.folder = Path(tempfile.mkdtemp(prefix='workbench-bus-'))
        self.addCleanup(shutil.rmtree, self.folder, True)
        (self.folder / 'bus.conf').write_text(BUS_CONFIG.format(folder=self.folder))
        daemon = self.started(['dbus-daemon', '--config-file=' + str(self.folder / 'bus.conf'), '--nofork',
                               '--print-address=1'])
        if not select.select([daemon.stdout], [], [], 5)[0]:
            self.fail('the private bus did not come up')
        self.address = os.read(daemon.stdout.fileno(), 4096).decode().split('\n')[0]
        self.assertIn(str(self.folder), self.address, 'not the test\'s own bus')
        self.daemon = daemon

    def started(self, argv, env=None):
        process = subprocess.Popen(argv, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                   env=env or self.env_without_a_bus())

        def end():
            if process.poll() is None:
                process.kill()
            process.wait(timeout=5)
            for stream in (process.stdin, process.stdout):
                stream.close()
        self.addCleanup(end)
        return process

    def env_without_a_bus(self):
        return {'PATH': os.environ['PATH'], 'HOME': str(HOME), 'XDG_RUNTIME_DIR': str(self.folder), 'LANG': 'C.UTF-8'}

    def service(self, abilities='actions,body'):
        fake = Lines(self.started([sys.executable, str(FAKE), self.address, abilities]))
        fake.expect('owned')
        return fake

    def helper(self, address=None):
        env = dict(self.env_without_a_bus(), DBUS_SESSION_BUS_ADDRESS=address or self.address)
        return Lines(self.started([sys.executable, str(HELPER)], env))

    def shown(self, key='1'):
        """A service, a sender and one banner up."""
        fake, helper = self.service(), self.helper()
        helper.expect('ready')
        helper.write(op='show', key=key, title='Agent relay — the coder asks you', body='Relay 2 · Q1.')
        sent = fake.expect('notify')
        helper.expect('shown')
        return fake, helper, sent

    def test_a_banner_is_critical_with_a_default_and_an_answer_button(self):
        fake, helper, sent = self.shown()
        self.assertEqual(sent['urgency'], 2)
        self.assertEqual(sent['actions'], ['default', 'Answer', 'answer', 'Answer'])
        self.assertEqual((sent['app'], sent['summary'], sent['body'], sent['timeout']),
                         ('Agent relay', 'Agent relay — the coder asks you', 'Relay 2 · Q1.', 0))

    def test_an_untouched_banner_is_withdrawn_by_its_own_sender(self):
        fake, helper, sent = self.shown()
        helper.write(op='close', key='1')
        closed = fake.expect('close')
        self.assertEqual((closed['id'], closed['sender'], closed['mine']), (sent['id'], sent['sender'], True))
        helper.quiet()   # the closure it asked for is not reported as anything

    def test_a_withdrawal_asked_before_the_id_has_come_is_made_when_it_does(self):
        fake, helper = self.service(), self.helper()
        helper.expect('ready')
        fake.write(cmd='hold')
        fake.expect('done')
        helper.write(op='show', key='1', title='t', body='b')
        sent = fake.expect('notify')
        helper.write(op='close', key='1')
        time.sleep(0.3)
        fake.write(cmd='release')
        fake.until('done')
        closed = fake.until('close')
        self.assertEqual((closed['id'], closed['mine']), (sent['id'], True))
        helper.quiet()   # never reported as shown

    def test_a_click_is_reported_with_the_token_that_came_before_it(self):
        self.click_with_token('answer')

    def test_a_click_on_the_banner_itself_answers_too(self):
        self.click_with_token('default')

    def click_with_token(self, key):
        fake, helper, sent = self.shown()
        fake.write(cmd='click', id=sent['id'], key=key, token='a-token')
        self.assertEqual(helper.expect('clicked'), {'ev': 'clicked', 'key': '1', 'token': 'a-token'})
        helper.quiet()   # the closure that follows a click is not a second report

    def test_a_click_without_a_token(self):
        fake, helper, sent = self.shown()
        fake.write(cmd='click', id=sent['id'], key='answer')
        self.assertEqual(helper.expect('clicked'), {'ev': 'clicked', 'key': '1', 'token': ''})

    def test_a_dismissal_is_not_a_click(self):
        fake, helper, sent = self.shown()
        fake.write(cmd='dismiss', id=sent['id'])
        self.assertEqual(helper.expect('dismissed'), {'ev': 'dismissed', 'key': '1'})

    def test_a_banner_the_desktop_lets_expire_is_closed(self):
        fake, helper, sent = self.shown()
        fake.write(cmd='expire', id=sent['id'])
        self.assertEqual(helper.expect('closed'), {'ev': 'closed', 'key': '1'})

    def test_a_service_without_buttons_gets_no_banner(self):
        fake, helper = self.service(abilities='body'), self.helper()
        self.assertIn('no buttons', helper.expect('unavailable')['why'])
        self.assertEqual(helper.process.wait(timeout=5), 0)
        fake.quiet()

    def test_with_no_service_nothing_is_started_and_it_says_so(self):
        helper = self.helper()
        self.assertIn('no notification service', helper.expect('unavailable')['why'])
        self.assertEqual(helper.process.wait(timeout=5), 0)

    def test_with_no_bus_it_says_so(self):
        helper = self.helper('unix:path=' + str(self.folder / 'no-bus'))
        self.assertIn('no session bus', helper.expect('unavailable')['why'])
        self.assertEqual(helper.process.wait(timeout=5), 0)

    def test_a_click_racing_a_withdrawal_is_not_reported(self):
        fake, helper, sent = self.shown()
        helper.write(op='close', key='1')
        fake.write(cmd='click', id=sent['id'], key='answer', token='late')
        time.sleep(0.5)
        self.assertNotIn('clicked', [e['ev'] for e in self.drain(helper)])

    def drain(self, lines):
        found = []
        while (line := lines.next(0.3)) is not None:
            found.append(line)
        return found

    def test_the_end_of_its_input_withdraws_what_is_up(self):
        fake, helper, sent = self.shown()
        helper.process.stdin.close()
        closed = fake.expect('close')
        self.assertEqual((closed['id'], closed['mine']), (sent['id'], True))
        self.assertEqual(helper.process.wait(timeout=5), 0)

    def test_the_end_of_its_input_waits_for_an_id_still_on_its_way(self):
        fake, helper = self.service(), self.helper()
        helper.expect('ready')
        fake.write(cmd='hold')
        fake.expect('done')
        helper.write(op='show', key='1', title='t', body='b')
        sent = fake.expect('notify')
        helper.process.stdin.close()
        time.sleep(0.3)
        self.assertIsNone(helper.process.poll())
        fake.write(cmd='release')
        self.assertEqual(fake.until('close')['id'], sent['id'])
        self.assertEqual(helper.process.wait(timeout=5), 0)

    def test_sigterm_withdraws_too(self):
        fake, helper, sent = self.shown()
        helper.process.send_signal(signal.SIGTERM)
        self.assertEqual(fake.expect('close')['id'], sent['id'])
        self.assertEqual(helper.process.wait(timeout=5), 0)

    def test_the_service_going_away_and_coming_back(self):
        fake, helper, sent = self.shown()
        fake.write(cmd='quit')
        helper.expect('gone')
        helper.write(op='show', key='2', title='t', body='b')
        self.assertEqual(helper.expect('failed')['key'], '2')
        again = self.service()
        helper.expect('back')
        helper.write(op='close', key='1')   # an id from the service that went is never used again
        again.quiet()
        helper.write(op='show', key='2', title='t', body='b')
        again.expect('notify')
        helper.expect('shown')

    def test_the_bus_going_away_ends_it(self):
        fake, helper, sent = self.shown()
        self.daemon.kill()
        found = self.drain(helper)
        self.assertTrue(found and found[-1]['ev'] in ('unavailable', 'gone'), found)
        self.assertEqual(helper.process.wait(timeout=8), 0)


if __name__ == '__main__':
    unittest.main(verbosity=2)
