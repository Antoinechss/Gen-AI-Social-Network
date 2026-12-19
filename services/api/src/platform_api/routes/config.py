from fastapi import APIRouter, Depends

from platform_api import schemas
from platform_api.context import ServicesDep, limit_by_ip

router = APIRouter()


@router.get("/config", dependencies=[Depends(limit_by_ip("config"))])
async def get_config(services: ServicesDep) -> schemas.AppConfig:
    return schemas.AppConfig(
        sharing_enabled=services.settings.sharing_enabled,
        vision_enabled=services.settings.vision_backend == "remote",
    )
