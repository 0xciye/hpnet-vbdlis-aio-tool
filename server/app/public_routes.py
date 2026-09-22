from __future__ import annotations

from pathlib import Path

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from .database import SessionLocal
from .models import PaymentPlan, Product, ReleaseStatus, SupportSetting, UpdateRelease
from .payments import is_sellable_plan
from .release_storage import stored_path


router = APIRouter(include_in_schema=False)
templates = Jinja2Templates(directory=str(Path(__file__).resolve().parents[1] / "templates"))


def _published_releases(session, *, limit: int = 50):
    return list(session.scalars(
        select(UpdateRelease)
        .where(UpdateRelease.channel == "stable",
               UpdateRelease.status.in_((ReleaseStatus.PUBLISHED, "ACTIVE")))
        .options(selectinload(UpdateRelease.product))
        .order_by(UpdateRelease.published_at.desc().nullslast(),
                  UpdateRelease.released_at.desc())
        .limit(limit)
    ))


def _page_context(session, request: Request, **values):
    releases = _published_releases(session, limit=1)
    support = session.scalar(select(SupportSetting).where(
        SupportSetting.setting_key == "public"))
    return {"request": request, "latest": releases[0] if releases else None,
            "support": support, **values}


@router.get("/", response_class=HTMLResponse)
def homepage(request: Request):
    with SessionLocal() as session:
        plans = list(session.scalars(select(PaymentPlan).join(Product).where(
            PaymentPlan.active.is_(True), PaymentPlan.amount >= 1_000,
            Product.active.is_(True)).options(selectinload(PaymentPlan.product))
            .order_by(PaymentPlan.display_order, PaymentPlan.amount)))
        plans = [plan for plan in plans
                 if is_sellable_plan(plan.product.code, plan.code)]
        return templates.TemplateResponse(request, "public/home.html",
                                          _page_context(
                                              session, request, plans=plans,
                                              plan_presentation={
                                                  "HPNET-VBDLIS:MONTH": ("Personal", "Gói 1 tháng", ["Đầy đủ chức năng", "Không hỗ trợ ngoài giờ hành chính"]),
                                                  "HPNET-VBDLIS:MONTH_2": ("Professional", "Gói 2 tháng", ["Đầy đủ chức năng", "Hỗ trợ kỹ thuật và hướng dẫn sử dụng"]),
                                                  "HPNET-VBDLIS:MONTH_3": ("Office", "Gói 3 tháng", ["Ưu tiên hỗ trợ", "Hỗ trợ cài đặt và sử dụng", "Xử lý lỗi dữ liệu và template mẫu"]),
                                                  "HPNET-VBDLIS:PERPETUAL": ("Lifetime", "Gói vĩnh viễn", ["Đầy đủ chức năng", "Cập nhật theo chính sách sản phẩm"]),
                                                  "HPNET:MONTH": ("HPNet Personal", "Gói HPNet", ["Chỉ sử dụng các phần mềm HPNet", "Không bao gồm công cụ VBDLIS"]),
                                                  "VBDLIS:MONTH": ("VBDLIS Personal", "Gói chuẩn bị dữ liệu", ["Chỉ sử dụng công cụ chuẩn bị dữ liệu VBDLIS", "Không bao gồm phần mềm HPNet"]),
                                              }))


@router.get("/download", response_class=HTMLResponse)
def download_page(request: Request):
    with SessionLocal() as session:
        return templates.TemplateResponse(request, "public/download.html",
                                          _page_context(session, request))


@router.get("/download/latest")
def download_latest(request: Request):
    with SessionLocal() as session:
        releases = _published_releases(session, limit=1)
        if not releases or not releases[0].installer_filename:
            return templates.TemplateResponse(
                request, "public/unavailable.html", _page_context(session, request),
                status_code=404)
        release = releases[0]
        if stored_path(release.id, "installer").is_file():
            return RedirectResponse(f"/releases/{release.id}/installer", status_code=307)
        if release.installer_url.startswith("https://"):
            return RedirectResponse(release.installer_url, status_code=307)
        return templates.TemplateResponse(
            request, "public/unavailable.html", _page_context(session, request),
            status_code=503)


@router.get("/changelog", response_class=HTMLResponse)
def changelog(request: Request):
    with SessionLocal() as session:
        releases = _published_releases(session)
        return templates.TemplateResponse(
            request, "public/changelog.html",
            _page_context(session, request, releases=releases))


@router.get("/help", response_class=HTMLResponse)
def help_page(request: Request):
    with SessionLocal() as session:
        return templates.TemplateResponse(request, "public/help.html",
                                          _page_context(session, request))


@router.get("/support", response_class=HTMLResponse)
def support_page(request: Request):
    with SessionLocal() as session:
        return templates.TemplateResponse(request, "public/support.html",
                                          _page_context(session, request))


@router.get("/releases/{release_id}/{kind}")
def release_file(release_id: str, kind: str):
    if kind not in {"installer", "update"}:
        raise HTTPException(404)
    with SessionLocal() as session:
        release = session.get(UpdateRelease, release_id)
        if not release or release.status not in (ReleaseStatus.PUBLISHED, "ACTIVE"):
            raise HTTPException(404)
        filename = release.installer_filename if kind == "installer" else release.package_filename
        path = stored_path(release.id, kind)
        if not filename or not path.is_file():
            raise HTTPException(404)
        media_type = "application/vnd.microsoft.portable-executable" if kind == "installer" else "application/zip"
        return FileResponse(path, media_type=media_type, filename=filename)


@router.get("/releases/by-version/{product_code}/{channel}/{version}/{kind}")
def release_file_by_version(product_code: str, channel: str, version: str, kind: str):
    """Stable public binary route used by signed manifests from private CI."""
    if kind not in {"installer", "update"} or channel not in {"stable", "beta", "internal"}:
        raise HTTPException(404)
    with SessionLocal() as session:
        release = session.scalar(select(UpdateRelease).join(Product).where(
            Product.code == product_code.strip().upper(),
            UpdateRelease.channel == channel,
            UpdateRelease.version == version,
            UpdateRelease.status.in_((ReleaseStatus.PUBLISHED, "ACTIVE")),
        ))
        if not release:
            raise HTTPException(404)
        filename = release.installer_filename if kind == "installer" else release.package_filename
        path = stored_path(release.id, kind)
        if not filename or not path.is_file():
            raise HTTPException(404)
        media_type = "application/vnd.microsoft.portable-executable" if kind == "installer" else "application/zip"
        return FileResponse(path, media_type=media_type, filename=filename)
