"""
rfp_produce — Parte 3: Flujo Agéntico de RFPs: Aprobación y Cierre.

Este paquete implementa el flujo de aprobación departamental con
interrupt/resume, arbitraje sobre triggers del BRIEFING, sintetizador
final, trazabilidad por nodo y checkpointer SQLite durable.

Flujo:
1. approval.py   — Interrupt: departamentos aprueban/rechazan/solicitan cambios
2. arbitration.py — Arbitraje: conflict triggers → fixed arbiter
3. synthesizer.py — Sintetizador final: consolidación del documento
4. trace.py      — Trazabilidad por nodo
5. checkpointer.py — Checkpointer SQLite durable
6. orchestrator.py — Orquestador que coordina el flujo completo
"""