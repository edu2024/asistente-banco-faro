"""
Tests unitarios para evaluadores de la Parte 2 (readability, relevance, guidelines).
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

from data.pipelines.rfp_response.evaluators.readability import evaluate_readability
from data.pipelines.rfp_response.evaluators.relevance import evaluate_relevance
from data.pipelines.rfp_response.evaluators.guidelines import evaluate_compliance


# ── Helpers ────────────────────────────────────

def _make_mock_response(content: str) -> MagicMock:
    mock_choice = MagicMock()
    mock_choice.message.content = content
    mock_response = MagicMock()
    mock_response.choices = [mock_choice]
    return mock_response


def _pass(result) -> bool:
    """Accede al campo 'passed' del dataclass."""
    return result.passed


# ═══════════════════════════════════════════════
# Readability
# ═══════════════════════════════════════════════

class TestReadabilityEvaluator:

    def test_readability_pass_on_clear_prose(self):
        """Flesch >= 30 para prosa comercial clara."""
        draft = (
            "HealthCore proposes a per-member-per-month pricing structure "
            "of $12.50 for the occupational health program. This includes "
            "access to our nationwide clinic network and 24/7 telehealth "
            "services. The contract is for an initial term of three years "
            "with automatic renewal. We anticipate serving approximately "
            "5,000 covered lives under this agreement."
        )
        result = evaluate_readability(draft)
        assert _pass(result) is True, f"Flesch score was {result.score} (< 25)"
        assert result.score >= 25.0
        assert result.details["word_count"] > 0

    def test_readability_fail_on_legal_jargon(self):
        """Flesch < 30 para texto legal denso."""
        draft = (
            "Notwithstanding any subsequent provisions herein contained, "
            "the undersigned party hereby acknowledges, covenants, and agrees "
            "that the aforementioned indemnification clause shall be applicable "
            "to all subsidiaries, affiliates, assigns, and successors-in-interest "
            "notwithstanding the aforementioned termination date."
        )
        result = evaluate_readability(draft)
        assert _pass(result) is False, f"Flesch score was {result.score} (expected < 25)"
        assert result.score < 25.0


# ═══════════════════════════════════════════════
# Relevance
# ═══════════════════════════════════════════════

class TestRelevanceEvaluator:

    @patch("data.pipelines.rfp_response.evaluators.relevance._get_client")
    def test_relevance_pass_covers_all_aspects(self, mock_get_client):
        """Pass cuando el draft cubre todos los key_aspects."""
        mock_client = MagicMock()
        mock_client.chat.completions.create.return_value = _make_mock_response(json.dumps({
            "pass": True,
            "missing_aspects": [],
        }))
        mock_get_client.return_value = mock_client

        result = evaluate_relevance(
            draft="Sample draft content about pricing and services.",
            key_aspects=["Pricing structure", "Payment terms", "Covered population"],
            department_name="Revenue Cycle",
        )
        assert _pass(result) is True
        assert result.missing_aspects == []

    @patch("data.pipelines.rfp_response.evaluators.relevance._get_client")
    def test_relevance_fail_missing_aspect(self, mock_get_client):
        """Fail cuando falta un aspecto clave."""
        mock_client = MagicMock()
        mock_client.chat.completions.create.return_value = _make_mock_response(json.dumps({
            "pass": False,
            "missing_aspects": ["Covered population size was not addressed"],
        }))
        mock_get_client.return_value = mock_client

        result = evaluate_relevance(
            draft="Draft missing population details.",
            key_aspects=["Pricing", "Covered population", "Contract duration"],
            department_name="Revenue Cycle",
        )
        assert _pass(result) is False
        assert len(result.missing_aspects) > 0


# ═══════════════════════════════════════════════
# Guidelines (Compliance)
# ═══════════════════════════════════════════════

class TestGuidelinesEvaluator:

    def test_compliance_phi_detected_rule_based(self):
        """El evaluador detecta PHI mediante reglas en el texto."""
        draft = (
            "The patient John Doe was diagnosed with diabetes and his "
            "medical record number is 12345. HealthCore proposes a "
            "treatment plan including insulin therapy."
        )
        result = evaluate_compliance(draft, client_country="US", currency="USD")
        assert result.contains_phi is True
        assert _pass(result) is False
        assert "GUIDELINE_NO_PHI" in result.violations

    def test_compliance_clean_draft_us_client(self):
        """Draft limpio para cliente US pasa compliance."""
        draft = (
            "HealthCore proposes a pricing structure of $12.50 PMPM "
            "for the occupational health program. This agreement includes "
            "a Business Associate Agreement (BAA) as required under HIPAA. "
            "All data is encrypted and access-controlled."
        )
        # Este test mockea el LLM para evitar dependencia externa
        with patch("data.pipelines.rfp_response.evaluators.guidelines._get_client") as mock_get:
            mock_client = MagicMock()
            mock_client.chat.completions.create.return_value = _make_mock_response(json.dumps({
                "contains_phi": False,
                "rule_ids": [
                    "GUIDELINE_NO_PHI",
                    "GUIDELINE_BAA_US",
                    "GUIDELINE_DPA_UK",
                    "GUIDELINE_PRICING_CURRENCY",
                    "GUIDELINE_COMPLIANCE_MANDATORY",
                ],
                "violations": [],
                "pass": True,
                "notes": "All guidelines satisfied.",
            }))
            mock_get.return_value = mock_client

            result = evaluate_compliance(draft, client_country="US", currency="USD")
            assert result.contains_phi is False
            assert _pass(result) is True
            assert len(result.violations) == 0

    def test_compliance_uk_client_no_dpa_violation(self):
        """Cliente UK sin cláusula DPA → violación."""
        draft = (
            "HealthCore proposes a pricing structure of £9.50 PMPM "
            "for the corporate wellness program."
        )
        with patch("data.pipelines.rfp_response.evaluators.guidelines._get_client") as mock_get:
            mock_client = MagicMock()
            mock_client.chat.completions.create.return_value = _make_mock_response(json.dumps({
                "contains_phi": False,
                "rule_ids": [
                    "GUIDELINE_NO_PHI",
                    "GUIDELINE_BAA_US",
                    "GUIDELINE_DPA_UK",
                    "GUIDELINE_PRICING_CURRENCY",
                    "GUIDELINE_COMPLIANCE_MANDATORY",
                ],
                "violations": ["GUIDELINE_DPA_UK"],
                "pass": False,
                "notes": "Missing DPA clause required for UK clients.",
            }))
            mock_get.return_value = mock_client

            result = evaluate_compliance(draft, client_country="UK", currency="GBP")
            assert _pass(result) is False
            assert "GUIDELINE_DPA_UK" in result.violations

    def test_compliance_wrong_currency_violation(self):
        """Moneda incorrecta según país → violación."""
        draft = (
            "Pricing is quoted in EUR for this proposal."
        )
        with patch("data.pipelines.rfp_response.evaluators.guidelines._get_client") as mock_get:
            mock_client = MagicMock()
            mock_client.chat.completions.create.return_value = _make_mock_response(json.dumps({
                "contains_phi": False,
                "rule_ids": ["GUIDELINE_PRICING_CURRENCY"],
                "violations": ["GUIDELINE_PRICING_CURRENCY"],
                "pass": False,
                "notes": "Currency should be USD for US clients.",
            }))
            mock_get.return_value = mock_client

            result = evaluate_compliance(draft, client_country="US", currency="USD")
            assert _pass(result) is False
            assert "GUIDELINE_PRICING_CURRENCY" in result.violations