"""Run the shared declarative authoring play-test driver with bounded isolation."""
import json
import sys

from game_platform.agent_import import GameImport
from game_platform.game_traces import RESOLUTIONS
from game_platform.tools.publish_declarative_games import play_trace, publication_configurations


def traces(body):
    for index, (mode, count, seat) in enumerate(publication_configurations(body)):
        for attempt in range(6):
            match, events = play_trace(body, seed=903 + index + 1009 * attempt, mode=mode,
                                       human_seat=seat, num_players=count, stop_after_human_move=True)
            observation = next((event for event in events if event["player_index"] == seat), None)
            if seat is None or observation is not None:
                break
        else:
            raise ValueError(f"{mode} with {count} players did not give seat {seat + 1} a turn.")
        yield {"match": match, "observation": observation, "record": {
            "mode": mode, "config": {"num_players": count,
                                    "resolution": RESOLUTIONS[index % len(RESOLUTIONS)]["label"],
                                    "orientation": "vertical" if index % 2 == 0 else "horizontal",
                                    "human_player_index": seat},
        }}


def main():
    # The subprocess needs only the candidate's content, not its write credential.
    body = GameImport.model_validate({**json.load(sys.stdin),
                                      "game_addition_request_id_and_secret": "validation-placeholder"})
    try:
        print(json.dumps({"traces": list(traces(body))}))
    except Exception as exc:
        print(json.dumps({"error": str(exc)[:8000]}))


if __name__ == "__main__":
    main()
