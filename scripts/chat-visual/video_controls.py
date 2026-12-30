"""Check decoded fixture media and the AVKit playback timeline."""

from struct import iter_unpack

from PIL import Image


def has_decoded_bars(image):
    # The photo and clip share red and blue bars. Playback controls can
    # dim them, and a visible timeline alone can overlay a blank player.
    sample = image.convert('RGB').resize((64, 64)).tobytes()
    red = sum(r > 75 and r > 2 * max(g, b) for r, g, b in iter_unpack('BBB', sample))
    blue = sum(b > 75 and b > 2 * max(r, g) for r, g, b in iter_unpack('BBB', sample))
    return min(red, blue) >= 12


def has_video_timeline(image):
    width, height = image.size
    # At the end of this clip AVKit draws a bright horizontal seek bar.
    # Sample its center below the color bars and above the home indicator.
    region = image.crop((width // 4, height * 90 // 100, width * 3 // 4, height * 99 // 100))
    strip = region.convert('RGB').resize((80, region.height), Image.Resampling.BOX)
    for y in range(strip.height):
        row = strip.crop((0, y, strip.width, y + 1))
        if sum(min(pixel) > 160 for pixel in row.get_flattened_data()) >= 64:
            return True
    return False
