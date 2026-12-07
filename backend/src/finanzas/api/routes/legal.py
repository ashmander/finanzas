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
    # Revalidate every time: after a version bump, the register page refetches on 409
    # policy_version_outdated and must get the new version, not a cached one.
    response.headers["Cache-Control"] = "no-cache"
    policy = current_data_policy(
        controller_name=settings.data_controller_name,
        controller_contact=settings.data_controller_contact,
    )
    return DataPolicyOut.from_policy(policy)
