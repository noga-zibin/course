# Change BuildPlay without a new release

Use the **default Firestore database of the running backend**. Open
`production_v3_app_content`. Only operators with database write access
should edit it. The fields below are public. Never put secrets, account
data, access rules, scripts or arbitrary links here.

The server loads this collection at startup and watches for edits. Save a
copy of the old field before editing. Check the public responses below,
then reopen Portal online. App refreshes (including returning to the app)
check for changes at most once a minute. Offline clients retain cached
settings and copy. A rejected edit leaves the previous in-memory value in
place. Correct it before deploying again. Restore the previous value to
undo an edit. Avoid deleting documents.

## Left menu

Edit the **portal** document. To show Games first and Matches second,
set the `menu` array to `["games", "matches"]`. Other items follow in
default order. Set `hidden` to `["calls", "leaderboard"]` to remove those
entries, or `[]` to restore them. Use each ID at most once per array.
Keep at least one universally available action visible. The app falls back
to the default menu if every item is hidden.

The default drawer starts with `games`, `build`, `matches`, `chats`. When both
`chats` and `calls` are enabled, current clients put Calls inside Chats and
combine both badges on the drawer row. Keep `calls` in the configuration for
older clients. Challenges & Rankings combines `streak` and `leaderboard`.
The remaining rows are `record`, `notifications`, `store` and `account`.
Trusted users always see Approvals and Analytics in that order
below a divider at the bottom of the drawer. The server retains the
`approvals` menu ID for older clients. Updated clients ignore it in the
scrolling list. Clients ignore unfamiliar IDs. New screens and
actions need client code. Hiding a menu entry leaves other entry points
and API permissions unchanged. Account and role checks always apply.

Check [the portal field in capabilities](https://buildplay.fun/storage/capabilities).

## Discovery

In **portal**, set `showSearch`, `showWelcome`, `showProposal`,
`showFavorites` or `showRecent` to true or false. `carouselPageSize`
controls the number of games per request (4–40, default 10).

The order of the `categories` array sets the order of the rows.
Keep at least one visible. Use `visible: false` to suppress a row.
Keep the existing ID when changing the title. Use `titles` for language
overrides. To add a combined row, insert a map such as

```json
{
  "id": "tabletop",
  "title": "Tabletop",
  "titles": {"es": "De mesa", "fr": "Jeux de table"},
  "sources": ["board", "cards"]
}
```

Choose a unique lowercase ID and up to 32 distinct [source IDs](../game_carousels.json).
Sources come from the backend's game taxonomy. A new grouping needs no app
release. Assigning a new source type to game records requires a backend change.
Verify [the rows](https://buildplay.fun/v2/games/carousels) and append
`/{id}` to inspect a row's games.

## Language

Each **locale-** document (for example `locale-es`) has two maps.

* `messages` uses stable keys such as `ui.action.save`. Edit the value.
* `copy` uses the original app phrase as its key. For example, to rename
  Chats in English, change the value of `Chats` under `copy` in `locale-en`.

Keep the keys and all placeholders such as `{count}` unchanged. Check
[the English catalog](https://buildplay.fun/i18n/en) or substitute another
language. The response fields are `messages` and `interface_copy`. The
[game translation system](game-translation.md) is separate.

Live wording corrections need no build. The English source contract in
`locales/en.json` also identifies API errors. Client code supplies source
phrases and offline fallbacks. `npm ci` in `frontends/portal` and CI restore
the other dictionaries with `python3 tools/restore-copy.py`. A clean checkout
needs network access once to fetch the pinned gzip file, or a copy of
`.offline-copy.gz` with the same SHA-256. Generated dictionaries are ignored.

When code adds or removes strings, update the eight Firestore documents
together with the source. See [the translation guide](i18n.md). CI checks
the pinned snapshot for missing keys, placeholder mismatches and unreferenced
entries. It cannot detect arbitrary later database edits.

## Avatar artwork and inventory

Open **avatars**, then `items`. Locate the stable `id`. Set `enabled` to
false to retire it from selection or sale. Existing owners keep their images.
In **portal**, set the `newStoreItems` array to the IDs that should show
a New badge. An empty list clears all badges.
Shop items have a `name`, a positive integer `price` and a `rarity`.
Keep the ID, kind and file path stable. Leave the size, digest and binary
chunks to the uploader. Keep at least one free user and computer choice.

From a trusted backend checkout named `game_platform` with the production Python environment
and its Firestore credentials, add an image or replace it with the same ID

```sh
python tools/avatar_assets.py --config /opt/game-platform/config.json \
  --kind user --id green-owl green-owl.png
python tools/avatar_assets.py --config /opt/game-platform/config.json \
  --kind shop --id avatar-moon-owl --name "Moon Owl" --price 50 \
  --rarity Uncommon moon-owl.png
```

Use a square PNG, 32–2048 pixels and at most 3 MB. The uploader also
accepts `--kind computer`. It verifies the bytes in
`production_v3_avatar_png` before publishing the index and rejects
concurrent edits. Replacement keeps existing metadata. Check the item's
`/static/avatars/{file}` URL and [shop listings](https://buildplay.fun/store/cosmetics).
The same URL serves updated bytes on revalidation. Local development
without Firestore uses a placeholder icon.

## Refresh the build snapshot

Run this from the parent of a `game_platform` checkout in the backend
Python environment. Omit `--publish` for a read-only check.

```sh
python -m game_platform.tools.publish_copy --config /opt/game-platform/config.json --publish
```

The command compares the live dictionaries with shipped code and writes a
new immutable snapshot only after validation. Confirm the returned digest
matches the SHA-256 downloaded from `/v2/offline-copy/{digest}`. Set
`DIGEST` in `tools/restore-copy.py` to that value, run the restore command,
and commit the new pin with the code. Preserve old versions for rebuilds.
