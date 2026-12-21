"""Pharmacy API under ``/api/v1/pharmacy`` (tech spec #86 §Contracts, routes): one router file per
area, all registered here in F-14-T1 so each later task fills only its own file."""

from fastapi import APIRouter

from app.modules.pharmacy.routes import adjustments, payments, purchases, returns, stock, suppliers

router = APIRouter(prefix="/pharmacy", tags=["pharmacy"])
for _area in (purchases, returns, payments, adjustments, stock, suppliers):
    router.include_router(_area.router)
