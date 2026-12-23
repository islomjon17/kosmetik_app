from types import UnionType
from typing import Any, Literal, Optional, Union, get_args, get_origin

from pydantic import BaseModel, ConfigDict, Field, model_validator


def _contains_list(annotation: Any) -> bool:
    origin = get_origin(annotation)
    if origin is list:
        return True
    if origin in {Union, UnionType}:
        return any(get_origin(arg) is list for arg in get_args(annotation))
    return False


def _literal_lookup(annotation: Any) -> dict[str, Any]:
    origin = get_origin(annotation)
    if origin is Literal:
        return {str(arg).casefold(): arg for arg in get_args(annotation)}
    if origin in {Union, UnionType}:
        for arg in get_args(annotation):
            if get_origin(arg) is Literal:
                return {str(item).casefold(): item for item in get_args(arg)}
    return {}


class Strict(BaseModel):
    model_config = ConfigDict(extra="ignore")

    @model_validator(mode="before")
    @classmethod
    def _normalize_llm_payload(cls, data: Any) -> Any:
        if not isinstance(data, dict):
            return data
        working = dict(data)
        for field_name, field_info in cls.model_fields.items():
            if field_name not in working:
                continue
            value = working[field_name]
            if value is None:
                if _contains_list(field_info.annotation):
                    working[field_name] = []
                elif field_info.annotation is str and not field_info.is_required():
                    working[field_name] = ""
                continue
            if isinstance(value, str):
                stripped = value.strip()
                literal_map = _literal_lookup(field_info.annotation)
                if literal_map:
                    working[field_name] = literal_map.get(stripped.casefold(), stripped)
                else:
                    working[field_name] = stripped
        return working


Category = Literal["skincare", "makeup", "other", "unknown"]


class Candidate(Strict):
    brand: Optional[str] = None
    name: Optional[str] = None
    variant: Optional[str] = None
    category: Category = "unknown"


class IdentificationResult(Strict):
    is_cosmetic: bool
    brand: Optional[str] = None
    name: Optional[str] = None
    category: Category = "unknown"
    variant: Optional[str] = None
    barcode: Optional[str] = None
    visible_text: str = ""
    confidence: float = Field(ge=0, le=1)
    candidates: list[Candidate] = []


class ExtractedIngredients(Strict):
    found: bool
    ingredients: list[str] = []
    full_inci_text: str = ""


class ExplainedIngredient(Strict):
    inci_name: str
    name_uz: Optional[str] = None
    function: Optional[str] = None
    benefits: Optional[str] = None
    possible_negative_effects: Optional[str] = None


class IngredientExplanation(Strict):
    summary: str
    items: list[ExplainedIngredient]


class ExtractedReview(Strict):
    text: str = Field(min_length=1)
    author: Optional[str] = None
    rating: Optional[float] = None
    date: Optional[str] = None
    language: Literal["uz", "ru", "en", "other"] = "other"
    sentiment: Literal["positive", "negative", "neutral"]
    product_match: bool


class ExtractedReviews(Strict):
    reviews: list[ExtractedReview] = []


class ReviewSummary(Strict):
    summary: str


class ExtractedOffer(Strict):
    product_title: str
    price: float = Field(gt=0)
    currency: Literal["UZS", "USD", "RUB", "other"]
    seller_name: Optional[str] = None
    in_stock: Optional[bool] = None
    variant_text: Optional[str] = None


class ExtractedOffers(Strict):
    offers: list[ExtractedOffer] = []


class OfferMatch(Strict):
    match: Literal["exact", "variant_mismatch", "different_product"]
    reason: str = ""


class SearchResult(BaseModel):
    title: str
    url: str
    snippet: str = ""
    source: str = ""
