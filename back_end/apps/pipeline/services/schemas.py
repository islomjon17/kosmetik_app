from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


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
