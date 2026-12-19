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


def screenshot(name):
    path = shots/(name+'.png')
    if android:
        path.write_bytes(subprocess.check_output(['adb','exec-out','screencap','-p']))
    else:
        subprocess.run(['xcrun','simctl','io',device,'screenshot',str(path)],check=True)


errors = []
try:
    wait_for('ready', True, 120)
    for index,key in enumerate(keys):
        if android:
            subprocess.run(['adb','shell',f'echo -n {index} > {folder}/request.txt; chmod 644 {folder}/request.txt'],check=True)
        else:
            Path(folder,'request.txt').write_text(str(index))
        result = wait_for('ticket',str(index),45)
        print(index,key,result.get('failure') or 'OK',flush=True)
        if result['key']!=key or result.get('failure'):
            errors.append(result)
        screenshot(f'{index:03}')
except Exception:
    screenshot('debug')
    raise
finally:
    (shots/'errors.json').write_text(json.dumps(errors))
if errors:
    sys.exit(f'{len(errors)} failed checkpoints')
