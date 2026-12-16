"""What the AI is allowed to return. Anything else is rejected.

Design rules:
- *_text fields are copied from the transcript, exactly as heard (any script).
- *_roman / *_english fields are plain re-writes (spelling in English letters, translation
  of a time phrase). They are NEVER corrected to a catalogue name: matching happens later in code.
- The AI never multiplies. "2 dozen" is quantity=2, unit="dozen"; code converts to 24 later.
"""
from typing import Literal

from pydantic import BaseModel, field_validator, model_validator

Intent = Literal["create_order", "check_stock", "get_quote", "other"]


class SpokenItem(BaseModel):
    product_text: str                    # as heard, e.g. "तूर डाल"
    product_roman: str | None = None     # same sounds in English letters, e.g. "toor dal"
    quantity: int | None = None          # the number spoken; null if missing or unclear
    quantity_text: str | None = None     # the number words as heard, e.g. "पांच"
    unit: str | None = None              # as heard: packet, bori, peti, dozen ...
    size_text: str | None = None         # size/weight/variant as heard: "5kg", "पांच किलो"

    @field_validator("quantity")
    @classmethod
    def quantity_is_sensible(cls, v):
        if v is not None and not (1 <= v <= 100000):
            raise ValueError("quantity must be between 1 and 100000 (or null)")
        return v

    @model_validator(mode="after")
    def quantity_needs_its_words(self):
        # A number must be traceable to the words that were heard. No number words -> no quantity.
        if self.quantity is not None and not (self.quantity_text or "").strip():
            raise ValueError("quantity is set but quantity_text is empty; use null if no number was heard")
        return self

    @field_validator("product_text")
    @classmethod
    def product_not_blank(cls, v):
        if not v.strip():
            raise ValueError("product_text must not be empty")
        return v.strip()


class Extraction(BaseModel):
    intent: Intent
    customer_text: str | None = None
    customer_roman: str | None = None
    items: list[SpokenItem] = []
    deadline_text: str | None = None      # as heard, e.g. "कल शाम तक"
    deadline_english: str | None = None   # plain English, e.g. "tomorrow evening"
