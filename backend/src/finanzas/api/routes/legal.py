"""Public legal documents (spec 004 US4). The only public endpoint besides health and auth."""

from fastapi import APIRouter, Response

from finanzas.api.deps import SettingsDep
from finanzas.api.schemas import DataPolicyOut
from finanzas.application.data_policy import current_data_policy

router = APIRouter(tags=["legal"])


@router.get(
    "/legal/data-policy",
    summary="Política de Tratamiento de Datos vigente (pública)",
)
def data_policy(response: Response, settings: SettingsDep) -> DataPolicyOut:
    response.headers["Cache-Control"] = "public, max-age=300"
    policy = current_data_policy(
        controller_name=settings.data_controller_name,
        controller_contact=settings.data_controller_contact,
    )
    return DataPolicyOut.from_policy(policy)
