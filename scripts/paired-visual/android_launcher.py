"""Prepare the disposable Pixel tablet before either screenshot journey."""
from pathlib import Path
import re
import subprocess
import time
from xml.etree import ElementTree


def dismiss_launcher_error():
    # A cold emulator can show this over an otherwise ready first frame.
    # Verify both the package and the button before touching anything.
    subprocess.run(['adb', 'shell', 'uiautomator', 'dump', '/sdcard/launcher.xml'], check=True, timeout=15)
    xml = subprocess.check_output(['adb', 'exec-out', 'cat', '/sdcard/launcher.xml'])
    nodes = ElementTree.fromstring(xml).iter('node')
    labels = {n.get('text'): n.get('bounds', '') for n in nodes if n.get('package') == 'android'}
    if not {"Quickstep isn't responding", "Quickstep isn’t responding"}.intersection(labels) or 'Close app' not in labels:
        raise RuntimeError('Unexpected launcher dialog')
    # Wait reschedules the same ANR every few seconds on a stuck launcher.
    # Let Android restart its launcher as in the Maestro walkthrough.
    x, y, right, bottom = map(int, re.findall(r'\d+', labels['Close app']))
    subprocess.run(['adb', 'shell', 'input', 'tap', str((x+right)//2), str((y+bottom)//2)], check=True)
    time.sleep(4)


def prepare_tablet():
    # In 51450316435 dismissing a boot-time Quickstep ANR over BuildPlay
    # killed the taskbar. Android then drew Back/Home on the message field.
    # Recover while Home is foreground so Quickstep can lay out its bar
    # before the transition to the app. Never dismiss another app's dialog.
    stable = 0
    recovered = False
    for _ in range(30):
        focus = subprocess.check_output(
            ['adb', 'shell', 'dumpsys window | grep mCurrentFocus= || true'],
            text=True, timeout=10).strip()
        if not recovered and 'Application Not Responding: com.android.launcher3}' in focus:
            print('Restoring Quickstep before opening BuildPlay', flush=True)
            dismiss_launcher_error()
            subprocess.run(['adb', 'shell', 'input', 'keyevent', 'KEYCODE_HOME'], check=True, timeout=10)
            recovered = True
        if 'com.android.launcher3/' in focus and 'QuickstepLauncher' in focus:
            stable += 1
            if stable == 3:
                print('Tablet launcher ready:', focus, flush=True)
                return
        else:
            stable = 0
        time.sleep(1)
    raise RuntimeError('Tablet launcher did not become ready: ' + focus)


def check_chat(shots):
    from PIL import Image
    from notice import tablet_navigation_visible

    # These checkpoints show the composer without the software keyboard.
    for stage in ('01-history', '03-sent', '08-long', '09-scroll'):
        shot, = shots.rglob(stage + '.png')
        with Image.open(shot) as frame:
            if not tablet_navigation_visible(frame):
                raise SystemExit(f'Android taskbar missing below the composer in {stage}. Check Quickstep in device-logcat.txt')


if __name__ == '__main__':
    import argparse

    parser = argparse.ArgumentParser()
    parser.add_argument('--check-chat', type=Path)
    args = parser.parse_args()
    if args.check_chat:
        check_chat(args.check_chat)
    else:
        prepare_tablet()
