"""Send scenario IDs through the disposable simulator's app data directory."""
import json
import subprocess
import sys
import time
from pathlib import Path

device, folder = sys.argv[1:]
android = device == 'android'
shots = Path('shots')
shots.mkdir(exist_ok=True)
cases = json.loads(Path(__file__).with_name('cases.json').read_text())
keys = [key for group in cases.values() for key in group]


def read_result():
    path = folder+'/result.json'
    try:
        data = (subprocess.check_output(['adb','exec-out','cat',path]) if android else Path(path).read_bytes())
        return json.loads(data)
    except (OSError, ValueError, subprocess.CalledProcessError):
        return {}


def wait_for(field, value, seconds):
    until = time.monotonic()+seconds
    while time.monotonic()<until:
        result = read_result()
        if result.get(field)==value:
            return result
        time.sleep(.15)
    raise RuntimeError(f'No device response for {field} {value}. Last result {read_result()}')


def check_android_focus():
    # Quickstep occasionally stalls after switching to a new display size.
    # Dismiss only the emulator launcher error. Never hide a client failure.
    for attempt in range(3):
        focus = subprocess.check_output(
            ['adb','shell','dumpsys window | grep mCurrentFocus= || true'],text=True).strip()
        if 'com.android.launcher3' not in focus and 'Not Responding' not in focus and 'Application Error' not in focus:
            return
        if 'com.android.launcher3' in focus:
            print('Replacing stalled emulator launcher',focus,flush=True)
            subprocess.run(['adb','shell','am','force-stop','com.android.launcher3'],check=True)
        time.sleep(.6)
    raise RuntimeError('Unexpected foreground window: '+focus)


def screenshot(name):
    path = shots/(name+'.png')
    if android:
        path.write_bytes(subprocess.check_output(['adb','exec-out','screencap','-p']))
    else:
        subprocess.run(['xcrun','simctl','io',device,'screenshot',str(path)],check=True)


errors = []
try:
    wait_for('ready', True, 120)
    if android:
        subprocess.run(['adb','shell','am','force-stop','com.android.launcher3'],check=True)
    for index,key in enumerate(keys):
        if android:
            subprocess.run(['adb','shell',f'echo -n {index} > {folder}/request.txt; chmod 644 {folder}/request.txt'],check=True)
        else:
            Path(folder,'request.txt').write_text(str(index))
        result = wait_for('ticket',str(index),45)
        print(index,key,result.get('failure') or 'OK',flush=True)
        if result['key']!=key or result.get('failure'):
            errors.append(result)
        if android:
            check_android_focus()
        screenshot(f'{index:03}')
except Exception:
    screenshot('debug')
    raise
finally:
    (shots/'errors.json').write_text(json.dumps(errors))
if errors:
    sys.exit(f'{len(errors)} failed checkpoints')
