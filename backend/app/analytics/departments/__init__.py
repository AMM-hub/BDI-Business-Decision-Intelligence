"""Pluggable department diagnostic packs registered in the core DepartmentRegistry."""

from backend.app.analytics.base_department import DepartmentRegistry
from backend.app.analytics.departments.finance_pack import FinanceDepartmentPack
from backend.app.analytics.departments.hr_capacity_pack import HrCapacityDepartmentPack
from backend.app.analytics.departments.it_infra_pack import ItInfraDepartmentPack
from backend.app.analytics.departments.legal_compliance_pack import LegalComplianceDepartmentPack
from backend.app.analytics.departments.marketing_pack import MarketingDepartmentPack
from backend.app.analytics.departments.operations_pack import OperationsDepartmentPack
from backend.app.analytics.departments.procurement_pack import ProcurementDepartmentPack
from backend.app.analytics.departments.product_pack import ProductDepartmentPack
from backend.app.analytics.departments.sales_pack import SalesDepartmentPack
from backend.app.analytics.departments.support_pack import SupportDepartmentPack


def create_default_registry() -> DepartmentRegistry:
    """Instantiate the default active 10-department pack registry."""
    registry = DepartmentRegistry()
    registry.register(MarketingDepartmentPack())
    registry.register(SalesDepartmentPack())
    registry.register(SupportDepartmentPack())
    registry.register(FinanceDepartmentPack())
    registry.register(OperationsDepartmentPack())
    registry.register(HrCapacityDepartmentPack())
    registry.register(ProductDepartmentPack())
    registry.register(ItInfraDepartmentPack())
    registry.register(ProcurementDepartmentPack())
    registry.register(LegalComplianceDepartmentPack())
    return registry
