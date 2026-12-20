"""Identify the AVKit timeline in the screenshot taken after revealing it."""

from PIL import Image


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
