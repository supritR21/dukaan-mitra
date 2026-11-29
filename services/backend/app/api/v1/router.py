from fastapi import APIRouter
from app.modules.assistant.router import router as assistant_router
from app.modules.catalog.router import router as catalog_router
from app.modules.catalog.inventory_router import router as inventory_router
from app.modules.finance.analytics_router import router as analytics_router
from app.modules.finance.router import router as finance_router
from app.modules.forecasting.router import router as forecasting_router
from app.modules.optimization.router import router as optimization_router
from app.modules.notifications.router import router as notifications_router
from app.modules.parties.router import router as parties_router
from app.modules.purchases.router import router as purchases_router
from app.modules.sales.router import router as sales_router
from app.modules.sales.imports_router import router as imports_router
from app.modules.shops.router import router as shops_router

router = APIRouter(prefix="/api/v1")
router.include_router(shops_router)
router.include_router(catalog_router)
router.include_router(parties_router)
router.include_router(inventory_router)
router.include_router(sales_router)
router.include_router(imports_router)
router.include_router(finance_router)
router.include_router(purchases_router)
router.include_router(analytics_router)
router.include_router(forecasting_router)
router.include_router(optimization_router)
router.include_router(notifications_router)
router.include_router(assistant_router)


@router.get("/status", tags=["system"])
async def status() -> dict[str, str]:
    return {"application": "DukaanMitra", "phase": "testing-and-security"}
