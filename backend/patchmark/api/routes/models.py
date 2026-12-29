from fastapi import APIRouter

from patchmark.api.dependencies import Injected, Limit, Offset
from patchmark.api.schemas import ModelCreate, ModelRead, PriceCreate, PriceRead, ProviderRead
from patchmark.providers.catalog import PROVIDERS
from patchmark.schemas.common import Page
from patchmark.services import model_configs, system

router = APIRouter(tags=["models"])


@router.get("/providers")
def list_providers(services: Injected) -> list[ProviderRead]:
    with services.sessions() as session:
        credentials = system.worker_report(session, services.settings).details.get(
            "credentials", {}
        )
    return [
        ProviderRead(
            name=info.name,
            display_name=info.display_name,
            is_simulated=info.is_simulated,
            supports_temperature=info.supports_temperature,
            models=None if info.models is None else list(info.models),
            settings=info.setting_choices(),
            credential_env_var=info.credential_env_var,
            credential_set=credentials.get(info.name) if info.credential_env_var else None,
        )
        for info in PROVIDERS.values()
    ]


@router.get("/models")
def list_models(
    services: Injected, archived: bool = False, limit: Limit = 50, offset: Offset = 0
) -> Page[ModelRead]:
    with services.sessions() as session:
        rows, total = model_configs.list_models(
            session, archived=archived, limit=limit, offset=offset
        )
        items = [ModelRead.of(model) for model in rows]
    return Page(items=items, total=total, limit=limit, offset=offset)


@router.post("/models", status_code=201)
def create_model(services: Injected, body: ModelCreate) -> ModelRead:
    values = body.model_dump()
    values["max_output_tokens"] = (
        body.max_output_tokens or services.settings.default_max_output_tokens
    )
    with services.sessions.begin() as session:
        return ModelRead.of(model_configs.create_model(session, **values))


@router.get("/prices")
def list_prices(services: Injected, limit: Limit = 50, offset: Offset = 0) -> Page[PriceRead]:
    """Newest first. A run uses the newest price of its model."""
    with services.sessions() as session:
        rows, total = model_configs.list_prices(session, limit=limit, offset=offset)
        items = [PriceRead.model_validate(price) for price in rows]
    return Page(items=items, total=total, limit=limit, offset=offset)


@router.post("/prices", status_code=201)
def add_price(services: Injected, body: PriceCreate) -> PriceRead:
    with services.sessions.begin() as session:
        return PriceRead.model_validate(model_configs.add_price(session, **body.model_dump()))
