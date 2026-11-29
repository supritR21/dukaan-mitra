from app.db.base_model import Base
from app.modules.assistant import models as assistant_models  # noqa: F401
from app.modules.catalog import models as catalog_models  # noqa: F401
from app.modules.finance import models as finance_models  # noqa: F401
from app.modules.forecasting import models as forecasting_models  # noqa: F401
from app.modules.operations import models as operations_models  # noqa: F401
from app.modules.optimization import models as optimization_models  # noqa: F401
from app.modules.notifications import models as notification_models  # noqa: F401
from app.modules.parties import models as parties_models  # noqa: F401
from app.modules.purchases import models as purchase_models  # noqa: F401
from app.modules.sales import models as sales_models  # noqa: F401
from app.modules.shops import models as shop_models  # noqa: F401

__all__ = ["Base"]
