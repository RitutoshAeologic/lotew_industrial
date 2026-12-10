"""
Pytest configuration and shared fixtures for Lotew Industrial backend tests.
"""

import sys
from pathlib import Path
import pytest
from fastapi.testclient import TestClient

# Ensure backend root is on sys.path
backend_root = Path(__file__).resolve().parents[1]
if str(backend_root) not in sys.path:
    sys.path.insert(0, str(backend_root))

from app.main import app
from app.core.config import Settings, get_settings


from typing import Optional
from app.services.auth_service import AuthUser, get_auth_service


@pytest.fixture
def auth_headers_for():
    """Returns Authorization header dict for any RBAC role during tests."""
    def _build(
        role: str = "admin",
        email: str = "admin@lotew.io",
        tenant_id: str = "lotew_platform",
        user_scope: str = "PLATFORM_INTERNAL",
        insurer_org_id: Optional[str] = None,
    ) -> dict:
        token = get_auth_service().create_access_token(
            AuthUser(
                user_id=email,
                email=email,
                full_name=f"Test {role.title()}",
                role=role,
                tenant_id=tenant_id,
                user_scope=user_scope,
                insurer_org_id=insurer_org_id,
            )
        )
        return {"Authorization": f"Bearer {token}"}
    return _build


@pytest.fixture
def client(auth_headers_for):
    """Authenticated Platform Admin TestClient fixture."""
    return TestClient(app, headers=auth_headers_for())


@pytest.fixture
def unauth_client():
    """Unauthenticated TestClient fixture for verifying 401/JWT enforcement."""
    return TestClient(app)


@pytest.fixture
def sample_pdf_bytes() -> bytes:
    """Generates a minimal valid PDF in memory for testing."""
    import io
    import pypdf

    writer = pypdf.PdfWriter()
    page = writer.add_blank_page(width=612, height=792)
    stream = io.BytesIO()
    writer.write(stream)
    return stream.getvalue()

