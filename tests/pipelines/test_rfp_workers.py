"""
Tests unitarios para workers departamentales del pipeline RFP.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

RAIZ = Path(__file__).resolve().parent.parent.parent
if str(RAIZ) not in sys.path:
    sys.path.insert(0, str(RAIZ))

from data.pipelines.rfp_intake.agents.workers import (
    run_clinical_worker,
    run_compliance_worker,
    run_revenue_worker,
)
from data.pipelines.rfp_intake.models import ClientCountry


def _make_mock_response(content: str) -> MagicMock:
    mock_choice = MagicMock()
    mock_choice.message.content = content
    mock_response = MagicMock()
    mock_response.choices = [mock_choice]
    return mock_response


class TestRevenueWorker:

    @patch("data.pipelines.rfp_intake.agents.workers._get_client")
    def test_revenue_worker_budget_extracted(self, mock_get_client):
        """Worker de Revenue extrae presupuesto."""
        mock_client = MagicMock()
        mock_client.chat.completions.create.return_value = _make_mock_response(json.dumps({
            "key_aspects": ["Budget of $500k-$750k", "Fee-for-service model"],
            "open_questions": ["Is pricing per-member-per-month?"],
            "budget_range": "$500,000-$750,000",
            "pricing_model": "fee-for-service",
            "currency": "USD",
            "draft_content": "Revenue section draft...",
            "evaluation": {"feasibility": "high", "risk_level": "low", "notes": "Clear budget"},
        }))
        mock_get_client.return_value = mock_client

        doc = "Budget: $500,000-$750,000 USD. Fee-for-service model preferred."
        result = run_revenue_worker(doc, currency="USD")

        assert len(result["key_aspects"]) > 0
        assert result["currency"] == "USD"
        assert "budget_range" in result

    @patch("data.pipelines.rfp_intake.agents.workers._get_client")
    def test_revenue_worker_uk_currency(self, mock_get_client):
        """Worker usa GBP para clientes UK."""
        mock_client = MagicMock()
        mock_client.chat.completions.create.return_value = _make_mock_response(json.dumps({
            "key_aspects": ["Budget of £200k-£300k"],
            "open_questions": [],
            "budget_range": "£200,000-£300,000",
            "pricing_model": "Not specified",
            "currency": "GBP",
            "draft_content": "",
            "evaluation": {"feasibility": "medium", "risk_level": "low", "notes": ""},
        }))
        mock_get_client.return_value = mock_client

        result = run_revenue_worker("Budget: £200,000", currency="GBP")
        assert result["currency"] == "GBP"


class TestClinicalWorker:

    @patch("data.pipelines.rfp_intake.agents.workers._get_client")
    def test_clinical_worker_population(self, mock_get_client):
        """Worker extrae población cubierta."""
        mock_client = MagicMock()
        mock_client.chat.completions.create.return_value = _make_mock_response(json.dumps({
            "key_aspects": [
                "5000 covered employees",
                "Annual health screenings required",
                "Mental health support included",
            ],
            "open_questions": ["Are dependents covered?"],
            "covered_population": 5000,
            "program_type": "corporate_wellness",
            "clinical_services": ["health screenings", "mental health support", "biometric testing"],
            "draft_content": "",
            "evaluation": {"feasibility": "high", "risk_level": "low", "notes": "Standard program"},
        }))
        mock_get_client.return_value = mock_client

        doc = "Wellness program for 5000 employees."
        result = run_clinical_worker(doc)

        assert result["covered_population"] == 5000
        assert "mental health" in str(result["key_aspects"]).lower()


class TestComplianceWorker:

    @patch("data.pipelines.rfp_intake.agents.workers._get_client")
    def test_compliance_worker_hippa_us(self, mock_get_client):
        """Worker identifica HIPAA para clientes US."""
        mock_client = MagicMock()
        mock_client.chat.completions.create.return_value = _make_mock_response(json.dumps({
            "key_aspects": [
                "HIPAA compliance required",
                "BAA must be signed",
                "Data encryption required",
            ],
            "open_questions": ["What is the breach notification timeline?"],
            "regulatory_frameworks": ["HIPAA"],
            "phi_detected": False,
            "phi_description": "",
            "required_certifications": ["SOC2"],
            "draft_content": "",
            "evaluation": {"feasibility": "high", "risk_level": "medium", "notes": "Standard US requirements"},
        }))
        mock_get_client.return_value = mock_client

        doc = "Must comply with HIPAA regulations."
        result = run_compliance_worker(doc, country=ClientCountry.us)

        assert "HIPAA" in str(result["regulatory_frameworks"]) or "HIPAA" in str(result["key_aspects"])

    @patch("data.pipelines.rfp_intake.agents.workers._get_client")
    def test_compliance_worker_gdpr_uk(self, mock_get_client):
        """Worker identifica UK GDPR para clientes UK."""
        mock_client = MagicMock()
        mock_client.chat.completions.create.return_value = _make_mock_response(json.dumps({
            "key_aspects": [
                "UK GDPR compliance required",
                "DPA 2018 compliance",
                "Data Protection Officer contact needed",
            ],
            "open_questions": ["International data transfer mechanism?"],
            "regulatory_frameworks": ["UK GDPR", "DPA 2018"],
            "phi_detected": False,
            "phi_description": "",
            "required_certifications": ["ISO 27001"],
            "draft_content": "",
            "evaluation": {"feasibility": "medium", "risk_level": "medium", "notes": "UK-specific requirements"},
        }))
        mock_get_client.return_value = mock_client

        doc = "Must comply with UK GDPR and Data Protection Act 2018."
        result = run_compliance_worker(doc, country=ClientCountry.uk)

        # Verificar que se menciona GDPR o DPA
        frameworks_str = str(result.get("regulatory_frameworks", ""))
        aspects_str = str(result.get("key_aspects", ""))
        combined = (frameworks_str + aspects_str).upper()
        assert "GDPR" in combined or "DPA" in combined


if __name__ == "__main__":
    pytest.main([__file__, "-v"])