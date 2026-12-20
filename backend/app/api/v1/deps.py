from fastapi import Depends

from app.core.security import rate_limit, require_api_key

protected = [Depends(require_api_key), Depends(rate_limit)]
