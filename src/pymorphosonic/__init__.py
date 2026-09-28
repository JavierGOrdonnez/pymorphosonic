"""pymorphosonic — oSPARC computational service running PySONIC/MorphoSONIC fibre simulations.

Package layout (see SPEC.md §I):
- runner: bundle staging, route selection, execution, result collection
- provenance: provenance.json + validation_report.json writers
- lookup_guard: pre-simulation LUT domain checks (SPEC V5gr/V6mw/V7fm)
- lookup_manifest: tooling to build/verify LUT manifests (SPEC V11yv)
- sources: service-owned GammaAcousticSource (SPEC I.adapter)
- service_runner: service-owned simulation route (SPEC C8)
"""

__version__ = "0.2.0"
