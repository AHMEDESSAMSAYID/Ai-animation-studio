"""MA Ocean Animation Studio deterministic engine.

Everything that must be reliable (state, validation, versioning, budgets,
approvals, file integrity) lives here. Creative work is done by Claude through
the plugin Skills, which call this engine through scripts/studio.py.
Standard library only; Pillow is used opportunistically when installed.
"""
__version__ = "1.2.0"
ENGINE_FORMAT = 1
