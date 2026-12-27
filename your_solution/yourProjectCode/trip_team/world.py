"""Read-only access to the task data and scenarios."""
import json
from pathlib import Path
from typing import Any

REPO = Path(__file__).resolve().parents[3]
PACK = REPO / "instructions_and_data"


def read_json(path: Path) -> Any:
    """Return the parsed content of a UTF-8 JSON file."""
    return json.loads(Path(path).read_text(encoding="utf-8"))


class World:
    """The travel data: the rules, and the transport, hotels and activities by id."""

    def __init__(self) -> None:
        data = PACK / "data"
        self.rules = read_json(data / "rules.json")
        self.transport = {item["id"]: item for item in read_json(data / "transport.json")}
        self.hotels = {item["id"]: item for item in read_json(data / "hotels.json")}
        self.activities = {item["id"]: item for item in read_json(data / "activities.json")}


def load_scenario(scenario_id: str) -> dict:
    """Return one scenario, for example load_scenario("s2")."""
    return read_json(PACK / "scenarios" / f"{scenario_id}.json")
