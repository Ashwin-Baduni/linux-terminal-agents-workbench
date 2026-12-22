#!/usr/bin/env python3
"""A stand-in for the desktop's notification service on a private bus of a test's own. What it does as the desktop
does is built from the service's documentation (the freedesktop specification) and GNOME Shell's source, not seen
live: signals go only to the connection that sent the banner, a connection may close only its own, a click sends the
activation token, then the action, then NotificationClosed with reason 2 (dismissed), and dismissing sends reason 2.

Run with the bus's address. It takes commands, one JSON object a line, and reports every call it receives the same way:
  {"cmd": "click", "id", "key", "token"}   {"cmd": "dismiss", "id"}   {"cmd": "expire", "id"}
  {"cmd": "hold"} the next Notify replies wait   {"cmd": "release"}   {"cmd": "signal-first"} the next Notify is
  answered only after its signals   {"cmd": "quit"}
It has no window, shows nothing and reaches no other bus."""
import json
import os
import sys

import gi

gi.require_version('Gio', '2.0')
from gi.repository import Gio, GLib  # noqa: E402

SERVICE, PATH = 'org.freedesktop.Notifications', '/org/freedesktop/Notifications'
XML = """<node><interface name="org.freedesktop.Notifications">
<method name="Notify"><arg type="s" direction="in"/><arg type="u" direction="in"/><arg type="s" direction="in"/>
<arg type="s" direction="in"/><arg type="s" direction="in"/><arg type="as" direction="in"/>
<arg type="a{sv}" direction="in"/><arg type="i" direction="in"/><arg type="u" direction="out"/></method>
<method name="CloseNotification"><arg type="u" direction="in"/></method>
<method name="GetCapabilities"><arg type="as" direction="out"/></method>
</interface></node>"""


def say(event, **fields):
    print(json.dumps({'ev': event, **fields}), flush=True)


def main():
    address = sys.argv[1]
    abilities = sys.argv[2].split(',') if len(sys.argv) > 2 else ['actions', 'body']
    connection = Gio.DBusConnection.new_for_address_sync(
        address, Gio.DBusConnectionFlags.AUTHENTICATION_CLIENT | Gio.DBusConnectionFlags.MESSAGE_BUS_CONNECTION,
        None, None)
    loop = GLib.MainLoop()
    up, held, state = {}, [], {'next': 1, 'hold': False}   # id: the sender's own connection name

    def emit(number, name, signature, *values):
        connection.emit_signal(up.get(number), PATH, SERVICE, name, GLib.Variant(signature, values))

    def closed(number, reason):
        emit(number, 'NotificationClosed', '(uu)', number, reason)
        up.pop(number, None)

    def called(_connection, sender, _path, _interface, method, parameters, invocation):
        values = parameters.unpack()
        if method == 'GetCapabilities':
            invocation.return_value(GLib.Variant('(as)', (abilities,)))
        elif method == 'Notify':
            app, replaces, icon, summary, body, actions, hints, timeout = values
            if replaces and up.get(replaces) == sender:
                number = replaces             # as the desktop does: the same notification, its words replaced
            else:
                number, state['next'] = state['next'], state['next'] + 1
            up[number] = sender
            say('notify', sender=sender, id=number, replaces=replaces, app=app, icon=icon, summary=summary, body=body,
                actions=actions, urgency=hints.get('urgency'), timeout=timeout)
            reply = lambda: invocation.return_value(GLib.Variant('(u)', (number,)))  # noqa: E731
            if state['hold']:
                held.append(reply)
            else:
                reply()
        else:
            number = values[0]
            mine = up.get(number) == sender
            say('close', sender=sender, id=number, mine=mine, known=number in up)
            if mine:
                closed(number, 3)
                invocation.return_value(None)
            else:
                invocation.return_dbus_error('org.freedesktop.Notifications.Error', 'not yours to close')

    node = Gio.DBusNodeInfo.new_for_xml(XML)
    connection.register_object(PATH, node.interfaces[0], called, None, None)
    Gio.bus_own_name_on_connection(connection, SERVICE, Gio.BusNameOwnerFlags.DO_NOT_QUEUE,
                                   lambda *_: say('owned'), lambda *_: (say('lost'), loop.quit()))
    buffer = bytearray()

    def read(*_):
        chunk = os.read(0, 65536)
        if not chunk:
            loop.quit()
            return False
        buffer.extend(chunk)
        while b'\n' in buffer:
            line, _, rest = bytes(buffer).partition(b'\n')
            buffer[:] = rest
            message = json.loads(line)
            command, number = message['cmd'], message.get('id')
            if command == 'click':
                if message.get('token'):
                    emit(number, 'ActivationToken', '(us)', number, message['token'])
                emit(number, 'ActionInvoked', '(us)', number, message.get('key', 'answer'))
                closed(number, 2)
            elif command == 'dismiss':
                closed(number, 2)
            elif command == 'expire':
                closed(number, 1)
            elif command == 'hold':
                state['hold'] = True
            elif command == 'release':
                state['hold'] = False
                while held:
                    held.pop(0)()
            elif command == 'quit':
                loop.quit()
                return False
            connection.flush_sync(None)
            say('done', cmd=command)
        return True

    GLib.io_add_watch(0, GLib.PRIORITY_DEFAULT, GLib.IOCondition.IN | GLib.IOCondition.HUP, read)
    loop.run()
    connection.flush_sync(None)
    connection.close_sync(None)


if __name__ == '__main__':
    main()
