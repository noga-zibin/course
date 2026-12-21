# Personal agent

Portal shows the companion for guest and registered accounts when
`/storage/capabilities` advertises `personal_agent`. The server needs query
storage and the existing non-root Build Codex login. A local file server
or an older deployment has no companion. No new provider key is required.

## What a turn can do

The header opens an overlay on the current page. The Games card starts
with a discovery question. The device saves consent per account and
server, separately from Build. Account can reset that choice. Only a
submitted message starts model work. Closing the overlay leaves a running
reply available on the next visit. Automatic navigation is limited to
the initiating open dialog.

Portal sends the message, page, current game, visible board and move
schema when available, and a bounded list of favorite IDs. It omits
portable saves, hidden handoff boards, raw rules state, replay boards
and credentials. The host authenticates every request. Tools use the
authenticated player for room membership, inbox and thread feeds,
match lists and projected state, and public player activity. The
sandbox cannot select the caller or run general HTTP requests.

Build leads, specialists and the personal agent read the same public
catalog file and bare Git mirror. Catalog headers come from the
existing warm snapshot. Each runner pins its own mapping and commit.
The host refreshes the mirror at startup, every minute and for
Build requests. The [shared agent reference](agent-reference.md) also
provides public rules, move formats, covers, translations and app settings.
Check the game version before advising on a player's visible board.
No game submission, validation, editing, publication or approval tool
is registered for the companion.

Private turns cannot search the web. A confirmed query starts a fresh
public search with only the reviewed text and no player tools. The two
concurrent slots use Build's paired CPU, memory, task and disk limits.
Each turn has a separate temporary directory, 26 tool calls and a
150-second model deadline. Each account can start 40 turns per hour.

## Persistence and decisions

The account's `personal_agents` document stores up to 18 recent messages,
4,000 characters of notes, pending action and reminder state. The model
summarizes older context before history rolls off. The account deletion
worker removes the document. Request logging excludes these bodies.

The client consumes a single-use proposal before sending a chat, changing
favorites, playing a move or starting a game. The ordinary Portal handlers
perform the action, including local saves, move validation and the chat
outbox. A move also requires the original match and move count. New
multiplayer lobbies are free. Account administration and purchases are
outside the tool set.

Confirmed match reminders use the indexed due time and the in-app inbox.
The worker checks every 30 seconds, skips ended matches and coalesces
missed repeats. There are at most eight reminders per account. The
minimum repeat interval is an hour. Scheduled work runs without a model
session and cannot act on behalf of an absent player.
