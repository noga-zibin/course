"""Generate the three catalog addition packages and their required examples."""
from __future__ import annotations

import argparse
import base64
import html
import json
from pathlib import Path

from game_platform.declarative_ui import DeclarativeLogic
from game_platform.game_logic import GameLogic
from game_platform.tools.game_ui_driver import ui_message
from game_platform.tools.reviewed_walkthrough import include_reviewed_walkthrough

PACKAGES = Path(__file__).resolve().parents[1] / 'games' / 'declarative'
SOURCE = PACKAGES / 'catalog-additions'
LOCALES = ('en', 'es', 'fr', 'de', 'pt', 'zh', 'hi', 'ar')
GAMES = ('ludo', 'junction_words', 'spectrum_ladder')
PLAYER_COUNTS = {'ludo': [2, 3, 4], 'junction_words': [2, 3], 'spectrum_ladder': [2, 3, 4]}
CATEGORIES = {'ludo': 'race', 'junction_words': 'word-puzzles', 'spectrum_ladder': 'rummy-matching'}
ALIASES = {'ludo': ['Ludo', 'Ludo King'], 'junction_words': ['Scrabble', 'Scrabble GO'], 'spectrum_ladder': ['Rummikub']}
PAWN_COLORS = ('#f45d62', '#3469d9', '#ffcd47', '#35c69b')
TILE_COLORS = ('#e294aa', '#97bbef', '#ecc56f', '#89ccb6')
PAPER = '#faf3e6'
INK = '#202739'


def integer(low, high):
    return {'type': 'integer', 'minimum': low, 'maximum': high}


def array(items, low, high, *, unique=False):
    return {'type': 'array', 'items': items, 'minItems': low, 'maxItems': high,
            **({'uniqueItems': True} if unique else {})}


def record(**fields):
    return {'type': 'object', 'properties': fields, 'required': list(fields), 'additionalProperties': False}


def nullable(field):
    return {'anyOf': [field, {'type': 'null'}]}


def schemas(kind):
    max_players = max(PLAYER_COUNTS[kind])
    state = dict(turn=integer(0, max_players - 1), winner=nullable(integer(-1, max_players - 1)))
    if kind == 'ludo':
        move = record(pawn=integer(-1, 3))
        capture = record(seat=integer(0, 3), pawn=integer(0, 3))
        state.update(sides=array(integer(0, 3), 2, 4, unique=True),
                     pawns=array(array(integer(-1, 56), 4, 4), 2, 4), die=integer(1, 6),
                     last=nullable(record(seat=integer(0, 3), die=integer(1, 6),
                                          pawn=integer(-1, 3), **{'from': integer(-1, 56)},
                                          to=integer(-1, 56), capture=nullable(capture))))
        view = dict(state)
        max_moves = 4
    elif kind == 'junction_words':
        word = {'type': 'string', 'pattern': '^[A-Z]{5}$'}
        move = {'oneOf': [record(slot=integer(0, 6), word=word),
                          record(slot={'const': -1}, word={'const': ''})]}
        state.update(deck=array(word, 0, 20, unique=True), market=array(word, 0, 12, unique=True),
                     grid=array({'type': 'string', 'pattern': '^[A-Z]?$'}, 63, 63),
                     filled=array({'type': 'boolean'}, 7, 7), bonus=integer(0, 6),
                     scores=array(integer(0, 100), 2, 3),
                     last=nullable(record(seat=integer(0, 2), slot=integer(-1, 6),
                                          word={'type': 'string', 'pattern': '^([A-Z]{5})?$'},
                                          points=integer(0, 14))))
        view = {key: value for key, value in state.items() if key != 'deck'}
        view['remaining'] = integer(0, 20)
        max_moves = 84
    else:
        tile = integer(0, 47)
        hand = array(tile, 0, 9, unique=True)
        trio = array(tile, 3, 3, unique=True)
        move = record(tiles={'oneOf': [array(tile, 0, 0), trio]})
        state.update(stock=array(tile, 0, 34, unique=True), hands=array(hand, 2, 4),
                     scores=array(integer(0, 20), 2, 4), bonus=integer(1, 12),
                     last=nullable(record(seat=integer(0, 3), tiles=trio, points=integer(3, 6))))
        view = {key: value for key, value in state.items() if key not in {'stock', 'hands'}}
        view.update(hand=hand, counts=array(integer(0, 9), 2, 4), remaining=integer(0, 34))
        max_moves = 85
    return dict(state=record(**state), move=move, view=record(**view, legal=array(move, 0, max_moves)))


def svg(width, height, artwork):
    return f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}">{artwork}</svg>'


def rect(x, y, width, height, fill, radius=0):
    return f'<rect x="{x}" y="{y}" width="{width}" height="{height}" rx="{radius}" fill="{fill}"/>'


def circle(x, y, radius, fill):
    return f'<circle cx="{x}" cy="{y}" r="{radius}" fill="{fill}"/>'


def rotate(x, y, side):
    for _ in range(side):
        x, y = 14 - y, x
    return x, y


def ludo_board():
    artwork = [rect(0, 0, 450, 450, '#39415c', 15)]
    for y in range(15):
        for x in range(15):
            if (6 <= x <= 8) != (6 <= y <= 8):
                artwork.append(rect(30 * x + 1, 30 * y + 1, 28, 28, '#eee6db', 3))
    for side, color in enumerate(PAWN_COLORS):
        corner_x = 270 if side in (1, 2) else 0
        corner_y = 270 if side >= 2 else 0
        artwork.append(rect(corner_x + 5, corner_y + 5, 170, 170, color, 13))
        artwork.append(rect(corner_x + 28, corner_y + 28, 124, 124, '#fff5e6', 12))
        for x, y in [(1, 6), *((step, 7) for step in range(1, 6))]:
            x, y = rotate(x, y, side)
            artwork.append(rect(30 * x + 1, 30 * y + 1, 28, 28, color, 3))
        x, y = rotate(6, 2, side)
        artwork.append(f'<path d="M{30*x+15} {30*y+7}l2.4 5 5.6 1-4 4 .9 5.6-4.9-2.6-4.9 2.6.9-5.6-4-4 5.6-1Z" fill="{INK}"/>')
        x, y = rotate(1, 6, side)
        artwork.append(f'<circle cx="{30*x+15}" cy="{30*y+15}" r="11" fill="none" stroke="{INK}" stroke-width="1.5"/>')
    artwork.append(rect(181, 181, 88, 88, '#fff5e6', 8))
    for side, color in enumerate(PAWN_COLORS):
        a, b = rotate(6, 6, side)
        c, d = rotate(6, 8, side)
        artwork.append(f'<polygon points="{225},{225} {30*a+15},{30*b+15} {30*c+15},{30*d+15}" fill="{color}"/>')
    return ''.join(artwork)


def board(identifier, x, y, width, height, **style):
    return {'id': identifier, 'kind': 'free', 'x': x, 'y': y, 'width': width, 'height': height, **style}


def tile(shape, width, height, color, contrast=INK):
    return dict(shape=shape, width=width, height=height, color=color, text_color=contrast)


def source(*names):
    return '\n'.join((SOURCE / f'{name}.js').read_text() for name in names)


def presentation(kind, table, background):
    prefix = 'const SOURCE_STRINGS = ' + json.dumps(table, ensure_ascii=False) + ';\n'
    assets = {}
    if kind == 'ludo':
        width, height = 480, 640
        image = base64.b64encode(svg(450, 450, background).encode()).decode()
        assets['ludo_board'] = {'uri': 'data:image/svg+xml;base64,' + image, 'media_type': 'image/svg+xml'}
        boards = [board('main', 15, 116, 450, 450, background_asset='ludo_board'),
                  board('status', 15, 11, 80, 48, color=PAPER),
                  board('scores', 15, 577, 450, 54, color=PAPER)]
        types = {
            f'pawn{i}': {**tile('circle', 23, 23, color, '#ffffff' if i == 1 else INK),
                         'action_outline': 'ellipse'}
            for i, color in enumerate(PAWN_COLORS)
        }
        types['die'] = tile('dice', 44, 44, PAPER)
        mechanics, ui = ('ludo-layout',), 'ludo-ui'
    elif kind == 'junction_words':
        width, height = 480, 637
        boards = [board('main', 8, 88, 464, 324, color='#f0e4f8'),
                  board('bank', 8, 462, 464, 175, color='#e2e9fd')]
        types = {name: tile('counter', w, h, color, contrast) for name, w, h, color, contrast in (
            ('blank', 65, 35, '#fbf3f8', INK), ('placed', 65, 35, '#684f83', '#ffffff'),
            ('marked', 65, 35, '#ffe6ad', INK), ('matched', 65, 35, '#ffd274', INK),
            ('recent', 65, 35, '#4c3268', '#ffffff'),
            ('tag', 65, 35, '#e4ccf0', '#50425b'), ('filled_tag', 65, 35, '#684f83', '#ffffff'),
            ('open_tag', 65, 35, '#196a56', '#ffffff'), ('hot_tag', 65, 35, '#ffd274', INK),
            ('word', 143, 38, '#f6f8fd', INK), ('choice', 143, 38, '#196a56', '#ffffff'),
            ('no_fit', 143, 38, '#dce1ee', '#505972'))}
        for name in ('open_tag', 'hot_tag', 'choice'):
            types[name]['action_outline'] = 'none'
        mechanics, ui = ('words-layout',), 'words-ui'
    else:
        width, height = 386, 445
        boards = [board('rack', 12, 189, 362, 108, color='#eae1d0'),
                  board('last', 12, 333, 362, 54, color='#eae1d0')]
        types = {f'color{i}': tile('counter', 63, 44, color) for i, color in enumerate(TILE_COLORS)}
        mechanics, ui = ('melds-layout',), 'melds-ui'
    return {'format': 'buildplay-ui', 'version': 1, 'viewport': {'width': width, 'height': height},
            'boards': boards, 'assets': assets, 'piece_types': types, 'strings': table,
            'ui_code': prefix + source('common-ui', *mechanics, ui)}


def render(rules, ui, result, ctx, viewer, background, caption):
    seat = next((i for i, player in enumerate(ctx['players']) if player['id'] == viewer), 0)
    message = ui_message(rules, result, ctx, seat, ctx['seed'])
    if viewer is None:
        message['view'] = message['state'] = rules.call('viewFor', result['state'], None, ctx=ctx, seed=ctx['seed'])
        message['my_player_index'] = message['acting_for_player_index'] = None
    scene = ui.reduce(message)['scene']
    spec = ui.spec
    width, height = spec['viewport']['width'], spec['viewport']['height']
    markup = [rect(0, 0, width, height, '#ffffff')]
    boards = {item['id']: item for item in spec['boards']}
    for identifier, item in boards.items():
        if identifier == 'main' and background:
            markup.append(f'<g transform="translate({item["x"]} {item["y"]})">{background}</g>')
        else:
            markup.append(rect(item['x'], item['y'], item['width'], item['height'], item.get('color', PAPER), 8))
    for item in scene.get('pieces', []):
        area = boards[item['board']]
        x = area['x'] + item['position']['x']
        y = area['y'] + item['position']['y']
        style = spec['piece_types'][item['type']]
        scale = item.get('scale', 1)
        w, h = style['width'] * scale, style['height'] * scale
        if style['shape'] == 'circle':
            markup.append(circle(x, y, w / 2, style['color']))
        else:
            markup.append(rect(x - w / 2, y - h / 2, w, h, style['color'], 4))
        content = item.get('die_value', item.get('text'))
        if content:
            markup.append(f'<text x="{x}" y="{y}" text-anchor="middle" dominant-baseline="central" font-size="{min(w/2, h*.55)}" fill="{style["text_color"]}">{html.escape(str(content))}</text>')
    for label in scene.get('labels', []):
        markup.append(f'<text x="{label["x"]}" y="{label["y"] + label["font_size"]}" font-size="{label["font_size"]}" fill="{label["color"]}">{html.escape(label["text"])}</text>')
    return {'caption': caption, 'svg': svg(width, height, ''.join(markup))}


def cover(kind, background):
    if kind == 'ludo':
        art = f'<g transform="translate(182 22) scale(.61)">{background}</g>'
        art += ''.join(circle(138 + (i % 2) * 26, 136 + i * 26, 10, color)
                       for i, color in enumerate(PAWN_COLORS))
        fill = '#2b3451'
    elif kind == 'junction_words':
        artwork = [rect(124, 36, 392, 288, '#7d62a1', 23)]
        for index in range(6):
            artwork.append(rect(147 + index * 58, 110, 49, 49, '#f1cd83', 8))
            if index != 2:
                artwork.append(rect(263, 8 + index * 51, 49, 45, '#e8d6f4', 8))
        artwork.append(rect(263, 149, 49, 43, '#8ed9bd', 8))
        artwork.append(circle(286, 170, 7, '#426a63'))
        art, fill = ''.join(artwork), '#382754'
    else:
        artwork = []
        for index, color in enumerate(TILE_COLORS):
            x, y = 132 + 100 * index, 160 - 26 * index
            artwork.append(rect(x + 7, y + 9, 83, 108, '#24343c', 13))
            artwork.append(rect(x, y, 83, 108, color, 13))
            artwork.extend(circle(x + 23 + n * 18, y + 52, 5, '#24343c') for n in range(3))
        art, fill = ''.join(artwork), '#3c5857'
    return {'caption': 'Cover', 'svg': svg(640, 360, rect(0, 0, 640, 360, fill) + art)}


def examples(code, spec, contract, background):
    logic = GameLogic(code, game_schemas=contract)
    ui = DeclarativeLogic(spec)
    players = [dict(id=f'player-{i}', kind='human', display_name=f'Player {i}', picture_url='',
                    max_loss=5, active=True) for i in (1, 2)]
    ctx = {'players': players, 'move_count': 0, 'pot': 10, 'seed': 82}
    current = logic.call('newMatch', ctx=ctx, seed=ctx['seed'])
    history = []
    for index in range(1000):
        step = {**ctx, 'move_count': index, 'seed': ctx['seed'] + index}
        mover = current['turn'][0]
        move = logic.call('computerMove', current['state'], mover, ctx=step, seed=step['seed'])
        following = logic.call('applyMove', current['state'], mover, move, ctx=step, seed=step['seed'])
        history.append((current, mover, move, following, step))
        if following['turn'] is None:
            break
        current = following
    else:
        raise RuntimeError('Example match did not finish')

    cases = []
    for label, index in [('initial', 0), ('intermediate', len(history) // 2), ('terminal', len(history) - 1)]:
        before, mover, move, after, ctx = history[index]
        next_ctx = {**ctx, 'move_count': ctx['move_count'] + 1}
        viewpoints = [('Before: mover', before, ctx, mover), ('Before: spectator', before, ctx, None),
                      ('After: mover', after, next_ctx, mover), ('After: spectator', after, next_ctx, None)]
        views = [logic.call('viewFor', result['state'], viewer, ctx=step, seed=step['seed'])
                 for _, result, step, viewer in viewpoints]
        images = [render(logic, ui, result, step, viewer, background, caption)
                  for caption, result, step, viewer in viewpoints]
        case = dict(name=label.title() + ' move', description='An example from a complete two-player match.',
                    kind=label, ctx=ctx, state=before['state'], player_id=mover, other_player_id=None,
                    move=move, expected_state=after['state'], expected_turn=after['turn'],
                    view_of_mover=views[0], view_of_other=views[1],
                    expected_view_of_mover=views[2], expected_view_of_other=views[3], images=images)
        if after['turn'] is None:
            case.update(expected_payouts=after['payouts'], expected_outcome=after['outcome'])
        cases.append(case)
    return cases


def package(kind, copy):
    metadata = copy[kind]
    strings = copy['common'] | metadata['strings']
    localized = [{key: items[i] for key, items in strings.items()} for i in range(len(LOCALES))]
    background = ludo_board() if kind == 'ludo' else ''
    spec = presentation(kind, localized[0], background)
    rules = {'ludo': ('ludo-layout', 'ludo-rules'),
             'junction_words': ('words-layout', 'words-rules'),
             'spectrum_ladder': ('melds-layout', 'melds-rules')}[kind]
    code = source('common', *rules)
    contract = schemas(kind)
    cases = examples(code, spec, contract, background)
    tutorial_text = metadata['rules'][0]
    translations = {
        locale: dict(display_name=metadata['name'][index], short_description=metadata['description'][index],
                     game_logic_rules=metadata['rules'][index], game_ui_rules=metadata['ui'][index],
                     tutorial_strings={tutorial_text: metadata['rules'][index]}, client_strings=localized[index])
        for index, locale in enumerate(LOCALES) if index
    }
    payload = dict(name=metadata['name'][0], description=metadata['description'][0], alternative_names=[],
                hidden_alternative_names=ALIASES[kind], category=CATEGORIES[kind], all_state_public=kind == 'ludo',
                allowed_player_counts=PLAYER_COUNTS[kind], server_code=code, declarative_ui=spec,
                rules=tutorial_text, ui_instructions=metadata['ui'][0],
                tutorial={'text': tutorial_text, 'html': '<meta name="viewport" content="width=device-width,initial-scale=1"><p>' + html.escape(tutorial_text) + '</p>'},
                images=[cover(kind, background), cases[0]['images'][0], cases[1]['images'][0], cases[2]['images'][2]],
                unit_tests={**{key + '_schema': value for key, value in contract.items()}, 'cases': cases},
                translations=translations,
                game_addition_request_id_and_secret=f'example-only-{kind}-replace-before-publishing')
    return include_reviewed_walkthrough(payload, PACKAGES / f'{kind}.json')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('kinds', nargs='*', choices=GAMES)
    args = parser.parse_args()
    copy = json.loads((SOURCE / 'text.json').read_text())
    for kind in args.kinds or GAMES:
        body = package(kind, copy)
        (PACKAGES / f'{kind}.json').write_text(json.dumps(body, ensure_ascii=False, indent=2) + '\n')


if __name__ == '__main__':
    main()
