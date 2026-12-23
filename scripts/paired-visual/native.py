"""Send scenario IDs through the disposable simulator's app data directory."""
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path
from xml.etree import ElementTree

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from visual_policy import action_advisory
from notice import daily_reward_visible, daily_standings_visible, has_contrast, ios_rating_ready, ios_store_ready, reactions_visible, reader_body_visible, toolbar_board_visible, wide_picker_ready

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
        time.sleep(.15 if android else .05)
    # A suspended host can resume after the deadline with a complete reply.
    result = read_result()
    if result.get(field)==value:
        return result
    raise TimeoutError(f'No device response for {field} {value}. Last result {result}')


def dismiss_launcher_error():
    # A cold emulator can show this over an otherwise ready first frame.
    # Verify both the package and the button before touching anything.
    subprocess.run(['adb', 'shell', 'uiautomator', 'dump', '/sdcard/launcher.xml'], check=True, timeout=15)
    xml = subprocess.check_output(['adb', 'exec-out', 'cat', '/sdcard/launcher.xml'])
    nodes = ElementTree.fromstring(xml).iter('node')
    labels = {n.get('text'): n.get('bounds', '') for n in nodes if n.get('package') == 'android'}
    if "Quickstep isn't responding" not in labels:
        raise RuntimeError('Unexpected launcher dialog')
    # Wait reschedules the same ANR every few seconds on a stuck launcher.
    # Let Android restart its launcher as in the Maestro walkthrough.
    x, y, right, bottom = map(int, re.findall(r'\d+', labels['Close app']))
    subprocess.run(['adb', 'shell', 'input', 'tap', str((x+right)//2), str((y+bottom)//2)], check=True)
    time.sleep(4)


def check_android_focus():
    # Quickstep owns the tablet taskbar. Stopping it moves Android's nav
    # buttons into the app, even if the activity still has focus.
    interrupted = False
    for attempt in range(4):
        focus = subprocess.check_output(
            ['adb','shell','dumpsys window | grep mCurrentFocus= || true'],text=True).strip()
        if 'fun.buildplay.debug' in focus and 'Not Responding' not in focus and 'Application Error' not in focus:
            return interrupted
        if attempt == 0 and 'Application Not Responding: com.android.launcher3}' in focus:
            dismiss_launcher_error()
            interrupted = True
        time.sleep(.6)
    raise RuntimeError('Unexpected foreground window: '+focus)


def screenshot(name):
    path = shots/(name+'.png')
    path.unlink(missing_ok=True)
    if android:
        path.write_bytes(subprocess.check_output(['adb','exec-out','screencap','-p']))
    else:
        subprocess.run(['xcrun','simctl','io',device,'screenshot',str(path)],check=True)


def wait_for_android_paint(index, key):
    # Android decodes the raster piece separately from the SVG board and
    # the translucent target. Require the opaque mint plus on the left.
    from PIL import Image
    for attempt in range(5):
        if attempt:
            time.sleep(.5)
            screenshot(f'{index:03}')
        with Image.open(shots/f'{index:03}.png') as frame:
            if key == 'platform-reactions':
                if reactions_visible(frame):
                    return
                continue
            w,h=frame.size
            strip=frame.crop((w*8//100,h//8,w*18//100,h*4//5)).convert('RGB')
            strip.thumbnail((100,700),Image.Resampling.BOX)
            if sum(abs(r-121)+abs(g-234)+abs(b-194)<34 for r,g,b in strip.getdata())>=40:
                return
    if key == 'platform-reactions':
        return 'Missing reaction chips'
    return 'Missing raster piece on the shared board'


def request_ios(index):
    # The app polls this file. A partial multi-digit number would select
    # another screen. A prefetched ticket stays in place until consumed.
    request = Path(folder, 'request.txt')
    if request.exists() and request.read_text() == str(index):
        return
    temp = request.with_suffix('.tmp')
    temp.write_text(str(index))
    temp.replace(request)


def restart_ios():
    app = 'edu.columbia.gameportal.starter'
    subprocess.run(['xcrun','simctl','terminate',device,app],check=False)
    for name in ['request.txt','result.json']:
        Path(folder,name).unlink(missing_ok=True)
    subprocess.run(['xcrun','simctl','launch',device,app],check=True)
    wait_for('ready',True,60)


last_preview = None


def ios_frame(index, result):
    from PIL import Image, ImageChops
    global last_preview
    path=shots/f'{index:03}.png'
    for attempt in range(4):
        if attempt:
            time.sleep(3)
            screenshot(f'{index:03}')
        image=Image.open(path)
        rotated=False
        if os.environ['SIZE']=='laptop':
            # simctl saves the physical framebuffer. Only reorient if the
            # running app confirms that it rendered in landscape.
            if result['width'] <= result['height']:
                raise RuntimeError('iPad did not enter landscape')
            if image.size==(2064,2752):
                image=image.transpose(Image.Transpose.ROTATE_90)
                rotated=True
        # A simulator notification covers both the otherwise dark safe
        # area and the app. On iPhone it appears below the Dynamic Island.
        center=image.width//2
        if image.width == 1179:
            top,bottom=165,186
        elif image.width in (1640,2752):
            top,bottom=24,40
        else:
            return image
        bar=image.crop((center-360,top,center+360,bottom)).convert('L')
        if sum(bar.histogram()[120:]) >= bar.width*bar.height//2:
            if attempt < 3:
                print('Waiting for iOS notification to clear',index,flush=True)
                image.close()
                continue
            result['failure']=result.get('failure') or 'iOS notification still visible'
        # Wait on the mounted screen before request_ios advances the app.
        if keys[index].startswith('reader-') and not reader_body_visible(image):
            if attempt < 3:
                print('Waiting for reader document to paint',index,flush=True)
                image.close()
                continue
            result['failure']=result.get('failure') or 'Empty reader document'
        if not ios_rating_ready(keys[index], image):
            if attempt < 3:
                print('Waiting for rating controls to paint',index,flush=True)
                image.close()
                continue
            result['failure']=result.get('failure') or 'Rating controls not painted'
        if image.width == 2752 and not wide_picker_ready(keys[index], image):
            if attempt < 3:
                print('Waiting for picker buttons to paint',index,flush=True)
                image.close()
                continue
            result['failure']=result.get('failure') or 'Picker buttons not painted'
        if keys[index] in ('today-ranked+Leaderboard', 'today-ranked+Leaderboard+Yesterday'):
            if not daily_standings_visible(image, keys[index].endswith('+Yesterday')):
                if attempt < 3:
                    print('Waiting for daily standings to paint',index,flush=True)
                    image.close()
                    continue
                result['failure']=result.get('failure') or 'Daily standings not painted for selected day'
        if not ios_store_ready(keys[index], image):
            if attempt < 3:
                print('Waiting for equipped items panel state',index,flush=True)
                image.close()
                continue
            result['failure']=result.get('failure') or 'Incorrect equipped items panel state'
        if keys[index] == 'toolbar' and not toolbar_board_visible(image):
            if attempt < 3:
                print('Waiting for toolbar board to paint',index,flush=True)
                image.close()
                continue
            result['failure']=result.get('failure') or 'Toolbar board not painted'
        if keys[index] == 'ready' and not daily_reward_visible(image):
            if attempt < 3:
                print('Waiting for daily reward controls',index,flush=True)
                image.close()
                continue
            result['failure']=result.get('failure') or 'Daily reward controls not painted'
        if keys[index] == 'platform-reactions' and not reactions_visible(image) and attempt < 3:
            print('Waiting for all reaction chips',index,flush=True)
            image.close()
            continue
        # UIKit can return the previous screen even after React reports layout.
        # Each adjacent pair in the inventory is visually distinct. A tiny
        # sample avoids reopening the previous PNG unless it could be the
        # same frame. Only exact equality outside the OS status bar counts.
        top = 120 if image.width == 1179 else 40
        box = (0, top, image.width, image.height)
        preview = image.resize((100, 100), Image.Resampling.NEAREST, box=box).tobytes()
        if not result.get('failure') and last_preview == (index-1, preview):
            with Image.open(shots/f'{index-1:03}.png') as previous:
                delta = ImageChops.difference(image.crop(box), previous.crop(box))
                if delta.getbbox(alpha_only=False) is None:
                    if attempt < 3:
                        print('Waiting for iOS to replace previous frame',index,flush=True)
                        image.close()
                        continue
                    result['failure']='iOS still showing previous frame'
        if not result.get('failure'):
            last_preview = (index, preview)
        # On shared simulators, once the frame is frozen and any
        # banner has cleared, overlap ONLY the next render with PNG encoding
        # and checks on this in-memory image. A restart clears both tickets.
        if (os.getenv('SIMULATOR') and index+1 < len(keys) and
                not result.get('failure') and result['key'] == keys[index]):
            request_ios(index+1)
        if rotated:
            image.save(path,compress_level=1)
        return image


class MissingComparisonFrame(Exception):
    pass


def comparison_frame(key):
    from PIL import Image
    path = shots/f"{keys.index(key):03}.png"
    if not path.exists():
        raise MissingComparisonFrame(f'Missing comparison capture for {key}')
    return Image.open(path)


def incomplete_ios(index, result):
    with ios_frame(index, result) as image:
        from notice import PRE_ACTION, action_visible, stale_chat_frame
        key = keys[index]
        if key in PRE_ACTION:
            with comparison_frame(PRE_ACTION[key]) as previous:
                if not action_visible(key, previous, image):
                    return True
        if stale_chat_frame(keys[index], image):
            return True
        # Exclude the system clock, status bar and home indicator.
        w,h = image.size
        top = 185 if w == 1179 else 60
        if keys[index].startswith('reader-'):
            top = max(top,round(h*.16))
        box = (0,top,w,h-70)
        if keys[index].startswith(('build+What','build-failed+','build-queued+')):
            # All three results must replace the initial loading view.
            with comparison_frame('build-loading') as previous:
                if image.crop(box).convert('RGB').tobytes()==previous.crop(box).convert('RGB').tobytes():
                    return True
        return not has_contrast(image, box)


errors = []
recovered_timeout = False
timings = []
try:
    wait_for('ready', True, 120)
    for index,key in enumerate(keys):
        started = time.monotonic()
        waiting = capturing = 0
        for attempt in range(3):
            requested = time.monotonic()
            if android:
                subprocess.run(['adb','shell',f'echo -n {index} > {folder}/request.txt; chmod 644 {folder}/request.txt'],check=True)
            else:
                request_ios(index)
            try:
                result = wait_for('ticket',str(index),45 if android else 90)
            except TimeoutError as exc:
                waiting += time.monotonic() - requested
                if android or recovered_timeout:
                    raise
                # Preserve the failure. Never label a stale screen with the
                # requested name or lose every following independent case.
                recovered_timeout = True
                print(f'::error::{key}: {exc}', flush=True)
                errors.append(dict(ticket=str(index),key=key,failure=str(exc)))
                result = None
                (shots/f'{index:03}.png').unlink(missing_ok=True)
                (shots/'diagnostics').mkdir(exist_ok=True)
                screenshot(f'diagnostics/timeout-{index:03}')
                if index+1 < len(keys):
                    restart_ios()
                break
            waiting += time.monotonic() - requested
            if android:
                check_android_focus()
            ready = time.monotonic()
            screenshot(f'{index:03}')
            capturing += time.monotonic() - ready
            if android:
                if key in ('boards','platform-reactions'):
                    result['failure']=result.get('failure') or wait_for_android_paint(index,key)
                # A launcher dialog can arrive between focus and screencap.
                # Keep the same checkpoint mounted until it has cleared.
                if check_android_focus():
                    screenshot(f'{index:03}')
                    if check_android_focus():
                        raise RuntimeError('Launcher repeatedly interrupted the same capture')
                break
            try:
                if incomplete_ios(index,result):
                    result['failure']=result.get('failure') or 'Empty or stale client area'
            except MissingComparisonFrame as exc:
                # Restarting this screen cannot recover a timed-out predecessor.
                # Fail the comparison and retain the remaining independent views.
                result['failure']='. '.join(filter(None, [result.get('failure'), str(exc)]))
                break
            # A React exception is evidence of a broken screen. Keep the
            # original stack and image. A fresh app can only help a stale
            # capture or readiness failure, not a rendering exception.
            if result.get('renderFailed') or not result.get('failure') or attempt==2:
                break
            print('Retry in fresh app',index,result['failure'],flush=True)
            restart_ios()
        timings.append((time.monotonic() - started, waiting, capturing, index))
        if result is None:
            continue
        print(index,key,result.get('failure') or 'OK',flush=True)
        if result['key']!=key:
            raise RuntimeError('Unexpected checkpoint for '+key)
        if result.get('failure'):
            errors.append(result)
except Exception:
    screenshot('debug')
    raise
finally:
    (shots/'errors.json').write_text(json.dumps(errors))
    # Measure the critical path. iOS may already be rendering during the
    # previous image check, so count only the time still spent waiting.
    if timings:
        total, wait, capture = (sum(values) for values in list(zip(*timings))[:3])
        print(f'Inventory ({len(timings)} screens): {wait:.1f}s requesting and waiting, '
              f'{capture:.1f}s taking screenshots, {total-wait-capture:.1f}s checks and recovery')
        for elapsed, wait, capture, index in sorted(timings, reverse=True)[:5]:
            print(f'Slow screen {index} {keys[index]}: {elapsed:.1f}s total, '
                  f'{wait:.1f}s waiting, {capture:.1f}s taking screenshots')
blocking=[]
for error in errors:
    if action_advisory(os.environ['SIZE'], 'android' if android else 'ios', error, keys):
        print(f"::warning::Report only · {error['key']} · see errors.json")
    else:
        blocking.append(error)
if blocking:
    sys.exit(f'{len(blocking)} failed checkpoints')
