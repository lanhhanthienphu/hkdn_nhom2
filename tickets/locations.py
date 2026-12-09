import json
from functools import lru_cache
from pathlib import Path


@lru_cache(maxsize=1)
def load_locations():
    path = Path(__file__).resolve().parent / "data" / "locations.json"
    with path.open(encoding="utf-8-sig") as file:
        return json.load(file)


def get_building_choices():
    data = load_locations()
    campuses = {item["id"]: item for item in data["campuses"]}

    buildings = sorted(
        data["buildings"],
        key=lambda item: (
            campuses[item["campus_id"]]["code"],
            item["code"],
        ),
    )

    return [("", "Chọn tòa nhà")] + [
        (
            str(building["id"]),
            f'{campuses[building["campus_id"]]["name"]} · '
            f'{building["name"]}',
        )
        for building in buildings
    ]


def get_room_choices(building_id):
    return [("", "Chọn phòng học")] + [
        (str(room["id"]), f'{room["code"]} · {room["name"]}')
        for room in load_locations()["rooms"]
        if str(room["building_id"]) == str(building_id)
    ]


def format_location(building_id, room_id):
    data = load_locations()

    building = next(
        (
            item for item in data["buildings"]
            if str(item["id"]) == str(building_id)
        ),
        None,
    )
    room = next(
        (
            item for item in data["rooms"]
            if str(item["id"]) == str(room_id)
        ),
        None,
    )

    if building is None or room is None:
        raise ValueError("Tòa nhà hoặc phòng học không hợp lệ.")

    if room["building_id"] != building["id"]:
        raise ValueError("Phòng học không thuộc tòa nhà đã chọn.")

    campus = next(
        item for item in data["campuses"]
        if item["id"] == building["campus_id"]
    )

    return f'{campus["name"]} · {building["name"]} · {room["code"]}'