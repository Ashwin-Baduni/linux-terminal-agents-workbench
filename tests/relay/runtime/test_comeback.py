#!/usr/bin/env python3
"""A relay that comes back, through the real version 4 runtime (decision: relay-comes-back-v4-0-9), in both shapes:
a turn that stops on an error waiting cannot cure says so once and waits for Try again; Pause and Resume say what they
did; the strip, relay.log, relay.ansi and the conversation get a date line for a relay's first entry and when the day
changes; a member busy at the start is named after 20 seconds, once, and the status keeps the reason.
Run: tests/run.py relay, or this file directly."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import runtime_harness as rh  # noqa: E402

rh.stage_or_rerun()

LEAF = 'coder'


def lead(shape):
    return 'orchestrator' if shape == 'pair' else 'auditor'


class Base(unittest.TestCase):
    def team(self, shape, **kwargs):
        return rh.Team(self, shape, **kwargs)

    def with_request(self, shape):
        """Every member ready; the lead has given the coder a request (MARK-R) and the coder's turn with it runs."""
        team = self.team(shape)
        team.ready()
        boss = lead(shape)
        if boss == 'orchestrator':
            team.take(boss)
        team.reply(boss, f'PAIR-REQUEST {LEAF}\nRun the export. MARK-R')
        team.step()
        team.take(LEAF)
        return team

    def control(self, team, command, name):
        team.relay.event_id = f'control:{name}.json'
        team.relay.apply_control(command, {})
        team.step()


class DeadTurn(Base):
    def test_a_permanent_error_says_so_once_and_try_again_brings_the_item_back(self):
        for shape in ('pair', 'four'):
            with self.subTest(shape=shape):
                team = self.with_request(shape)
                number = team.item('MARK-R').number
                team.hook(LEAF, 'StopFailure', error='authentication_failed', error_details='key revoked')
                team.step()
                self.assertIn(f'The coder needs you · its turn on #{number} stopped on an error (authentication_failed) '
                              'that waiting cannot cure · fix the cause, then Try again, or talk to it in its pane',
                              team.strip())
                self.assertEqual(team.status()['retry'], [LEAF])
                self.assertEqual(team.status()['mode'], 'running')     # no pause: the others go on
                team.later(3600, steps=3)                               # nothing retries it by itself
                self.assertFalse([t for t in team.new(LEAF) if 'still yours' in t])
                self.control(team, 'resume', 'retry')
                self.assertIn('Trying again · recovery queued for the coder', team.strip())
                self.assertNotIn('Resumed', team.strip())               # a running relay: no unpause is announced
                self.assertTrue([t for t in team.new(LEAF) if f'#{number} is still yours' in t])
                self.assertEqual(team.status()['retry'], [])


class PauseResumeWords(Base):
    def test_the_strip_puts_what_pause_and_resume_did_first(self):
        for shape in ('pair', 'four'):
            with self.subTest(shape=shape):
                team = self.with_request(shape)
                self.control(team, 'pause', 'pause')
                self.assertRegex(team.strip(), r'Paused · checkpoint queued for the (orchestrator, )?coder\n')
                self.control(team, 'resume', 'resume')
                self.assertIn('Resumed · no messages queued', team.strip())
                self.assertIn('Resumed', (team.directory / 'relay.ansi').read_text())


class Dates(Base):
    def test_a_date_line_first_and_when_the_day_changes(self):
        for shape in ('pair', 'four'):
            with self.subTest(shape=shape):
                team = self.with_request(shape)
                log = team.strip()
                first = rh.real_time.strftime('%Y-%m-%d', rh.real_time.gmtime(rh.START))
                self.assertTrue(log.startswith(f'── {first} ──\n'), log[:80])
                self.assertEqual(log.count('── '), 1)
                talk = (team.directory / 'conversation.md').read_text()
                self.assertEqual(talk.count('\n## ') + talk.startswith('## '), 1)
                midnight = (int(team.clock.wall) // 86400 + 1) * 86400
                team.clock.advance(midnight - team.clock.wall + 5)
                team.reply(LEAF, 'Done: the export ran. MARK-DONE')
                team.step()
                second = rh.real_time.strftime('%Y-%m-%d', rh.real_time.gmtime(midnight + 5))
                self.assertIn(f'── {second} ──', team.strip())
                self.assertIn(f'## {second}', (team.directory / 'conversation.md').read_text())
                self.assertEqual((team.directory / 'relay.ansi').read_text().count(second), 1)

    def test_a_restart_on_the_same_day_adds_no_date_line(self):
        team = self.with_request('pair')
        team.close()
        team.open()
        team.step()
        team.route.say('A line after the restart.')
        self.assertEqual(team.strip().count('── '), 1)

    def test_a_history_without_dates_gets_none_invented(self):
        team = self.team('pair')
        (team.directory / 'relay.log').write_text('10:00:00  An old line.\n')
        team.ready()
        log = (team.directory / 'relay.log').read_text().splitlines()
        self.assertEqual(log[0], '10:00:00  An old line.')
        self.assertTrue(log[1].startswith('── '))


class BusyAtTheStart(Base):
    def test_a_busy_member_is_named_after_20_seconds_once_and_its_reason_stays(self):
        for shape in ('pair', 'four'):
            with self.subTest(shape=shape):
                team = self.team(shape)
                team.busy.add(LEAF)
                team.step()
                self.assertNotIn('Waiting for the coder', team.strip())
                team.later(10)
                self.assertNotIn('Waiting for the coder', team.strip())
                team.later(11)
                notice = 'Waiting for the coder · pane looks busy. Let it finish or ask it to stop at a safe point. Its ' \
                         'brief is waiting.'
                self.assertIn(notice, team.strip())
                self.assertEqual(team.status()['waiting_for'][LEAF], 'busy before the brief was sent')
                team.later(60, steps=3)
                self.assertEqual(team.strip().count(notice), 1)
                for role in team.roles:
                    if role != LEAF:
                        team.take(role)
                        team.reply(role, 'READY')
                self.assertEqual(team.state.life, 'setup')            # nobody starts early
                team.busy.discard(LEAF)
                team.step()
                self.assertEqual(team.status()['waiting_for'][LEAF], 'brief sent, READY awaited')
                team.take(LEAF)
                team.reply(LEAF, 'READY')
                self.assertEqual(team.state.life, 'running')
                self.assertEqual(team.status()['waiting_for'], {})


if __name__ == '__main__':
    unittest.main()
