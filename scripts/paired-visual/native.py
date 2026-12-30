"""Send scenario IDs through the disposable simulator's app data directory."""
import json
import os
import subprocess
import sys
import time
from pathlib import Path
from struct import iter_unpack
from android_launcher import dismiss_launcher_error

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from visual_policy import action_advisory
from notice import catalog_challenge_visible, daily_controls_visible, daily_standings_visible, has_contrast, invite_error_visible, ios_picker_ready, ios_rating_ready, ios_store_ready, ranked_result_visible, reactions_visible, reader_body_visible, toolbar_board_visible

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


def screenshot(name, timeout=None):
    path = shots/(name+'.png')
    path.unlink(missing_ok=True)
    if android:
        path.write_bytes(subprocess.check_output(['adb','exec-out','screencap','-p'],timeout=timeout))
    else:
        subprocess.run(['xcrun','simctl','io',device,'screenshot',str(path)],check=True,timeout=timeout)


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
            pixels = iter_unpack('BBB', strip.tobytes())
            if sum(abs(r-121)+abs(g-234)+abs(b-194)<34 for r,g,b in pixels)>=40:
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


def capture_invite_keyboard():
    # Keep these raw phone diagnostics outside the comparison inventory.
    diagnostics = shots/'diagnostics'
    diagnostics.mkdir(exist_ok=True)
    receipts = {}

    def request(ticket):
        if android:
            subprocess.run(['adb','shell',f'echo -n {ticket} > {folder}/request.txt && chmod 644 {folder}/request.txt'],
                           check=True, timeout=10)
        else:
            request_ios(ticket)
        result = wait_for('ticket',ticket,30)
        receipts[ticket] = result
        if result.get('failure'):
            raise RuntimeError(result['failure'])
        return result

    if android:
        subprocess.run(['adb','shell','settings','put','secure','show_ime_with_hard_keyboard','1'],
                       check=True, timeout=10)
    for ticket in ('invite-keyboard-ready', 'invite-keyboard-bank'):
        try:
            result = request(ticket)
            if not result.get('keyboard',{}).get('height'):
                raise RuntimeError('Software keyboard did not open')
            screenshot(f'diagnostics/{ticket}', timeout=30)
            if android:
                # Deliver real Android key events to the focused numeric field.
                subprocess.run(['adb','shell','input','keyevent','KEYCODE_MOVE_END','KEYCODE_1'],
                               check=True, timeout=10)
                edited = request(ticket+'-edited')
                screenshot(f'diagnostics/{ticket}-edited', timeout=30)
                if ticket == 'invite-keyboard-bank':
                    tap_invite_above_keyboard(diagnostics/(ticket+'-edited.png'), edited['keyboard']['screenY'],
                                              result['width'])
                    submitted = request('invite-keyboard-submit')
                    capture_invite_submit(submitted['keyboard']['screenY'], result['width'])
        except (OSError, RuntimeError, subprocess.SubprocessError) as exc:
            failed_ticket = 'invite-keyboard-submit' if 'invite-keyboard-submit' in receipts else ticket
            receipts[failed_ticket] = {**receipts.get(failed_ticket,{}), 'failure':str(exc)}
            print(f'::warning::{failed_ticket}: {exc}', flush=True)
            try:
                screenshot(f'diagnostics/{failed_ticket}-failure', timeout=15)
            except (OSError, subprocess.SubprocessError):
                pass
    (diagnostics/'invite-keyboard.json').write_text(json.dumps(receipts))
    if any(result.get('failure') for result in receipts.values()):
        raise RuntimeError('Native invite keyboard diagnostic failed')


def capture_invite_submit(keyboard_top, logical_width):
    from PIL import Image
    name = 'diagnostics/invite-keyboard-submit'
    deadline = time.monotonic() + 6
    # The tap has already happened. Wait for the same notice to paint in
    # Android's framebuffer before saving proof, without touching the UI.
    while time.monotonic() < deadline:
        screenshot(name, timeout=6)
        with Image.open(shots/(name+'.png')) as frame:
            if invite_error_visible(frame, keyboard_top, logical_width):
                return
        time.sleep(.2)
    raise RuntimeError('Insufficient tokens notice did not paint above the software keyboard')


def tap_invite_above_keyboard(path, keyboard_top, logical_width):
    from PIL import Image
    with Image.open(path) as frame:
        rgb = frame.convert('RGB')
    width, height = rgb.size
    # The pinned CTA is the only wide, solid accent control in this fixture.
    # Sample each side of its label and require a single full-height button.
    top = min(height, round(keyboard_top * width / logical_width))
    accent = (198, 244, 50)
    rows = [y for y in range(top) if rgb.getpixel((width//4,y)) == accent
            and rgb.getpixel((3*width//4,y)) == accent]
    if len(rows) < width//12 or len(rows) != rows[-1]-rows[0]+1:
        raise RuntimeError('No visible Create invite button above the software keyboard')
    subprocess.run(['adb','shell','input','tap',str(width//2),str((rows[0]+rows[-1])//2)],
                   check=True, timeout=10)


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
            # Preserve the rejected framebuffer before simctl overwrites it.
            # Only probe the same mounted screen, never replay its actions.
            (shots/'diagnostics').mkdir(exist_ok=True)
            path.replace(shots/'diagnostics'/f'prepaint-{index:03}-{attempt}.png')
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
            image.close()
            raise MissingComparisonFrame(f'Unexpected iOS framebuffer width {image.width}')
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
        if not ios_picker_ready(keys[index], image):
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
        if keys[index] == 'today-ranked' and not ranked_result_visible(image):
            if attempt < 3:
                print('Waiting for the ranked daily result to paint',index,flush=True)
                image.close()
                continue
            image.close()
            raise MissingComparisonFrame('Ranked daily result not painted')
        if keys[index] == 'catalog' and not catalog_challenge_visible(image):
            if attempt < 3:
                print('Waiting for catalog Daily Challenge controls to paint',index,flush=True)
                image.close()
                continue
            image.close()
            raise MissingComparisonFrame('Catalog Daily Challenge controls not painted')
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
        if keys[index] in ('ready', 'claimed') and not daily_controls_visible(keys[index], image):
            if attempt < 3:
                print('Waiting for milestone and challenge controls',index,flush=True)
                image.close()
                continue
            result['failure']=result.get('failure') or 'Incorrect milestone or missing challenge control'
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
        # Checking after prefetch would unmount the screen before the
        # compositor could present the action or replace the blank reset.
        if not result.get('failure'):
            try:
                pending = ios_paint_error(keys[index], image)
            except MissingComparisonFrame as exc:
                result['failure'] = str(exc)
            else:
                if pending:
                    if attempt < 3:
                        print('Waiting for iOS paint', index, pending, flush=True)
                        image.close()
                        continue
                    result['failure'] = pending
        if not result.get('failure'):
            last_preview = (index, preview)
        # Overlap the next render only with encoding the verified image.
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


def android_reward_failure(key):
    # Keep the actual screenshot, even when Android acknowledged the scroll
    # but the controls never reached the framebuffer.
    from notice import action_visible
    with comparison_frame(key) as image:
        if not daily_controls_visible(key, image):
            return 'Incorrect milestone or missing challenge control'
        if key == 'claimed':
            with comparison_frame('ready') as previous:
                if not action_visible(key, previous, image):
                    return 'Claimed did not replace Claim in the same row'


def ios_paint_error(key, image):
    from notice import PRE_ACTION, action_visible, stale_chat_frame
    if key in PRE_ACTION:
        with comparison_frame(PRE_ACTION[key]) as previous:
            if not action_visible(key, previous, image):
                return 'Action has not replaced the initial view'
    if stale_chat_frame(key, image):
        return 'Expected screen content not painted'
    # Exclude the system clock, status bar and home indicator.
    w,h = image.size
    top = 185 if w == 1179 else 60
    if key.startswith('reader-'):
        top = max(top,round(h*.16))
    box = (0,top,w,h-70)
    if key.startswith(('build+What','build-failed+','build-queued+')):
        with comparison_frame('build-loading') as previous:
            if image.crop(box).convert('RGB').tobytes()==previous.crop(box).convert('RGB').tobytes():
                return 'Build still showing loading view'
    if not has_contrast(image, box):
        return 'Empty iOS client area'


errors = []
recovered_timeout = False
timings = []
try:
    wait_for('ready', True, 120)
    for index,key in enumerate(keys):
        started = time.monotonic()
        waiting = capturing = 0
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
            (shots/f'{index:03}.png').unlink(missing_ok=True)
            (shots/'diagnostics').mkdir(exist_ok=True)
            screenshot(f'diagnostics/timeout-{index:03}')
            if index+1 < len(keys):
                restart_ios()
            timings.append((time.monotonic() - started, waiting, capturing, index))
            continue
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
            if key in ('ready','claimed'):
                result['failure']=result.get('failure') or android_reward_failure(key)
        else:
            try:
                ios_frame(index, result).close()
            except MissingComparisonFrame as exc:
                # Keep the failure and continue with independent checkpoints.
                result['failure']='. '.join(filter(None, [result.get('failure'), str(exc)]))
        timings.append((time.monotonic() - started, waiting, capturing, index))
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
if os.environ['SIZE']=='phone':
    capture_invite_keyboard()
blocking=[]
for error in errors:
    if action_advisory(os.environ['SIZE'], 'android' if android else 'ios', error, keys):
        print(f"::warning::Report only · {error['key']} · see errors.json")
    else:
        blocking.append(error)
if blocking:
    sys.exit(f'{len(blocking)} failed checkpoints')
