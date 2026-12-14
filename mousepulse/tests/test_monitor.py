import json
import os
import select
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

from gi.repository import Gio, GLib


PLUGIN = Path(__file__).resolve().parents[1]
INTERFACE = 'org.freedesktop.Notifications'
OBJECT_PATH = '/org/freedesktop/Notifications'
NOTIFICATIONS = '''
<node>
  <interface name="org.freedesktop.Notifications">
    <method name="Notify">
      <arg type="s"/><arg type="u"/><arg type="s"/><arg type="s"/>
      <arg type="s"/><arg type="as"/><arg type="a{sv}"/><arg type="i"/>
      <arg type="u" direction="out"/>
    </method>
  </interface>
</node>
'''
MONITOR = '''
import mousepulse

mousepulse.save({'rules': [
    {'app': 'MousePulseTeste', 'app_exact': True, 'waveform': 3},
    {'app': 'Legado', 'waveform': 4},
]})
mousepulse.play = lambda *args: print('Vibração solicitada', *args, flush=True)
mousepulse.monitor()
'''


class MonitorTest(unittest.TestCase):
    def test_processes_two_notifications_on_the_same_connection(self):
        bus = Gio.TestDBus.new(Gio.TestDBusFlags.NONE)
        bus.up()
        self.addCleanup(bus.down)
        flags = Gio.DBusConnectionFlags.AUTHENTICATION_CLIENT | Gio.DBusConnectionFlags.MESSAGE_BUS_CONNECTION
        receiver = Gio.DBusConnection.new_for_address_sync(bus.get_bus_address(), flags, None, None)
        sender = Gio.DBusConnection.new_for_address_sync(bus.get_bus_address(), flags, None, None)
        self.addCleanup(receiver.close_sync, None)
        self.addCleanup(sender.close_sync, None)

        interface = Gio.DBusNodeInfo.new_for_xml(NOTIFICATIONS).interfaces[0]

        def receive(_connection, _sender, _path, _interface, _method, _args, invocation):
            invocation.return_value(GLib.Variant('(u)', (1,)))

        receiver.register_object(OBJECT_PATH, interface, receive, None, None)
        receiver.call_sync(
            'org.freedesktop.DBus', '/org/freedesktop/DBus', 'org.freedesktop.DBus', 'RequestName',
            GLib.Variant('(su)', (INTERFACE, 0)), None, Gio.DBusCallFlags.NONE, 3000, None,
        )
        loop = GLib.MainLoop()
        receiver_thread = threading.Thread(target=loop.run, daemon=True)
        receiver_thread.start()
        self.addCleanup(receiver_thread.join, 3)
        self.addCleanup(loop.quit)

        with tempfile.TemporaryDirectory() as data_dir, subprocess.Popen(
            [sys.executable, '-B', '-u', '-c', MONITOR],
            cwd=PLUGIN,
            env={
                **os.environ,
                'DBUS_SESSION_BUS_ADDRESS': bus.get_bus_address(),
                'XDG_DATA_HOME': data_dir,
            },
            stdout=subprocess.PIPE,
            text=True,
        ) as monitor:
            try:
                self.assert_monitor_output(monitor, 'MousePulse ativo')
                for app in ('MousePulseTeste Extra', 'mousepulseteste extra', ''):
                    self.send_notification(sender, app)
                self.assertFalse(select.select([monitor.stdout], [], [], 0.4)[0])
                self.send_notification(sender, 'MousePulseTeste')
                self.assert_monitor_output(monitor, 'Vibração solicitada 3 1 300')
                # Aguarda o intervalo global do monitor.
                time.sleep(1.1)
                self.send_notification(sender, 'Aplicativo Legado')
                self.assert_monitor_output(monitor, 'Vibração solicitada 4 1 300')
                apps = subprocess.check_output(
                    [sys.executable, '-B', 'mousepulse.py', 'apps'],
                    cwd=PLUGIN,
                    env={**os.environ, 'XDG_DATA_HOME': data_dir},
                )
                self.assertEqual(json.loads(apps), [
                    'Aplicativo Legado', 'MousePulseTeste', 'MousePulseTeste Extra',
                ])
            finally:
                monitor.terminate()
                monitor.wait(timeout=3)

    def send_notification(self, sender, app):
        result = sender.call_sync(
            INTERFACE, OBJECT_PATH, INTERFACE, 'Notify',
            GLib.Variant('(susssasa{sv}i)', (
                app, 0, '', 'Título sintético', 'Mensagem sintética', [], {}, 0,
            )),
            GLib.VariantType.new('(u)'), Gio.DBusCallFlags.NONE, 3000, None,
        )
        self.assertEqual(result.unpack(), (1,))

    def assert_monitor_output(self, monitor, expected):
        self.assertTrue(select.select([monitor.stdout], [], [], 3)[0], f'Sem saída: {expected}')
        self.assertEqual(monitor.stdout.readline().strip(), expected)


if __name__ == '__main__':
    unittest.main()
