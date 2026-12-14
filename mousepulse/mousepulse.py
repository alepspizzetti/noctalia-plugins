#!/usr/bin/env python3
"""MousePulse: notification rules and Logitech HID++ haptics."""
import argparse
import glob
import json
import os
import queue
import select
import sys
import tempfile
import threading
import time
from pathlib import Path

DATA = Path(os.environ.get('XDG_DATA_HOME', Path.home() / '.local/share')) / 'mousepulse'
CONFIG = DATA / 'rules.json'
APPS = DATA / 'apps.json'
MAX_APPS = 200
DEFAULT = {'rules': []}


def load():
    try:
        data = json.loads(CONFIG.read_text())
        return data if isinstance(data, dict) and isinstance(data.get('rules'), list) else DEFAULT.copy()
    except FileNotFoundError:
        return DEFAULT.copy()


def write_json(path, data):
    DATA.mkdir(mode=0o700, parents=True, exist_ok=True)
    file = tempfile.NamedTemporaryFile(mode='w', dir=DATA, delete=False)
    tmp = Path(file.name)
    try:
        with file:
            json.dump(data, file, ensure_ascii=False)
        tmp.replace(path)
    finally:
        tmp.unlink(missing_ok=True)


def save(data):
    validate(data)
    write_json(CONFIG, data)


def load_apps():
    try:
        names = json.loads(APPS.read_text())
    except (FileNotFoundError, json.JSONDecodeError):
        return []
    if not isinstance(names, list):
        return []
    return [name for name in names if isinstance(name, str)][-MAX_APPS:]


def validate(data):
    if not isinstance(data, dict) or not isinstance(data.get('rules'), list) or len(data['rules']) > 50:
        raise ValueError('Lista de regras inválida')
    for r in data['rules']:
        if not isinstance(r, dict) or not isinstance(r.get('app'), str) or not r['app'].strip():
            raise ValueError('Informe o aplicativo em cada regra')
        if r.get('waveform') not in (2, 3, 4, 5):
            raise ValueError('Padrão de vibração inválido')
        if not 1 <= int(r.get('repeat', 1)) <= 5 or not 100 <= int(r.get('interval', 300)) <= 3000:
            raise ValueError('Repetições ou intervalo inválidos')


def matching(rule, app, summary, body):
    pattern = rule['app'].casefold()
    app_matches = pattern == app.strip().casefold() if rule.get('app_exact') else pattern in app.casefold()
    return (rule.get('enabled', True) and app_matches
            and rule.get('text', '').casefold() in (summary + '\n' + body).casefold())


def mouse_path():
    for uevent in glob.glob('/sys/class/hidraw/hidraw*/device/uevent'):
        try:
            content = Path(uevent).read_text()
            if 'HID_ID=0005:0000046D:0000B042' in content:
                return '/dev/' + Path(uevent).parts[4]
        except OSError:
            continue
    raise RuntimeError('MX Master 4 Bluetooth não encontrado')


def exchange(fd, feature, function, payload):
    packet = bytes([0x11, 0xff, feature, function | 0x0c, *payload]).ljust(20, b'\x00')
    os.write(fd, packet)
    until = time.monotonic() + 1.5
    while time.monotonic() < until:
        if not select.select([fd], [], [], max(0, until - time.monotonic()))[0]: break
        reply = os.read(fd, 64)
        if len(reply) >= 5 and reply[1] == 0xff:
            if reply[2] == 0x8f and reply[3] == feature and reply[4] == (function | 0x0c):
                raise RuntimeError('Mouse recusou o comando HID++')
            if reply[2] == feature and reply[3] == (function | 0x0c): return reply
    raise RuntimeError('Mouse não respondeu')


def play(waveform, repeat=1, interval=300):
    fd = os.open(mouse_path(), os.O_RDWR | os.O_NONBLOCK)
    try:
        feature = exchange(fd, 0, 0, [0x19, 0xb0, 0])[4]
        if not feature: raise RuntimeError('Recurso de vibração indisponível')
        for i in range(repeat):
            exchange(fd, feature, 0x40, [waveform, 0, 0])
            if i + 1 < repeat: time.sleep(interval / 1000)
    finally:
        os.close(fd)


def monitor():
    import gi
    gi.require_version('Gio', '2.0')
    from gi.repository import Gio, GLib
    events = queue.Queue(maxsize=20)
    def worker():
        last = 0.0
        apps = []
        try:
            apps = load_apps()
        except OSError:
            print('MousePulse: não foi possível ler os aplicativos detectados', file=sys.stderr, flush=True)
        known_apps = {name.casefold() for name in apps}
        while True:
            app, summary, body = events.get()
            name = app.strip()
            if 0 < len(name) <= 256 and name.isprintable() and name.casefold() not in known_apps:
                updated = (apps + [name])[-MAX_APPS:]
                try:
                    write_json(APPS, updated)
                except OSError:
                    print('MousePulse: não foi possível salvar os aplicativos detectados', file=sys.stderr, flush=True)
                else:
                    apps = updated
                    known_apps = {name.casefold() for name in apps}
            try:
                for rule in load()['rules']:
                    if matching(rule, app, summary, body):
                        if time.monotonic() - last >= 1.0:
                            play(rule['waveform'], int(rule.get('repeat', 1)), int(rule.get('interval', 300)))
                            last = time.monotonic()
                        break
            except Exception as e:
                print('MousePulse:', str(e), file=sys.stderr, flush=True)
    threading.Thread(target=worker, daemon=True).start()
    addr = Gio.dbus_address_get_for_bus_sync(Gio.BusType.SESSION, None)
    conn = Gio.DBusConnection.new_for_address_sync(addr, Gio.DBusConnectionFlags.AUTHENTICATION_CLIENT | Gio.DBusConnectionFlags.MESSAGE_BUS_CONNECTION, None, None)
    def filt(_conn, msg, incoming, _data=None):
        if incoming and msg.get_message_type() == Gio.DBusMessageType.METHOD_CALL and msg.get_interface() == 'org.freedesktop.Notifications' and msg.get_member() == 'Notify':
            try:
                fields = msg.get_body().unpack()
                events.put_nowait((str(fields[0]), str(fields[3]), str(fields[4])))
            except (queue.Full, IndexError, TypeError): pass
            # Consume the monitored copy so Gio doesn't send a reply.
            return None
        return msg
    conn.add_filter(filt, None)
    conn.call_sync('org.freedesktop.DBus', '/org/freedesktop/DBus', 'org.freedesktop.DBus.Monitoring', 'BecomeMonitor', GLib.Variant('(asu)', (["type='method_call',interface='org.freedesktop.Notifications',member='Notify'"], 0)), None, Gio.DBusCallFlags.NONE, -1, None)
    print('MousePulse ativo', flush=True)
    GLib.MainLoop().run()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('action', choices=['monitor', 'list', 'apps', 'save', 'test'])
    parser.add_argument('--json', default='')
    parser.add_argument('--waveform', type=int, default=5)
    parser.add_argument('--repeat', type=int, default=1)
    parser.add_argument('--interval', type=int, default=300)
    args = parser.parse_args()
    try:
        if args.action == 'monitor': monitor()
        elif args.action == 'list': print(json.dumps(load(), ensure_ascii=False))
        elif args.action == 'apps': print(json.dumps(sorted(load_apps(), key=str.casefold), ensure_ascii=False))
        elif args.action == 'save':
            data = json.loads(args.json); save(data); print(json.dumps(data, ensure_ascii=False))
        else:
            validate({'rules': [{'app': 'teste', 'waveform': args.waveform, 'repeat': args.repeat, 'interval': args.interval}]})
            play(args.waveform, args.repeat, args.interval); print(json.dumps({'ok': True}))
    except Exception as e:
        print(json.dumps({'error': str(e)}, ensure_ascii=False), flush=True)
        sys.exit(1)

if __name__ == '__main__': main()
