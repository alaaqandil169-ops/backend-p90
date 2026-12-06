"""Demo data identical to the frontend mock (js/mocks/seed.js).

    python -m app.seed            # add demo data if the DB is empty
    python -m app.seed --reset    # DROP everything and recreate (development only!)

Demo passwords are the same as the frontend README. CHANGE/REMOVE them before a real deployment.
"""
import sys
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from .database import Base, SessionLocal, engine
from .models import Application, Provider, SavedScholarship, Scholarship, StudentProfile, User
from .security import hash_password
from .services.matching import compute_match


def _dt(value: str) -> datetime:
    return datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ")


USERS = [  # (full_name, email, password, role, created_at)
    ("مدير النظام", "admin@smart.test", "Admin@1234", "Admin", "2026-08-01T09:00:00Z"),
    ("أحمد علي محمد", "ahmed@student.test", "Student@1234", "Student", "2026-09-10T10:00:00Z"),
    ("سارة محمود حسن", "sara@student.test", "Student@1234", "Student", "2026-09-12T10:00:00Z"),
    ("عمر خالد إبراهيم", "omar@student.test", "Student@1234", "Student", "2026-09-20T10:00:00Z"),
    ("مريم أحمد طارق", "mariam@student.test", "Student@1234", "Student", "2026-10-02T10:00:00Z"),
    ("يوسف حسن علي", "youssef@student.test", "Student@1234", "Student", "2026-10-15T10:00:00Z"),
    ("مؤسسة تشيفنينج", "chevening@provider.test", "Provider@1234", "Provider", "2026-08-05T10:00:00Z"),
    ("الهيئة الألمانية DAAD", "daad@provider.test", "Provider@1234", "Provider", "2026-08-06T10:00:00Z"),
    ("برنامج إيراسموس+", "erasmus@provider.test", "Provider@1234", "Provider", "2026-08-07T10:00:00Z"),
    ("جامعة تورنتو", "toronto@provider.test", "Provider@1234", "Provider", "2026-08-08T10:00:00Z"),
    ("برنامج فولبرايت", "fulbright@provider.test", "Provider@1234", "Provider", "2026-08-09T10:00:00Z"),
    ("مؤسسة المستقبل للتعليم", "pending@provider.test", "Provider@1234", "Provider", "2026-11-20T10:00:00Z"),
    ("وكالة الشرق للمنح", "orient@provider.test", "Provider@1234", "Provider", "2026-11-25T10:00:00Z"),
]

PROVIDERS = [  # (user email, organization, country, website, verified)
    ("chevening@provider.test", "مؤسسة تشيفنينج", "UK", "https://www.chevening.org", True),
    ("daad@provider.test", "الهيئة الألمانية للتبادل الأكاديمي DAAD", "DE", "https://www.daad.de", True),
    ("erasmus@provider.test", "برنامج إيراسموس+", "EU", "https://erasmus-plus.ec.europa.eu", True),
    ("toronto@provider.test", "جامعة تورنتو", "CA", "https://www.utoronto.ca", True),
    ("fulbright@provider.test", "برنامج فولبرايت", "US", "https://fulbrightprogram.org", True),
    ("pending@provider.test", "مؤسسة المستقبل للتعليم", "TR", "https://future-edu.example.org", False),
    ("orient@provider.test", "وكالة الشرق للمنح", "JP", "https://orient-grants.example.org", False),
]

PROFILES = {  # user email -> profile
    "ahmed@student.test": dict(
        degree_level="Master", major="ComputerScience", gpa=3.6, english_score=7.0,
        skills=["Python", "Machine Learning", "SQL", "FastAPI", "Data Analysis"],
        extracted_cv_text="Ahmed Ali Mohamed — B.Sc. Computer Science, GPA 3.6/4.0. Skills: Python, FastAPI, SQL, Machine Learning, Data Analysis, Leadership in student activities. Experience: 2 years backend developer. English: IELTS 7.0.",
        cv_file_name="CV_Ahmed_Ali.pdf", cv_file_size=2411724, cv_uploaded_at=_dt("2026-11-01T12:00:00Z"),
    ),
    "sara@student.test": dict(
        degree_level="Master", major="BusinessAdministration", gpa=3.8, english_score=7.5,
        skills=["Leadership", "Management", "Data Analysis"],
        extracted_cv_text="Sara Mahmoud — Business Administration, leadership, management, public policy volunteer, data analysis.",
        cv_file_name="Sara_CV.pdf", cv_file_size=1200000, cv_uploaded_at=_dt("2026-10-01T12:00:00Z"),
    ),
    "omar@student.test": dict(
        degree_level="Master", major="Engineering", gpa=3.4, english_score=6.5,
        skills=["AutoCAD", "Project Management"],
        extracted_cv_text="Omar Khaled — Civil Engineering, project management, AutoCAD.",
        cv_file_name="Omar_CV.pdf", cv_file_size=900000, cv_uploaded_at=_dt("2026-10-05T12:00:00Z"),
    ),
    "mariam@student.test": dict(
        degree_level="Master", major="ComputerScience", gpa=3.2, english_score=6.5,
        skills=["Java", "SQL", "Leadership"],
        extracted_cv_text="Mariam Ahmed — Computer Science, Java, SQL, leadership, community service.",
        cv_file_name="Mariam_CV.pdf", cv_file_size=800000, cv_uploaded_at=_dt("2026-10-20T12:00:00Z"),
    ),
    "youssef@student.test": dict(degree_level="Bachelor", major="Engineering", gpa=None, english_score=None, skills=[], extracted_cv_text=""),
}

# (provider idx, title, country, degree, major, min_gpa, funding, pct, description, requirements, deadline, active, review, created, keywords)
SCHOLARSHIPS = [
    (0, "منحة تشيفنينج البريطانية للقيادات", "UK", "Master", "Any", 3.0, "Full", 100,
     "منحة تشيفنينج هي برنامج المنح العالمي لحكومة المملكة المتحدة، وتمنح قادة المستقبل فرصة دراسة الماجستير لمدة عام كامل في أي جامعة بريطانية، مع تغطية الرسوم الدراسية وتكاليف المعيشة وتذاكر السفر.",
     "معدل تراكمي لا يقل عن 3.0 من 4.0\nإجادة اللغة الإنجليزية بدرجة IELTS 6.5 على الأقل\nخبرة عملية أو تطوعية لا تقل عن سنتين\nسيرة ذاتية محدثة بصيغة PDF + خطاب دافع (Statement of Purpose)",
     "2027-01-30T23:59:00Z", True, "Approved", "2026-09-01T10:00:00Z", ["leadership", "python", "data analysis", "management", "policy"]),
    (1, "منحة DAAD للماجستير في الذكاء الاصطناعي", "DE", "Master", "ArtificialIntelligence", 3.0, "Full", 100,
     "برنامج DAAD لدراسة الماجستير في الذكاء الاصطناعي وعلوم البيانات في الجامعات الألمانية، مع راتب شهري وتأمين صحي.",
     "بكالوريوس في علوم الحاسب أو مجال قريب\nمعدل لا يقل عن 3.0\nIELTS 6.5 أو ما يعادله\nخبرة في Python وتعلم الآلة",
     "2027-02-15T23:59:00Z", True, "Approved", "2026-09-05T10:00:00Z", ["python", "machine learning", "deep learning", "data analysis", "sql"]),
    (2, "منحة إيراسموس+ للماجستير المشترك في علوم البيانات", "EU", "Master", "DataScience", 3.0, "Full", 100,
     "ماجستير مشترك بين ثلاث جامعات أوروبية في علوم البيانات، يدرس الطالب كل فصل في دولة مختلفة.",
     "بكالوريوس في مجال تقني\nمعدل لا يقل عن 3.0\nIELTS 6.5\nخطاب دافع باللغة الإنجليزية",
     "2027-01-15T23:59:00Z", True, "Approved", "2026-09-10T10:00:00Z", ["data analysis", "python", "statistics", "sql", "machine learning"]),
    (3, "منحة التميز في علوم الحاسب والبيانات", "CA", "Master", "ComputerScience", 3.3, "Partial", 75,
     "منحة جزئية تغطي 75% من الرسوم الدراسية لبرنامج ماجستير علوم الحاسب في جامعة تورنتو.",
     "معدل لا يقل عن 3.3\nIELTS 7.0\nخطابا توصية أكاديمية\nمشروع برمجي أو بحثي سابق",
     "2027-03-01T23:59:00Z", True, "Approved", "2026-09-20T10:00:00Z", ["python", "algorithms", "research", "sql", "java"]),
    (4, "منحة فولبرايت للدراسات العليا", "US", "Master", "Any", 3.2, "Full", 100,
     "منحة فولبرايت لدراسة الماجستير في الولايات المتحدة في مختلف التخصصات، مع برنامج تبادل ثقافي.",
     "معدل لا يقل عن 3.2\nTOEFL أو IELTS\nخبرة قيادية أو مجتمعية\nثلاثة خطابات توصية",
     "2027-04-01T23:59:00Z", True, "Approved", "2026-10-01T10:00:00Z", ["leadership", "research", "community", "management"]),
    (0, "منحة تشيفنينج للعلوم والتكنولوجيا", "UK", "Master", "Engineering", 3.0, "Full", 100,
     "مسار خاص من تشيفنينج لتخصصات العلوم والتكنولوجيا والهندسة.",
     "بكالوريوس هندسة أو علوم\nمعدل لا يقل عن 3.0\nIELTS 6.5",
     "2026-12-20T23:59:00Z", True, "Approved", "2026-10-05T10:00:00Z", ["engineering", "project management", "autocad", "research"]),
    (3, "منحة الدكتوراه في هندسة البرمجيات", "CA", "PhD", "ComputerScience", 3.5, "Partial", 50,
     "منحة دكتوراه بحثية في هندسة البرمجيات مع فرصة عمل كمساعد تدريس.",
     "ماجستير في علوم الحاسب\nمعدل لا يقل عن 3.5\nمقترح بحثي",
     "2027-05-01T23:59:00Z", True, "Approved", "2026-10-10T10:00:00Z", ["research", "software engineering", "python", "java"]),
    (1, "منحة البكالوريوس في الهندسة بألمانيا", "DE", "Bachelor", "Engineering", 2.8, "Partial", 60,
     "منحة جزئية لدراسة البكالوريوس في الهندسة باللغة الإنجليزية في ألمانيا.",
     "شهادة الثانوية العامة بمجموع مرتفع\nIELTS 6.0",
     "2027-02-28T23:59:00Z", True, "Approved", "2026-10-15T10:00:00Z", ["engineering", "mathematics", "physics"]),
    (2, "منحة القيادات الشابة لإدارة الأعمال", "EU", "Master", "BusinessAdministration", 3.0, "Full", 100,
     "منحة جديدة لإدارة الأعمال الدولية — في انتظار مراجعة المشرف.",
     "بكالوريوس تجارة أو إدارة أعمال\nخبرة قيادية\nIELTS 6.5",
     "2027-03-15T23:59:00Z", True, "Pending", "2026-11-28T10:00:00Z", ["leadership", "management", "business"]),
    (0, "منحة تشيفنينج للقيادات النسائية 2026", "UK", "Master", "PublicPolicy", 3.0, "Full", 100,
     "دورة سابقة (مغلقة).", "معدل لا يقل عن 3.0",
     "2026-06-30T23:59:00Z", False, "Approved", "2026-03-01T10:00:00Z", ["leadership", "policy"]),
]

# (scholarship idx, student email, score, statement, status, applied_at)
APPLICATIONS = [
    (0, "ahmed@student.test", 92.4, "أطمح لدراسة الماجستير في علوم الحاسب والذكاء الاصطناعي لتطوير حلول تقنية تخدم مجتمعي وأساهم في التحول الرقمي في بلدي.", "Shortlisted", "2026-11-05T10:00:00Z"),
    (3, "ahmed@student.test", 81.2, "أرغب في التخصص في علوم البيانات والذكاء الاصطناعي لأن لدي خبرة عملية في تطوير الأنظمة الخلفية وتحليل البيانات.", "Pending", "2026-11-12T10:00:00Z"),
    (0, "sara@student.test", 89.1, "خبرتي في القيادة والعمل التطوعي ودراستي لإدارة الأعمال تدفعني للتقدم لهذه المنحة لأصبح قائدة مؤثرة في مجتمعي.", "Pending", "2026-11-06T10:00:00Z"),
    (0, "omar@student.test", 63.5, "أسعى لتطوير مهاراتي الهندسية ودراسة الماجستير في بريطانيا لأعود وأساهم في مشروعات البنية التحتية في بلدي.", "Pending", "2026-11-08T10:00:00Z"),
    (0, "mariam@student.test", 78.0, "شاركت في عدة مبادرات مجتمعية وأمتلك خلفية قوية في علوم الحاسب وأتطلع لتطوير مهاراتي القيادية في بريطانيا.", "Accepted", "2026-11-02T10:00:00Z"),
    (1, "mariam@student.test", 71.3, "اهتمامي بالذكاء الاصطناعي بدأ منذ مشروع التخرج وأرغب في التعمق فيه ضمن برنامج DAAD في ألمانيا.", "Rejected", "2026-10-28T10:00:00Z"),
    (5, "omar@student.test", 84.6, "خبرتي في إدارة المشروعات الهندسية ودراستي للهندسة المدنية تؤهلني للاستفادة من هذا المسار الخاص بالعلوم والتكنولوجيا.", "Pending", "2026-11-15T10:00:00Z"),
]

SAVED = [("ahmed@student.test", 2)]  # (student email, scholarship idx)


def seed(db: Session) -> None:
    users = {}
    for full_name, email, password, role, created in USERS:
        users[email] = User(full_name=full_name, email=email, password_hash=hash_password(password), role=role, created_at=_dt(created))
    db.add_all(users.values())
    db.flush()

    providers = []
    for email, org, country, website, verified in PROVIDERS:
        providers.append(Provider(user_id=users[email].id, organization_name=org, country=country, official_website=website, is_verified=verified))
    db.add_all(providers)

    for email, data in PROFILES.items():
        db.add(StudentProfile(user_id=users[email].id, **data))
    db.flush()

    scholarships = []
    for prov, title, country, degree, major, gpa, funding, pct, desc, req, deadline, active, review, created, keywords in SCHOLARSHIPS:
        scholarships.append(
            Scholarship(
                provider_id=providers[prov].id, title=title, country=country, target_degree=degree, required_major=major,
                min_gpa=gpa, funding_type=funding, funding_percentage=pct, description=desc, requirements_text=req,
                deadline=_dt(deadline), is_active=active, review_status=review, created_at=_dt(created), keywords=keywords,
            )
        )
    db.add_all(scholarships)
    db.flush()

    for idx, email, _fixed_score, sop, status, applied in APPLICATIONS:
        # score is computed by the real engine (not the frontend's fixed numbers) so lists and detail pages agree
        score = compute_match(db.get(StudentProfile, users[email].id), scholarships[idx])["match_score"]
        db.add(
            Application(
                scholarship_id=scholarships[idx].id, student_user_id=users[email].id, ai_match_score=score,
                statement_of_purpose=sop, status=status, applied_at=_dt(applied),
            )
        )
    for email, idx in SAVED:
        db.add(SavedScholarship(student_user_id=users[email].id, scholarship_id=scholarships[idx].id))
    db.commit()


def seed_if_empty(db: Session) -> bool:
    if db.scalar(select(User.id).limit(1)) is not None:
        return False
    seed(db)
    return True


if __name__ == "__main__":
    if "--reset" in sys.argv:
        Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    with SessionLocal() as session:
        print("seeded" if seed_if_empty(session) else "database not empty — nothing to do (use --reset to wipe)")
