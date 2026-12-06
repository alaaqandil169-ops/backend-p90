# Smart Scholarships — Backend (FastAPI)

باك اند منصة المنح الذكية. بيطبّق `docs/API_CONTRACT.md` بتاع الفرونت حرفيًا (نفس المسارات والـ JSON والـ enums وأكواد الأخطاء).

## تشغيل سريع (من غير أي إعداد)
```bash
cd backend
python -m venv .venv && source .venv/bin/activate      # ويندوز: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env                                    # ويندوز: copy .env.example .env
uvicorn app.main:app --reload --port 8000
```
- أول تشغيل بيعمل الجداول ويملاها ببيانات تجريبية (SQLite في ملف `scholarships.db`).
- التوثيق التفاعلي: http://localhost:8000/docs
- اختبار: `pip install pytest httpx && pytest`

## ربطه بالفرونت
في `js/env.js` (أو `.env` بتاع الـ Docker):
```
USE_MOCK=false
API_BASE_URL=http://localhost:8000/api/v1
```
أو بالـ nginx proxy (من غير CORS): `USE_MOCK=false` و `BACKEND_URL=http://backend:8000`.
لو الفرونت شغال على GitHub Pages (https) والباك لازم يكون على https كمان.

## حسابات تجريبية (نفس الفرونت)
| الدور | الإيميل | الباسورد |
|---|---|---|
| Student | ahmed@student.test | Student@1234 |
| Provider (موثق) | chevening@provider.test | Provider@1234 |
| Provider (غير موثق) | pending@provider.test | Provider@1234 |
| Admin | admin@smart.test | Admin@1234 |

**قبل أي نشر حقيقي:** `SEED_DEMO_DATA=false`، وغيّر `SECRET_KEY`، وأنشئ حساب Admin بباسورد قوي.

## قاعدة البيانات
الجداول: `Users, Providers, StudentProfiles, Scholarships, Applications, SavedScholarships`.
بتتحدد بـ `DATABASE_URL`:
- SQLite (افتراضي) · SQL Server (`mssql+pyodbc://...`، محتاج `pip install pyodbc` + ODBC Driver 18) · PostgreSQL (`postgresql+psycopg://...`).
- سكريبتات SQL جاهزة: `sql/schema_sqlserver.sql` و `sql/schema_postgresql.sql` (متولّدة من `app/models.py` بـ `python -m app.export_schema`).
- المهارات والـ keywords متخزنة كـ JSON في عمود.

## Docker
في `docker-compose.yml` بتاع الفرونت فعّل بلوك `backend`:
```yaml
  backend:
    build: ../backend
    ports: ["8000:8000"]
    environment:
      SECRET_KEY: "غيّرني-لقيمة-عشوائية-طويلة-جدًا-32+"
      CORS_ORIGINS: "http://localhost:8080"
    volumes: ["backend-data:/data"]
volumes:
  backend-data:
```
ثم `.env`: `USE_MOCK=false` و `BACKEND_URL=http://backend:8000`.

## محرك المطابقة
- فلترة صارمة: GPA ≥ الحد الأدنى + الدرجة العلمية مطابقة.
- 30 نقطة للمعدل (30 لو اجتاز الحد، وإلا `gpa/min×20`) + 70 للتشابه.
- التشابه الافتراضي `lexical`: مهارات الـ CV مقابل المهارات المطلوبة في نص المنحة (عربي/إنجليزي)، وبيدّي أسباب قابلة للتفسير.
- اختياري `EMBEDDING_BACKEND=sbert` (`pip install sentence-transformers`): embeddings حقيقية بتتحسب مرة واحدة عند حفظ المنحة. **الكود ده مكتوب بس مش متجرّب** (محتاج تحميل موديل).

## ملاحظات
- كود `429 TOO_MANY_REQUESTS` (حد محاولات الدخول) مش متترجم في الفرونت، هيظهر كرسالة عامة.
- الـ rate limit في الذاكرة (نسخة واحدة من السيرفر). للإنتاج استخدم Redis.
- الجداول بتتعمل بـ `create_all`؛ لو بدأت تغيّر الـ schema استخدم Alembic.
