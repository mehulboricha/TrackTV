from datetime import datetime
from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field

from app.db.models import User
from app.services.auth import require_admin
from app.services.cert_service import build_apple_mobileconfig, generate_server_cert, get_cert_status

router = APIRouter(prefix="/api/certs", tags=["certs"])


class CertStatusResponse(BaseModel):
    ca_exists: bool
    server_exists: bool
    https_active: bool
    https_port: int
    sans: list[str] = Field(default_factory=list)
    fingerprint_sha256: Optional[str] = None
    expires_at: Optional[datetime] = None
    ca_fingerprint_sha256: Optional[str] = None
    ca_expires_at: Optional[datetime] = None


class GenerateCertRequest(BaseModel):
    hosts: list[str] = Field(default_factory=list, max_length=32)
    rotate_ca: bool = False


@router.get("/info", response_model=CertStatusResponse)
async def get_public_cert_info(request: Request) -> CertStatusResponse:
    settings = request.app.state.settings
    mgr = getattr(request.app.state, "https_manager", None)
    active = bool(mgr and mgr.is_active)
    data = get_cert_status(settings.certs_dir, https_active=active, https_port=settings.https_port)
    # Public info omits admin SAN list if desired, or exposes minimal trust info
    return CertStatusResponse(
        ca_exists=data["ca_exists"],
        server_exists=data["server_exists"],
        https_active=data["https_active"],
        https_port=data["https_port"],
        sans=[],
        fingerprint_sha256=data["fingerprint_sha256"],
        expires_at=data["expires_at"],
        ca_fingerprint_sha256=data["ca_fingerprint_sha256"],
        ca_expires_at=data["ca_expires_at"],
    )


@router.get("/status", response_model=CertStatusResponse)
async def get_admin_cert_status(
    request: Request,
    _admin: User = Depends(require_admin),
) -> CertStatusResponse:
    settings = request.app.state.settings
    mgr = getattr(request.app.state, "https_manager", None)
    active = bool(mgr and mgr.is_active)
    return CertStatusResponse(**get_cert_status(settings.certs_dir, https_active=active, https_port=settings.https_port))


@router.post("/generate", response_model=CertStatusResponse)
async def generate_certificates(
    body: GenerateCertRequest,
    request: Request,
    _admin: User = Depends(require_admin),
) -> CertStatusResponse:
    settings = request.app.state.settings
    generate_server_cert(settings.certs_dir, body.hosts, rotate_ca=body.rotate_ca)
    mgr = getattr(request.app.state, "https_manager", None)
    if mgr is not None:
        await mgr.start_or_reload()
    active = bool(mgr and mgr.is_active)
    return CertStatusResponse(**get_cert_status(settings.certs_dir, https_active=active, https_port=settings.https_port))


@router.get("/ca.crt")
async def download_ca_cert(request: Request) -> Response:
    ca_path = request.app.state.settings.certs_dir / "ca.crt"
    if not ca_path.exists():
        raise HTTPException(status_code=404, detail="Root CA certificate has not been generated yet")
    return Response(
        content=ca_path.read_bytes(),
        media_type="application/x-x509-ca-cert",
        headers={"Content-Disposition": 'attachment; filename="tracktv-ca.crt"'},
    )


@router.get("/tracktv-ca.mobileconfig")
async def download_apple_mobileconfig(request: Request) -> Response:
    certs_dir = request.app.state.settings.certs_dir
    if not (certs_dir / "ca.crt").exists():
        raise HTTPException(status_code=404, detail="Root CA certificate has not been generated yet")
    return Response(
        content=build_apple_mobileconfig(certs_dir),
        media_type="application/x-apple-aspen-config",
        headers={"Content-Disposition": 'attachment; filename="tracktv-ca.mobileconfig"'},
    )
