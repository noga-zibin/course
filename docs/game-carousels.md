# Portal game carousels

Published game records store a `category` and a numeric `popularity_score`
between 0 and 100. BuildPlay sorts each standing category by descending score.
Equal scores sort by game name and then by ID. The
[source list](../game_carousels.json) defines the backend taxonomy.
[Firestore settings](app-content.md#discovery) control row visibility, grouping, titles and order.

New Games shows up to five games published in the past seven days, newest first.
Popular Games ranks available games by the number of different accounts that
made a move during the past seven days. Choose a standing category when
submitting a game. Older records missing a category appear in Miscellaneous.

Use `GET /v2/games/carousels` to find category IDs and
`GET /v2/games/carousels/{category}` to check current placement. Update a
published game's category or score with the
[game metadata API](agent-game-import.md#updating-a-game). Prefer comparable
play counts, active players, or tournaments when estimating relative popularity.

The one-time backfill assigned progressively lower decimal scores to each
existing category in its previous order. It saved placements in Firestore
without rewriting playable packages or creating game versions.
