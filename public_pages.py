"""Searchable public pages built from the same published catalog as the player."""

import json
from collections.abc import Iterable
from html import escape
from urllib.parse import quote

from game_platform import i18n
from game_platform.game_catalog import GameCatalog, public_community_paths, public_game_text, public_tournament_path
from game_platform.models import Game
from game_platform.schemas import GameSummaryOut


def game_path(game: Game) -> str:
    return "/game/" + quote(game.game_code or game.id, safe="")


def sitemap(base: str, games: dict[str, Game]) -> str:
    pages = ["/", "/game-index", "/support", "/terms", "/child-safety", "/privacy", "/delete-account"]
    pages.extend(sorted(game_path(game) for game in games.values()))
    pages.extend(sorted(path for game in games.values() if (path := public_tournament_path(game))))
    pages.extend(sorted(path for game in games.values() for path in public_community_paths(game).values()))
    urls = "".join(f"<url><loc>{escape(base + path)}</loc></url>\n" for path in pages)
    return ('<?xml version="1.0" encoding="UTF-8"?>\n'
            '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n' + urls + '</urlset>\n')


def metadata(url: str, title: str, description: str, *, image: str = "", schema: dict | None = None) -> str:
    summary = " ".join(description.split())
    if len(summary) > 200:
        # Keep meaningful snippets in languages that do not use word spaces.
        boundary = summary.rfind(" ", 155, 200)
        summary = summary[:boundary if boundary > 0 else 199] + "…"
    summary = escape(summary)
    tags = [
        f'<title>{escape(title)}</title>',
        f'<link rel="canonical" href="{escape(url)}">',
        f'<meta name="description" content="{summary}">',
        '<meta name="robots" content="max-image-preview:large">',
        '<meta property="og:site_name" content="BuildPlay">',
        '<meta property="og:type" content="website">',
        f'<meta property="og:title" content="{escape(title)}">',
        f'<meta property="og:description" content="{summary}">',
        f'<meta property="og:url" content="{escape(url)}">',
    ]
    if image:
        tags.append(f'<meta property="og:image" content="{escape(image)}">')
    if schema:
        # HTML parsers recognize a closing script tag even inside JSON strings.
        data = json.dumps({"@context": "https://schema.org", "url": url, **schema},
                          ensure_ascii=False).replace("<", r"\u003c")
        tags.append(f'<script type="application/ld+json">{data}</script>')
    return "\n".join(tags)


def game_links(catalog: GameCatalog, ids: Iterable[str]) -> str:
    return "".join(f'<a dir="auto" href="{game_path(game)}">{escape(game.name)}</a>'
                   for game in (catalog.games[key] for key in ids))


def game_document(base: str, game: Game, catalog: GameCatalog, requested: str | None) -> tuple[str, str, str]:
    """Return the language, head and visible content. Never embed a game package or source."""
    card = GameSummaryOut.of(game, include_schemas=False)
    package = game.import_package or {}
    rules = package.get("rules_text")
    versions = {"en": (card.name, card.description, public_game_text(game, rules) if isinstance(rules, str) else "")}
    translations = package.get("translations")
    if isinstance(translations, dict):
        for code in i18n.LOCALE_CODES:
            row = translations.get(code)
            if code == "en" or not isinstance(row, dict):
                continue
            name, description, instructions = (row.get(key) for key in
                                               ("display_name", "short_description", "game_logic_rules"))
            if (isinstance(name, str) and name.strip() and isinstance(description, str) and description.strip()
                    and isinstance(instructions, str) and instructions.strip()):
                versions[code] = (public_game_text(game, name), public_game_text(game, description),
                                  public_game_text(game, instructions))

    locale = requested if requested and requested in versions else "en"
    name, description, instructions = versions[locale]
    direction = i18n.get_locale(locale).direction
    labels = i18n.interface_copy(locale)
    path = game_path(game)
    urls = {code: base + path + ("" if code == "en" else "?lang=" + code) for code in versions}
    title = f"Play {name} Online | BuildPlay" if locale == "en" else f"{name} | BuildPlay"
    image = base + card.cover_url if card.cover_url else ""
    schema = {"@type": "Game", "name": name, "description": description, "inLanguage": locale}
    if image:
        schema["image"] = image
    head = metadata(urls[locale], title, description or title, image=image, schema=schema)
    head += "".join(f'<link rel="alternate" hreflang="{code}" href="{escape(url)}">'
                    for code, url in urls.items())

    cover = (f'<img class="game-cover" src="{escape(card.cover_url)}" alt="" width="144" height="144">'
             if image else "")
    players = ", ".join(map(str, card.allowed_player_counts))
    play = escape(labels.get("Play", "Play"))
    browse = escape(i18n.translate("ui.home.browse", locale))
    language = "" if locale == "en" else "?lang=" + locale
    content = f"""<main id="buildplay-home" data-game-path="{path}" lang="{locale}" dir="{direction}">
  <div class="home-content">
    <nav><a href="/">BuildPlay</a><a href="/game-index{language}">{browse}</a></nav>
    <header>{cover}<div><h1>{escape(name)}</h1>
      <p>{escape(i18n.translate("ui.match.players", locale))} · {players}</p>
      <a class="play" href="#play">{play}</a>
      <a data-daily-puzzle="{escape(game.id)}" hidden></a>
    </div></header>
    <p class="purpose">{escape(description)}</p>"""
    if instructions and instructions.strip() != description.strip():
        content += (f'<section><h2>{escape(labels.get("How to play", "How to play"))}</h2>'
                    f'<p class="rules">{escape(instructions)}</p></section>')
    related = [key for key in catalog.rows.get(game.category or "miscellaneous", ()) if key != game.id][:5]
    if related:
        content += f'<h2>{browse}</h2><nav>{game_links(catalog, related)}</nav>'
    if len(versions) > 1:
        links = "".join(f'<a lang="{code}" hreflang="{code}" href="{escape(url)}">'
                        f'{escape(i18n.get_locale(code).name)}</a>' for code, url in urls.items() if code != locale)
        content += f'<footer>{links}</footer>'
    return locale, head, content + "</div></main>"
