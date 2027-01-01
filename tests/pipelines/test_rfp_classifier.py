"""
Tests unitarios para el clasificador de RFP.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

# Asegurar path del proyecto
RAIZ = Path(__file__).resolve().parent.parent.parent
if str(RAIZ) not in sys.path:
    sys.path.insert(0, str(RAIZ))

from data.pipelines.rfp_intake.agents.classifier import (
    CLASSIFIER_OUTPUT_SCHEMA,
    classify_document,
)


# ── Mocks ─────────────────────────────────────

def _make_mock_response(content: str) -> MagicMock:
    """Crea un mock de respuesta de OpenAI."""
    mock_choice = MagicMock()
    mock_choice.message.content = content

    mock_response = MagicMock()
    mock_response.choices = [mock_choice]
    return mock_response


# ── Tests ─────────────────────────────────────

class TestClassifier:

    @patch("data.pipelines.rfp_intake.agents.classifier._get_client")
    def test_classify_valid_rfp(self, mock_get_client):
        """Clasifica correctamente una RFP válida."""
        mock_client = MagicMock()
        mock_client.chat.completions.create.return_value = _make_mock_response(json.dumps({
            "is_rfp": True,
            "confidence": 0.95,
            "reason": "Document is a formal Request for Proposal from a corporate client.",
            "client_country": "US",
            "detected_departments": ["revenue", "clinical", "compliance"],
            "is_informal": False,
            "rfp_summary": "A corporate wellness program RFP for 5000 employees.",
            "phi_detected": False,
            "phi_description": "",
        }))
        mock_get_client.return_value = mock_client

        doc = """# Request for Proposal
    
## Corporate Wellness Program

ABC Corp is seeking proposals for a corporate wellness program
covering approximately 5000 employees across 3 states.

Budget: $500,000-$750,000 USD

## Requirements
- Annual health screenings
- Mental health support
- Biometric testing"""
        result = classify_document(doc)

        assert result["is_rfp"] is True
        assert result["confidence"] >= 0.9
        assert result["client_country"] == "US"
        assert "compliance" in result["detected_departments"]
        assert result["phi_detected"] is False

    @patch("data.pipelines.rfp_intake.agents.classifier._get_client")
    def test_classify_non_rfp(self, mock_get_client):
        """Clasifica correctamente un documento que NO es RFP."""
        mock_client = MagicMock()
        mock_client.chat.completions.create.return_value = _make_mock_response(json.dumps({
            "is_rfp": False,
            "confidence": 0.98,
            "reason": "This is a product invoice, not a Request for Proposal.",
            "client_country": "US",
            "detected_departments": ["compliance"],
            "is_informal": False,
            "rfp_summary": "",
            "phi_detected": False,
            "phi_description": "",
        }))
        mock_get_client.return_value = mock_client

        doc = """INVOICE #12345
Date: 2024-01-15
Amount: $1,500.00
Description: Monthly service fee"""
        result = classify_document(doc)

        assert result["is_rfp"] is False
        assert result["confidence"] > 0.9

    @patch("data.pipelines.rfp_intake.agents.classifier._get_client")
    def test_classify_uk_rfp(self, mock_get_client):
        """Detecta correctamente RFP del Reino Unido."""
        mock_client = MagicMock()
        mock_client.chat.completions.create.return_value = _make_mock_response(json.dumps({
            "is_rfp": True,
            "confidence": 0.92,
            "reason": "NHS trust RFP with UK-specific regulatory requirements.",
            "client_country": "UK",
            "detected_departments": ["revenue", "clinical", "compliance"],
            "is_informal": False,
            "rfp_summary": "NHS Occupational Health Services RFP.",
            "phi_detected": False,
            "phi_description": "",
        }))
        mock_get_client.return_value = mock_client

        doc = """# Request for Proposal
    
## NHS Occupational Health Services

NHS Trust is seeking occupational health services.
Budget: £200,000-£300,000 GBP

## Requirements
- Must comply with UK GDPR and DPA 2018
- Staff health screening services"""
        result = classify_document(doc)

        assert result["client_country"] == "UK"
        assert result["is_rfp"] is True

    @patch("data.pipelines.rfp_intake.agents.classifier._get_client")
    def test_classify_with_phi_detected(self, mock_get_client):
        """Detecta PHI en el documento RFP."""
        mock_client = MagicMock()
        mock_client.chat.completions.create.return_value = _make_mock_response(json.dumps({
            "is_rfp": True,
            "confidence": 0.85,
            "reason": "RFP contains PHI that needs handling.",
            "client_country": "US",
            "detected_departments": ["revenue", "clinical", "compliance"],
            "is_informal": False,
            "rfp_summary": "Patient health services RFP.",
            "phi_detected": True,
            "phi_description": "Document contains patient names and medical record numbers.",
        }))
        mock_get_client.return_value = mock_client

        doc = """# RFP for Patient Services
    
Patient: John Doe (MRN: 123-45-6789)
Diagnosis: Hypertension"""
        result = classify_document(doc)

        assert result["phi_detected"] is True
        assert len(result["phi_description"]) > 0

    @patch("data.pipelines.rfp_intake.agents.classifier._get_client")
    def test_classify_informal_rfp(self, mock_get_client):
        """Detecta RFP informal (email/chat)."""
        mock_client = MagicMock()
        mock_client.chat.completions.create.return_value = _make_mock_response(json.dumps({
            "is_rfp": True,
            "confidence": 0.80,
            "reason": "Informal email request for proposal.",
            "client_country": "US",
            "detected_departments": ["revenue", "compliance"],
            "is_informal": True,
            "rfp_summary": "Email inquiry about wellness program pricing.",
            "phi_detected": False,
            "phi_description": "",
        }))
        mock_get_client.return_value = mock_client

        doc = """Hi Team,

Hope you're doing well! We're looking for a wellness program for our startup.
About 50 employees, flexible budget. Can you share pricing?

Thanks,
Sarah"""
        result = classify_document(doc)

        assert result["is_informal"] is True
        assert result["is_rfp"] is True

    def test_classifier_schema_has_required_fields(self):
        """Verifica que el esquema de salida tenga todos los campos requeridos."""
        required = CLASSIFIER_OUTPUT_SCHEMA["required"]
        props = CLASSIFIER_OUTPUT_SCHEMA["properties"]

        for field in required:
            assert field in props, f"Campo '{field}' no está definido en properties"

    @patch("data.pipelines.rfp_intake.agents.classifier._get_client")
    def test_classify_empty_document(self, mock_get_client):
        """Maneja documento vacío."""
        mock_client = MagicMock()
        mock_client.chat.completions.create.return_value = _make_mock_response(json.dumps({
            "is_rfp": False,
            "confidence": 0.0,
            "reason": "Empty document, cannot classify.",
            "client_country": "US",
            "detected_departments": ["compliance"],
            "is_informal": False,
            "rfp_summary": "",
            "phi_detected": False,
            "phi_description": "",
        }))
        mock_get_client.return_value = mock_client

        result = classify_document("")

        assert result["is_rfp"] is False

    @patch("data.pipelines.rfp_intake.agents.classifier._get_client")
    def test_classify_with_llm_json_error(self, mock_get_client):
        """Maneja respuesta JSON inválida del LLM."""
        mock_client = MagicMock()
        mock_client.chat.completions.create.return_value = _make_mock_response("not valid json")
        mock_get_client.return_value = mock_client

        result = classify_document("Some RFP text")

        assert result["is_rfp"] is False
        assert "confidence" in result


if __name__ == "__main__":
    pytest.main([__file__, "-v"])