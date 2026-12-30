"""Compare each platform with its own reviewed baseline, pair native with web."""
from pathlib import Path
from PIL import Image, ImageChops, ImageDraw
import json
import sys
from video_controls import has_decoded_bars, has_video_timeline

inputs = Path(sys.argv[1])
out = Path(sys.argv[2])
web_only = '--web-only' in sys.argv[3:]
approved = Path(__file__).parent / 'approved'
stages = ['01-history','02-keyboard','03-sent','04-preview','05-photo','06-video',
          '07-audio','08-long','09-scroll','10-emoji']
viewers = [stage+'-viewer' for stage in stages[4:7]]
devices = ['iphone','pixel','ipad','laptop']
out.mkdir(parents=True, exist_ok=True)
current = out/'current'
current.mkdir(exist_ok=True)
missing, changes, sizes = [], {}, {}
problems = []


def clipped_pixel_status(raw):
    # On the standalone Pixel 7, the clock and battery can both be cut
    # off at the default 28dp window edge (74px at 420dpi). Check the
    # shared cutoff before masking the variable status bar contents.
    if raw.size != (1080, 2400):
        return False
    for left in (0, 810):
        corner = raw.crop((left, 0, left + 270, 136)).convert('L')
        bounds = corner.point(lambda value: 255 if value > 128 else 0).getbbox()
        if not bounds or bounds[3] != 74:
            return False
    return True


def capture(device,stage,web):
    platform = ('web-' if web else '') + device
    src = inputs/'chat-web'/platform if web else inputs/('chat-'+device)
    name = platform+'-'+stage+'.png'
    candidates = list(src.rglob(stage+'.png')) or list(src.rglob('*-'+stage+'.png'))
    if len(candidates)!=1:
        missing.append(name)
        return None
    try:
        with Image.open(candidates[0]) as raw:
            raw = raw.convert('RGB')
            sizes[name] = raw.size
            if name == 'pixel-01-history.png' and clipped_pixel_status(raw):
                problems.append(f'{name}: Android status icons clipped at row 74')
            width = 720 if device=='laptop' else 440 if device=='ipad' else 360
            image=raw.resize((width,round(raw.height*width/raw.width)),Image.Resampling.LANCZOS)
    except (OSError,Image.DecompressionBombError) as error:
        # An interrupted simulator capture can leave a zero-byte PNG. Fail
        # the check but still build sheets for the remaining devices.
        missing.append(name)
        problems.append(f'{name}: unreadable capture ({type(error).__name__})')
        return None
    if not web:
        # Clock, connectivity, battery and dynamic island vary by runner.
        ImageDraw.Draw(image).rectangle((0,0,width,round(image.height*(.019 if device=='ipad' else .035))),fill='#10141f')
    if stage=='02-keyboard':
        # A visible, enabled Send button must rise above the software keyboard.
        # Maestro can see and tap controls underneath an Android IME.
        top=round(image.height*(.70 if web else .25))
        bottom=image.height if web else round(image.height*.82)
        area=image.crop((round(width*.88),top,width,bottom))
        green=[top+i//area.width for i,(r,g,b) in enumerate(area.getdata())
               if r>165 and g>220 and b<120]
        if len(green)<160:
            problems.append(f'{name}: enabled Send button missing from visible typing area')
        elif not web:
            # The blank right part of the editor should have the raised input
            # color. A wrap-content editor leaves bare toolbar here.
            y=green[len(green)//2]
            right=image.crop((round(width*.58),y-5,round(width*.72),y+5))
            raised=sum(abs(r-34)+abs(g-42)+abs(b-61)<10 for r,g,b in right.getdata())
            if raised<right.width*right.height*.6:
                problems.append(f'{name}: text field no longer fills the composer')
    if not web and stage=='07-audio-viewer':
        # Quick Look and the Android audio activity both hide the bright
        # composer. An inbox row can have the same text as the file button.
        if device in ('iphone','ipad'):
            center=image.crop((width*3//8,image.height*3//8,width*5//8,image.height*5//8))
            light=sum(min(rgb)>70 for rgb in center.getdata())
            # The iPhone glyph fills most of its center. Check for a black
            # player around it, where no waveform is expected on either device.
            edge=image.crop((0,image.height*3//8,width//8,image.height*5//8))
            black=sum(max(rgb)<8 for rgb in edge.getdata())
            if light<75 or black<0.9*edge.width*edge.height:
                problems.append(f'{name}: audio waveform missing')
        else:
            # The player shows tone.wav. Require visible text even when the
            # label alone would fall below the full-screen diff threshold.
            filename=(24,image.height//2+4,293,image.height//2+36)
            if sum(min(rgb)>100 for rgb in image.crop(filename).getdata())<90:
                problems.append(f'{name}: audio filename missing')
            green=sum(g>105 and g>r*1.15 and g>b*2 for r,g,b in image.crop(
                (width//6,image.height*2//5,width*5//6,image.height*3//5)).getdata())
            if green<150:
                problems.append(f'{name}: audio playback bar missing')
    if stage in ('05-photo-viewer','06-video-viewer'):
        # The reference media contains saturated red and blue bars. An open
        # player with an undecoded, black surface cannot pass a capture.
        colors=list(image.resize((64,64)).getdata())
        if name=='pixel-06-video-viewer.png':
            # ExoPlayer dims the frame to 40% when playback controls appear.
            # Require each stripe in its own column. This distinguishes the
            # dimmed video from a black player with colored controls.
            stripes=[(1,0,0),(0,1,0),(1,1,0),(0,0,1),(1,0,1),(0,1,1)]
            for column,expected in enumerate(stripes):
                matches=sum(
                    all(value>75 if on else value<32 for value,on in zip(rgb,expected))
                    for i,rgb in enumerate(colors)
                    if 22<=i//64<42 and (i%64)*6//64==column)
                if matches<12:
                    problems.append(f'{name}: missing video stripe {column+1}')
        else:
            red=sum(r>180 and b<85 and g<85 for r,g,b in colors)
            blue=sum(b>170 and r<85 and g<100 for r,g,b in colors)
            if min(red,blue)<12:
                problems.append(f'{name}: test pattern missing from viewer')
    image.save(current/name,optimize=True)
    reference=approved/name
    if not reference.exists():
        changes[name]='new'
    else:
        with Image.open(reference) as previous:
            if previous.size!=image.size:
                changes[name]='resized'
            else:
                expected=previous.convert('RGB')
                new_navigation=False
                if name=='pixel-02-keyboard.png':
                    # System UI owns the bottom 126 of 2400 raw rows. Require
                    # an exact match for the entire bar, including icon shapes.
                    bar=(0,image.height-42,width,image.height)
                    actual=image.crop(bar).tobytes()
                    # A new chat reference can have any of the three bars.
                    # Keep their exact pixels independent of that choice.
                    for variant in ('light-navigation', 'dark-navigation', 'dark-navigation-2'):
                        with Image.open(approved/variant/name) as reviewed:
                            if reviewed.size!=image.size:
                                continue
                            icons=reviewed.crop(bar).convert('RGB')
                            if actual==icons.tobytes():
                                expected.paste(icons,bar)
                                break
                    else:
                        new_navigation=True
                diff=ImageChops.difference(expected,image)
                # Only the emulator navigation icons vary here. The download
                # UUID is a directory, so native audio titles are stable.
                if device=='pixel' and not web and stage!='02-keyboard':
                    ImageDraw.Draw(diff).rectangle((0,image.height-21,width,image.height),fill='black')
                mask=diff.convert('L').point(lambda n: 255 if n>22 else 0)
                changed=mask.histogram()[255]
                # Losing both iPad predictions changed only 259 pixels in
                # 51313688167. Check the prediction strip separately from
                # the blinking caret in the composer above it.
                strip={'ipad-02-keyboard.png': (454,484),
                       'iphone-02-keyboard.png': (476,520)}.get(name)
                predictions_changed=False
                if strip:
                    band=mask.crop((0,strip[0],width,strip[1]))
                    predictions_changed=band.histogram()[255]>30
                if new_navigation or predictions_changed or changed>max(30,image.width*image.height*.001):
                    changes[name]='unreviewed navigation bar' if new_navigation else changed
                    diff.save(out/('diff-'+name))
                    expected.save(out/('before-'+name))
    return image


for device in devices:
    for group,labels in [('messages',stages[:5]),('history',stages[5:]),('viewers',viewers)]:
        row_width = 720 if device=='laptop' else 440 if device=='ipad' else 360
        images=[]
        for stage in labels:
            for web in ([True] if web_only or device=='laptop' else [False,True]):
                image=capture(device,stage,web)
                if image:
                    images.append((stage+(' web' if web else ' native'),image))
        if not images:
            continue
        cols=2 if web_only or device=='laptop' else 4
        height=max(im.height for _,im in images)+32
        sheet=Image.new('RGB',(cols*(row_width+5),height*((len(images)+cols-1)//cols)), '#dee4ef')
        draw=ImageDraw.Draw(sheet)
        for i,(label,im) in enumerate(images):
            x,y=(i%cols)*(row_width+5),(i//cols)*height
            draw.text((x+4,y+4),label,fill='black',font_size=16)
            sheet.paste(im,(x,y+26))
        sheet.save(out/(device+'-'+group+'.jpg'),quality=92)

for old in approved.glob('web-*.png' if web_only else '*.png'):
    if old.name not in sizes and old.name not in missing:
        missing.append(old.name)
for device in (() if web_only else ('iphone', 'ipad')):
    name = f'{device}-06-video-controls.png'
    frames = list((inputs / f'chat-{device}').rglob('06-video-controls.png'))
    if len(frames) != 1:
        problems.append(f'{name}: expected one capture, found {len(frames)}')
        continue
    try:
        with Image.open(frames[0]) as frame:
            viewer_size = sizes.get(f'{device}-06-video-viewer.png')
            if viewer_size is not None and frame.size != viewer_size:
                problems.append(f'{name}: unexpected size {frame.size}')
            elif not has_decoded_bars(frame):
                problems.append(f'{name}: missing decoded color bars')
            elif not has_video_timeline(frame):
                problems.append(f'{name}: video timeline missing')
    except (OSError, Image.DecompressionBombError) as error:
        problems.append(f'{name}: unreadable capture ({type(error).__name__})')
report={'captured':len(sizes),'missing':missing,'problems':problems,'changes':changes,'pixels':sizes}
(out/'review.json').write_text(json.dumps(report,indent=2))
print(f"Captured {len(sizes)} screens. {len(changes)} changed, {len(missing)} missing.")
if missing or problems:
    print(*problems,sep='\n')
    print('Missing:',', '.join(missing))
    raise SystemExit(1)
if changes:
    print('Inspect the chat-review artifact before approving:',', '.join(changes))
    raise SystemExit(2)
