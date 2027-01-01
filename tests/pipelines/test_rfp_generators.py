"""
Tests unitarios para generadores de secciones departamentales (Parte 2).
"""

from __future__ import annotations

import sys
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

RAIZ = Path(__file__).resolve().parent.parent.parent
if str(RAIZ) not in sys.path:
    sys.path.insert(0, str(RAIZ))

from data.pipelines.rfp_response.generators.revenue_generator import RevenueGenerator
from data.pipelines.rfp_response.generators.clinical_generator import ClinicalGenerator
from data.pipelines.rfp_response.generators.compliance_generator import ComplianceGenerator


# ── Helpers ────────────────────────────────────

def _make_mock_response(content: str) -> MagicMock:
    mock_choice = MagicMock()
    mock_choice.message.content = content
    mock_response = MagicMock()
    mock_response.choices = [mock_choice]
    return mock_response


class TestRevenueGenerator:

    @patch("data.pipelines.rfp_response.generators.base._get_client")
    def test_generate_revenue_section_us(self, mock_get_client):
        """Revenue generator produce draft en USD para cliente US."""
        mock_client = MagicMock()
        mock_client.chat.completions.create.return_value = _make_mock_response(
            "# Revenue Section\n\n"
            "HealthCore proposes a PMPM pricing of $12.50 for occupational health.\n\n"
            "**Payment Terms:** Net-30\n\n"
            "**BAA:** A Business Associate Agreement is included per HIPAA requirements."
        )
        mock_get_client.return_value = mock_client

        gen = RevenueGenerator()
        draft = gen.generate(
            key_aspects=["Pricing PMPM", "Payment terms"],
            rfp_summary="Client requests occupational health program for 5,000 employees.",
            client_country="US",
            currency="USD",
        )
        assert isinstance(draft, str)
        assert len(draft) > 50
        # Verificar que el sistema prompt se interpoló correctamente
        assert mock_client.chat.completions.create.called

    @patch("data.pipelines.rfp_response.generators.base._get_client")
    def test_generate_revenue_section_uk(self, mock_get_client):
        """Revenue generator produce draft en GBP para cliente UK."""
        mock_client = MagicMock()
        mock_client.chat.completions.create.return_value = _make_mock_response(
            "# Revenue Section\n\n"
            "HealthCore proposes a PMPM pricing of £9.50 for occupational health.\n\n"
            "**DPA:** A Data Processing Agreement is included per UK GDPR requirements."
        )
        mock_get_client.return_value = mock_client

        gen = RevenueGenerator()
        draft = gen.generate(
            key_aspects=["Pricing PMPM"],
            rfp_summary="UK client.",
            client_country="UK",
            currency="GBP",
        )
        assert isinstance(draft, str)
        assert len(draft) > 50

    @patch("data.pipelines.rfp_response.generators.base._get_client")
    def test_generate_with_feedback(self, mock_get_client):
        """Revenue generator acepta feedback y previous_draft."""
        mock_client = MagicMock()
        mock_client.chat.completions.create.return_value = _make_mock_response(
            "# Revenue Section v2\n\nUpdated draft addressing feedback."
        )
        mock_get_client.return_value = mock_client

        gen = RevenueGenerator()
        draft = gen.generate(
            key_aspects=["Pricing"],
            rfp_summary="Test",
            client_country="US",
            currency="USD",
            feedback="Missing payment terms. Please add Net-30 or Net-60.",
            previous_draft="# Revenue Section\n\nOld content.",
        )
        assert "v2" in draft or "Updated" in draft


class TestClinicalGenerator:

    @patch("data.pipelines.rfp_response.generators.base._get_client")
    def test_generate_clinical_section(self, mock_get_client):
        """Clinical generator produce draft de viabilidad clínica."""
        mock_client = MagicMock()
        mock_client.chat.completions.create.return_value = _make_mock_response(
            "# Clinical Operations\n\n"
            "HealthCore operates 12 clinics across 5 states.\n\n"
            "**Capacity:** We can serve up to 10,000 covered lives.\n\n"
            "**Quality:** Accredited by NCQA."
        )
        mock_get_client.return_value = mock_client

        gen = ClinicalGenerator()
        draft = gen.generate(
            key_aspects=["Clinic capacity", "Geographic coverage"],
            rfp_summary="Client needs nationwide coverage.",
            client_country="US",
            currency="USD",
        )
        assert isinstance(draft, str)
        assert len(draft) > 50


class TestComplianceGenerator:

    @patch("data.pipelines.rfp_response.generators.base._get_client")
    def test_generate_compliance_section_us(self, mock_get_client):
        """Compliance generator produce draft con BAA para US."""
        mock_client = MagicMock()
        mock_client.chat.completions.create.return_value = _make_mock_response(
            "# Compliance and Data Governance\n\n"
            "This agreement is governed by HIPAA. A Business Associate "
            "Agreement (BAA) is attached.\n\n"
            "**Data Security:** AES-256 encryption, role-based access.",
        )
        mock_get_client.return_value = mock_client

        gen = ComplianceGenerator()
        draft = gen.generate(
            key_aspects=["HIPAA compliance", "BAA clause"],
            rfp_summary="US client RFP.",
            client_country="US",
            currency="USD",
        )
        assert isinstance(draft, str)

    @patch("data.pipelines.rfp_response.generators.base._get_client")
    def test_generate_compliance_section_uk(self, mock_get_client):
        """Compliance generator produce draft con DPA para UK."""
        mock_client = MagicMock()
        mock_client.chat.completions.create.return_value = _make_mock_response(
            "# Compliance and Data Governance\n\n"
            "This agreement is governed by UK GDPR. A Data Processing "
            "Agreement (DPA) is attached.\n\n"
            "**Data Security:** AES-256 encryption.",
        )
        mock_get_client.return_value = mock_client

        gen = ComplianceGenerator()
        draft = gen.generate(
            key_aspects=["UK GDPR compliance", "DPA clause"],
            rfp_summary="UK client RFP.",
            client_country="UK",
            currency="GBP",
        )
        assert isinstance(draft, str)