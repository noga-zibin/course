"""Wait for Android to paint the external player over the chat."""
from io import BytesIO
from pathlib import Path
import subprocess
import sys
import time

from PIL import Image


def player_visible(image):
    w, h = image.size
    center = image.crop((w//3, h*2//5, 2*w//3, h*3//5)).convert('RGB')
    center.thumbnail((320, 320), Image.Resampling.BOX)
    green = sum(g > 105 and g > r*1.15 and g > b*2 for r, g, b in center.getdata())
    return green >= 150


def wait_for_player(path):
    with Image.open(path) as image:
        if player_visible(image):
            return
        size = image.size
    # Maestro can see the player's title in accessibility while still
    # returning the previous chat surface. Keep that evidence separately.
    # No action is replayed and no reference image is consulted.
    print('Waiting for the Android player surface', flush=True)
    for _ in range(6):
        time.sleep(1)
        frame = subprocess.check_output(['adb', 'exec-out', 'screencap', '-p'], timeout=10)
        with Image.open(BytesIO(frame)) as image:
            if image.size != size or not player_visible(image):
                continue
        path.rename(path.with_name('before-player-paint.png'))
        path.write_bytes(frame)
        return
    sys.exit('Android audio playback bar never appeared')


if __name__ == '__main__':
    shot, = Path(sys.argv[1]).rglob('07-audio-viewer.png')
    wait_for_player(shot)
