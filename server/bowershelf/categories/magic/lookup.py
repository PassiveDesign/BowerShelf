"""What Scryfall says about one printing."""

from typing import Any

from bowershelf.lookups.scryfall import Card

_TEXT = 500
_COLOURS = "WUBRG"
_FACES = 10


def _present(values: dict[str, Any]) -> dict[str, Any]:
    return {name: value for name, value in values.items() if value not in (None, "", [])}


def details(card: Card) -> dict[str, Any]:
    faces = [
        _present(
            {
                "name": face.name[:_TEXT],
                "mana_cost": face.mana_cost[:_TEXT],
                "type_line": face.type_line[:_TEXT],
            }
        )
        for face in card.faces[:_FACES]
    ]
    return _present(
        {
            "set_code": card.set[:_TEXT].lower(),
            "set_name": card.set_name[:_TEXT],
            "collector_number": card.collector_number[:_TEXT],
            "rarity": card.rarity[:_TEXT],
            "mana_cost": card.mana_cost[:_TEXT],
            "type_line": card.type_line[:_TEXT],
            "colours": [colour for colour in _COLOURS if colour in card.colours],
            "faces": faces,
            "scryfall_id": card.id,
        }
    )
