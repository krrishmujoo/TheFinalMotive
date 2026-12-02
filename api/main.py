import logging
import os
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from src.recommender import Recommender
from src.llm.anthropic_provider import AnthropicProvider
from src.llm.rule_based_provider import RuleBasedProvider
from src.explanations import GroundedExplanationGenerator
from fastapi.middleware.cors import CORSMiddleware

from api.events import router as events_router
from api.funnel import router as funnel_router
from api.snippet import router as snippet_router
from api.ratings import router as ratings_router
from api.stores import router as stores_router
from src.snippet_service import STORE_ORIGINS
from api.suggestions import router as suggestions_router
from api.recs_performance import router as recs_performance_router

# ============================================================
# FastAPI application
# ============================================================

logger = logging.getLogger("motive.api")

app = FastAPI(
    title="AI Recommender API",
    version="1.0.0",
    description=(
        "Adaptive e-commerce recommendation system using "
        "content-based retrieval, behavioral co-visitation, "
        "learned reranking, intent-aware ranking, and "
        "grounded recommendation explanations."
    ),

)
# Origins allowed to call the API from a browser: Motive's own frontend in
# development, every store's site (the snippet runs there), and any extra
# origins set with MOTIVE_ALLOWED_ORIGINS (comma-separated) when hosting.
DEV_ORIGINS = (
    "http://localhost:5173",
    "http://127.0.0.1:5173",
)
ALLOWED_ORIGINS_ENV = "MOTIVE_ALLOWED_ORIGINS"


def allowed_origins() -> list[str]:
    extra = os.getenv(ALLOWED_ORIGINS_ENV, "")
    origins = [
        *DEV_ORIGINS,
        *(o for site in STORE_ORIGINS.values() for o in site),
        *(o.strip().rstrip("/") for o in extra.split(",") if o.strip()),
    ]
    return list(dict.fromkeys(origins))


app.add_middleware(
    CORSMiddleware,
    allow_origins=allowed_origins(),
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# ============================================================
# Frontend build location (React/Vite output)
# ============================================================

PROJECT_ROOT = Path(__file__).resolve().parent.parent
FRONTEND_DIST = PROJECT_ROOT / "frontend" / "dist"
FRONTEND_INDEX = FRONTEND_DIST / "index.html"

# First path segments that belong to the API and must never
# fall through to the single-page-app fallback.
API_PATH_PREFIXES = {
    "recommend",
    "events",
    "analytics",
    "snippet",
    "snippet.js",
    "stores",
    "health",
    "docs",
    "redoc",
    "openapi.json",
}

INDEX_HEADERS = {"Cache-Control": "no-cache"}


def frontend_is_built() -> bool:
    return FRONTEND_INDEX.is_file()


# ============================================================
# Core services
# ============================================================

class _LazyRecommender:
    """The Retailrocket recommender, loaded on first use (Release-demo).

    Its artifacts take several hundred MB once loaded, more than the hosted
    free plan's 512 MB. Only /recommend and /recommend/intelligent use it; the
    store, snippet and dashboard routes use the small per-store model in
    src.snippet_service. Loading it lazily lets the API start and serve the
    store without ever loading it.
    """

    def __init__(self):
        self._loaded = None

    def __getattr__(self, name):
        if self._loaded is None:
            self._loaded = Recommender()
        return getattr(self._loaded, name)


recommender = _LazyRecommender()

explanation_generator = GroundedExplanationGenerator()


# ============================================================
# Request schemas
# ============================================================

class IntelligentRecommendationRequest(BaseModel):
    user_id: int

    query: str = Field(
        min_length=1
    )

    k: int = Field(
        default=10,
        ge=1,
        le=100
    )


# ============================================================
# Helper
# ============================================================

def recommendations_to_records(
    recommendations
):
    """
    Convert recommendation output into a JSON-safe list.
    """

    # Newer structure:
    # {
    #     "segment": ...,
    #     "recommendations": DataFrame,
    #     ...
    # }

    if isinstance(
        recommendations,
        dict
    ):
        nested = recommendations.get(
            "recommendations",
            []
        )

        if hasattr(
            nested,
            "to_dict"
        ):
            return nested.to_dict(
                orient="records"
            )

        if isinstance(
            nested,
            list
        ):
            return nested

        return []

    # Original pandas DataFrame output

    if hasattr(
        recommendations,
        "to_dict"
    ):
        return recommendations.to_dict(
            orient="records"
        )

    # Already JSON-ready

    if isinstance(
        recommendations,
        list
    ):
        return recommendations

    raise TypeError(
        "Unsupported recommendation "
        f"output type: {type(recommendations)}"
    )


# ============================================================
# Basic routes
# ============================================================

@app.get("/", include_in_schema=False)
def root():
    # Serve the React app when it has been built;
    # otherwise keep the original API status message.
    if frontend_is_built():
        return FileResponse(
            FRONTEND_INDEX,
            headers=INDEX_HEADERS
        )

    # Hosted (render.yaml sets MOTIVE_STORE_URL and MOTIVE_DASHBOARD_URL):
    # this is a backend only, so point visitors at the two sites instead of
    # suggesting a frontend build the free plan couldn't run anyway.
    store_url = os.getenv("MOTIVE_STORE_URL")
    dashboard_url = os.getenv("MOTIVE_DASHBOARD_URL")
    if store_url or dashboard_url:
        return {
            "message": "Motive API is running. This is the backend; open the store or the dashboard.",
            "store": store_url,
            "dashboard": dashboard_url,
            "health": "/health",
        }

    return {
        "message":
            "AI Recommender API is running",
        "frontend":
            "Not built. Run `npm run build` "
            "inside frontend/ to serve the UI here."
    }


app.include_router(events_router)
app.include_router(funnel_router)
app.include_router(snippet_router)
app.include_router(ratings_router)
app.include_router(stores_router)
app.include_router(suggestions_router)
app.include_router(recs_performance_router)


@app.get("/health")
def health():
    return {
        "status": "healthy"
    }


# ============================================================
# Standard recommendation endpoint
# ============================================================

@app.get(
    "/recommend/{user_id}"
)
def recommend(
    user_id: int,
    k: int = 10
):
    if k < 1 or k > 100:
        raise HTTPException(
            status_code=400,
            detail="k must be between 1 and 100"
        )

    try:
        result = recommender.recommend(
            user_id=user_id,
            k=k
        )

        segment = (
            recommender.router
            .get_segment(
                user_id
            )
        )

        records = recommendations_to_records(
            result
        )

        return {
            "user_id": user_id,
            "segment": segment,
            "count": len(records),
            "recommendations": records,
        }

    except HTTPException:
        raise

    except Exception as exc:
        raise HTTPException(
            status_code=500,
            detail=(
                "Recommendation generation "
                f"failed: {exc}"
            )
        ) from exc


# ============================================================
# Intelligent natural-language endpoint
# ============================================================

def parse_request_intent(query: str):
    """(intent, parser name). Claude parses the request when it can; if it
    can't be reached or fails, the rule-based parser takes over, so the
    request still gets ranked instead of failing. Neither picks products."""
    try:
        return AnthropicProvider().parse_intent(query), "claude"
    except Exception as exc:
        logger.warning("Claude unavailable, using the rule-based parser: %s", exc)
        return RuleBasedProvider().parse_intent(query), "rule_based"


@app.post(
    "/recommend/intelligent"
)
def intelligent_recommendation(
    request: IntelligentRecommendationRequest
):
    # 1-2. Parse natural language into a UserIntent: Claude first, the
    # rule-based parser when Claude is unavailable (no key, network, outage).

    intent, intent_parser = parse_request_intent(
        request.query
    )

    # 3. Run ML recommender with evidence

    try:
        result = (
            recommender
            .recommend_with_evidence(
                user_id=request.user_id,
                k=request.k,
                intent=intent
            )
        )

    except Exception as exc:
        raise HTTPException(
            status_code=500,
            detail=(
                "Recommendation generation "
                f"failed: {exc}"
            )
        ) from exc

    # 4. Convert recommendations to JSON-safe records

    recommendations = (
        recommendations_to_records(
            result
        )
    )

    # 5. Evidence

    evidence = result.get(
        "evidence",
        []
    )

    # 6. Grounded explanations

    try:
        explanations = (
            explanation_generator
            .generate(
                evidence,
                intent=intent
            )
        )

    except Exception as exc:
        raise HTTPException(
            status_code=500,
            detail=(
                "Explanation generation "
                f"failed: {exc}"
            )
        ) from exc

    # 7. Final response

    return {
        "user_id":
            request.user_id,

        "query":
            request.query,

        "segment":
            result.get(
                "segment",
                recommender.router
                .get_segment(
                    request.user_id
                )
            ),

        "parsed_intent":
            intent.to_dict(),

        # Which parser read the request: "claude", or "rule_based" when
        # Claude was unavailable.
        "intent_parser":
            intent_parser,

        "recommendations":
            recommendations,

        "evidence":
            evidence,

        "explanations":
            explanations,

        "unverifiable_constraints":
            (
                intent
                .unverifiable_constraints
                or []
            ),
    }


# ============================================================
# React frontend (single-server hosting)
#
# Registered LAST so every API route above matches first.
# ============================================================

if (FRONTEND_DIST / "assets").is_dir():
    app.mount(
        "/assets",
        StaticFiles(
            directory=FRONTEND_DIST / "assets"
        ),
        name="frontend-assets",
    )


@app.get(
    "/{full_path:path}",
    include_in_schema=False
)
def serve_frontend(full_path: str):
    first_segment = full_path.split("/", 1)[0]

    # Unknown API-looking paths get a real 404,
    # never the HTML page.
    if first_segment in API_PATH_PREFIXES:
        raise HTTPException(
            status_code=404,
            detail="Not Found"
        )

    if not frontend_is_built():
        raise HTTPException(
            status_code=404,
            detail=(
                "Frontend not built. Run "
                "`npm run build` inside frontend/."
            )
        )

    # Top-level files from the build (favicon.svg etc.),
    # guarded against path traversal.
    dist_root = FRONTEND_DIST.resolve()
    candidate = (dist_root / full_path).resolve()

    if (
        full_path
        and candidate.is_file()
        and dist_root in candidate.parents
    ):
        return FileResponse(candidate)

    # The frontend routes with #fragments, so only the root serves the
    # page. Any other path is a mistake and gets a real 404.
    if full_path:
        raise HTTPException(
            status_code=404,
            detail="Not Found"
        )

    return FileResponse(
        FRONTEND_INDEX,
        headers=INDEX_HEADERS
    )