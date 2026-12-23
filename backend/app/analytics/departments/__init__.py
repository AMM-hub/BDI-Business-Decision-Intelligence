"""Pluggable department diagnostic packs registered in the core DepartmentRegistry."""

from backend.app.analytics.base_department import DepartmentRegistry
from backend.app.analytics.departments.marketing_pack import MarketingDepartmentPack
from backend.app.analytics.departments.sales_pack import SalesDepartmentPack
from backend.app.analytics.departments.support_pack import SupportDepartmentPack


def create_default_registry() -> DepartmentRegistry:
    """Instantiate the default active department pack registry."""
    registry = DepartmentRegistry()
    registry.register(MarketingDepartmentPack())
    registry.register(SalesDepartmentPack())
    registry.register(SupportDepartmentPack())
    return registry
