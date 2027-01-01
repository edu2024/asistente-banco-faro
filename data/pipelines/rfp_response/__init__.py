"""
rfp_response — Pipeline de generación y evaluación de respuestas a RFP (Parte 2).

Consume el handoff de enrutamiento de la Parte 1 (ticket_id + payload del synthesizer)
y produce borradores por departamento con evaluación estructurada.

Arquitectura:
  Part 1 Handoff → Generators (por depto) → Evaluators (paralelo) → Loop → Synthesizer → Part 3 Handoff
"""