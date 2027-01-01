"""
Generadores de secciones departamentales para la propuesta económica (Parte 2).

Re-exporta las tres implementaciones concretas de BaseGenerator.
"""

from data.pipelines.rfp_response.generators.base import BaseGenerator
from data.pipelines.rfp_response.generators.revenue_generator import RevenueGenerator
from data.pipelines.rfp_response.generators.clinical_generator import ClinicalGenerator
from data.pipelines.rfp_response.generators.compliance_generator import ComplianceGenerator

__all__ = [
    "BaseGenerator",
    "RevenueGenerator",
    "ClinicalGenerator",
    "ComplianceGenerator",
]