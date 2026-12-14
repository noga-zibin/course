# Portal game carousels

[game_carousels.json](../game_carousels.json) is the display order for the public
Portal carousels. The order of the rows and of the entries within each row
matters. Use IDs as the keys and current catalog names as the labels for
reviewers. A game appears in one public category at a time. New Games shows
up to five games created in the past seven days, newest first. Popular Games,
right below it, shows up to ten games ranked by how many different accounts
made a move in them in the past seven days; it is hidden until there is play. The ranking
is part of the catalog snapshot, so it follows the same refresh interval. The chat game picker fills up to twelve slots with
eligible favorites first, then uses the same seven-day ranking to fill any
remaining slots. The popular games API offers the full ranking so the picker can
page past favorites and games without multiplayer support. All other games appear
in their assigned categories. Unassigned games appear
alphabetically at the end of Miscellaneous, the last row. The Portal hides
New Games when the window is empty.

Rank new titles against their neighbors using online play where available.
Prefer comparable plays, active players, or tournaments on the same platform
and in the same time window. For titles with limited data, use public releases
of the same game or gaming family and documented reach as rough signals. Keep
close calls stable. The initial ordering used online reach and editorial
estimates for smaller titles.

The December 2, 2026 review assigned all 764 published games to a home row.
Ordering within categories uses Board Game Arena's recent-play counts for
matching titles and clearly identified editions of the same game, and Lichess
weekly player counts for its chess variants. BuildPlay match starts and
documented online reach help place titles with sparse external numbers. The
order for games without comparable activity data is an editorial estimate.

- [Board Game Arena game catalog](https://en.boardgamearena.com/gamelist)
- [Board Game Arena 2025 plays and tournaments](https://en.boardgamearena.com/news?id=1025)
- [Lichess weekly ratings and activity](https://lichess.org/stat/rating/distribution/chess960)
- [Chess.com game database](https://www.chess.com/news/view/announcing-chesscom-games-database)
- [CardGames.io catalog](https://cardgames.io/)
- [Dominion on Steam](https://store.steampowered.com/app/1131620/Dominion/)
- [UNO app reach](https://play.google.com/store/apps/details?id=com.matteljv.uno)
- [Ludo and Snakes and Ladders app reach](https://play.google.com/store/apps/details?id=com.ludo.king)
- [Carrom Pool app reach](https://play.google.com/store/apps/details?id=com.miniclip.carrom)
- [Dominos Online Jogatina game modes and install range](https://play.google.com/store/apps/details/?id=air.com.jogatina.domino.android)
- [Codenames Online audience](https://www.codenamesgame.com/play-online)

Keep Chess, Backgammon, and Connect Four in the first three Classical Board
Games positions. When several games serve a recognizable audience and would
be hard to discover in the existing rows, consider adding a category before
Miscellaneous. Compare the full published catalog with the manifest before
pushing an update. The BuildPlay VM runs the weekly review every Monday at
09:00 UTC. It compares the live catalog with the manifest on `main` and writes
the review prompt and uncategorized titles to a single GitHub issue. The
scheduled command is `python3 catalog-carousel-review.py --publish`.

The Portal loads the list of categories first and fetches each row from
`/v2/games/carousels/{category}` as it approaches the viewport. It fetches
more games in batches of ten as the player scrolls horizontally. Its VM
keeps playable game summaries and ordered carousel IDs in memory. Writes
that change live game records invalidate the local snapshot. The VM warms the
catalog at startup and refreshes it in the background after 15 minutes on the
next request. Recently played uses the same summaries and pages the signed-in
player's own game IDs.
