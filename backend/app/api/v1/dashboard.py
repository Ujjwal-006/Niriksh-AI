from typing import Any

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.db.session import get_db
from app.models.user import User
from app.schemas.domain import DashboardOverviewResponse
from app.services.qa.radar import build_radar_analytics

router = APIRouter(tags=["dashboard"])


@router.get("/dashboard/overview", response_model=DashboardOverviewResponse)
def get_dashboard_overview(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> DashboardOverviewResponse:
    """Return real database metrics, trends, leaderboard, and radar alerts scoped by user role."""
    data = build_radar_analytics(db, current_user)
    return DashboardOverviewResponse(**data)


@router.get("/analytics/radar")
def get_analytics_radar(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict[str, Any]:
    """Return full QA radar analytics including team performance, compliance/FCR trends, and KB gaps."""
    return build_radar_analytics(db, current_user)
