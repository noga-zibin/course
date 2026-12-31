"""Verify the expected state on the actual framebuffer, even after JS layout."""
from struct import iter_unpack

from PIL import Image, ImageChops


def rgb_rows(image):
    # Scan the packed RGB data once, without cropping a Pillow image per row.
    data = memoryview(image.tobytes())
    stride = image.width * 3
    for start in range(0, len(data), stride):
        yield iter_unpack('BBB', data[start:start+stride])


def has_contrast(image, box=None):
    # A pair of actual pixels proves the range exceeds 32. NEAREST only
    # selects original pixels. If inconclusive, always scan the full region,
    # including single-pixel changes. Ignore the alpha channel in both paths.
    sample = image.resize((96, 96), Image.Resampling.NEAREST, box=box)
    if any(high-low > 32 for low, high in sample.getextrema()[:3]):
        return True
    area = image if box is None else image.crop(box)
    return any(high-low > 32 for low, high in area.getextrema()[:3])


def reader_body_visible(image):
    # The native header and bottom account button can paint before WebKit.
    return has_contrast(image, (0, round(image.height*.16), image.width, round(image.height*.85)))


def ios_banner_visible(image):
    """Check the oriented simulator framebuffer before advancing the inventory."""
    center = image.width // 2

    def covered(radius, top, bottom, minimum):
        bar = image.crop((center-radius, top, center+radius, bottom)).convert('L')
        return sum(bar.histogram()[minimum:]) >= bar.width * bar.height // 2

    if image.width == 1179:
        return covered(360, 165, 186, 120)  # Below the Dynamic Island.
    # As in ChatTests, inspect the iPad's upper center too. A retracting
    # notification in 52720840429 still reached the comparison area after
    # its bright body had cleared the lower strip.
    return covered(360, 24, 40, 120) or covered(180, 4, 16, 70)


def reactions_visible(image):
    # An onLayout for all three chips can precede the individual fade-ins.
    # Look for three separate bands of bright lettering and emoji, away
    # from the status icons. Do not consult the reference or exact colors.
    scale = 3 if image.width == 1179 else 2 if image.width in (1640, 2752) else 1
    mid = image.width // 2
    strip = image.crop((mid-52*scale, 0, mid+52*scale, 210*scale))
    strip = strip.convert("L").resize((104, 210), Image.Resampling.BOX)
    rows = strip.tobytes()
    bands = 0
    height = 0
    for offset in range(0, len(rows), strip.width):
        if sum(pixel > 155 for pixel in rows[offset:offset+strip.width]) >= 5:
            height += 1
            if height == 8:
                bands += 1
        else:
            height = 0
    return bands == 3


def picker_error(image, split=True):
    # One logical row of the error border and several rows of salmon text.
    # Require the lettering too so an empty notice cannot pass.
    width = image.width
    scale = 3 if width == 1179 else 2 if width in (1640, 2752) else 1
    w, h = width // scale, image.height // scale
    logical = image.convert('RGB').resize((w, h), Image.Resampling.BOX)
    left = 335 if split and w >= 820 else 0
    area = logical.crop((left, 60, w, 420))
    rows = [sum(r>124 and r-g>27 and r-b>23 for r,g,b in row) for row in rgb_rows(area)]
    return any(n>120 and sum(count>12 for count in rows[y+5:y+46])>=3
               for y,n in enumerate(rows))


def invite_button_rows(image, keyboard_top, logical_width):
    # Only Create invite spans both sample columns. Require the full
    # non-compact button (44 dp) above the number pad, including after the
    # notice grows the footer. Return framebuffer coordinates for the tap.
    rgb = image.convert('RGB')
    width = rgb.width
    top = min(rgb.height, round(keyboard_top * width / logical_width))
    accent = (198, 244, 50)
    rows = [y for y in range(top) if rgb.getpixel((width//4,y)) == accent
            and rgb.getpixel((3*width//4,y)) == accent]
    if not rows or len(rows) < max(width//12, round(44 * width / logical_width)):
        return None
    if len(rows) != rows[-1]-rows[0]+1:
        return None
    return rows[0], rows[-1]


def invite_error_visible(image, keyboard_top, logical_width):
    # Layout confirms the message. Its text and both borders must paint
    # between the modal header and the still-visible Create invite button.
    button = invite_button_rows(image, keyboard_top, logical_width)
    scale = image.width / logical_width
    header = round(110 * scale)
    if not button or button[0] <= header:
        return False
    modal = image.crop((0, header, image.width, button[0])).convert('RGB')
    logical = modal.resize((logical_width, max(1, round(modal.height / scale))), Image.Resampling.BOX)

    def error_color(pixel):
        red, green, blue = pixel
        return red > 145 and red - green > 40 and red - blue > 40

    text = logical.crop((round(logical_width / 6), 0, round(logical_width * 5 / 6), logical.height))
    border_rows = [sum(map(error_color, row)) > logical.width / 2 for row in rgb_rows(logical)]
    text_rows = [sum(map(error_color, row)) >= 8 for row in rgb_rows(text)]
    return any(border and sum(text_rows[y+8:y+42]) >= 3 and any(border_rows[y+42:])
               for y, border in enumerate(border_rows))


def ios_picker_ready(key, image):
    # React can report layout before UIKit paints the picker. Look for
    # lettering in each visible row of the fixture's button column.
    scale = {1179: 3, 1640: 2, 2752: 2}.get(image.width, 1)
    width = image.width // scale

    def painted(left, right, y, half_height):
        box = (left*scale, (y-half_height)*scale, right*scale, (y+half_height)*scale)
        return sum(image.crop(box).convert('L').histogram()[165:]) >= 40*scale*scale

    if key == 'messages+New chat' and width == 1376:
        return all(painted(225, 305, y, 18) for y in (619, 703, 749))  # Select, Select, Unblock
    if key == 'platform-edge-region+Choose phone country or region':
        if width not in (393, 820, 1376):
            return True
        # The form is centered independently of the login choices. Locate
        # the empty search field by its dark fill, then check the labels
        # below it (46pt field, 8pt gap, 40pt buttons with a 10pt gap).
        mid = image.width // 2
        column = image.crop((mid, 0, mid+1, image.height)).convert('L')
        run = 0
        for y, shade in enumerate(column.tobytes()):
            run = run + 1 if 17 <= shade <= 22 else 0
            if run == 40 * scale:
                first = (y + 1 - run) // scale + 73
                break
        else:
            return False
        # Show more sits beside Aruba on iPhone and starts its own row
        # at the left edge of the centered form on both iPads.
        if width == 393:
            return (all(painted(54, 155, first + 50*i, 8) for i in range(7))
                    and painted(180, 265, first + 300, 8))
        left, right, half_height = (150, 258, 8) if width == 820 else (740, 925, 18)
        # Without the fifth row, the Phone number label moves into the
        # Show more position. Require both lines of text independently.
        form_left = width//2 - 242
        return (all(painted(left, right, first + 50*i, half_height) for i in range(4))
                and painted(form_left + 12, form_left + 92, first + 200, 8)
                and painted(form_left, form_left + 90, first + 249, 8))
    return True


def ios_rating_ready(key, image):
    # The setup card paints once without its rating. UIKit can then present
    # the completed setup card when the next ticket expects the vote prompt.
    # Look for the summary thumb or both separate voting icons, respectively.
    scale = 3 if image.width == 1179 else 2 if image.width in (1640, 2752) else 1
    phone = image.width == 393*scale

    def thumb(x, y):
        box = tuple(v*scale for v in (x-16, y-16, x+16, y+16))
        area = image.crop(box).convert('RGB')
        return sum(r > 190 and r > g > 105 and g > 1.6*b
                   for r, g, b in iter_unpack('BBB', area.tobytes())) >= 40*scale*scale

    if key == 'platform-edge-stakes':
        return thumb(78, 229 if phone else 156)
    if key == 'platform-edge-rating':
        y = 101 if phone else 74
        return thumb(254, y) and thumb(310, y)
    return True


def daily_standings_visible(image, yesterday):
    # The first row can report layout while UIKit still displays Loading…
    # or the previously selected day. Count separate bands of the blue
    # initial circles to the left of the names. Today scrolls, with at
    # least seven players visible. Yesterday has only the three winners.
    scale = 3 if image.width == 1179 else 2 if image.width in (1640, 2752) else 1
    mid = image.width // 2
    strip = image.crop((max(0, mid-240*scale), 190*scale, mid, image.height))
    strip = strip.convert('RGB').resize((strip.width//scale, strip.height//scale), Image.Resampling.BOX)
    bands = height = 0
    for row in rgb_rows(strip):
        if sum(r > 160 and g > 185 and b-r > 35 for r,g,b in row) >= 10:
            height += 1
            if height == 12:
                bands += 1
        else:
            height = 0
    return bands == 3 if yesterday else bands >= 7


def ranked_result_visible(image):
    # The ranked card has a compact Share result button. A stale card can
    # paint a wider Play or Resume button in the same action row.
    scale = {1179: 3, 1640: 2, 2752: 2}.get(image.width, 1)
    area = image.crop((0, 290*scale, 340*scale, 370*scale)).convert('RGB')
    area = area.resize((340, 80), Image.Resampling.NEAREST)
    row_widths = [
        sum(g > 180 and g > r and g > 2*b for r,g,b in row)
        for row in rgb_rows(area)
    ]
    return 95 <= max(row_widths) <= 125 and sum(row_widths) > 1500


def catalog_details_visible(image):
    # Favorites precedes the offscreen Daily Challenge. paired.tsx still
    # requires the challenge layout and enabled play control. In addition
    # to the cover outline, require the filled Game details button on the
    # first favorite, including the centered column on landscape iPad.
    scale = {1179: 3, 1640: 2, 2752: 2}.get(image.width, 1)
    width = image.width // scale
    top, bottom = (680, 800) if width == 393 else (675, 750)
    left = {393: 30, 820: 47, 1376: 115}[width]
    area = image.crop((left*scale, top*scale, (left+118)*scale, bottom*scale)).convert('RGB')
    area = area.resize((118, bottom-top), Image.Resampling.NEAREST)
    rows = 0
    for row in rgb_rows(area):
        filled = sum(g > 180 and g > r and g > 2*b for r,g,b in row)
        rows = rows + 1 if filled >= 80 else 0
        if rows >= 8:
            return True
    return False


def equipped_item_visible(image):
    # The Store can register "Hide equipped items" and report layout
    # while UIKit still shows the collapsed panel. Look for the small
    # light portrait under the divider, away from the wallet and grid.
    scale = 3 if image.width == 1179 else 2 if image.width in (1640, 2752) else 1
    width = image.width // scale
    x, y = {393: (45, 435), 820: (58, 431), 1376: (127, 649)}[width]
    box = ((x-15)*scale, (y-24)*scale, (x+15)*scale, (y+24)*scale)
    area = image.crop(box).convert('RGB').resize((30, 48), Image.Resampling.BOX)
    height = 0
    for row in range(area.height):
        bright = sum(min(area.getpixel((col, row))) > 135 for col in range(area.width))
        height = height + 1 if bright >= 10 else 0
        if height >= 16:
            return True
    return False


def ios_store_ready(key, image):
    if key == 'shop':
        return not equipped_item_visible(image)
    if key == 'shop+Manage equipped items':
        return equipped_item_visible(image)
    return True


def toolbar_board_visible(image):
    # The toolbar can mount while the board is still loading. The middle
    # row of the finished board lies in this band on all three layouts,
    # below the spinner and above any system controls.
    w, h = image.size
    return has_contrast(image, (0, h*55//100, w, h*76//100))


def accent_button_top(image, box, min_width):
    # Inline progress tracks use the same accent as the controls. Require
    # 32 consecutive logical rows of fill, even across the button label.
    scale = {1179: 3, 1640: 2, 2752: 2}.get(image.width, 1)
    left, top, right, bottom = box
    area = image.crop(box).convert('RGB').resize(((right-left)//scale, (bottom-top)//scale), Image.Resampling.BOX)
    height = 0
    for y, row in enumerate(rgb_rows(area)):
        filled = sum(g > 130 and g > r and g > 2*b for r,g,b in row)
        height = height+1 if filled >= min_width else 0
        if height == 32:
            return top + (y+1-height)*scale
    return None


def daily_claim_top(image):
    # The milestone moves with the mission list and the viewport height.
    scale = {1179: 3, 1640: 2, 2752: 2}.get(image.width, 1)
    w, h = image.size
    return accent_button_top(image, (w-110*scale, 0, w, h), 30)


def daily_controls_visible(key, image):
    scale = {1179: 3, 1640: 2, 2752: 2}.get(image.width, 1)
    h = image.height
    play = accent_button_top(image, (0, h//2, 220*scale, h), 65)
    return play is not None and (daily_claim_top(image) is not None) == (key == 'ready')


def mission_progress_visible(key, image):
    # React can register the inline controls while the previous mission is
    # still visible. Both 8dp tracks must be painted, with the right fills.
    scale = {1179: 3, 1640: 2, 2752: 2}.get(image.width, 1)

    def track(top, bottom, low, high):
        strip = image.crop((0, top*scale, image.width, bottom*scale)).convert('RGB')
        strip = strip.resize((100, bottom-top), Image.Resampling.BOX)
        height = 0
        for row in rgb_rows(strip):
            filled = sum(g > 175 and g > r and g > 2*b for r, g, b in row)
            height = height+1 if low <= filled <= high else 0
            if height >= 6:
                return True
        return False

    if key == 'platform-edge-counted':
        # The completed weekly track starts at y=378 on WebKit after the
        # mission notes were removed. The approved iPhone track ends at 502.
        return track(190, 355, 85, 100) and track(370, 515, 80, 100)
    # The unfinished fixture has made 2/5 moves and played 1/3 friends.
    return track(190, 355, 34, 42) and track(390, 600, 26, 35)


def stale_chat_frame(key, image):
    if key in ('platform-edge-counted', 'platform-edge-streak'):
        return not mission_progress_visible(key, image)
    if key in ('platform-edge-download', 'shop-partial+More+Collections'):
        # A stalled simulator can still show just a game description or
        # Store loading label after the controls have mounted in React.
        # Check below the heading, away from system bars and window handles.
        scale = 3 if image.width == 1179 else 2 if image.width in (1640, 2752) else 1
        body = image.crop((0, 200*scale, image.width, 700*scale)).convert('L')
        low, high = body.getextrema()
        return high-low <= 32
    if key.startswith('platform-edge-rating+game-vote-down') or key == 'platform-saved-bulk+Select+Select all':
        # The simulator can still show the rating prompt or an unchecked
        # match after React has registered the updated controls. Look for
        # the green Send button or filled checkbox. The green "You won"
        # text alone has no solid block this tall.
        scale = 3 if image.width == 1179 else 2 if image.width in (1640, 2752) else 1
        top, bottom = (160, 320) if key.startswith('platform-edge-rating') else (420, 800)
        area = image.crop((0, top*scale, 210*scale, bottom*scale)).convert('RGB')
        area = area.resize((210, bottom-top), Image.Resampling.BOX)
        consecutive = 0
        for row in rgb_rows(area):
            filled = sum(g>90 and g>r and g>2*b for r,g,b in row)
            consecutive = consecutive+1 if filled >= 14 else 0
            if consecutive >= 14:
                return False
        return True
    if key == 'audio':
        # Ada's gradient and avatar contain as much red as the End call
        # text. Require both long edges of its 40dp danger button and the
        # brighter lettering between them in the centered control strip.
        scale = 3 if image.width == 1179 else 2 if image.width in (1640, 2752) else 1
        center = image.width // 2
        area = image.crop((center-190*scale, image.height-150*scale,
                           center-80*scale, image.height-30*scale)).convert('RGB')
        area = area.resize((110, 120), Image.Resampling.BOX)
        edges = []
        for y, row in enumerate(rgb_rows(area)):
            if sum(r>60 and r-g>20 and r-b>12 for r,g,b in row) > 55:
                edges.append(y)
        for top in edges:
            if any(37 <= bottom-top <= 41 for bottom in edges):
                text = area.crop((0, top+8, area.width, top+32))
                if sum(r>150 and r-g>28 and r-b>28 for r,g,b in iter_unpack('BBB', text.tobytes())) >= 40:
                    return False
        return True
    if key == 'platform-chat-games':
        return not picker_error(image)
    if key == 'platform-chat-calls-error':
        # The Calls screen must display its own error, not an inbox.
        return not picker_error(image, split=False)
    if key in ('platform-chat-games+Done', 'platform-chat-draft', 'platform-chat-draft+Remove',
               'thread', 'group'):
        # A painted conversation has a Send control in the lower right.
        w, h = image.size
        area = image.crop((w-275, h-430, w, h)).convert('RGB')
        return sum(g>90 and g>r and g>2*b for r,g,b in iter_unpack('BBB', area.tobytes())) < 400
    if key in ('platform-saved-welcome','catalog'):
        # The horizontal list can mount after its heading. Require the
        # blue diamond in the first game cover. The Play button can be
        # below the fold on a guest phone.
        scale = 3 if image.width==1179 else 2 if image.width in (1640,2752) else 1
        # PageContent centers the column in landscape. On phones the
        # guest sign-in panel pushes the cover below the old 600dp limit.
        phone = image.width // scale == 393
        if key == 'platform-saved-welcome':
            top, bottom = (510, 675) if phone else (410, 565)
        else:
            # Search for the full-size outline of the first favorite.
            top, bottom = (360, 830) if phone else (310, 745)
        area = image.crop((120*scale, top*scale, 260*scale, bottom*scale))
        area = area.convert('RGB').resize((140, bottom-top), Image.Resampling.BOX)
        # Require the four tips of the 40dp outline. A blue link or a
        # player count alone must never stand in for the cover.
        blue = {(x, y) for y, row in enumerate(rgb_rows(area)) for x, (r, g, b) in enumerate(row)
                if b > 125 and b-r > 42 and g-r > 26}
        if len(blue) < 15:
            return True
        # Start at a possible left tip and require the remaining three.
        # Nearby text and multiple cards must not move the outline's center.
        def near(x, y):
            return any((x+dx,y+dy) in blue for dx in range(-3,4) for dy in range(-3,4))
        return not any(near(x+38,y) and near(x+19,y-19) and near(x+19,y+19)
                       for x,y in blue)
    if key in ('record', 'platform-saved-record'):
        # A slow iPad can still display Loading after React registers the
        # controls. The player record's bar sits below the stats grid,
        # which wraps onto a second row on the phone.
        scale = 3 if image.width == 1179 else 2 if image.width in (1640, 2752) else 1
        top, bottom = (70, 340) if key == 'record' else (350, 550)
        area = image.crop((0, top*scale, image.width, bottom*scale)).convert('RGB')
        area = area.resize((image.width // scale, bottom-top), Image.Resampling.BOX)
        return not any(sum(g>140 and g>r and r>2*b for r,g,b in row) >= area.width//3
                       for row in rgb_rows(area))
    if key == 'messages':
        # Each populated inbox row has a light avatar on the left.
        scale = 3 if image.width == 1179 else 2
        area = image.crop((0, 0, 100*scale, 650*scale)).convert('RGB').resize((100,650))
        rows = [sum(min(pixel)>130 for pixel in row)>=15
                for row in rgb_rows(area.crop((0,160,100,650)))]
        return sum(all(rows[y:y+12]) and not rows[y-1] for y in range(1,len(rows)-11)) < 2
    return False


# Compare the actual frame with its pre-action view. A completed React
# render can precede presentation by the simulator compositor.
PRE_ACTION = {
    'ready': 'error',
    'claimed': 'ready',
    'platform-edge-edit+Request account deletion': 'platform-edge-edit',
    'platform-edge-edit-disconnect+Request account deletion': 'platform-edge-edit',
    'report-sent+Send report+Allow and send': 'report+Send report',
    'report-queued+Send report+Allow and send': 'report+Send report',
    'shop+Manage equipped items': 'shop',
    'shop+More+Saved looks': 'shop+More',
    'shop+More+Owned': 'shop+More',
    'shop+More+Milestone rewards': 'shop+More',
    'seed-ranked': 'platform-edge-seed',
    'platform-edge-analytics': 'platform-edge-analytics-loading',
    'platform-edge-analytics-error': 'platform-edge-analytics-loading',
    'platform-edge-analytics+Break down by*+Country': 'platform-edge-analytics+Break down by*',
    'platform-edge-analytics+Break down by*+Country+Table': 'platform-edge-analytics+Break down by*+Country',
    'platform-edge-random': 'platform-declined',
    'platform-edge-unlink+Unlink *': 'platform-edge-edit',
    'platform-chat-roster': 'platform-chat-inbox',
    'platform-edge-rating': 'platform-edge-stakes',
    'platform-edge-rating+game-vote-up': 'platform-edge-rating',
    'platform-guest-matches': 'platform-edge-rating+game-vote-up',
    'calls+Call info for Ada': 'calls',
    'calls-missed+Call info for Ada': 'calls-missed',
    'calls-answered+Call info for Ada+Profile': 'calls-answered+Call info for Ada',
    'calls+New call': 'calls',
    'calls+New call+Select': 'calls+New call',
    'search+Search games=Tic': 'search',
    'search+Search games=xyz': 'search',
    'thread+Emoji': 'thread',
    'messages+New chat': 'messages',
    'messages+New chat+Select': 'messages+New chat',
    'messages+New chat+Search people=Ada': 'messages+New chat',
    'contacts+Search contacts=Ada': 'contacts',
    'contacts+Search contacts=xyz': 'contacts',
    'platform-chat-draft+Remove': 'platform-chat-draft',
    'platform-chat-games+Done': 'platform-chat-games',
}


def action_visible(key, previous, image):
    if key == 'claimed':
        # The same row must replace Claim with the laid-out Claimed label.
        top = daily_claim_top(previous)
        if top is None or daily_claim_top(image) is not None:
            return False
        scale = {1179: 3, 1640: 2, 2752: 2}.get(image.width, 1)
        label = image.crop((image.width-110*scale, top, image.width, top+40*scale)).convert('L')
        return sum(label.histogram()[145:]) > 40*scale*scale

    def content(frame):
        w, h = frame.size
        top = .65 if key in ('thread+Emoji', 'platform-chat-draft+Remove') else .09
        if key.startswith('search+Search games='):
            # Include the input and its results on short and tall displays.
            scale = 3 if w==1179 else 2 if w in (1640,2752) else 1
            return frame.crop((0, 60*scale, w, 290*scale)).convert('RGB').resize(
                (480, 200), Image.Resampling.BOX)
        if key in ('platform-edge-rating+game-vote-up', 'seed-ranked'):
            # The confirmation and daily results occupy only the very top on large devices.
            return frame.crop((0, 0, w, round(h*.25))).convert('RGB').resize(
                (480, 180), Image.Resampling.BOX)
        right = w
        if key.startswith('messages+') and w/h > .6:
            # On the larger displays only the left pane contains recipients.
            right = round(w * (.28 if w > h else .45))
        region = frame.crop((0, round(h*top), right, round(h*.96)))
        return region.convert('RGB').resize((320, 180), Image.Resampling.BOX)
    delta = ImageChops.difference(content(previous), content(image))
    mask = ImageChops.lighter(*delta.split()[:2])
    return sum(ImageChops.lighter(mask, delta.getchannel('B')).histogram()[25:]) >= 100


def tablet_navigation_visible(image):
    # On the API 35 image the back, home and overview buttons belong in
    # the 56dp taskbar. When the launcher dies, a solid strip remains and
    # the buttons float over the composer instead. Check only the system
    # area, below the rounded window corners and away from app content.
    w, h = image.size
    scale = 2 if w in (1640, 2752) else 1
    bar = image.crop((w*2//3, h-44*scale, w-16*scale, h-12*scale)).convert('L')
    low, high = bar.getextrema()
    return high-low > 64
