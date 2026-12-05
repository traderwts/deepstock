from fastapi import APIRouter

from . import annual, concepts, daily, merges, search, stocks

api_router = APIRouter()
api_router.include_router(concepts.router, tags=["concepts"])
api_router.include_router(search.router, tags=["search"])
api_router.include_router(stocks.router, tags=["stocks"])
api_router.include_router(merges.router, tags=["merges"])
api_router.include_router(daily.router, tags=["daily"])
api_router.include_router(annual.router, tags=["annual"])