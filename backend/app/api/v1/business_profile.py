import re
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional
from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import get_current_user
from app.models.models import (
    BusinessProfile,
    BusinessProfileProject,
    CrmProfileVersion,
    Organization,
    User,
    generate_uuid,
)
from app.services import voice_service_client

router = APIRouter()

HTML_TAG_REGEX = re.compile(r"<[a-zA-Z][\s\S]*>")
CONTROL_CHAR_REGEX = re.compile(r"[\x00-\x08\x0B\x0C\x0E-\x1F\x7F]")


def sanitize_input(val: Optional[str], max_len: int, field_name: str) -> str:
    if not val:
        return ""
    text_val = str(val)
    if HTML_TAG_REGEX.search(text_val):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"HTML tags are not allowed in {field_name}",
        )
    # Strip non-printable control characters (keep \n and \t)
    cleaned = CONTROL_CHAR_REGEX.sub("", text_val)
    # Normalize spaces
    cleaned = "\n".join(re.sub(r"[ \t]+", " ", line).strip() for line in cleaned.split("\n")).strip()
    if len(cleaned) > max_len:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"{field_name} exceeds maximum length of {max_len} characters (length: {len(cleaned)})",
        )
    return cleaned


class UnitTypeSchema(BaseModel):
    name: str
    size: Optional[str] = ""
    price: Optional[str] = ""


class ProjectSchema(BaseModel):
    id: Optional[str] = None
    crm_project_id: Optional[str] = None
    project_name_en: str
    project_name_te: Optional[str] = ""
    location_en: Optional[str] = ""
    nearby_places_en: Optional[str] = ""
    unit_types: Optional[List[UnitTypeSchema]] = []
    price_text_en: Optional[str] = ""
    approvals_text_en: Optional[str] = ""
    possession_text_en: Optional[str] = ""
    amenities_en: Optional[str] = ""
    loan_text_en: Optional[str] = ""
    booking_amount_text_en: Optional[str] = ""
    maintenance_text_en: Optional[str] = ""
    parking_and_power_text_en: Optional[str] = ""
    extra_facts_en: Optional[List[str]] = []
    is_default: Optional[bool] = False
    facts_te: Optional[str] = ""
    english_lines: Optional[List[str]] = []


class ProfileDataSchema(BaseModel):
    business_name_en: str
    business_name_te: Optional[str] = ""
    about_en: Optional[str] = ""
    service_areas: Optional[str] = ""
    agent_name: Optional[str] = "మాయ"
    call_goal: Optional[str] = "both"  # site_visit, callback, both
    visit_hours_text: Optional[str] = ""
    free_pickup_text: Optional[str] = ""
    qualifying_questions_en: Optional[List[str]] = []
    never_say_en: Optional[List[str]] = []
    share_contact: Optional[bool] = False
    sales_contact_name: Optional[str] = ""
    sales_contact_phone: Optional[str] = ""
    projects: List[ProjectSchema]


class PublishSchema(BaseModel):
    approval_confirmed: bool = Field(..., description="Must check that Telugu text has been verified")


class RollbackSchema(BaseModel):
    version: int


def calculate_project_english_length(p: ProjectSchema) -> int:
    total = len(p.project_name_en or "") + len(p.location_en or "") + len(p.nearby_places_en or "")
    total += len(p.price_text_en or "") + len(p.approvals_text_en or "") + len(p.possession_text_en or "")
    total += len(p.amenities_en or "") + len(p.loan_text_en or "") + len(p.booking_amount_text_en or "")
    total += len(p.maintenance_text_en or "") + len(p.parking_and_power_text_en or "")
    if p.unit_types:
        for u in p.unit_types:
            total += len(u.name or "") + len(u.size or "") + len(u.price or "")
    if p.extra_facts_en:
        for ef in p.extra_facts_en:
            total += len(ef or "")
    return total


@router.get("")
async def get_business_profile(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    """Retrieves the working copy of the business profile, projects, and active version info."""
    org = db.query(Organization).filter(Organization.id == current_user.organization_id).first()
    if not org:
        raise HTTPException(status_code=404, detail="Organization not found")

    profile = db.query(BusinessProfile).filter(BusinessProfile.organization_id == org.id).first()

    # If no profile exists, create initial working copy
    if not profile:
        profile = BusinessProfile(
            organization_id=org.id,
            business_name_en=org.name or "Aarunya Developers",
            business_name_te="ఆరుణ్య డెవలపర్స్",
            about_en=f"{org.name} is a leading real estate developer in Hyderabad.",
            service_areas="Hyderabad",
            agent_name="మాయ",
            call_goal="both",
            visit_hours_text="ప్రతిరోజూ ఉదయం 10 నుంచి సాయంత్రం 6 వరకు",
            free_pickup_text="10 కి.మీ ఉచిత పికప్ సదుపాయం",
            qualifying_questions_en=[
                "Are you looking for a 2BHK or 3BHK flat?",
                "What is your expected timeframe for possession?",
            ],
            never_say_en=[
                "Never promise custom floor plan modifications",
                "Never quote unofficial discount percentages",
            ],
            share_contact=False,
            sales_contact_name=org.contact_name or "సేల్స్ టీమ్",
            sales_contact_phone=org.contact_phone or "",
        )
        db.add(profile)
        db.flush()

        default_proj = BusinessProfileProject(
            profile_id=profile.id,
            crm_project_id="vennela-heights",
            project_name_en="Vennela Heights",
            project_name_te="వెన్నెల హైట్స్",
            location_en="Tellapur - Usman Nagar Main Road, Hyderabad",
            nearby_places_en="Oakridge School 4km, Continental Hospital 20 mins",
            unit_types=[
                {"name": "2BHK", "size": "1245-1340 sq.ft", "price": "₹95 Lakhs - ₹1.05 Cr"},
                {"name": "3BHK", "size": "1680-1950 sq.ft", "price": "₹1.30 Cr - ₹1.55 Cr"},
            ],
            price_text_en="₹95 Lakhs to ₹1.55 Crores (Base rate ₹7,600/sq.ft)",
            approvals_text_en="HMDA Approved & Telangana RERA Registered",
            possession_text_en="December 2028 (Under Construction)",
            amenities_en="40,000 sq.ft Clubhouse, Swimming Pool, Gym, 24/7 Security",
            loan_text_en="Approved by SBI, HDFC, ICICI (up to 80% loan)",
            booking_amount_text_en="₹5 Lakhs booking token",
            maintenance_text_en="₹3 per sq.ft / month",
            parking_and_power_text_en="1 covered parking for 2BHK, 2 for 3BHK. 100% power backup.",
            is_default=True,
            order_index=0,
        )
        db.add(default_proj)
        db.commit()
        db.refresh(profile)

    projects_db = (
        db.query(BusinessProfileProject)
        .filter(BusinessProfileProject.profile_id == profile.id)
        .order_by(BusinessProfileProject.order_index.asc())
        .all()
    )

    # Active published version
    active_ver = (
        db.query(CrmProfileVersion)
        .filter(CrmProfileVersion.organization_id == org.id, CrmProfileVersion.status == "ACTIVE")
        .order_by(CrmProfileVersion.version.desc())
        .first()
    )

    can_edit = (current_user.role or "").upper() in {"ADMIN", "OWNER"}

    return {
        "can_edit": can_edit,
        "profile": {
            "business_name_en": profile.business_name_en,
            "business_name_te": profile.business_name_te or "",
            "about_en": profile.about_en or "",
            "service_areas": profile.service_areas or "",
            "agent_name": profile.agent_name or "మాయ",
            "call_goal": profile.call_goal or "both",
            "visit_hours_text": profile.visit_hours_text or "",
            "free_pickup_text": profile.free_pickup_text or "",
            "qualifying_questions_en": profile.qualifying_questions_en or [],
            "never_say_en": profile.never_say_en or [],
            "share_contact": profile.share_contact,
            "sales_contact_name": profile.sales_contact_name or "",
            "sales_contact_phone": profile.sales_contact_phone or "",
            "updated_at": profile.updated_at.isoformat() if profile.updated_at else None,
        },
        "projects": [
            {
                "id": p.id,
                "crm_project_id": p.crm_project_id,
                "project_name_en": p.project_name_en,
                "project_name_te": p.project_name_te or "",
                "location_en": p.location_en or "",
                "nearby_places_en": p.nearby_places_en or "",
                "unit_types": p.unit_types or [],
                "price_text_en": p.price_text_en or "",
                "approvals_text_en": p.approvals_text_en or "",
                "possession_text_en": p.possession_text_en or "",
                "amenities_en": p.amenities_en or "",
                "loan_text_en": p.loan_text_en or "",
                "booking_amount_text_en": p.booking_amount_text_en or "",
                "maintenance_text_en": p.maintenance_text_en or "",
                "parking_and_power_text_en": p.parking_and_power_text_en or "",
                "extra_facts_en": p.extra_facts_en or [],
                "is_default": p.is_default,
                "facts_te": p.facts_te or "",
                "english_lines": p.english_lines or [],
                "order_index": p.order_index,
            }
            for p in projects_db
        ],
        "active_version": {
            "version": active_ver.version,
            "published_at": active_ver.published_at.isoformat(),
            "published_by": active_ver.published_by,
            "project_count": active_ver.project_count,
            "facts_hash": active_ver.facts_hash,
        }
        if active_ver
        else None,
    }


@router.put("")
async def save_business_profile(
    data: ProfileDataSchema,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    """Autosaves or manually updates the working copy in the CRM."""
    if (current_user.role or "").upper() not in {"ADMIN", "OWNER"}:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only administrators can edit business profiles",
        )

    if not data.projects or len(data.projects) == 0:
        raise HTTPException(status_code=422, detail="At least one project is required")
    if len(data.projects) > 20:
        raise HTTPException(status_code=422, detail="At most 20 projects are allowed per organization")

    # 1. Sanitize Profile level fields
    business_name_en = sanitize_input(data.business_name_en, 255, "business_name_en")
    business_name_te = sanitize_input(data.business_name_te, 255, "business_name_te")
    about_en = sanitize_input(data.about_en, 1000, "about_en")
    service_areas = sanitize_input(data.service_areas, 500, "service_areas")
    agent_name = sanitize_input(data.agent_name or "మాయ", 64, "agent_name")
    call_goal = data.call_goal if data.call_goal in {"site_visit", "callback", "both"} else "both"
    visit_hours_text = sanitize_input(data.visit_hours_text, 255, "visit_hours_text")
    free_pickup_text = sanitize_input(data.free_pickup_text, 255, "free_pickup_text")
    sales_contact_name = sanitize_input(data.sales_contact_name, 128, "sales_contact_name")
    sales_contact_phone = sanitize_input(data.sales_contact_phone, 32, "sales_contact_phone")

    # Sanitize qualifying questions (max 5, max 120 chars)
    qualifying_questions = []
    for idx, q in enumerate(data.qualifying_questions_en or []):
        if idx >= 5:
            break
        cleaned_q = sanitize_input(q, 120, f"qualifying_question_{idx + 1}")
        if cleaned_q:
            qualifying_questions.append(cleaned_q)

    # Sanitize never say (max 20, max 100 chars)
    never_say = []
    for idx, n in enumerate(data.never_say_en or []):
        if idx >= 20:
            break
        cleaned_n = sanitize_input(n, 100, f"never_say_{idx + 1}")
        if cleaned_n:
            never_say.append(cleaned_n)

    # 2. Validate projects & limits
    has_default = False
    sanitized_projects: List[Dict[str, Any]] = []

    for idx, p in enumerate(data.projects):
        p_len = calculate_project_english_length(p)
        if p_len > 6000:
            raise HTTPException(
                status_code=422,
                detail=f"Project '{p.project_name_en}' English source exceeds 6,000 characters limit ({p_len} chars)",
            )

        name_en = sanitize_input(p.project_name_en, 255, f"project_{idx + 1}_name_en")
        name_te = sanitize_input(p.project_name_te, 255, f"project_{idx + 1}_name_te")
        location_en = sanitize_input(p.location_en, 255, f"project_{idx + 1}_location_en")
        nearby_places_en = sanitize_input(p.nearby_places_en, 1000, f"project_{idx + 1}_nearby_places_en")
        price_text_en = sanitize_input(p.price_text_en, 255, f"project_{idx + 1}_price_text_en")
        approvals_text_en = sanitize_input(p.approvals_text_en, 255, f"project_{idx + 1}_approvals_text_en")
        possession_text_en = sanitize_input(p.possession_text_en, 255, f"project_{idx + 1}_possession_text_en")
        amenities_en = sanitize_input(p.amenities_en, 1000, f"project_{idx + 1}_amenities_en")
        loan_text_en = sanitize_input(p.loan_text_en, 255, f"project_{idx + 1}_loan_text_en")
        booking_amount_text_en = sanitize_input(p.booking_amount_text_en, 255, f"project_{idx + 1}_booking_amount_text_en")
        maintenance_text_en = sanitize_input(p.maintenance_text_en, 255, f"project_{idx + 1}_maintenance_text_en")
        parking_and_power_text_en = sanitize_input(p.parking_and_power_text_en, 255, f"project_{idx + 1}_parking_and_power_text_en")

        # Extra facts (max 20, max 200 chars each)
        extra_facts = []
        for e_idx, ef in enumerate(p.extra_facts_en or []):
            if e_idx >= 20:
                break
            cleaned_ef = sanitize_input(ef, 200, f"project_{idx + 1}_extra_fact_{e_idx + 1}")
            if cleaned_ef:
                extra_facts.append(cleaned_ef)

        is_def = bool(p.is_default)
        if is_def:
            if has_default:
                is_def = False
            else:
                has_default = True

        sanitized_projects.append({
            "id": p.id,
            "crm_project_id": p.crm_project_id or generate_uuid(),
            "project_name_en": name_en,
            "project_name_te": name_te,
            "location_en": location_en,
            "nearby_places_en": nearby_places_en,
            "unit_types": [u.model_dump() for u in (p.unit_types or [])],
            "price_text_en": price_text_en,
            "approvals_text_en": approvals_text_en,
            "possession_text_en": possession_text_en,
            "amenities_en": amenities_en,
            "loan_text_en": loan_text_en,
            "booking_amount_text_en": booking_amount_text_en,
            "maintenance_text_en": maintenance_text_en,
            "parking_and_power_text_en": parking_and_power_text_en,
            "extra_facts_en": extra_facts,
            "is_default": is_def,
            "facts_te": p.facts_te or "",
            "english_lines": p.english_lines or [],
            "order_index": idx,
        })

    if not has_default and len(sanitized_projects) > 0:
        sanitized_projects[0]["is_default"] = True

    # 3. Save to DB
    profile = db.query(BusinessProfile).filter(BusinessProfile.organization_id == current_user.organization_id).first()
    if not profile:
        profile = BusinessProfile(organization_id=current_user.organization_id)
        db.add(profile)
        db.flush()

    profile.business_name_en = business_name_en
    profile.business_name_te = business_name_te
    profile.about_en = about_en
    profile.service_areas = service_areas
    profile.agent_name = agent_name
    profile.call_goal = call_goal
    profile.visit_hours_text = visit_hours_text
    profile.free_pickup_text = free_pickup_text
    profile.qualifying_questions_en = qualifying_questions
    profile.never_say_en = never_say
    profile.share_contact = bool(data.share_contact)
    profile.sales_contact_name = sales_contact_name
    profile.sales_contact_phone = sales_contact_phone
    profile.updated_at = datetime.now(timezone.utc)

    # Re-sync projects
    existing_projects = (
        db.query(BusinessProfileProject)
        .filter(BusinessProfileProject.profile_id == profile.id)
        .all()
    )
    existing_map = {p.id: p for p in existing_projects}
    retained_ids = set()

    for p_data in sanitized_projects:
        p_id = p_data.get("id")
        proj_obj = existing_map.get(p_id) if p_id else None
        if not proj_obj:
            proj_obj = BusinessProfileProject(profile_id=profile.id)
            db.add(proj_obj)

        proj_obj.crm_project_id = p_data["crm_project_id"]
        proj_obj.project_name_en = p_data["project_name_en"]
        proj_obj.project_name_te = p_data["project_name_te"]
        proj_obj.location_en = p_data["location_en"]
        proj_obj.nearby_places_en = p_data["nearby_places_en"]
        proj_obj.unit_types = p_data["unit_types"]
        proj_obj.price_text_en = p_data["price_text_en"]
        proj_obj.approvals_text_en = p_data["approvals_text_en"]
        proj_obj.possession_text_en = p_data["possession_text_en"]
        proj_obj.amenities_en = p_data["amenities_en"]
        proj_obj.loan_text_en = p_data["loan_text_en"]
        proj_obj.booking_amount_text_en = p_data["booking_amount_text_en"]
        proj_obj.maintenance_text_en = p_data["maintenance_text_en"]
        proj_obj.parking_and_power_text_en = p_data["parking_and_power_text_en"]
        proj_obj.extra_facts_en = p_data["extra_facts_en"]
        proj_obj.is_default = p_data["is_default"]
        proj_obj.facts_te = p_data["facts_te"]
        proj_obj.english_lines = p_data["english_lines"]
        proj_obj.order_index = p_data["order_index"]
        proj_obj.updated_at = datetime.now(timezone.utc)

        db.flush()
        retained_ids.add(proj_obj.id)

    # Delete removed projects
    for ep in existing_projects:
        if ep.id not in retained_ids:
            db.delete(ep)

    db.commit()
    return {"ok": True, "message": "Working copy saved successfully", "updated_at": profile.updated_at.isoformat()}


@router.post("/draft")
async def generate_draft(
    data: Optional[ProfileDataSchema] = None,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    """Generates an approved-format Telugu knowledge pack draft using the Voice Platform."""
    if (current_user.role or "").upper() not in {"ADMIN", "OWNER"}:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only administrators can generate drafts",
        )

    # If data provided in body, save working copy first
    if data:
        await save_business_profile(data, current_user, db)

    profile = db.query(BusinessProfile).filter(BusinessProfile.organization_id == current_user.organization_id).first()
    if not profile:
        raise HTTPException(status_code=404, detail="Business profile not found")

    projects = (
        db.query(BusinessProfileProject)
        .filter(BusinessProfileProject.profile_id == profile.id)
        .order_by(BusinessProfileProject.order_index.asc())
        .all()
    )

    if not projects:
        raise HTTPException(status_code=422, detail="No projects configured")

    payload = {
        "business_name_en": profile.business_name_en,
        "business_name_te": profile.business_name_te,
        "about_en": profile.about_en,
        "service_areas": profile.service_areas,
        "agent_name": profile.agent_name,
        "call_goal": profile.call_goal,
        "visit_hours_text": profile.visit_hours_text,
        "free_pickup_text": profile.free_pickup_text,
        "qualifying_questions_en": profile.qualifying_questions_en,
        "never_say_en": profile.never_say_en,
        "share_contact": profile.share_contact,
        "sales_contact_name": profile.sales_contact_name,
        "sales_contact_phone": profile.sales_contact_phone,
        "projects": [
            {
                "crm_project_id": p.crm_project_id,
                "project_name_en": p.project_name_en,
                "project_name_te": p.project_name_te,
                "location_en": p.location_en,
                "nearby_places_en": p.nearby_places_en,
                "unit_types": p.unit_types,
                "price_text_en": p.price_text_en,
                "approvals_text_en": p.approvals_text_en,
                "possession_text_en": p.possession_text_en,
                "amenities_en": p.amenities_en,
                "loan_text_en": p.loan_text_en,
                "booking_amount_text_en": p.booking_amount_text_en,
                "maintenance_text_en": p.maintenance_text_en,
                "parking_and_power_text_en": p.parking_and_power_text_en,
                "extra_facts_en": p.extra_facts_en,
                "is_default": p.is_default,
            }
            for p in projects
        ],
    }

    result = await voice_service_client.generate_profile_draft(payload, org_id=current_user.organization_id)

    if not result.ok:
        if result.status_code == 429:
            raise HTTPException(
                status_code=429,
                detail=result.data.get("message") or "Daily draft limit (20/day) exceeded. Please try again tomorrow.",
            )
        raise HTTPException(
            status_code=result.status_code or 503,
            detail=result.error or "Voice draft service failed",
        )

    draft_data = result.data
    # Update working copy with generated draft facts
    if "projects" in draft_data and isinstance(draft_data["projects"], list):
        for gen_p in draft_data["projects"]:
            matching_db_p = next((p for p in projects if p.crm_project_id == gen_p.get("crm_project_id")), None)
            if matching_db_p:
                matching_db_p.facts_te = gen_p.get("facts_te") or ""
                matching_db_p.english_lines = gen_p.get("english_lines") or []
                if gen_p.get("name_te"):
                    matching_db_p.project_name_te = gen_p.get("name_te")

    if draft_data.get("company_name_te") and not profile.business_name_te:
        profile.business_name_te = draft_data.get("company_name_te")

    db.commit()

    return draft_data


@router.post("/publish")
async def publish_profile(
    publish_req: PublishSchema,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    """Approves and publishes the current working profile to the Voice Platform."""
    if (current_user.role or "").upper() not in {"ADMIN", "OWNER"}:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only administrators can publish business profiles",
        )

    if not publish_req.approval_confirmed:
        raise HTTPException(
            status_code=422,
            detail="You must verify and approve the Telugu knowledge pack before publishing.",
        )

    profile = db.query(BusinessProfile).filter(BusinessProfile.organization_id == current_user.organization_id).first()
    if not profile:
        raise HTTPException(status_code=404, detail="No business profile found")

    projects = (
        db.query(BusinessProfileProject)
        .filter(BusinessProfileProject.profile_id == profile.id)
        .order_by(BusinessProfileProject.order_index.asc())
        .all()
    )

    if not projects:
        raise HTTPException(status_code=422, detail="At least one project is required to publish.")

    # Check facts_te exist on all projects
    for p in projects:
        if not p.facts_te or not p.facts_te.strip():
            raise HTTPException(
                status_code=422,
                detail=f"Project '{p.project_name_en}' does not have generated/approved Telugu facts.",
            )

    # Determine next version number
    max_ver_row = (
        db.query(CrmProfileVersion.version)
        .filter(CrmProfileVersion.organization_id == current_user.organization_id)
        .order_by(CrmProfileVersion.version.desc())
        .first()
    )
    next_version = (max_ver_row[0] + 1) if max_ver_row else 1

    payload = {
        "version": next_version,
        "business_name_en": profile.business_name_en,
        "business_name_te": profile.business_name_te or profile.business_name_en,
        "about_en": profile.about_en,
        "service_areas": profile.service_areas,
        "agent_name": profile.agent_name or "మాయ",
        "call_goal": profile.call_goal or "both",
        "visit_hours_text": profile.visit_hours_text,
        "free_pickup_text": profile.free_pickup_text,
        "qualifying_questions_en": profile.qualifying_questions_en or [],
        "never_say_en": profile.never_say_en or [],
        "share_contact": profile.share_contact,
        "sales_contact_name": profile.sales_contact_name,
        "sales_contact_phone": profile.sales_contact_phone,
        "published_by": current_user.email,
        "projects": [
            {
                "crm_project_id": p.crm_project_id,
                "project_name_en": p.project_name_en,
                "project_name_te": p.project_name_te or p.project_name_en,
                "facts_te": p.facts_te.strip(),
                "is_default": p.is_default,
            }
            for p in projects
        ],
    }

    # Push to Voice Platform
    result = await voice_service_client.publish_business_profile(payload, org_id=current_user.organization_id)

    if not result.ok:
        if result.status_code == 422:
            raise HTTPException(
                status_code=422,
                detail=result.data.get("message") or "Validation of facts failed on voice platform.",
            )
        raise HTTPException(
            status_code=result.status_code or 503,
            detail=result.error or "Failed to publish business profile to voice platform",
        )

    resp_data = result.data
    facts_hash = resp_data.get("facts_hash")

    # Mark existing active versions as SUPERSEDED
    db.query(CrmProfileVersion).filter(
        CrmProfileVersion.organization_id == current_user.organization_id,
        CrmProfileVersion.status == "ACTIVE",
    ).update({"status": "SUPERSEDED"})

    # Store new version in CRM
    snapshot = {
        "profile": {
            "business_name_en": profile.business_name_en,
            "business_name_te": profile.business_name_te,
            "about_en": profile.about_en,
            "service_areas": profile.service_areas,
            "agent_name": profile.agent_name,
            "call_goal": profile.call_goal,
            "visit_hours_text": profile.visit_hours_text,
            "free_pickup_text": profile.free_pickup_text,
            "qualifying_questions_en": profile.qualifying_questions_en,
            "never_say_en": profile.never_say_en,
            "share_contact": profile.share_contact,
            "sales_contact_name": profile.sales_contact_name,
            "sales_contact_phone": profile.sales_contact_phone,
        },
        "projects": [
            {
                "crm_project_id": p.crm_project_id,
                "project_name_en": p.project_name_en,
                "project_name_te": p.project_name_te,
                "location_en": p.location_en,
                "nearby_places_en": p.nearby_places_en,
                "unit_types": p.unit_types,
                "price_text_en": p.price_text_en,
                "approvals_text_en": p.approvals_text_en,
                "possession_text_en": p.possession_text_en,
                "amenities_en": p.amenities_en,
                "loan_text_en": p.loan_text_en,
                "booking_amount_text_en": p.booking_amount_text_en,
                "maintenance_text_en": p.maintenance_text_en,
                "parking_and_power_text_en": p.parking_and_power_text_en,
                "extra_facts_en": p.extra_facts_en,
                "is_default": p.is_default,
                "facts_te": p.facts_te,
                "english_lines": p.english_lines,
            }
            for p in projects
        ],
    }

    new_ver = CrmProfileVersion(
        organization_id=current_user.organization_id,
        version=next_version,
        published_by=current_user.email,
        published_at=datetime.now(timezone.utc),
        project_count=len(projects),
        facts_hash=facts_hash,
        snapshot=snapshot,
        status="ACTIVE",
    )
    db.add(new_ver)
    db.commit()

    return {
        "ok": True,
        "version": next_version,
        "published_at": new_ver.published_at.isoformat(),
        "facts_hash": facts_hash,
        "project_count": len(projects),
    }


@router.get("/history")
async def get_version_history(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> List[Dict[str, Any]]:
    """Lists published profile versions for the organization."""
    versions = (
        db.query(CrmProfileVersion)
        .filter(CrmProfileVersion.organization_id == current_user.organization_id)
        .order_by(CrmProfileVersion.version.desc())
        .all()
    )

    return [
        {
            "id": v.id,
            "version": v.version,
            "published_at": v.published_at.isoformat(),
            "published_by": v.published_by,
            "project_count": v.project_count,
            "facts_hash": v.facts_hash,
            "status": v.status,
        }
        for v in versions
    ]


@router.post("/rollback")
async def rollback_to_version(
    req: RollbackSchema,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    """Rolls back by publishing a past version's snapshot as version N+1."""
    if (current_user.role or "").upper() not in {"ADMIN", "OWNER"}:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only administrators can rollback versions",
        )

    target_ver = (
        db.query(CrmProfileVersion)
        .filter(
            CrmProfileVersion.organization_id == current_user.organization_id,
            CrmProfileVersion.version == req.version,
        )
        .first()
    )
    if not target_ver:
        raise HTTPException(status_code=404, detail=f"Version {req.version} not found")

    snapshot = target_ver.snapshot
    p_data = snapshot.get("profile", {})
    projects_data = snapshot.get("projects", [])

    # Restore working copy
    profile = db.query(BusinessProfile).filter(BusinessProfile.organization_id == current_user.organization_id).first()
    if profile:
        profile.business_name_en = p_data.get("business_name_en", profile.business_name_en)
        profile.business_name_te = p_data.get("business_name_te", profile.business_name_te)
        profile.about_en = p_data.get("about_en", profile.about_en)
        profile.service_areas = p_data.get("service_areas", profile.service_areas)
        profile.agent_name = p_data.get("agent_name", profile.agent_name)
        profile.call_goal = p_data.get("call_goal", profile.call_goal)
        profile.visit_hours_text = p_data.get("visit_hours_text", profile.visit_hours_text)
        profile.free_pickup_text = p_data.get("free_pickup_text", profile.free_pickup_text)
        profile.qualifying_questions_en = p_data.get("qualifying_questions_en", [])
        profile.never_say_en = p_data.get("never_say_en", [])
        profile.share_contact = bool(p_data.get("share_contact", False))
        profile.sales_contact_name = p_data.get("sales_contact_name")
        profile.sales_contact_phone = p_data.get("sales_contact_phone")

    # Recreate projects
    db.query(BusinessProfileProject).filter(BusinessProfileProject.profile_id == profile.id).delete()
    for idx, p in enumerate(projects_data):
        new_p = BusinessProfileProject(
            profile_id=profile.id,
            crm_project_id=p.get("crm_project_id", generate_uuid()),
            project_name_en=p.get("project_name_en", ""),
            project_name_te=p.get("project_name_te", ""),
            location_en=p.get("location_en", ""),
            nearby_places_en=p.get("nearby_places_en", ""),
            unit_types=p.get("unit_types", []),
            price_text_en=p.get("price_text_en", ""),
            approvals_text_en=p.get("approvals_text_en", ""),
            possession_text_en=p.get("possession_text_en", ""),
            amenities_en=p.get("amenities_en", ""),
            loan_text_en=p.get("loan_text_en", ""),
            booking_amount_text_en=p.get("booking_amount_text_en", ""),
            maintenance_text_en=p.get("maintenance_text_en", ""),
            parking_and_power_text_en=p.get("parking_and_power_text_en", ""),
            extra_facts_en=p.get("extra_facts_en", []),
            is_default=bool(p.get("is_default", False)),
            facts_te=p.get("facts_te", ""),
            english_lines=p.get("english_lines", []),
            order_index=idx,
        )
        db.add(new_p)

    db.commit()

    # Now publish restored profile
    return await publish_profile(PublishSchema(approval_confirmed=True), current_user, db)


@router.get("/preview")
async def preview_knowledge_facts(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    """Returns the approved Telugu facts lines of each project, numbered, exactly as in the prompt."""
    profile = db.query(BusinessProfile).filter(BusinessProfile.organization_id == current_user.organization_id).first()
    if not profile:
        raise HTTPException(status_code=404, detail="No business profile found")

    projects = (
        db.query(BusinessProfileProject)
        .filter(BusinessProfileProject.profile_id == profile.id)
        .order_by(BusinessProfileProject.order_index.asc())
        .all()
    )

    return {
        "company_name": profile.business_name_te or profile.business_name_en,
        "agent_name": profile.agent_name,
        "projects": [
            {
                "crm_project_id": p.crm_project_id,
                "project_name": p.project_name_te or p.project_name_en,
                "is_default": p.is_default,
                "facts_te": p.facts_te or "",
                "lines": [line.strip() for line in (p.facts_te or "").split("\n") if line.strip()],
            }
            for p in projects
        ],
    }
