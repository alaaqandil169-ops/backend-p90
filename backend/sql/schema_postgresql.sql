-- PostgreSQL schema (generated from app/models.py)
-- Do not edit by hand: change app/models.py and run `python -m app.export_schema`.

CREATE TABLE "Users" (
	id SERIAL NOT NULL, 
	full_name VARCHAR(200) NOT NULL, 
	email VARCHAR(255) NOT NULL, 
	password_hash VARCHAR(255) NOT NULL, 
	role VARCHAR(20) NOT NULL, 
	created_at TIMESTAMP WITHOUT TIME ZONE NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT ck_users_role CHECK (role IN ('Student', 'Provider', 'Admin'))
);

CREATE UNIQUE INDEX "ix_Users_email" ON "Users" (email);

CREATE INDEX "ix_Users_role" ON "Users" (role);

CREATE TABLE "Providers" (
	id SERIAL NOT NULL, 
	user_id INTEGER NOT NULL, 
	organization_name VARCHAR(250) NOT NULL, 
	country VARCHAR(10) NOT NULL, 
	official_website VARCHAR(300) NOT NULL, 
	is_verified BOOLEAN NOT NULL, 
	PRIMARY KEY (id), 
	UNIQUE (user_id), 
	FOREIGN KEY(user_id) REFERENCES "Users" (id) ON DELETE CASCADE
);

CREATE INDEX "ix_Providers_is_verified" ON "Providers" (is_verified);

CREATE TABLE "StudentProfiles" (
	user_id INTEGER NOT NULL, 
	degree_level VARCHAR(20), 
	major VARCHAR(60), 
	gpa FLOAT, 
	english_score FLOAT, 
	skills JSON NOT NULL, 
	extracted_cv_text TEXT NOT NULL, 
	cv_file_name VARCHAR(255), 
	cv_stored_name VARCHAR(100), 
	cv_file_size INTEGER, 
	cv_uploaded_at TIMESTAMP WITHOUT TIME ZONE, 
	PRIMARY KEY (user_id), 
	CONSTRAINT ck_profile_gpa CHECK (gpa IS NULL OR (gpa >= 0 AND gpa <= 4)), 
	CONSTRAINT ck_profile_degree CHECK (degree_level IS NULL OR degree_level IN ('Bachelor', 'Master', 'PhD')), 
	FOREIGN KEY(user_id) REFERENCES "Users" (id) ON DELETE CASCADE
);

CREATE TABLE "Scholarships" (
	id SERIAL NOT NULL, 
	provider_id INTEGER NOT NULL, 
	title VARCHAR(300) NOT NULL, 
	description TEXT NOT NULL, 
	country VARCHAR(10) NOT NULL, 
	target_degree VARCHAR(20) NOT NULL, 
	required_major VARCHAR(60) NOT NULL, 
	min_gpa FLOAT NOT NULL, 
	funding_type VARCHAR(10) NOT NULL, 
	funding_percentage INTEGER, 
	requirements_text TEXT NOT NULL, 
	deadline TIMESTAMP WITHOUT TIME ZONE NOT NULL, 
	is_active BOOLEAN NOT NULL, 
	is_deleted BOOLEAN NOT NULL, 
	review_status VARCHAR(10) NOT NULL, 
	keywords JSON NOT NULL, 
	embedding JSON, 
	created_at TIMESTAMP WITHOUT TIME ZONE NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT ck_sch_min_gpa CHECK (min_gpa >= 0 AND min_gpa <= 4), 
	CONSTRAINT ck_sch_degree CHECK (target_degree IN ('Bachelor', 'Master', 'PhD')), 
	CONSTRAINT ck_sch_funding CHECK (funding_type IN ('Full', 'Partial')), 
	CONSTRAINT ck_sch_review CHECK (review_status IN ('Pending', 'Approved', 'Rejected')), 
	CONSTRAINT ck_sch_pct CHECK (funding_percentage IS NULL OR (funding_percentage >= 1 AND funding_percentage <= 100)), 
	FOREIGN KEY(provider_id) REFERENCES "Providers" (id)
);

CREATE INDEX "ix_Scholarships_country" ON "Scholarships" (country);

CREATE INDEX "ix_Scholarships_provider_id" ON "Scholarships" (provider_id);

CREATE INDEX "ix_Scholarships_review_status" ON "Scholarships" (review_status);

CREATE INDEX "ix_Scholarships_target_degree" ON "Scholarships" (target_degree);

CREATE TABLE "Applications" (
	id SERIAL NOT NULL, 
	scholarship_id INTEGER NOT NULL, 
	student_user_id INTEGER NOT NULL, 
	statement_of_purpose TEXT NOT NULL, 
	ai_match_score FLOAT, 
	status VARCHAR(12) NOT NULL, 
	applied_at TIMESTAMP WITHOUT TIME ZONE NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_application_once UNIQUE (scholarship_id, student_user_id), 
	CONSTRAINT ck_app_status CHECK (status IN ('Pending', 'Shortlisted', 'Accepted', 'Rejected')), 
	FOREIGN KEY(scholarship_id) REFERENCES "Scholarships" (id) ON DELETE CASCADE, 
	FOREIGN KEY(student_user_id) REFERENCES "Users" (id)
);

CREATE INDEX "ix_Applications_applied_at" ON "Applications" (applied_at);

CREATE INDEX "ix_Applications_scholarship_id" ON "Applications" (scholarship_id);

CREATE INDEX "ix_Applications_status" ON "Applications" (status);

CREATE INDEX "ix_Applications_student_user_id" ON "Applications" (student_user_id);

CREATE TABLE "SavedScholarships" (
	student_user_id INTEGER NOT NULL, 
	scholarship_id INTEGER NOT NULL, 
	created_at TIMESTAMP WITHOUT TIME ZONE NOT NULL, 
	PRIMARY KEY (student_user_id, scholarship_id), 
	FOREIGN KEY(student_user_id) REFERENCES "Users" (id), 
	FOREIGN KEY(scholarship_id) REFERENCES "Scholarships" (id) ON DELETE CASCADE
);
