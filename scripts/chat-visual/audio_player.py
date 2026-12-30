"""Wait for the one-second tone to finish in the Android player."""
from io import BytesIO
from pathlib import Path
from struct import iter_unpack
import subprocess
import sys
import time

from PIL import Image


def green(pixel):
    r, g, b = pixel
    return g > 105 and g > r*1.15 and g > b*2


def playback_finished(image):
    w, h = image.size
    center = image.crop((w//3, h*2//5, 2*w//3, h*3//5)).convert('RGB')
    center.thumbnail((320, 320), Image.Resampling.BOX)
    if sum(map(green, iter_unpack('BBB', center.tobytes()))) < 150:
        return False

    # The player is centered. Its filled track spans 953 raw pixels on
    # the matched phone and 901 on both tablets. Require a green row
    # across the track, clear of the thumb and rounded ends. A partially
    # played tone can already fill the center third on a narrow screen.
    track = image.crop((w//2 - 425, h*2//5, w//2 + 425, h//2)).convert('RGB')
    track.thumbnail((320, 160), Image.Resampling.BOX)
    return any(all(green(track.getpixel((x, y))) for x in range(track.width))
               for y in range(track.height))


def wait_for_player(path):
    with Image.open(path) as image:
        if playback_finished(image):
            return
        size = image.size
    # Maestro can see the player's title in accessibility while still
    # returning the chat or a seek bar mid-playback. Keep that evidence separately.
    # No action is replayed and no reference image is consulted.
    print('Waiting for Android audio playback to finish', flush=True)
    # On a busy tablet even the player window can take longer than six
    # seconds to paint after gaining focus. Keep the last observation as
    # well as the original chat frame if the player never finishes.
    deadline = time.monotonic() + 30
    for attempt in range(15):
        if attempt and time.monotonic() >= deadline:
            break
        time.sleep(1 if attempt < 5 else 2)
        frame = subprocess.check_output(['adb', 'exec-out', 'screencap', '-p'], timeout=10)
        with Image.open(BytesIO(frame)) as image:
            if image.size != size or not playback_finished(image):
                continue
        path.rename(path.with_name('before-player-paint.png'))
        path.write_bytes(frame)
        return
    path.with_name('last-player-paint.png').write_bytes(frame)
    sys.exit('Completed Android audio playback bar never appeared')


if __name__ == '__main__':
    shot, = Path(sys.argv[1]).rglob('07-audio-viewer.png')
    wait_for_player(shot)
