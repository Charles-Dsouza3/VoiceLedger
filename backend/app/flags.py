from dataclasses import asdict, dataclass


@dataclass
class Flag:
    """A warning shown to the person who approves the order.

    level "red"    = must be fixed before the order can be confirmed
    level "yellow" = please look at it; can be acknowledged
    """

    level: str
    code: str
    message: str
    item_index: int | None = None     # which spoken item (position in the extraction)
    candidates: list[dict] | None = None
    spoken: dict | None = None

    def to_dict(self) -> dict:
        return {k: v for k, v in asdict(self).items() if v is not None}
