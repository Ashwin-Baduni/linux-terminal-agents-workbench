#!/usr/bin/env python3
"""The relay's banner sender (decision: the-question-banner): one small process per relay that keeps one connection to
the desktop's notification service, because only the connection that showed a banner may close it and only that
connection hears its clicks. It knows nothing of the relay: it shows and closes what it is told to, under keys it is
given.

In, one JSON object a line: {"op": "show", "key", "title", "body"} and {"op": "close", "key"}. Out, likewise:
  {"ev": "ready"}                      the service is there and offers actions
  {"ev": "unavailable", "why": ...}    no session bus, no service, or one without actions: nothing will be shown
  {"ev": "shown", "key"}               the service took the banner
  {"ev": "clicked", "key", "token"}    Answer or the banner itself; token: the desktop's activation token, or ""
  {"ev": "dismissed", "key"}           the person closed it
  {"ev": "closed", "key"}              it went some other way
  {"ev": "failed", "key", "why"}       the service refused it
  {"ev": "gone"} / {"ev": "back"}      the service went away (every banner with it) / came back
The end of its input, or SIGTERM, closes every banner and ends it: a relay that dies leaves none behind. A withdrawal
asked for while the service has not yet returned a banner's id is remembered and made when the id comes. It never
starts a notification service, and never looks for a session bus beyond the one its environment names."""
from __future__ import annotations

import json
import os
import signal
import sys

SERVICE = 'org.freedesktop.Notifications'
PATH = '/org/freedesktop/Notifications'
DISMISSED = 2          # NotificationClosed's reason when the person closed it (the freedesktop specification)
CRITICAL = 2           # urgency: the desktop keeps the banner until it is acted on
ENDING_SECONDS = 5     # how long the end waits for ids still outstanding


def say(event, **fields):
    try:
        print(json.dumps({'ev': event, **fields}), flush=True)
    except OSError:
        pass   # the relay has gone; the end of its input follows


def address():
    """The session bus the environment names, or the one in its runtime folder; never an autolaunched one."""
    found = os.environ.get('DBUS_SESSION_BUS_ADDRESS')
    if found:
        return found
    runtime = os.environ.get('XDG_RUNTIME_DIR')
    path = os.path.join(runtime, 'bus') if runtime else ''
    return 'unix:path=' + path if path and os.path.exists(path) else ''


class Sender:
    def __init__(self, Gio, GLib, connection, loop):
        self.Gio, self.GLib, self.connection, self.loop = Gio, GLib, connection, loop
        self.ids = {}          # the service's id: our key, for every banner that is up
        self.pending = set()   # keys whose Notify has not returned
        self.cancelled = set()  # pending keys already withdrawn
        self.wanted = {}       # pending keys asked for again: what to show once the id is known
        self.tokens, self.early = {}, []
        self.waiting = []      # shows asked for before the service's abilities are known
        self.ready = self.present = self.ending = False

    # --- the service -------------------------------------------------------------------------------------------------
    def call(self, method, parameters, reply, done):
        self.connection.call(SERVICE, PATH, SERVICE, method, parameters, self.GLib.VariantType.new(reply) if reply else None,
                             self.Gio.DBusCallFlags.NO_AUTO_START, 5000, None, done)

    def appeared(self, *_):
        def answered(connection, result):
            try:
                abilities = connection.call_finish(result).unpack()[0]
            except self.GLib.Error as error:
                return self.give_up(f'the notification service does not answer ({error.message})')
            if 'actions' not in abilities:
                return self.give_up('the notification service offers no buttons')
            was, self.present = self.ready, True
            self.ready = True
            say('back' if was else 'ready')
            waiting, self.waiting = self.waiting, []
            for message in waiting:
                self.show(message)
        self.call('GetCapabilities', None, '(as)', answered)

    def vanished(self, *_):
        if not self.ready:
            return self.give_up('there is no notification service')
        if self.present:   # every id it gave is worthless now: a new service numbers from the start
            self.present = False
            self.ids.clear(), self.tokens.clear(), self.early.clear(), self.wanted.clear()
            say('gone')

    def give_up(self, why):
        say('unavailable', why=why)
        self.loop.quit()

    # --- what the relay asks -----------------------------------------------------------------------------------------
    def show(self, message):
        key = message['key']
        if not self.ready:
            self.waiting.append(message)
            return
        if not self.present:
            return say('failed', key=key, why='there is no notification service')
        GLib = self.GLib
        self.cancelled.discard(key)
        if key in self.pending:     # one Notify at a time for a banner: two without an id would be two banners
            self.wanted[key] = message
            return
        self.pending.add(key)
        replaces = next((number for number, shown in self.ids.items() if shown == key), 0)
        parameters = GLib.Variant('(susssasa{sv}i)', (
            'Agent relay', replaces, 'utilities-terminal', message['title'], message['body'],
            ['default', 'Answer', 'answer', 'Answer'], {'urgency': GLib.Variant('y', CRITICAL)}, 0))

        def answered(connection, result):
            self.pending.discard(key)
            try:
                number = connection.call_finish(result).unpack()[0]
            except GLib.Error as error:
                self.cancelled.discard(key)
                self.wanted.pop(key, None)
                say('failed', key=key, why=error.message)
                return self.settle()
            if key in self.cancelled:
                self.cancelled.discard(key)
                self.withdraw(number)
            else:
                self.ids[number] = key
                say('shown', key=key)
                for signal_name, values in [s for s in self.early if s[1][0] == number]:
                    self.heard(signal_name, values)
                if key in self.wanted and number in self.ids:   # new words came meanwhile: replace it
                    self.show(self.wanted.pop(key))
            self.wanted.pop(key, None)
            self.early = [s for s in self.early if s[1][0] != number]
            self.settle()
        self.call('Notify', parameters, '(u)', answered)

    def withdraw(self, number):
        def answered(connection, result):
            try:
                connection.call_finish(result)
            except self.GLib.Error:
                pass   # already gone
            self.settle()
        self.call('CloseNotification', self.GLib.Variant('(u)', (number,)), None, answered)

    def close(self, key):
        self.waiting = [m for m in self.waiting if m['key'] != key]
        self.wanted.pop(key, None)
        if key in self.pending:
            self.cancelled.add(key)
        for number in [n for n, k in self.ids.items() if k == key]:
            del self.ids[number]   # forgotten first: a click racing this withdrawal is not reported
            self.tokens.pop(number, None)
            self.withdraw(number)

    # --- what the service says ---------------------------------------------------------------------------------------
    def signalled(self, _connection, _sender, _path, _interface, name, parameters):
        self.heard(name, parameters.unpack())

    def heard(self, name, values):
        number = values[0]
        key = self.ids.get(number)
        if key is None:
            if self.pending:   # it may be about the banner whose id is still on its way
                self.early.append((name, values))
            return
        if name == 'ActivationToken':
            self.tokens[number] = values[1]
        elif name == 'ActionInvoked' and values[1] in ('default', 'answer'):
            say('clicked', key=key, token=self.tokens.pop(number, ''))
            del self.ids[number]
            self.withdraw(number)
        elif name == 'NotificationClosed':
            del self.ids[number]
            self.tokens.pop(number, None)
            say('dismissed' if values[1] == DISMISSED else 'closed', key=key)

    # --- the end -----------------------------------------------------------------------------------------------------
    def end(self):
        if self.ending:
            return
        self.ending = True
        self.waiting = []
        for key in list(self.ids.values()) + list(self.pending):
            self.close(key)
        self.GLib.timeout_add_seconds(ENDING_SECONDS, self.loop.quit)
        self.settle()

    def settle(self):
        """At the end: once no id is outstanding, what was sent is flushed and the process ends."""
        if self.ending and not self.pending:
            def flushed(connection, result):
                try:
                    connection.flush_finish(result)
                except self.GLib.Error:
                    pass
                self.loop.quit()
            self.connection.flush(None, flushed)


def main():
    try:
        import gi
        gi.require_version('Gio', '2.0')
        from gi.repository import Gio, GLib
    except (ImportError, ValueError) as error:
        say('unavailable', why=f'Python cannot reach the desktop ({error})')
        return 0
    try:
        gi.require_version('GLibUnix', '2.0')
        from gi.repository import GLibUnix
        on_signal = GLibUnix.signal_add
    except (ImportError, ValueError, AttributeError):
        on_signal = GLib.unix_signal_add     # a library from before GLibUnix had its own
    bus = address()
    if not bus:
        say('unavailable', why='there is no session bus')
        return 0
    try:
        connection = Gio.DBusConnection.new_for_address_sync(
            bus, Gio.DBusConnectionFlags.AUTHENTICATION_CLIENT | Gio.DBusConnectionFlags.MESSAGE_BUS_CONNECTION,
            None, None)
    except GLib.Error as error:
        say('unavailable', why=f'there is no session bus ({error.message})')
        return 0
    connection.set_exit_on_close(False)
    loop = GLib.MainLoop()
    sender = Sender(Gio, GLib, connection, loop)
    connection.connect('closed', lambda *_: sender.give_up('the session bus is gone'))
    connection.signal_subscribe(SERVICE, SERVICE, None, PATH, None, Gio.DBusSignalFlags.NONE, sender.signalled)
    Gio.bus_watch_name_on_connection(connection, SERVICE, Gio.BusNameWatcherFlags.NONE, sender.appeared, sender.vanished)

    buffer = bytearray()

    def read(*_):
        try:
            chunk = os.read(0, 65536)
        except OSError:
            chunk = b''
        if not chunk:
            sender.end()
            return False
        buffer.extend(chunk)
        while b'\n' in buffer:
            line, _, rest = bytes(buffer).partition(b'\n')
            buffer[:] = rest
            try:
                message = json.loads(line)
                if message['op'] == 'show':
                    sender.show({'key': message['key'], 'title': str(message['title']), 'body': str(message['body'])})
                elif message['op'] == 'close':
                    sender.close(message['key'])
            except (ValueError, KeyError, TypeError):
                continue
        return True

    GLib.io_add_watch(0, GLib.PRIORITY_DEFAULT, GLib.IOCondition.IN | GLib.IOCondition.HUP, read)
    for number in (signal.SIGTERM, signal.SIGINT):
        on_signal(GLib.PRIORITY_DEFAULT, number, lambda *_: (sender.end(), True)[1])
    loop.run()
    return 0


if __name__ == '__main__':
    sys.exit(main())
