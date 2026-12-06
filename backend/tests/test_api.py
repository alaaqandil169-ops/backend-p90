"""Contract tests: the same flows as docs/BACKEND_HANDOVER.md §5 (smoke test) + permission checks."""
import io
from datetime import datetime, timedelta, timezone

import pymupdf

from conftest import login

API = "/api/v1"


def make_pdf(text: str | None) -> bytes:
    doc = pymupdf.open()
    page = doc.new_page()
    if text:
        page.insert_text((72, 72), text)
    else:
        page.draw_rect(pymupdf.Rect(50, 50, 300, 300), fill=(0, 0, 0))  # image-only page → no text
    data = doc.tobytes()
    doc.close()
    return data


CV_TEXT = "Jane Doe - B.Sc. Computer Science. Skills: Python, SQL, Machine Learning, FastAPI. 2 years backend developer. IELTS 7.0"
SOP = "I want to study this master's degree because it matches my goals and my professional experience in the field."


# ------------------------------------------------------------------ auth
def test_register_validation_and_login(client):
    body = {"full_name": "Jane Doe", "email": "Jane@Test.com", "password": "Strong@123", "role": "Student"}
    assert client.post(f"{API}/auth/register", json={**body, "password": "weak"}).json()["code"] == "WEAK_PASSWORD"
    assert client.post(f"{API}/auth/register", json={**body, "role": "Admin"}).status_code == 403

    r = client.post(f"{API}/auth/register", json=body)
    assert r.status_code == 201 and r.json()["role"] == "Student" and r.json()["email"] == "jane@test.com"
    assert "password" not in r.text
    dup = client.post(f"{API}/auth/register", json=body)
    assert dup.status_code == 409 and dup.json()["code"] == "EMAIL_EXISTS"

    bad = client.post(f"{API}/auth/login", json={"email": "jane@test.com", "password": "Wrong@1234"})
    assert bad.status_code == 401 and bad.json()["code"] == "INVALID_CREDENTIALS"
    ok = client.post(f"{API}/auth/login", json={"email": "JANE@test.com", "password": "Strong@123"})
    assert ok.status_code == 200 and ok.json()["token_type"] == "bearer"


def test_provider_register_requires_org_fields(client):
    base = {"full_name": "Org", "email": "org@test.com", "password": "Strong@123", "role": "Provider"}
    r = client.post(f"{API}/auth/register", json=base)
    assert r.status_code == 422 and r.json()["detail"][0]["loc"][-1] == "organization_name"
    r = client.post(f"{API}/auth/register", json={**base, "organization_name": "Org Inc", "country": "UK"})
    assert r.status_code == 201 and r.json()["provider"]["is_verified"] is False


def test_me_and_unauthorized(client, provider):
    assert client.get(f"{API}/auth/me").json()["code"] == "UNAUTHORIZED"
    assert client.get(f"{API}/auth/me", headers={"Authorization": "Bearer garbage"}).status_code == 401
    me = client.get(f"{API}/auth/me", headers=provider).json()
    assert me["role"] == "Provider" and me["provider"]["is_verified"] is True


def test_login_rate_limit(client):
    for _ in range(10):
        client.post(f"{API}/auth/login", json={"email": "x@y.com", "password": "nope"})
    assert client.post(f"{API}/auth/login", json={"email": "x@y.com", "password": "nope"}).status_code == 429


# ------------------------------------------------------------------ public catalogue
def test_public_list_filters_and_pagination(client):
    r = client.get(f"{API}/scholarships").json()
    titles = [s["title"] for s in r["items"]]
    assert r["total"] == 8 and r["page_size"] == 9  # 10 seeded − 1 pending review − 1 inactive
    assert not any("القيادات الشابة" in t for t in titles) and not any("النسائية" in t for t in titles)
    assert "match" not in r["items"][0]  # anonymous → no match

    assert client.get(f"{API}/scholarships", params={"country": "UK"}).json()["total"] == 2
    assert client.get(f"{API}/scholarships", params=[("degree", "Master"), ("degree", "PhD")]).json()["total"] == 7
    assert client.get(f"{API}/scholarships", params={"funding": "Partial"}).json()["total"] == 3
    assert client.get(f"{API}/scholarships", params={"q": "DAAD"}).json()["total"] == 2
    # major filter: exact match OR "Any"
    majors = {s["required_major"] for s in client.get(f"{API}/scholarships", params={"major": "Engineering"}).json()["items"]}
    assert majors <= {"Engineering", "Any"}
    deadlines = [s["deadline"] for s in client.get(f"{API}/scholarships", params={"sort": "deadline"}).json()["items"]]
    assert deadlines == sorted(deadlines)
    page2 = client.get(f"{API}/scholarships", params={"page": 2, "page_size": 5}).json()
    assert len(page2["items"]) == 3 and page2["page"] == 2
    assert client.get(f"{API}/scholarships", params={"page_size": 500}).json()["page_size"] == 50


def test_detail_hidden_scholarships(client, provider, admin):
    assert client.get(f"{API}/scholarships/9").status_code == 404  # pending review
    assert client.get(f"{API}/scholarships/10").status_code == 404  # inactive
    assert client.get(f"{API}/scholarships/9", headers=admin).status_code == 200
    s = client.get(f"{API}/scholarships/1").json()
    assert s["provider_verified"] is True and s["requirements_text"].count("\n") == 3
    assert client.get(f"{API}/scholarships/999").json()["code"] == "NOT_FOUND"


# ------------------------------------------------------------------ student flow
def test_student_match_and_recommendations(client, student):
    s = client.get(f"{API}/scholarships/1", headers=student).json()
    m = s["match"]
    assert m["is_eligible"] is True and m["gpa_score"] == 30
    assert round(m["match_score"], 2) == round(m["gpa_score"] + m["similarity_score"], 2) <= 100
    assert s["application"]["status"] == "Shortlisted" and s["is_saved"] is False
    assert {r["code"] for r in m["reasons"]} >= {"GPA_OK", "DEGREE_OK"}

    rec = client.get(f"{API}/students/recommendations", headers=student).json()
    scores = [x["match"]["match_score"] for x in rec["items"]]
    assert scores == sorted(scores, reverse=True) and all(x["match"]["is_eligible"] for x in rec["items"])
    assert all(x["target_degree"] == "Master" for x in rec["items"])  # PhD / Bachelor excluded by hard filter

    ranked = client.get(f"{API}/scholarships", params={"sort": "match"}, headers=student).json()["items"]
    ms = [x["match"]["match_score"] for x in ranked]
    assert ms == sorted(ms, reverse=True)


def test_new_student_profile_cv_and_apply(client):
    h = None
    r = client.post(f"{API}/auth/register", json={"full_name": "Jane", "email": "jane2@test.com", "password": "Strong@123", "role": "Student"})
    assert r.status_code == 201
    h = login(client, "jane2@test.com", "Strong@123")

    prof = client.get(f"{API}/students/profile", headers=h).json()
    assert prof["completion"] == 0 and prof["skills"] == []

    # cannot apply before the profile + CV exist
    early = client.post(f"{API}/applications/apply", json={"scholarship_id": 1, "statement_of_purpose": SOP}, headers=h)
    assert early.status_code == 400 and early.json()["code"] == "PROFILE_INCOMPLETE"

    bad = client.put(f"{API}/students/profile", json={"degree_level": "Master", "major": "ComputerScience", "gpa": 4.5}, headers=h)
    assert bad.status_code == 422 and bad.json()["detail"][0]["loc"][-1] == "gpa"
    ok = client.put(
        f"{API}/students/profile",
        json={"degree_level": "Master", "major": "ComputerScience", "gpa": 3.5, "english_score": 7.0, "skills": ["Python", "python", " "]},
        headers=h,
    )
    assert ok.status_code == 200 and ok.json()["skills"] == ["Python"] and ok.json()["completion"] == 80

    # CV validation
    def up(name, data):
        return client.post(f"{API}/students/cv-upload", files={"file": (name, io.BytesIO(data), "application/pdf")}, headers=h)

    assert up("cv.txt", b"hello").json()["code"] == "INVALID_FILE_TYPE"
    assert up("cv.pdf", b"not really a pdf").status_code == 415  # magic bytes checked
    assert up("big.pdf", b"%PDF" + b"0" * (5 * 1024 * 1024 + 10)).json()["code"] == "FILE_TOO_LARGE"
    scanned = up("scan.pdf", make_pdf(None))
    assert scanned.status_code == 422 and scanned.json()["code"] == "SCANNED_PDF"

    good = up("CV_Jane.pdf", make_pdf(CV_TEXT))
    assert good.status_code == 200, good.text
    body = good.json()
    assert "Python" in body["extracted_cv_text"] and {"Python", "SQL", "Machine Learning", "FastAPI"} <= set(body["skills"])
    assert body["completion"] == 100 and body["cv_file_name"] == "CV_Jane.pdf"

    # apply
    short = client.post(f"{API}/applications/apply", json={"scholarship_id": 1, "statement_of_purpose": "too short"}, headers=h)
    assert short.status_code == 422 and short.json()["detail"][0]["loc"][-1] == "statement_of_purpose"
    assert client.post(f"{API}/applications/apply", json={"scholarship_id": 10, "statement_of_purpose": SOP}, headers=h).status_code == 404
    done = client.post(f"{API}/applications/apply", json={"scholarship_id": 1, "statement_of_purpose": SOP}, headers=h)
    assert done.status_code == 201 and done.json()["status"] == "Pending" and done.json()["ai_match_score"] > 60
    again = client.post(f"{API}/applications/apply", json={"scholarship_id": 1, "statement_of_purpose": SOP}, headers=h)
    assert again.status_code == 409 and again.json()["code"] == "ALREADY_APPLIED"

    mine = client.get(f"{API}/students/applications", headers=h).json()
    assert mine["total"] == 1 and mine["items"][0]["scholarship_title"].startswith("منحة تشيفنينج")


def test_deadline_passed(client, student):
    from app.database import SessionLocal
    from app.models import Scholarship

    with SessionLocal() as db:
        s = db.get(Scholarship, 8)  # Bachelor → not Ahmed's level but apply doesn't check degree; expire it
        s.deadline = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(days=1)
        db.commit()
    r = client.post(f"{API}/applications/apply", json={"scholarship_id": 8, "statement_of_purpose": SOP}, headers=student)
    assert r.status_code == 400 and r.json()["code"] == "DEADLINE_PASSED"


def test_favorites(client, student):
    assert client.get(f"{API}/students/saved-scholarships", headers=student).json()["total"] == 1
    assert client.post(f"{API}/students/saved-scholarships/1", headers=student).status_code == 201
    assert client.post(f"{API}/students/saved-scholarships/1", headers=student).status_code == 201  # idempotent
    assert client.get(f"{API}/scholarships/1", headers=student).json()["is_saved"] is True
    assert client.delete(f"{API}/students/saved-scholarships/1", headers=student).status_code == 204
    assert client.post(f"{API}/students/saved-scholarships/999", headers=student).status_code == 404


# ------------------------------------------------------------------ provider flow + permissions
def test_applicants_sorted_and_status_update(client, provider):
    r = client.get(f"{API}/scholarships/1/applicants", headers=provider).json()
    scores = [a["ai_match_score"] for a in r["items"]]
    assert scores == sorted(scores, reverse=True) and r["total"] >= 4
    assert set(r["counts"]) == {"Pending", "Shortlisted", "Accepted", "Rejected"}
    only = client.get(f"{API}/scholarships/1/applicants", params={"status": "Accepted"}, headers=provider).json()
    assert only["total"] == 1

    app_id = r["items"][0]["application_id"]
    up = client.patch(f"{API}/applications/{app_id}/status", json={"status": "Accepted"}, headers=provider)
    assert up.status_code == 200 and up.json()["status"] == "Accepted"
    assert client.patch(f"{API}/applications/{app_id}/status", json={"status": "Maybe"}, headers=provider).status_code == 422


def test_permissions(client, student, provider):
    assert client.get(f"{API}/providers/me/stats", headers=student).status_code == 403
    assert client.get(f"{API}/admin/stats", headers=provider).status_code == 403
    assert client.post(f"{API}/students/cv-upload", headers=provider).status_code == 403
    other = login(client, "daad@provider.test", "Provider@1234")
    # provider B can't see provider A's applicants / edit / delete / change statuses
    assert client.get(f"{API}/scholarships/1/applicants", headers=other).status_code == 403
    assert client.patch(f"{API}/scholarships/1", json={"title": "hacked"}, headers=other).status_code == 403
    assert client.delete(f"{API}/scholarships/1", headers=other).status_code == 403
    assert client.patch(f"{API}/applications/1/status", json={"status": "Rejected"}, headers=other).status_code == 403
    assert client.get(f"{API}/scholarships/1/applicants", headers=student).status_code == 403


def test_provider_stats_and_list(client, provider):
    stats = client.get(f"{API}/providers/me/stats", headers=provider).json()
    assert stats["scholarships_count"] == 3 and stats["applicants_count"] >= 5
    mine = client.get(f"{API}/providers/me/scholarships", headers=provider).json()
    assert mine["total"] == 3 and all("applicants_count" in s for s in mine["items"])


def test_publish_review_edit_delete_cycle(client, provider, admin):
    unverified = login(client, "pending@provider.test", "Provider@1234")
    payload = {
        "title": "منحة جديدة", "country": "UK", "target_degree": "Master", "required_major": "Any", "min_gpa": 3.0,
        "funding_type": "Full", "description": "desc", "requirements_text": "Python experience\nLeadership",
        "deadline": (datetime.now(timezone.utc) + timedelta(days=60)).strftime("%Y-%m-%dT%H:%M:%SZ"),
    }
    blocked = client.post(f"{API}/scholarships", json=payload, headers=unverified)
    assert blocked.status_code == 403 and blocked.json()["code"] == "PROVIDER_NOT_VERIFIED"
    assert client.post(f"{API}/scholarships", json={**payload, "min_gpa": 5}, headers=provider).status_code == 422
    past = {**payload, "deadline": "2020-01-01T00:00:00Z"}
    assert client.post(f"{API}/scholarships", json=past, headers=provider).json()["detail"][0]["loc"][-1] == "deadline"

    created = client.post(f"{API}/scholarships", json=payload, headers=provider)
    assert created.status_code == 201
    sid = created.json()["id"]
    assert created.json()["review_status"] == "Pending" and created.json()["funding_percentage"] == 100
    assert client.get(f"{API}/scholarships/{sid}").status_code == 404  # hidden until approved
    assert client.get(f"{API}/scholarships/{sid}", headers=provider).status_code == 200  # owner can see it

    pending = client.get(f"{API}/admin/scholarships", params={"review": "Pending"}, headers=admin).json()
    assert sid in [s["id"] for s in pending["items"]]
    rv = client.patch(f"{API}/admin/scholarships/{sid}/review", json={"review_status": "Approved"}, headers=admin)
    assert rv.status_code == 200 and rv.json()["review_status"] == "Approved"
    assert client.get(f"{API}/scholarships/{sid}").status_code == 200

    edited = client.patch(f"{API}/scholarships/{sid}", json={"title": "منحة معدلة", "funding_type": "Partial", "funding_percentage": 40}, headers=provider)
    assert edited.status_code == 200 and edited.json()["title"] == "منحة معدلة" and edited.json()["funding_percentage"] == 40

    assert client.delete(f"{API}/scholarships/{sid}", headers=provider).status_code == 204
    assert client.get(f"{API}/scholarships/{sid}").status_code == 404
    assert sid not in [s["id"] for s in client.get(f"{API}/providers/me/scholarships", headers=provider).json()["items"]]


# ------------------------------------------------------------------ admin
def test_admin_stats_and_provider_verification(client, admin):
    st = client.get(f"{API}/admin/stats", headers=admin).json()
    assert st["students_count"] >= 5 and st["providers_count"] >= 7
    assert len(st["monthly_applications"]) == 6 and st["monthly_applications"][0]["month"] < st["monthly_applications"][-1]["month"]
    assert sum(st["match_distribution"].values()) == st["applications_count"]

    pending = client.get(f"{API}/admin/providers", params={"verified": "false"}, headers=admin).json()
    assert pending["total"] >= 2 and all(p["is_verified"] is False for p in pending["items"])
    pid = pending["items"][0]["id"]
    v = client.patch(f"{API}/admin/providers/{pid}/verify", json={"is_verified": True}, headers=admin)
    assert v.status_code == 200 and v.json()["is_verified"] is True
    assert client.patch(f"{API}/admin/providers/9999/verify", json={"is_verified": True}, headers=admin).status_code == 404


def test_error_shape(client):
    r = client.get(f"{API}/nope")
    assert r.status_code == 404 and r.json()["code"] == "NOT_FOUND"
    r = client.post(f"{API}/auth/login", json={"email": "a@b.com"})
    assert r.status_code == 422 and r.json()["code"] == "VALIDATION_ERROR" and r.json()["detail"][0]["loc"] == ["body", "password"]
