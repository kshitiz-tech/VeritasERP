"""FastAPI REST API package for VeritasERP."""

from backend.api.app import app, create_app
from backend.api.state import WorkspaceSession

__all__ = ["WorkspaceSession", "app", "create_app"]
