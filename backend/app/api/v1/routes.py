from fastapi import APIRouter, HTTPException, Query, Response, Request, Depends
from fastapi.responses import StreamingResponse
from typing import Optional, Any
from app.models.schemas import (
    FetchBusinessesRequest,
    AnalyzeWebsiteRequest,
    RunPipelineRequest,
    LeadFilters,
    LeadWithBusiness,
    ExportRequest,
    PipelineRequestCreate,
    DeleteLeadsByFilterRequest,
    BatchAuditRequest,
    BatchAuditResponse,
    BatchAuditStatusResponse,
)
from app.models.research import ManualResearchCreate, ManualResearchCorrection
from app.services.database import db
from app.services import database as database_module
from app.services.audit_queue import audit_queue
import csv
import io
import json
import os
import sys
import subprocess
import threading
import httpx
from pathlib import Path
import ipaddress
from urllib.parse import urlsplit
from uuid import UUID

RESEARCH_SCRIPT = str(Path.home() / ".hermes" / "scripts" / "orpaq-research.py")

router = APIRouter()


@router.get("/health")
async def health_check():
    return {"status": "healthy", "service": "orpaq-ai"}


def require_local_research_request(request: Request):
    """Additional local-only guard, not an authentication system."""
    def local_host(host: Optional[str]) -> bool:
        if host == "localhost":
            return True
        try:
            return bool(host and ipaddress.ip_address(host).is_loopback)
        except ValueError:
            return False

    # Check the actual request peer as exposed by ASGI, Host and browser Origin.
    # Never expose this API through a proxy or trust injected forwarding headers.
    try:
        host = urlsplit("//" + request.headers.get("host", "")).hostname
        origin = request.headers.get("origin")
        origin_parts = urlsplit(origin) if origin else None
    except ValueError:
        raise HTTPException(status_code=403, detail="Local research only")
    if (not request.client or not local_host(request.client.host) or not local_host(host) or
            (origin_parts is not None and
             (origin_parts.scheme not in ("http", "https") or not local_host(origin_parts.hostname)))):
        raise HTTPException(status_code=403, detail="Local research only")


@router.post("/research-candidates", status_code=201, dependencies=[Depends(require_local_research_request)])
async def create_research_candidate(request: ManualResearchCreate, response: Response):
    try:
        candidate, inserted = db.create_research_candidate(request.model_dump(mode="json"))
    except ValueError:
        raise HTTPException(status_code=409, detail="Candidate already exists with different research")
    if not inserted:
        response.status_code = 200
    return candidate


@router.put("/research-candidates/{candidate_id}", dependencies=[Depends(require_local_research_request)])
async def correct_research_candidate(candidate_id: UUID, request: ManualResearchCorrection):
    try:
        return db.correct_research_candidate(
            str(candidate_id), request.expected_revision,
            request.model_dump(mode="json", exclude={"expected_revision"}),
        )
    except LookupError:
        raise HTTPException(status_code=404, detail="Research candidate not found")
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc))


@router.get("/research-candidates", dependencies=[Depends(require_local_research_request)])
async def list_research_candidates(limit: int = Query(100, ge=1, le=500),
                                   cursor: Optional[UUID] = Query(None)):
    try:
        return db.get_research_candidate_page(limit, str(cursor) if cursor is not None else None)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from None


@router.post("/fetch-businesses")
async def fetch_businesses(request: FetchBusinessesRequest):
    """
    Discover businesses via the research engine (Playwright-based Google Maps scraping).
    Falls back to web_search if Maps scraping fails.
    """
    # Run the research engine's discover subcommand
    limit = request.limit or 20
    try:
        result = subprocess.run(
            [sys.executable or "python3", RESEARCH_SCRIPT, "discover",
             request.location, request.category, "--max", str(limit)],
            capture_output=True, text=True, timeout=120,
        )
        # Check DB for results
        recent_runs = db.get_pipeline_runs(limit=1)
        run_info = recent_runs[0] if recent_runs else {}
        stored_biz = db.get_businesses(location=request.location, category=request.category)
        return {
            "location": request.location,
            "category": request.category,
            "found": run_info.get("businesses_found", len(stored_biz)),
            "stored": len(stored_biz),
            "businesses": stored_biz[:10],
            "run_id": run_info.get("id"),
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/analyze-website")
async def analyze_website(request: AnalyzeWebsiteRequest):
    """
    Analyze a single business's website using the research engine.
    """
    business = db.get_business(request.business_id)
    if not business:
        raise HTTPException(status_code=404, detail="Business not found")
    if not business.get("website"):
        raise HTTPException(status_code=400, detail="No website to analyze")

    # Use the research engine to analyze
    try:
        # Run the analysis engine on this specific business
        result = subprocess.run(
            [sys.executable or "python3", RESEARCH_SCRIPT, "analyze",
             business.get("location", ""), business.get("category", ""), "--max", "10"],
            capture_output=True, text=True, timeout=120,
        )
        # Return the stored analysis from DB
        analysis = db.get_analysis(request.business_id)
        if not analysis:
            return {
                "business_id": request.business_id,
                "analysis_status": "error",
                "message": "Analysis did not produce results",
            }
        return analysis
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/leads")
async def get_leads(
    priority: Optional[str] = Query(None),
    min_score: Optional[int] = Query(None),
    max_score: Optional[int] = Query(None),
    has_website: Optional[bool] = Query(None),
    location: Optional[str] = Query(None),
    category: Optional[str] = Query(None),
    search: Optional[str] = Query(None),
    limit: int = Query(100, le=500),
):
    filters = {}
    if priority:
        filters["priority"] = priority
    if min_score is not None:
        filters["min_score"] = min_score
    if max_score is not None:
        filters["max_score"] = max_score

    leads = db.get_leads(filters=filters, limit=limit)

    if location or category or search or has_website is not None:
        filtered = []
        for lead in leads:
            business = lead.get("businesses", {})
            if (
                location
                and location.lower() not in business.get("location", "").lower()
            ):
                continue
            if category and category.lower() != business.get("category", "").lower():
                continue
            if search and search.lower() not in business.get("name", "").lower():
                continue
            if has_website is not None:
                has_site = bool(business.get("website"))
                if has_site != has_website:
                    continue
            filtered.append(lead)
        leads = filtered

    return {"total": len(leads), "leads": leads}


@router.get("/leads/{lead_id}")
async def get_lead(lead_id: str):
    lead = db.get_lead(lead_id)
    if not lead:
        raise HTTPException(status_code=404, detail="Lead not found")
    return lead


@router.get("/stats")
async def get_stats():
    stats = db.get_lead_stats()
    businesses = db.get_businesses(limit=1000)

    # Count analyses from SQLite
    try:
        cur = db.conn.execute("SELECT COUNT(*) as c FROM analyses")
        analyses_count = cur.fetchone()["c"]
    except:
        analyses_count = 0

    return {
        "leads": stats,
        "total_businesses": len(businesses),
        "total_analyses": analyses_count,
    }


@router.post("/run-pipeline")
async def run_pipeline(request: RunPipelineRequest):
    """
    Run the full lead research pipeline via the Hermes research engine.
    Launches in background thread; create a pipeline_run record immediately.
    """
    if not Path(RESEARCH_SCRIPT).is_file():
        raise HTTPException(status_code=503, detail="Local research worker is not installed")

    try:
        run_id = db.create_pipeline_run(request.location, request.category)
    except Exception:
        raise HTTPException(status_code=503, detail="Could not record pipeline run")

    def finish_failed(message: str):
        db.finish_pipeline_run(run_id, failure=message)

    def run_in_background():
        try:
            # Use the same configured SQLite file as this API. The independently
            # installed worker must honor SQLITE_PATH and the supplied run ID.
            result = subprocess.run(
                [sys.executable or "python3", RESEARCH_SCRIPT, "full",
                 request.location, request.category, "--max", str(request.limit or 20),
                 "--run-id", run_id],
                capture_output=True, text=True, timeout=300,
                env={**os.environ, "SQLITE_PATH": str(database_module.DB_PATH.resolve())},
            )
            if result.returncode != 0:
                finish_failed(f"Research worker exited with code {result.returncode}")
                return
            # A zero exit code alone is not a receipt for a discovery run.
            # The worker must acknowledge this specific run in SQLite.
            db.finish_pipeline_run(run_id)
        except subprocess.TimeoutExpired:
            finish_failed("Research worker timed out")
        except Exception:
            # Avoid forwarding worker output / environment secrets to the API.
            finish_failed("Research worker could not finish")

    thread = threading.Thread(target=run_in_background, daemon=True)
    try:
        thread.start()
    except Exception:
        finish_failed("Research worker could not start")
        raise HTTPException(status_code=503, detail="Could not start research worker")

    return {
        "run_id": run_id,
        "status": "running",
        "location": request.location,
        "category": request.category,
        "message": "Pipeline started. Refresh the dashboard to see results.",
    }


CSV_EXPORT_HEADERS = [
    "Business Name",
    "Website",
    "Phone",
    "Email",
    "Category",
    "Location",
    "Address",
    "Rating",
    "Reviews Count",
    "Source",
    "Lead Score",
    "Priority",
    "Outreach Message",
    "Redesign Suggestions",
    "PageSpeed Score",
    "PageSpeed Issues",
    "Mobile Friendly",
    "AI UI Score",
    "Outdated",
    "AI Issues",
    "AI Suggestions",
]


def format_lead_csv_row(lead: dict) -> list[str]:
    b = lead.get("businesses", {}) or {}
    a = lead.get("analyses", {}) or {}

    def format_bool(val: Optional[bool]) -> str:
        if val is True:
            return "Yes"
        elif val is False:
            return "No"
        return ""

    def format_json_field(val: Any) -> str:
        if val is None:
            return ""
        if isinstance(val, (list, dict)):
            return json.dumps(val, ensure_ascii=False)
        return str(val)

    return [
        b.get("name") or "",
        b.get("website") or "",
        b.get("phone") or "",
        b.get("email") or "",
        b.get("category") or "",
        b.get("location") or "",
        b.get("address") or "",
        str(b.get("rating")) if b.get("rating") is not None else "",
        str(b.get("reviews_count")) if b.get("reviews_count") is not None else "",
        b.get("source") or "",
        str(lead.get("lead_score")) if lead.get("lead_score") is not None else "",
        lead.get("priority") or "",
        lead.get("outreach_message") or "",
        lead.get("redesign_suggestions") or "",
        str(a.get("pagespeed_score")) if a.get("pagespeed_score") is not None else "",
        format_json_field(a.get("pagespeed_issues")),
        format_bool(a.get("mobile_friendly")),
        str(a.get("ai_ui_score")) if a.get("ai_ui_score") is not None else "",
        format_bool(a.get("ai_outdated")),
        format_json_field(a.get("ai_issues")),
        a.get("ai_suggestions") or "",
    ]


def generate_csv_stream(leads: list[dict]):
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(CSV_EXPORT_HEADERS)
    yield output.getvalue()
    output.seek(0)
    output.truncate(0)

    for lead in leads:
        writer.writerow(format_lead_csv_row(lead))
        yield output.getvalue()
        output.seek(0)
        output.truncate(0)


def _build_db_filters(lead_filters: Optional[LeadFilters]) -> dict:
    if not lead_filters:
        return {}
    filters = {}
    if lead_filters.priority:
        filters["priority"] = lead_filters.priority
    if lead_filters.min_score is not None:
        filters["min_score"] = lead_filters.min_score
    if lead_filters.max_score is not None:
        filters["max_score"] = lead_filters.max_score
    if lead_filters.has_website is not None:
        filters["has_website"] = lead_filters.has_website
    if lead_filters.location:
        filters["location"] = lead_filters.location
    if lead_filters.category:
        filters["category"] = lead_filters.category
    if lead_filters.search:
        filters["search"] = lead_filters.search
    return filters


@router.post("/export")
async def export_leads(request: ExportRequest):
    db_filters = _build_db_filters(request.filters)
    limit = request.limit or 50000
    leads = db.get_leads(filters=db_filters, limit=limit)

    if request.format == "json":
        return {"leads": leads}

    if request.direct_download is False:
        output = io.StringIO()
        writer = csv.writer(output)
        writer.writerow(CSV_EXPORT_HEADERS)
        for lead in leads:
            writer.writerow(format_lead_csv_row(lead))
        return {"format": "csv", "data": output.getvalue()}

    return StreamingResponse(
        generate_csv_stream(leads),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="leads_export.csv"'},
    )


@router.get("/export/csv")
async def export_leads_csv(
    priority: Optional[str] = Query(None),
    min_score: Optional[int] = Query(None),
    max_score: Optional[int] = Query(None),
    has_website: Optional[bool] = Query(None),
    location: Optional[str] = Query(None),
    category: Optional[str] = Query(None),
    search: Optional[str] = Query(None),
    limit: int = Query(50000, le=100000),
):
    filters = {}
    if priority:
        filters["priority"] = priority
    if min_score is not None:
        filters["min_score"] = min_score
    if max_score is not None:
        filters["max_score"] = max_score
    if has_website is not None:
        filters["has_website"] = has_website
    if location:
        filters["location"] = location
    if category:
        filters["category"] = category
    if search:
        filters["search"] = search

    leads = db.get_leads(filters=filters, limit=limit)
    return StreamingResponse(
        generate_csv_stream(leads),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="leads_export.csv"'},
    )


@router.post("/audit/batch", response_model=BatchAuditResponse, status_code=202)
async def create_batch_audit(request: BatchAuditRequest):
    if not request.urls:
        raise HTTPException(status_code=400, detail="URLs list cannot be empty")
    if len(request.urls) > 100:
        raise HTTPException(status_code=400, detail="Batch size exceeds maximum limit of 100 URLs")

    batch_id = audit_queue.enqueue(
        urls=request.urls,
        screenshot_only=request.screenshot_only,
    )
    batch = audit_queue.get_batch_status(batch_id)
    return BatchAuditResponse(
        batch_id=batch_id,
        status=batch["status"],
        total_urls=batch["total_urls"],
        created_at=batch["created_at"],
        message="Batch audit queued successfully",
    )


@router.get("/audit/batch/{batch_id}", response_model=BatchAuditStatusResponse)
async def get_batch_audit_status(batch_id: str):
    batch = audit_queue.get_batch_status(batch_id)
    if not batch:
        raise HTTPException(status_code=404, detail=f"Batch audit {batch_id} not found")
    return BatchAuditStatusResponse(**batch)


@router.post("/audit/batch/{batch_id}/cancel")
async def cancel_batch_audit(batch_id: str):
    success = audit_queue.cancel_batch(batch_id)
    if not success:
        raise HTTPException(status_code=404, detail=f"Batch audit {batch_id} not found")
    return {"batch_id": batch_id, "status": "cancelled"}


@router.delete("/leads/{lead_id}")
async def delete_lead(lead_id: str):
    success = db.delete_lead(lead_id)
    if not success:
        raise HTTPException(status_code=404, detail="Lead not found")
    return {"message": "Lead deleted successfully"}


@router.delete("/leads")
async def delete_leads_by_filter(request: DeleteLeadsByFilterRequest):
    """Delete all leads matching the given filters."""
    leads = db.get_leads(
        filters={
            "priority": request.priority,
            "location": request.location,
            "category": request.category,
        },
        limit=10000,
    )
    count = 0
    for lead in leads:
        if db.delete_lead(lead["id"]):
            count += 1
    return {"message": f"Deleted {count} leads"}


@router.post("/pipeline-requests")
async def create_pipeline_request(request: PipelineRequestCreate):
    req = db.create_pipeline_request(request.location, request.category, request.limit_count)
    return req


@router.get("/pipeline-requests")
async def list_pipeline_requests(limit: int = 20):
    cur = db.conn.execute("SELECT * FROM pipeline_requests ORDER BY requested_at DESC LIMIT ?", (limit,))
    all_requests = [dict(r) for r in cur.fetchall()]
    return all_requests


@router.get("/pipeline-runs")
async def list_pipeline_runs(limit: int = 20):
    return db.get_pipeline_runs(limit)


@router.get("/suggestions")
async def get_suggestions(location: Optional[str] = Query(None), limit: int = 12):
    """
    Auto-generate lead suggestions from existing data + known categories.
    """
    known_categories = [
        {"category": "dentists", "label": "Dentists", "desc": "Need booking + credibility sites", "priority": "high"},
        {"category": "salons", "label": "Salons", "desc": "Image-heavy, portfolio matters", "priority": "high"},
        {"category": "interior-designers", "label": "Interior Designers", "desc": "Portfolio = entire sales tool", "priority": "high"},
        {"category": "gyms", "label": "Gyms", "desc": "Schedule + pricing, many on IG only", "priority": "high"},
        {"category": "real-estate", "label": "Real Estate", "desc": "Listings portals, big projects", "priority": "high"},
        {"category": "clinics", "label": "Clinics", "desc": "Booking + credibility, high budget", "priority": "high"},
        {"category": "wedding-planners", "label": "Wedding Planners", "desc": "Portfolio + inquiry funnel", "priority": "medium"},
        {"category": "architects", "label": "Architects", "desc": "Portfolio is their resume", "priority": "medium"},
        {"category": "furniture", "label": "Furniture Stores", "desc": "E-commerce / catalog sites", "priority": "medium"},
        {"category": "event-management", "label": "Event Management", "desc": "Portfolio + booking system", "priority": "medium"},
        {"category": "restaurants", "label": "Restaurants", "desc": "Menu + location, quick turnarounds", "priority": "low"},
        {"category": "agencies", "label": "Agencies", "desc": "Should know better but often don't", "priority": "low"},
    ]

    # Get existing data from DB
    existing = {}
    try:
        rows = db.conn.execute(
            "SELECT category, location, COUNT(*) as cnt FROM businesses GROUP BY category, location ORDER BY cnt DESC LIMIT 50"
        ).fetchall()
        for row in rows:
            key = f"{row['category']}|{row['location']}"
            existing[key] = {"category": row["category"], "location": row["location"], "count": row["cnt"]}
    except:
        pass

    # Get lead counts per category-location
    lead_counts = {}
    try:
        rows = db.conn.execute(
            """SELECT b.category, b.location, COUNT(*) as cnt
               FROM leads l JOIN businesses b ON l.business_id = b.id
               GROUP BY b.category, b.location ORDER BY cnt DESC LIMIT 50"""
        ).fetchall()
        for row in rows:
            key = f"{row['category']}|{row['location']}"
            lead_counts[key] = row["cnt"]
    except:
        pass

    suggestions = []
    seen_keys = set()

    # 1. From existing businesses (you found businesses here before)
    for key, data in existing.items():
        cat = data["category"]
        loc = data["location"]
        if location and location.lower() not in loc.lower():
            continue
        k = f"{cat}|{loc}"
        seen_keys.add(k)

        match = next((c for c in known_categories if c["category"] == cat), None)
        suggestions.append({
            "category": cat,
            "location": loc,
            "label": match["label"] if match else cat.title(),
            "desc": f"Found {data['count']} businesses" + (f", {lead_counts.get(k, 0)} leads" if lead_counts.get(k) else ""),
            "priority": match["priority"] if match else "medium",
            "source": "existing",
            "count": data["count"],
            "lead_count": lead_counts.get(k, 0),
        })

    # 2. Fill in recommended categories with best-guess locations
    target_locations = ["Kochi", "Trivandrum", "Kozhikode", "Thrissur", "Palakkad"]
    for cat_info in known_categories:
        if len(suggestions) >= limit + 5:
            break
        cat = cat_info["category"]

        # For each known category, suggest locations that aren't already covered
        for target_loc in target_locations:
            if location and location.lower() not in target_loc.lower():
                continue
            k = f"{cat}|{target_loc}"
            if k in seen_keys:
                continue
            if len(suggestions) >= limit + 5:
                break
            seen_keys.add(k)
            suggestions.append({
                "category": cat,
                "location": target_loc,
                "label": cat_info["label"],
                "desc": cat_info["desc"],
                "priority": cat_info["priority"],
                "source": "recommended",
                "count": 0,
                "lead_count": 0,
            })

    # Sort: existing leads first, then by priority, then by count
    priority_order = {"high": 0, "medium": 1, "low": 2}
    suggestions.sort(key=lambda s: (
        0 if s["source"] == "existing" and s["lead_count"] > 0 else
        1 if s["source"] == "existing" else 2,
        priority_order.get(s["priority"], 3),
        -s.get("lead_count", 0),
    ))

    return suggestions[:limit]

@router.post("/leads/{lead_id}/enrich")
async def enrich_lead(lead_id: str):
    """Re-trigger single-lead visual enrichment."""
    try:
        subprocess.run(
            ["hermes", "run", "-s", "orpaq-browser-search", "-c", f"enrich {lead_id}"],
            capture_output=True, text=True, timeout=300,
        )
        lead = db.get_lead(lead_id)
        if not lead:
            raise HTTPException(status_code=404, detail="Lead not found")
        return lead
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@router.post("/leads/{lead_id}/whatsapp")
async def send_whatsapp(lead_id: str):
    """Wire lead outreach messages directly to the local WhatsApp browser bridge."""
    lead = db.get_lead(lead_id)
    if not lead:
        raise HTTPException(status_code=404, detail="Lead not found")
    phone = lead.get("businesses", {}).get("phone") or lead.get("business", {}).get("phone")
    message = lead.get("outreach_message")
    if not phone or not message:
        raise HTTPException(status_code=400, detail="Missing phone or message")
    
    try:
        async with httpx.AsyncClient() as client:
            resp = await client.post("http://127.0.0.1:10086/send", json={"phone": phone, "message": message}, timeout=30)
            if resp.status_code != 200:
                raise HTTPException(status_code=500, detail="WhatsApp bridge failed")
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
    return {"status": "sent"}

