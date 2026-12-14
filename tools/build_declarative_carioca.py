"""Build the declarative Carioca package (the reference game, converted).

Run from the package parent:
  CARIOCA_SAMPLE_DIR=/path/to/carioca python -m game_platform.tools.build_declarative_carioca
The rules and the computer player come unchanged from the sample server
(`server.js` in the sample directory), and
so do its texts in eight languages (texts.py next to it); the strings for the
new board screen are added here. The checked-in submission secret is only an
example; replace it when publishing.
"""
from __future__ import annotations

import base64
import copy
import html
import importlib.util
import json
import os
from pathlib import Path

from game_platform.game_logic import GameLogic
from game_platform.tools.game_alternative_names import reviewed_names
from game_platform.tools.reviewed_walkthrough import include_reviewed_walkthrough

ROOT = Path(__file__).resolve().parents[1]
DEST = ROOT / 'games' / 'declarative'
SAMPLE = Path(os.environ.get('CARIOCA_SAMPLE_DIR', ROOT / 'frontends' / 'local-game-samples' / 'sample-games' / 'carioca'))
KIND = 'carioca'
LOCALES = ['en', 'es', 'fr', 'de', 'pt', 'zh', 'hi', 'ar']


def sample_texts():
    spec = importlib.util.spec_from_file_location('carioca_texts', SAMPLE / 'texts.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


T = sample_texts()
CLIENT_SOURCE = json.loads((SAMPLE / 'client.html').read_text().split('<script type="application/json" id="i18n-strings">')[1].split('</script>')[0])


def per_locale(field, english):
    return [english] + [T.T[locale][field] for locale in LOCALES[1:]]


NAMES = per_locale('name', T.NAME)
DESCRIPTIONS = per_locale('description', T.DESCRIPTION)
RULES = per_locale('rules', T.RULES)
UI_RULES = [
    'The top shows the round’s contract and everyone’s total (lowest wins). The table shows the other players’ card counts (✓ once their contract is down), the stock and the discard, and every trio and escalera put down, each with a dot in its owner’s colour. On your turn, tap the stock or the discard to draw. Then tap cards to select them (tap again to unselect). Before your contract is down: “Make group” for each trio or escalera, then “Put down” (💡 Suggest makes the groups the computer would). On later turns: select cards and tap a trio or escalera on the table to add them (one card can also swap for a joker it stands for). To end your turn, select one card and tap “Discard”.',
    'Arriba se ven el contrato de la ronda y el total de cada uno (gana el más bajo). La mesa muestra cuántas cartas tienen los demás (✓ cuando bajaron su contrato), el mazo y el descarte, y cada trío y escalera bajados, con un punto del color de su dueño. En tu turno toca el mazo o el descarte para robar. Luego toca cartas para seleccionarlas (otra vez para quitarlas). Antes de bajar tu contrato: «Formar grupo» por cada trío o escalera y luego «Bajar» (💡 Sugerir forma los grupos que haría la computadora). En turnos siguientes: selecciona cartas y toca un trío o escalera de la mesa para añadirlas (una carta también puede cambiarse por el comodín que representa). Para terminar el turno, selecciona una carta y toca «Descartar».',
    'En haut : le contrat de la manche et le total de chacun (le plus bas gagne). La table montre le nombre de cartes des autres (✓ une fois leur contrat posé), la pioche et la défausse, et chaque brelan et suite posés, avec un point de la couleur de leur propriétaire. À votre tour, touchez la pioche ou la défausse pour piocher. Puis touchez des cartes pour les sélectionner (à nouveau pour les retirer). Avant de poser votre contrat : « Former un groupe » pour chaque brelan ou suite, puis « Poser » (💡 Suggérer forme les groupes que ferait l’ordinateur). Aux tours suivants : sélectionnez des cartes et touchez un brelan ou une suite de la table pour les ajouter (une carte peut aussi remplacer le joker qu’elle représente). Pour finir le tour, sélectionnez une carte et touchez « Défausser ».',
    'Oben stehen der Kontrakt der Runde und die Summe jedes Spielers (die niedrigste gewinnt). Der Tisch zeigt die Kartenzahl der anderen (✓ sobald ihr Kontrakt liegt), Stapel und Ablage und jedes ausgelegte Trio und jede Treppe, mit einem Punkt in der Farbe des Besitzers. In deinem Zug tippst du auf Stapel oder Ablage, um zu ziehen. Dann wählst du Karten durch Antippen (nochmal zum Abwählen). Bevor dein Kontrakt liegt: „Gruppe bilden“ für jedes Trio und jede Treppe, dann „Auslegen“ (💡 Vorschlag bildet die Gruppen des Computers). In späteren Zügen: Karten wählen und ein Trio oder eine Treppe auf dem Tisch antippen, um anzulegen (eine Karte kann auch den Joker ersetzen, für den er steht). Zum Zugende eine Karte wählen und „Abwerfen“ tippen.',
    'No alto aparecem o contrato da rodada e o total de cada um (vence o mais baixo). A mesa mostra quantas cartas têm os outros (✓ quando baixaram o contrato), o monte e o descarte, e cada trinca e sequência baixadas, com um ponto da cor do dono. Na sua vez, toque no monte ou no descarte para comprar. Depois toque nas cartas para selecioná-las (de novo para tirar). Antes de baixar seu contrato: «Formar grupo» para cada trinca ou sequência e depois «Baixar» (💡 Sugerir forma os grupos que o computador faria). Nas vezes seguintes: selecione cartas e toque numa trinca ou sequência da mesa para juntá-las (uma carta também pode trocar pelo curinga que ele representa). Para terminar a vez, selecione uma carta e toque em «Descartar».',
    '顶部显示本轮的契约和每个人的总分（最低者获胜）。桌面显示其他玩家的牌数（契约放下后显示 ✓）、牌堆和弃牌，以及放下的每个三条和顺子，旁边有主人颜色的圆点。轮到你时，点牌堆或弃牌摸牌。然后点牌选中（再点取消）。放下契约前：每个三条或顺子点一次“组成一组”，然后点“放下”（💡 建议会组成电脑会组的牌）。之后的回合：选中牌再点桌上的三条或顺子把牌加上去（一张牌也可以换下它所代表的百搭）。要结束回合，选一张牌再点“弃牌”。',
    'ऊपर दौर का अनुबंध और सबका कुल दिखता है (सबसे कम जीतता है)। मेज़ पर दूसरों के पत्तों की गिनती (अनुबंध रखने पर ✓), गड्डी और फेंका पत्ता, और रखे गए हर ट्रायो और सीढ़ी, मालिक के रंग के बिंदु के साथ दिखते हैं। अपनी बारी में पत्ता लेने के लिए गड्डी या फेंका पत्ता छुएँ। फिर पत्ते छूकर चुनें (दोबारा छूकर हटाएँ)। अनुबंध रखने से पहले: हर ट्रायो या सीढ़ी के लिए “समूह बनाएँ”, फिर “नीचे रखें” (💡 सुझाव वही समूह बनाता है जो कंप्यूटर बनाता)। बाद की बारियों में: पत्ते चुनकर मेज़ का कोई ट्रायो या सीढ़ी छुएँ और जोड़ें (एक पत्ता उस जोकर से बदला भी जा सकता है जिसकी जगह वह है)। बारी खत्म करने के लिए एक पत्ता चुनकर “फेंकें” छुएँ।',
    'في الأعلى عقد الجولة ومجموع كل لاعب (الأقل يفوز). تُظهر الطاولة عدد أوراق الآخرين (✓ بعد إنزال عقدهم) والكومة والمرمى، وكل ثلاثية وسلسلة أُنزلت مع نقطة بلون صاحبها. في دورك المس الكومة أو المرمى للسحب. ثم المس الأوراق لتحديدها (مرة أخرى لإلغائها). قبل إنزال عقدك: «كوّن مجموعة» لكل ثلاثية أو سلسلة ثم «أنزل» (💡 اقتراح يكوّن المجموعات التي كان سيكوّنها الحاسوب). في الأدوار اللاحقة: حدد أوراقًا والمس ثلاثية أو سلسلة على الطاولة لإضافتها (يمكن لورقة أن تحل محل الجوكر الذي يمثلها). لإنهاء دورك حدد ورقة واحدة والمس «ارمِ».',
]
NEW_TEXTS = {
    'seat_name': ['{color} · {name}'] * 8,
    'you': ['{name} (you)', '{name} (tú)', '{name} (vous)', '{name} (du)', '{name} (você)', '{name}（你）', '{name} (आप)', '{name} (أنت)'],
    'player': ['Player {n}', 'Jugador {n}', 'Joueur {n}', 'Spieler {n}', 'Jogador {n}', '玩家{n}', 'खिलाड़ी {n}', 'اللاعب {n}'],
    'color_rose': ['Rose', 'Rosa', 'Rose', 'Rosa', 'Rosa', '玫瑰', 'गुलाबी', 'وردي'],
    'color_gold': ['Gold', 'Oro', 'Or', 'Gold', 'Ouro', '金', 'सुनहरा', 'ذهبي'],
    'color_sky': ['Sky', 'Cielo', 'Ciel', 'Himmel', 'Céu', '天蓝', 'आसमानी', 'سماوي'],
    'color_lime': ['Lime', 'Lima', 'Citron vert', 'Limette', 'Lima', '青柠', 'नींबू', 'ليموني'],
    'color_violet': ['Violet', 'Violeta', 'Violet', 'Violett', 'Violeta', '紫罗兰', 'बैंगनी', 'بنفسجي'],
    'not_a_group': ['Those cards are not a trio or an escalera', 'Esas cartas no son un trío ni una escalera', 'Ces cartes ne forment ni brelan ni suite', 'Diese Karten sind weder Trio noch Treppe', 'Essas cartas não são trinca nem sequência', '这些牌不是三条也不是顺子', 'ये पत्ते न ट्रायो हैं न सीढ़ी', 'هذه الأوراق ليست ثلاثية ولا سلسلة'],
    'does_not_fit': ['Those cards do not fit there', 'Esas cartas no encajan ahí', 'Ces cartes ne vont pas là', 'Diese Karten passen dort nicht', 'Essas cartas não cabem aí', '这些牌放不上去', 'ये पत्ते वहाँ नहीं बैठते', 'هذه الأوراق لا تناسب هناك'],
    'add_here': ['Add the selected cards to group {n} of {name}', 'Añadir las cartas al grupo {n} de {name}', 'Ajouter les cartes au groupe {n} de {name}', 'Karten an Gruppe {n} von {name} anlegen', 'Juntar as cartas ao grupo {n} de {name}', '把选中的牌加到{name}的第 {n} 组', 'चुने पत्ते {name} के समूह {n} में जोड़ें', 'أضف الأوراق إلى المجموعة {n} لـ{name}'],
    'staged': ['Groups ready:', 'Grupos listos:', 'Groupes prêts :', 'Fertige Gruppen:', 'Grupos prontos:', '已组好：', 'तैयार समूह:', 'مجموعات جاهزة:'],
    'your_hand': ['Your hand', 'Tu mano', 'Votre main', 'Deine Hand', 'Sua mão', '你的手牌', 'आपके पत्ते', 'يدك'],
    'select_card': ['Select the {card}', 'Seleccionar el {card}', 'Choisir le {card}', '{card} wählen', 'Selecionar o {card}', '选中{card}', '{card} चुनें', 'حدد {card}'],
    'unselect_card': ['Unselect the {card}', 'Quitar el {card}', 'Retirer le {card}', '{card} abwählen', 'Desmarcar o {card}', '取消选中{card}', '{card} हटाएँ', 'ألغِ تحديد {card}'],
    'discard_card': ['Discard the {card}', 'Descartar el {card}', 'Défausser le {card}', '{card} abwerfen', 'Descartar o {card}', '弃掉{card}', '{card} फेंकें', 'ارمِ {card}'],
    'suggest_btn': ['💡 Suggest', '💡 Sugerir', '💡 Suggérer', '💡 Vorschlag', '💡 Sugerir', '💡 建议', '💡 सुझाव', '💡 اقتراح'],
    'suggest_label': ['Suggest the groups for the contract', 'Sugerir los grupos del contrato', 'Suggérer les groupes du contrat', 'Gruppen für den Kontrakt vorschlagen', 'Sugerir os grupos do contrato', '建议契约的分组', 'अनुबंध के समूह सुझाएँ', 'اقترح مجموعات العقد'],
    'server_two_to_five_players': ['two to five players', 'de dos a cinco jugadores', 'deux à cinq joueurs', 'zwei bis fünf Spieler', 'dois a cinco jogadores', '需要两到五名玩家', 'दो से पाँच खिलाड़ी', 'من لاعبَين إلى خمسة'],
    'server_unknown_player': ['unknown player', 'jugador desconocido', 'joueur inconnu', 'unbekannter Spieler', 'jogador desconhecido', '未知玩家', 'अज्ञात खिलाड़ी', 'لاعب غير معروف'],
}


def strings(index=0):
    base = dict(CLIENT_SOURCE) if index == 0 else dict(T.T[LOCALES[index]]['client'])
    base['title'] = NAMES[index]
    base.update({key: values[index] for key, values in NEW_TEXTS.items()})
    return base


CARD = {'type': 'string', 'pattern': '^([A23456789TJQK][SHDC]|XX)$'}
CARDS = {'type': 'array', 'items': CARD}
SEATS = {'type': 'array', 'minItems': 2, 'maxItems': 5}
COMMON = {'round': {'type': 'integer'}, 'to_move': {'type': 'integer'}, 'phase': {'enum': ['draw', 'play', 'over']},
          'melds': {'type': 'array', 'items': {'type': 'object'}}, 'down': {**SEATS, 'items': {'type': 'boolean'}},
          'just_down': {'type': 'boolean'}, 'totals': {**SEATS, 'items': {'type': 'integer'}}, 'history': {'type': 'array', 'items': {'type': 'object'}},
          'last': {'type': ['object', 'null']}, 'over': {'type': 'boolean'}, 'winners': {'type': ['array', 'null'], 'items': {'type': 'integer'}}}
STATE = {**COMMON, 'hands': {**SEATS, 'items': CARDS}, 'stock': CARDS, 'discard': CARDS, 'taken': {'type': ['string', 'null']}}
VIEW = {**COMMON, 'rounds': {'type': 'integer'}, 'contract': {'type': 'array', 'items': {'type': 'integer'}}, 'my_hand': {'type': ['array', 'null'], 'items': CARD},
        'hand_counts': {**SEATS, 'items': {'type': 'integer'}}, 'stock_count': {'type': 'integer'}, 'discard_top': {'type': ['string', 'null']},
        'my_seat': {'type': ['integer', 'null']}}
MOVE = {'type': 'object', 'minProperties': 1, 'maxProperties': 1,
        'properties': {'draw': {'enum': ['stock', 'discard']}, 'discard': CARD, 'meld': {'type': 'array'}, 'add': {'type': 'object'}, 'replace': {'type': 'object'}},
        'additionalProperties': False}
SCHEMAS = {
    'state': {'$schema': 'https://json-schema.org/draft/2020-12/schema', 'type': 'object', 'additionalProperties': False, 'required': list(STATE), 'properties': STATE},
    'view': {'$schema': 'https://json-schema.org/draft/2020-12/schema', 'type': 'object', 'additionalProperties': False, 'required': list(VIEW), 'properties': VIEW},
    'move': {'$schema': 'https://json-schema.org/draft/2020-12/schema', **MOVE},
}


def schemas():
    return copy.deepcopy(SCHEMAS)


SVG = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="{0}">'
BG = '#10141F'
SEAT_HEX = ['#FF5FA2', '#FFD84D', '#5FD4FF', '#C6F432', '#B49BFF']


def asset(svg):
    return {'uri': 'data:image/svg+xml;base64,' + base64.b64encode(svg.encode()).decode(), 'media_type': 'image/svg+xml'}


def ring_svg(w, h, color, width=3, fill_opacity=0, dash=False):
    dasharray = ' stroke-dasharray="6 4"' if dash else ''
    return (SVG.format(f'0 0 {w} {h}') + f'<rect x="{width}" y="{width}" width="{w - 2 * width}" height="{h - 2 * width}" rx="8" fill="{color}" fill-opacity="{fill_opacity}" '
            f'stroke="{color}" stroke-width="{width}"{dasharray}/></svg>')


def card_assets():
    """Selection rings for the card table (also used by Three Thirteen)."""
    return {'ring': asset(ring_svg(64, 88, '#C6F432', 2, 0, True)), 'ring_on': asset(ring_svg(64, 88, '#C6F432', 4, .2)),
            'ring_mid': asset(ring_svg(64, 88, '#C6F432', 3)), 'ring_meld': asset(ring_svg(284, 60, '#C6F432', 2, .08, True))}


def card_piece_types(special='joker', special_ink='#7B3FE4', special_paper='#F1EAFF'):
    """Playing cards in three sizes plus a card back (also used by Three Thirteen, whose special
    cards are its wild cards)."""
    card = lambda w, h, ink, font, paper='#F7F3EA': {'shape': 'rect', 'width': w, 'height': h, 'color': paper, 'border_color': '#2A3247', 'text_color': ink, 'font_size': font}
    types = {}
    for size, (w, h, font) in {'card': (60, 84, 22), 'mid': (60, 84, 22), 'mini': (40, 56, 15)}.items():
        types[f'{size}_red'] = card(w, h, '#D7263D', font)
        types[f'{size}_black'] = card(w, h, '#141821', font)
        types[f'{size}_{special}'] = card(w, h, special_ink, font, special_paper)
    types['back'] = {'shape': 'rect', 'width': 60, 'height': 84, 'color': '#8c2b2b', 'border_color': '#EEF0F5', 'text_color': '#EEF0F5', 'font_size': 20}
    return types


def specification():
    server = (DEST / f'{KIND}.server.js').read_text()
    shared = server[server.index('// ---- shared rules'):server.index('// ---- end shared rules ----')]
    assets = card_assets()
    types = card_piece_types()
    for seat, color in enumerate(SEAT_HEX):
        types[f'owner{seat}'] = {'shape': 'circle', 'width': 14, 'height': 14, 'color': color, 'border_color': BG}
    return {'format': 'buildplay-ui', 'version': 1, 'viewport': {'width': 600, 'height': 1060},
            'motion': {'move_ms': 350, 'turn_pause_ms': 600},
            'assets': assets,
            'boards': [
                {'id': 'hud', 'kind': 'zone', 'x': 0, 'y': 0, 'width': 600, 'height': 100, 'color': BG, 'line_color': BG},
                {'id': 'table', 'kind': 'zone', 'x': 0, 'y': 100, 'width': 600, 'height': 500, 'color': '#2a1f3d', 'line_color': '#2a1f3d'},
                {'id': 'hand', 'kind': 'zone', 'x': 0, 'y': 600, 'width': 600, 'height': 460, 'color': BG, 'line_color': BG}],
            'piece_types': types,
            'strings': strings(),
            'ui_code': 'const SOURCE_STRINGS=' + json.dumps(strings(), ensure_ascii=False) + ';\n' + shared + '\n' + (DEST / f'{KIND}.ui.js').read_text()}


INK = {'D': '#D7263D', 'H': '#D7263D', 'C': '#141821', 'S': '#141821'}


def mini(card, x, y):
    color = '#7B3FE4' if card == 'XX' else INK[card[1]]
    return f'<rect x="{x}" y="{y}" width="26" height="36" rx="3" fill="#F7F3EA"/><rect x="{x + 4}" y="{y + 4}" width="18" height="6" fill="{color}"/>'


def table_svg(view):
    p = ['<rect width="600" height="500" fill="#2a1f3d"/>', '<rect x="30" y="40" width="60" height="84" rx="5" fill="#8c2b2b"/>']
    for i, meld in enumerate(view['melds'][:12]):
        p.append(f'<circle cx="{14 + (i % 2) * 290}" cy="{168 + (i // 2) * 42}" r="6" fill="{SEAT_HEX[meld["owner"]]}"/>')
        for j, c in enumerate(meld['cards']):
            p.append(mini(c, 26 + (i % 2) * 290 + j * 16, 150 + (i // 2) * 42))
    for i, c in enumerate((view['my_hand'] or [])[:20]):
        p.append(mini(c, 20 + i * 28, 455))
    return ''.join(p)


def illustration(view, caption):
    return {'caption': caption, 'svg': SVG.format('0 0 600 500') + table_svg(view) + '</svg>'}


def cover_svg():
    groups = [['7H', '7S', '7D'], ['9C', 'TC', 'JC', 'QC'], ['KS', 'KH', 'XX']]
    body = ''
    for i, group in enumerate(groups):
        for j, c in enumerate(group):
            color = '#7B3FE4' if c == 'XX' else INK[c[1]]
            x, y = 330 + j * 130, 150 + i * 220
            body += f'<rect x="{x}" y="{y}" width="150" height="200" rx="14" fill="#F7F3EA" stroke="#10141F" stroke-width="4"/><rect x="{x + 20}" y="{y + 20}" width="110" height="30" fill="{color}"/>'
    return SVG.format('0 0 1600 900') + '<rect width="1600" height="900" fill="#2a1f3d"/>' + body + '</svg>'


def players(n=2):
    return [{'id': f'u{i + 1}', 'kind': 'human', 'display_name': name, 'picture_url': '', 'max_loss': 0, 'active': True}
            for i, name in enumerate(['Alice', 'Bob', 'Cara', 'Dan', 'Eve'][:n])]


def play(logic, seed):
    ctx = {'players': players(), 'pot': 0, 'move_count': 0}
    result = logic.call('newMatch', ctx=ctx, seed=seed)
    steps = []
    for i in range(8000):
        ctx['move_count'] = i
        state, pid, s = result['state'], result['turn'][0], seed * 10000 + i
        move = logic.call('computerMove', state, pid, ctx=ctx, seed=s)
        result = logic.call('applyMove', state, pid, move, ctx=ctx, seed=s)
        steps.append((copy.deepcopy(ctx), state, pid, move, result, s))
        if result['turn'] is None:
            return steps
    raise RuntimeError('Carioca did not finish')


def package():
    code = (DEST / f'{KIND}.server.js').read_text()
    game_schemas = schemas()
    logic = GameLogic(code, game_schemas=game_schemas)
    steps = play(logic, 4)
    first = lambda pred: next(s for s in steps if pred(s))
    selected = [('initial', 'The first draw of the match', steps[0]),
                ('intermediate', 'A contract is put down', first(lambda s: 'meld' in s[3])),
                ('intermediate', 'A card is added to a trio or escalera on the table', first(lambda s: 'add' in s[3])),
                ('intermediate', 'A player goes out and the round is scored', first(lambda s: s[4]['state']['round'] > s[1]['round'])),
                ('terminal', 'After seven rounds the lowest total wins', steps[-1])]
    cases = []
    for kind, label, (cctx, state, pid, move, after, seed) in selected:
        other = next(p['id'] for p in cctx['players'] if p['id'] != pid)
        before = [logic.call('viewFor', state, who, ctx=cctx, seed=seed) for who in (pid, other)]
        nctx = {**cctx, 'move_count': cctx['move_count'] + 1}
        after_views = [logic.call('viewFor', after['state'], who, ctx=nctx, seed=seed) for who in (pid, other)]
        case = {'name': label, 'description': RULES[0], 'kind': kind, 'ctx': {**cctx, 'seed': seed}, 'state': state,
                'view_of_mover': before[0], 'view_of_other': before[1], 'player_id': pid, 'other_player_id': other, 'move': move,
                'expected_state': after['state'], 'expected_turn': after['turn'],
                'expected_view_of_mover': after_views[0], 'expected_view_of_other': after_views[1],
                'images': [illustration(v, c) for v, c in zip(before + after_views, ['Before: mover', 'Before: other player', 'After: mover', 'After: other player'])]}
        if 'payouts' in after:
            case['expected_payouts'] = after['payouts']
        if 'outcome' in after:
            case['expected_outcome'] = after['outcome']
        cases.append(case)
    payload = {'name': NAMES[0], 'alternative_names': reviewed_names(NAMES[0]), 'description': DESCRIPTIONS[0],
            'allowed_player_counts': [2, 3, 4, 5], 'all_state_public': False,
            'server_code': code, 'declarative_ui': specification(),
            'game_addition_request_id_and_secret': f'example-only-declarative-{KIND}-replace-before-publishing',
            'rules': RULES[0], 'ui_instructions': UI_RULES[0],
            'tutorial': {'text': RULES[0], 'html': '<meta name="viewport" content="width=device-width,initial-scale=1"><p>' + html.escape(RULES[0]) + '</p>'},
            'images': [{'caption': 'Cover', 'svg': cover_svg()}, cases[1]['images'][2], cases[2]['images'][2], {**cases[-1]['images'][2], 'caption': 'The end'}],
            'unit_tests': {**{key + '_schema': value for key, value in game_schemas.items()}, 'cases': cases},
            'translations': {locale: {'display_name': NAMES[i], 'short_description': DESCRIPTIONS[i],
                                      'game_logic_rules': RULES[i], 'game_ui_rules': UI_RULES[i],
                                      'tutorial_strings': {RULES[0]: RULES[i]}, 'client_strings': strings(i)}
                             for i, locale in enumerate(LOCALES) if i}}
    return include_reviewed_walkthrough(payload, DEST / f'{KIND}.json')


def main():
    payload = package()
    target = DEST / f'{KIND}.json'
    target.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + '\n')
    print(f'{target.name}: {len(json.dumps(payload).encode())} bytes')


if __name__ == '__main__':
    main()
