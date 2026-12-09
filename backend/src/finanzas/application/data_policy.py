"""Política de Tratamiento de Datos: única fuente de texto y versión (spec 004 FR-016, FR-017;
data-model.md › DataPolicy.version, DataPolicy.effective_date, DataPolicy.controller,
DataPolicy.processors, DataPolicy.sections).

Cambios de fondo (finalidades, datos, encargados, países, retención) suben
CURRENT_POLICY_VERSION: los registros nuevos deben aceptar la versión vigente. Correcciones de
redacción pueden hacerse sin subirla. El texto sigue ADR 0005; no es asesoría legal.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

CURRENT_POLICY_VERSION = "1.1"
EFFECTIVE_DATE = date(2026, 12, 8)


@dataclass(frozen=True, slots=True)
class Controller:
    name: str
    contact: str


@dataclass(frozen=True, slots=True)
class Processor:
    name: str
    purpose: str
    country: str


@dataclass(frozen=True, slots=True)
class Section:
    id: str
    title: str
    paragraphs: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class DataPolicy:
    version: str
    effective_date: date
    controller: Controller
    processors: tuple[Processor, ...]
    sections: tuple[Section, ...]


PROCESSORS = (
    Processor(
        "Google Cloud",
        "Alojamiento de la aplicación, copias de seguridad y registros",
        "Estados Unidos",
    ),
    Processor("Neon", "Base de datos", "Estados Unidos"),
    Processor("OpenAI", "Transcripción e interpretación de las notas de voz", "Estados Unidos"),
    Processor(
        "Arize AX",
        "Trazas técnicas para diagnosticar errores, sin datos financieros, sin tu email y sin "
        "tu identificador de usuario",
        "Estados Unidos",
    ),
)


def _sections(controller: Controller) -> tuple[Section, ...]:
    return (
        Section(
            "responsable",
            "Responsable del tratamiento",
            (
                f"{controller.name} es responsable del tratamiento de tus datos personales en "
                "esta aplicación de finanzas personales.",
                "Contacto para cualquier consulta o reclamo sobre tus datos: "
                f"{controller.contact}.",
            ),
        ),
        Section(
            "finalidades",
            "Para qué usamos tus datos",
            (
                "Crear y proteger tu cuenta, e iniciar tu sesión.",
                "Registrar tus cuentas, ingresos, gastos y transferencias, y calcular tus saldos "
                "e historial.",
                "Interpretar tus notas de voz para proponerte un movimiento que tú confirmas.",
                "Diagnosticar errores y mantener la seguridad del servicio.",
                "No vendemos tus datos ni los usamos para publicidad.",
            ),
        ),
        Section(
            "datos",
            "Qué datos tratamos",
            (
                "Tu email, una huella (hash) de tu contraseña —nunca la contraseña— y tu zona "
                "horaria.",
                "Los datos financieros que registras: cuentas, montos, fechas, categorías y "
                "descripciones.",
                "Registros técnicos de uso (operación, hora, resultado y un identificador interno "
                "de usuario), sin montos, descripciones, nombres de cuenta ni tu email.",
            ),
        ),
        Section(
            "voz",
            "Notas de voz",
            (
                "El audio de tus notas de voz se envía para transcribirlo y no se guarda: se "
                "descarta apenas se transcribe. La transcripción tampoco se guarda.",
                "Tu voz no se usa para identificarte. Solo se conserva el movimiento que tú "
                "confirmas.",
            ),
        ),
        Section(
            "derechos",
            "Tus derechos",
            (
                "Puedes conocer, actualizar, rectificar y suprimir tus datos, pedir prueba de esta "
                "autorización y revocarla (Ley 1581 de 2012).",
                f"Escríbenos a {controller.contact}. Respondemos consultas en máximo 10 días "
                "hábiles y reclamos en máximo 15 días hábiles.",
                "Puedes pedir una copia de tus datos o la eliminación de tu cuenta con todos sus "
                "datos. Si no quedas conforme, puedes acudir a la Superintendencia de Industria y "
                "Comercio.",
            ),
        ),
        Section(
            "encargados",
            "Quién procesa tus datos por nosotros",
            (
                "Estos proveedores procesan datos por cuenta nuestra y solo para prestar el "
                "servicio:",
                *(f"{p.name} ({p.country}): {p.purpose}." for p in PROCESSORS),
                "Google Cloud, Neon y OpenAI lo hacen bajo sus acuerdos de tratamiento de datos.",
                "Arize AX no tiene un acuerdo de tratamiento de datos con nosotros. Solo recibe "
                "datos técnicos de funcionamiento: tiempos, rutas, resultados y códigos de error, "
                "consultas a la base de datos sin sus valores, el tipo de navegador y métricas de "
                "las notas de voz (duración, tamaño, número de palabras, modelo usado y qué "
                "campos corregiste, sin su contenido). Nunca recibe tu email, tu identificador de "
                "usuario, montos, descripciones, nombres de cuentas ni el texto de tus notas.",
                "Cada operación lleva un código de referencia aleatorio que solo nosotros podemos "
                "relacionar con tu cuenta, para atender tus reportes de errores. Al aceptar esta "
                "política nos das tu autorización expresa para ese envío a Estados Unidos.",
            ),
        ),
        Section(
            "retencion",
            "Cuánto tiempo los conservamos",
            (
                "Tus datos de cuenta y financieros se conservan mientras tengas la cuenta; al "
                "eliminarla se borran.",
                "Los registros técnicos se conservan 90 días y las trazas, 15 días. Las copias de "
                "seguridad, 35 días.",
            ),
        ),
        Section(
            "seguridad",
            "Cómo los protegemos",
            (
                "Conexión cifrada (HTTPS), datos cifrados en reposo por los proveedores, sesiones "
                "que puedes cerrar y acceso solo a tus propios datos.",
            ),
        ),
        Section(
            "cambios",
            "Cambios a esta política",
            (
                "Si cambiamos esta política de forma relevante publicaremos una nueva versión con "
                "su fecha de vigencia.",
            ),
        ),
    )


def current_data_policy(*, controller_name: str, controller_contact: str) -> DataPolicy:
    """The current policy, with the controller injected from configuration (not in the repo)."""
    controller = Controller(controller_name, controller_contact)
    return DataPolicy(
        version=CURRENT_POLICY_VERSION,
        effective_date=EFFECTIVE_DATE,
        controller=controller,
        processors=PROCESSORS,
        sections=_sections(controller),
    )
