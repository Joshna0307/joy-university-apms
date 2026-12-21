import os

os.environ["DATABASE_URL"] = "sqlite://"
os.environ["SECRET_KEY"] = "apms-test-secret-key"
os.environ["FLASK_ENV"] = "testing"

import pytest

from app import create_app, db
from datetime import datetime, timedelta, timezone

from app.models import Assignment, AssignmentSubmission, Assessment, AttendanceRecord, AttendanceSession, Course, Department, Enrollment, Faculty, FacultyFeedback, Mark, Remediation, Semester, Student, TranscriptVerification, User


@pytest.fixture()
def app():
    application = create_app()
    application.config.update(TESTING=True)
    with application.app_context():
        db.drop_all()
        db.create_all()
    yield application
    with application.app_context():
        db.session.remove()
        db.drop_all()


@pytest.fixture()
def client(app):
    return app.test_client()


def make_user(name, email, role, password="TestPassword123!"):
    user = User(name=name, email=email, role=role, active=True)
    user.set_password(password)
    db.session.add(user)
    db.session.flush()
    return user


def test_student_registration_requires_admin_approval(client, app):
    response = client.post("/api/auth/register", json={
        "name": "Test Student",
        "email": "teststudent@joyuniversity.edu.in",
        "register_number": "JU-TEST-001",
        "password": "StrongPassword123!",
    })
    assert response.status_code == 202

    blocked = client.post("/api/auth/login", json={
        "email": "teststudent@joyuniversity.edu.in",
        "password": "StrongPassword123!",
    })
    assert blocked.status_code == 403

    with app.app_context():
        make_user("Admin", "admin@joyuniversity.edu.in", "admin")
        db.session.commit()
        pending_user_id = User.query.filter_by(email="teststudent@joyuniversity.edu.in").first().id
    assert client.post("/api/auth/login", json={
        "email": "admin@joyuniversity.edu.in",
        "password": "TestPassword123!",
    }).status_code == 200

    approved = client.post(f"/api/admin/pending-registrations/{pending_user_id}/approve")
    assert approved.status_code == 200
    assert client.post("/api/auth/logout").status_code == 200
    active = client.post("/api/auth/login", json={
        "email": "teststudent@joyuniversity.edu.in",
        "password": "StrongPassword123!",
    })
    assert active.status_code == 200


def test_student_registration_rejects_non_university_email(client):
    response = client.post("/api/auth/register", json={
        "name": "Test Student",
        "email": "outside@example.com",
        "register_number": "JU-TEST-002",
        "password": "StrongPassword123!",
    })
    assert response.status_code == 400


def test_admin_routes_require_admin_role(client, app):
    with app.app_context():
        user = make_user("Student", "student@joyuniversity.edu.in", "student")
        Student(user_id=user.id, register_number="JU-TEST-003")
        db.session.commit()
    assert client.post("/api/auth/login", json={
        "email": "student@joyuniversity.edu.in",
        "password": "TestPassword123!",
    }).status_code == 200
    response = client.get("/api/admin/departments")
    assert response.status_code == 403


def test_qr_attendance_checkin_and_duplicate_prevention(client, app):
    with app.app_context():
        faculty_user = make_user("Faculty", "faculty@joyuniversity.edu.in", "faculty")
        faculty = Faculty(user_id=faculty_user.id, employee_number="FAC-001")
        student_user = make_user("Student", "student@joyuniversity.edu.in", "student")
        student = Student(user_id=student_user.id, register_number="JU-TEST-004")
        course = Course(code="CS101", title="Computer Science", credits=3)
        semester = Semester(name="Semester 1", academic_year="2026-2027", number=1)
        db.session.add_all([faculty, student, course, semester])
        db.session.flush()
        db.session.add(Enrollment(
            student_id=student.id, course_id=course.id,
            semester_id=semester.id, faculty_id=faculty.id,
        ))
        db.session.commit()
        course_id = course.id
        faculty_id = faculty.id

    assert client.post("/api/auth/login", json={
        "email": "faculty@joyuniversity.edu.in",
        "password": "TestPassword123!",
    }).status_code == 200
    created = client.post("/api/attendance/sessions", json={"course_id": course_id})
    assert created.status_code == 201
    payload = created.get_json()
    token = payload["qr_payload"]
    session_id = payload["session_id"]

    client.post("/api/auth/logout")
    assert client.post("/api/auth/login", json={
        "email": "student@joyuniversity.edu.in",
        "password": "TestPassword123!",
    }).status_code == 200
    first = client.post("/api/attendance/check-in", json={"token": token})
    assert first.status_code == 201
    duplicate = client.post("/api/attendance/check-in", json={"token": token})
    assert duplicate.status_code == 409

    client.post("/api/auth/logout")
    client.post("/api/auth/login", json={
        "email": "faculty@joyuniversity.edu.in",
        "password": "TestPassword123!",
    })
    feed = client.get(f"/api/attendance/sessions/{session_id}/feed")
    assert feed.status_code == 200
    assert feed.get_json()["total_checked_in"] == 1
    assert feed.get_json()["check_ins"][0]["register_number"] == "JU-TEST-004"


def test_admin_can_edit_core_records_and_students_cannot(client, app):
    with app.app_context():
        admin = make_user("Admin", "admin-edit@joyuniversity.edu.in", "admin")
        student_user = make_user("Student", "student-edit@joyuniversity.edu.in", "student")
        student = Student(user_id=student_user.id, register_number="JU-EDIT-001")
        faculty_user = make_user("Faculty", "faculty-edit@joyuniversity.edu.in", "faculty")
        faculty = Faculty(user_id=faculty_user.id, employee_number="FAC-EDIT-001")
        department = Department(name="Computing", code="COMP")
        course = Course(code="CS100", title="Intro to Computing", credits=3)
        semester = Semester(name="Semester 1", academic_year="2026-2027", number=1)
        db.session.add_all([student, faculty, department, course, semester])
        db.session.commit()
        ids = {
            "student": student.id,
            "faculty": faculty.id,
            "department": department.id,
            "course": course.id,
            "semester": semester.id,
        }

    assert client.post("/api/auth/login", json={
        "email": "admin-edit@joyuniversity.edu.in",
        "password": "TestPassword123!",
    }).status_code == 200

    department_update = client.patch(f"/api/admin/departments/{ids['department']}", json={
        "name": "School of Computing", "code": "SOC",
    })
    assert department_update.status_code == 200
    assert department_update.get_json()["department"]["code"] == "SOC"

    course_update = client.patch(f"/api/admin/courses/{ids['course']}", json={
        "code": "CS101", "title": "Foundations of Computing", "credits": 4,
        "department_id": ids["department"],
    })
    assert course_update.status_code == 200
    assert course_update.get_json()["course"]["credits"] == 4.0

    student_update = client.patch(f"/api/admin/students/{ids['student']}", json={
        "name": "Updated Student", "register_number": "JU-EDIT-002",
        "semester": 2, "department_id": ids["department"],
    })
    assert student_update.status_code == 200
    assert student_update.get_json()["student"]["name"] == "Updated Student"

    faculty_update = client.patch(f"/api/admin/faculty/{ids['faculty']}", json={
        "name": "Updated Faculty", "employee_number": "FAC-EDIT-002",
        "department_id": ids["department"],
    })
    assert faculty_update.status_code == 200
    assert faculty_update.get_json()["faculty"]["employee_number"] == "FAC-EDIT-002"

    semester_update = client.patch(f"/api/admin/semesters/{ids['semester']}", json={
        "name": "Semester One", "academic_year": "2026-2027", "number": 2,
    })
    assert semester_update.status_code == 200
    assert semester_update.get_json()["semester"]["number"] == 2

    client.post("/api/auth/logout")
    assert client.post("/api/auth/login", json={
        "email": "student-edit@joyuniversity.edu.in",
        "password": "TestPassword123!",
    }).status_code == 200
    denied = client.patch(f"/api/admin/courses/{ids['course']}", json={"title": "Unauthorized"})
    assert denied.status_code == 403

def test_admin_can_edit_enrollments_and_students_cannot(client, app):
    with app.app_context():
        admin_user = make_user("Admin", "admin-enrollment@joyuniversity.edu.in", "admin")
        student_one_user = make_user("Student One", "student-one-enrollment@joyuniversity.edu.in", "student")
        student_two_user = make_user("Student Two", "student-two-enrollment@joyuniversity.edu.in", "student")
        faculty_user = make_user("Faculty", "faculty-enrollment@joyuniversity.edu.in", "faculty")
        student_one = Student(user_id=student_one_user.id, register_number="JU-ENR-001")
        student_two = Student(user_id=student_two_user.id, register_number="JU-ENR-002")
        faculty = Faculty(user_id=faculty_user.id, employee_number="FAC-ENR-001")
        original_course = Course(code="ENR101", title="Original Course", credits=3)
        target_course = Course(code="ENR201", title="Target Course", credits=4)
        semester = Semester(name="Semester 1", academic_year="2026-2027", number=1)
        db.session.add_all([
            student_one, student_two, faculty, original_course, target_course, semester,
        ])
        db.session.flush()
        original = Enrollment(
            student_id=student_one.id,
            course_id=original_course.id,
            semester_id=semester.id,
        )
        duplicate_guard = Enrollment(
            student_id=student_two.id,
            course_id=target_course.id,
            semester_id=semester.id,
        )
        db.session.add_all([original, duplicate_guard])
        db.session.commit()
        enrollment_id = original.id
        student_two_id = student_two.id
        target_course_id = target_course.id
        faculty_id = faculty.id

    assert client.post("/api/auth/login", json={
        "email": "admin-enrollment@joyuniversity.edu.in",
        "password": "TestPassword123!",
    }).status_code == 200

    listed = client.get("/api/admin/enrollments")
    assert listed.status_code == 200
    enrollment = next(item for item in listed.get_json()["enrollments"] if item["id"] == enrollment_id)
    assert enrollment["course_id"] != target_course_id
    assert enrollment["faculty_id"] is None

    updated = client.patch(f"/api/admin/enrollments/{enrollment_id}", json={
        "course_id": target_course_id,
        "faculty_id": faculty_id,
    })
    assert updated.status_code == 200
    assert updated.get_json()["enrollment"]["course_id"] == target_course_id
    assert updated.get_json()["enrollment"]["faculty_id"] == faculty_id

    duplicate = client.patch(f"/api/admin/enrollments/{enrollment_id}", json={
        "student_id": student_two_id,
    })
    assert duplicate.status_code == 409

    client.post("/api/auth/logout")
    assert client.post("/api/auth/login", json={
        "email": "student-one-enrollment@joyuniversity.edu.in",
        "password": "TestPassword123!",
    }).status_code == 200
    denied = client.patch(f"/api/admin/enrollments/{enrollment_id}", json={
        "faculty_id": None,
    })
    assert denied.status_code == 403

def test_faculty_can_grade_assignment_submissions_and_students_cannot(client, app):
    with app.app_context():
        faculty_user = make_user("Faculty", "faculty-grade@joyuniversity.edu.in", "faculty")
        faculty = Faculty(user_id=faculty_user.id, employee_number="FAC-GRADE-001")
        student_user = make_user("Student", "student-grade@joyuniversity.edu.in", "student")
        student = Student(user_id=student_user.id, register_number="JU-GRADE-001")
        course = Course(code="GRADE101", title="Assessment Course", credits=3)
        semester = Semester(name="Semester 1", academic_year="2026-2027", number=1)
        db.session.add_all([faculty, student, course, semester])
        db.session.flush()
        db.session.add(Enrollment(
            student_id=student.id,
            course_id=course.id,
            semester_id=semester.id,
            faculty_id=faculty.id,
        ))
        assignment = Assignment(
            course_id=course.id,
            faculty_id=faculty.id,
            title="Lab report",
            instructions="Submit the report link",
            due_at=datetime(2026, 12, 1, 12, 0),
        )
        db.session.add(assignment)
        db.session.flush()
        submission = AssignmentSubmission(
            assignment_id=assignment.id,
            student_id=student.id,
            file_url="https://example.edu/submissions/lab-report",
        )
        db.session.add(submission)
        db.session.commit()
        assignment_id = assignment.id
        student_id = student.id

    assert client.post("/api/auth/login", json={
        "email": "faculty-grade@joyuniversity.edu.in",
        "password": "TestPassword123!",
    }).status_code == 200

    listed = client.get(f"/api/academics/assignments/{assignment_id}/submissions")
    assert listed.status_code == 200
    assert listed.get_json()["submissions"][0]["student_id"] == student_id

    graded = client.patch(
        f"/api/academics/assignments/{assignment_id}/submissions/{student_id}",
        json={"score": 87.5, "feedback": "Clear explanation and good analysis."},
    )
    assert graded.status_code == 200
    assert graded.get_json()["score"] == 87.5

    invalid = client.patch(
        f"/api/academics/assignments/{assignment_id}/submissions/{student_id}",
        json={"score": 101, "feedback": "Invalid score"},
    )
    assert invalid.status_code == 400

    client.post("/api/auth/logout")
    assert client.post("/api/auth/login", json={
        "email": "student-grade@joyuniversity.edu.in",
        "password": "TestPassword123!",
    }).status_code == 200
    student_assignments = client.get("/api/academics/assignments")
    assert student_assignments.status_code == 200
    visible = student_assignments.get_json()["assignments"][0]["submission"]
    assert visible["score"] == 87.5
    assert visible["feedback"] == "Clear explanation and good analysis."

    denied = client.patch(
        f"/api/academics/assignments/{assignment_id}/submissions/{student_id}",
        json={"score": 90},
    )
    assert denied.status_code == 403


def test_ptm_request_schedule_complete_cancel_and_permissions(client, app):
    with app.app_context():
        faculty_one_user = make_user("Faculty One", "faculty-ptm-one@joyuniversity.edu.in", "faculty")
        faculty_one = Faculty(user_id=faculty_one_user.id, employee_number="FAC-PTM-001")
        faculty_two_user = make_user("Faculty Two", "faculty-ptm-two@joyuniversity.edu.in", "faculty")
        faculty_two = Faculty(user_id=faculty_two_user.id, employee_number="FAC-PTM-002")
        student_user = make_user("Student PTM", "student-ptm@joyuniversity.edu.in", "student")
        student = Student(user_id=student_user.id, register_number="JU-PTM-001")
        course = Course(code="PTM101", title="PTM Course", credits=3)
        semester = Semester(name="Semester 1", academic_year="2026-2027", number=1)
        db.session.add_all([faculty_one, faculty_two, student, course, semester])
        db.session.flush()
        db.session.add(Enrollment(
            student_id=student.id, course_id=course.id,
            semester_id=semester.id, faculty_id=faculty_one.id,
        ))
        faculty_one_id, faculty_two_id = faculty_one.id, faculty_two.id
        student_id = student.id
        db.session.commit()

    assert client.post("/api/auth/login", json={
        "email": "student-ptm@joyuniversity.edu.in",
        "password": "TestPassword123!",
    }).status_code == 200
    requested = client.post("/api/academics/ptm", json={
        "faculty_id": faculty_one_id, "mode": "virtual",
    })
    assert requested.status_code == 201
    meeting_id = requested.get_json()["meeting_id"]

    unassigned = client.post("/api/academics/ptm", json={
        "faculty_id": faculty_two_id, "mode": "in_person",
    })
    assert unassigned.status_code == 403
    invalid_mode = client.post("/api/academics/ptm", json={
        "faculty_id": faculty_one_id, "mode": "invalid",
    })
    assert invalid_mode.status_code == 400
    student_update = client.patch(f"/api/academics/ptm/{meeting_id}", json={"status": "Scheduled"})
    assert student_update.status_code == 403

    client.post("/api/auth/logout")
    assert client.post("/api/auth/login", json={
        "email": "faculty-ptm-two@joyuniversity.edu.in",
        "password": "TestPassword123!",
    }).status_code == 200
    assert client.get("/api/academics/ptm").get_json()["meetings"] == []
    assert client.patch(f"/api/academics/ptm/{meeting_id}", json={"status": "Scheduled"}).status_code == 404

    client.post("/api/auth/logout")
    assert client.post("/api/auth/login", json={
        "email": "faculty-ptm-one@joyuniversity.edu.in",
        "password": "TestPassword123!",
    }).status_code == 200
    listed = client.get("/api/academics/ptm")
    assert listed.status_code == 200
    assert listed.get_json()["meetings"][0]["id"] == meeting_id

    premature = client.patch(f"/api/academics/ptm/{meeting_id}", json={
        "status": "Completed", "meeting_minutes": "Not yet held",
    })
    assert premature.status_code == 409
    past = (datetime.now(timezone.utc) - timedelta(days=1)).isoformat().replace("+00:00", "Z")
    assert client.patch(f"/api/academics/ptm/{meeting_id}", json={
        "status": "Scheduled", "scheduled_at": past,
    }).status_code == 400

    future = (datetime.now(timezone.utc) + timedelta(days=2)).replace(microsecond=0).isoformat().replace("+00:00", "Z")
    scheduled = client.patch(f"/api/academics/ptm/{meeting_id}", json={
        "status": "Scheduled", "scheduled_at": future,
    })
    assert scheduled.status_code == 200
    assert scheduled.get_json()["status"] == "Scheduled"

    client.post("/api/auth/logout")
    assert client.post("/api/auth/login", json={
        "email": "student-ptm@joyuniversity.edu.in",
        "password": "TestPassword123!",
    }).status_code == 200
    visible = client.get("/api/academics/ptm").get_json()["meetings"]
    assert next(item for item in visible if item["id"] == meeting_id)["status"] == "Scheduled"
    second_request = client.post("/api/academics/ptm", json={
        "faculty_id": faculty_one_id, "mode": "in_person",
    })
    assert second_request.status_code == 201
    cancelled_id = second_request.get_json()["meeting_id"]

    client.post("/api/auth/logout")
    assert client.post("/api/auth/login", json={
        "email": "faculty-ptm-one@joyuniversity.edu.in",
        "password": "TestPassword123!",
    }).status_code == 200
    completed = client.patch(f"/api/academics/ptm/{meeting_id}", json={
        "status": "Completed", "meeting_minutes": "Discussed progress and next steps.",
    })
    assert completed.status_code == 200
    assert client.patch(f"/api/academics/ptm/{meeting_id}", json={
        "status": "Cancelled",
    }).status_code == 409
    cancelled = client.patch(f"/api/academics/ptm/{cancelled_id}", json={"status": "Cancelled"})
    assert cancelled.status_code == 200
    final_list = client.get("/api/academics/ptm").get_json()["meetings"]
    assert next(item for item in final_list if item["id"] == meeting_id)["meeting_minutes"] == "Discussed progress and next steps."
    assert next(item for item in final_list if item["id"] == cancelled_id)["status"] == "Cancelled"


def test_anonymous_feedback_preserves_privacy_and_validates_enrollment(client, app):
    with app.app_context():
        faculty_user = make_user("Feedback Faculty", "faculty-feedback@joyuniversity.edu.in", "faculty")
        faculty = Faculty(user_id=faculty_user.id, employee_number="FAC-FB-001")
        other_faculty_user = make_user("Other Faculty", "other-feedback@joyuniversity.edu.in", "faculty")
        other_faculty = Faculty(user_id=other_faculty_user.id, employee_number="FAC-FB-002")
        student_user = make_user("Feedback Student", "student-feedback@joyuniversity.edu.in", "student")
        student = Student(user_id=student_user.id, register_number="JU-FB-001")
        course = Course(code="FB101", title="Feedback Course", credits=3)
        semester = Semester(name="Semester 1", academic_year="2026-2027", number=1)
        db.session.add_all([faculty, other_faculty, student, course, semester])
        db.session.flush()
        db.session.add(Enrollment(
            student_id=student.id, course_id=course.id,
            semester_id=semester.id, faculty_id=faculty.id,
        ))
        faculty_id, other_faculty_id = faculty.id, other_faculty.id
        db.session.commit()

    assert client.post("/api/auth/login", json={
        "email": "student-feedback@joyuniversity.edu.in",
        "password": "TestPassword123!",
    }).status_code == 200
    payload = {
        "faculty_id": faculty_id,
        "teaching_clarity": 5,
        "punctuality_coverage": 4,
        "doubt_resolution": 5,
        "practical_guidance": 4,
        "course_materials": 5,
        "comments": "Helpful feedback",
        "is_anonymous": True,
    }
    submitted = client.post("/api/academics/feedback", json=payload)
    assert submitted.status_code == 201
    with app.app_context():
        row = FacultyFeedback.query.first()
        assert row is not None and row.is_anonymous is True
        assert row.student_id is None
        assert row.comments == "Helpful feedback"

    unassigned = client.post("/api/academics/feedback", json={
        **payload, "faculty_id": other_faculty_id,
    })
    assert unassigned.status_code == 403
    invalid_rating = client.post("/api/academics/feedback", json={
        **payload, "teaching_clarity": 6,
    })
    assert invalid_rating.status_code == 400

    client.post("/api/auth/logout")
    assert client.post("/api/auth/login", json={
        "email": "faculty-feedback@joyuniversity.edu.in",
        "password": "TestPassword123!",
    }).status_code == 200
    denied = client.post("/api/academics/feedback", json=payload)
    assert denied.status_code == 403


def test_transcript_generation_estimates_and_public_verification(client, app):
    with app.app_context():
        admin_user = make_user("Transcript Admin", "admin-transcript@joyuniversity.edu.in", "admin")
        student_one_user = make_user("Transcript Student", "student-transcript@joyuniversity.edu.in", "student")
        student_one = Student(user_id=student_one_user.id, register_number="JU-TR-001", batch="2026", semester=1)
        student_two_user = make_user("Other Student", "other-transcript@joyuniversity.edu.in", "student")
        student_two = Student(user_id=student_two_user.id, register_number="JU-TR-002")
        course = Course(code="TR101", title="Transcript Course", credits=3)
        semester = Semester(name="Semester 1", academic_year="2026-2027", number=1)
        db.session.add_all([student_one, student_two, course, semester])
        db.session.flush()
        db.session.add(Enrollment(student_id=student_one.id, course_id=course.id, semester_id=semester.id))
        assessment = Assessment(course_id=course.id, semester_id=semester.id, title="Internal", assessment_type="internal", max_marks=100)
        db.session.add(assessment)
        db.session.flush()
        db.session.add(Mark(assessment_id=assessment.id, student_id=student_one.id, score=80))
        student_one_id, student_two_id = student_one.id, student_two.id
        db.session.commit()

    assert client.post("/api/auth/login", json={
        "email": "student-transcript@joyuniversity.edu.in",
        "password": "TestPassword123!",
    }).status_code == 200
    own = client.get(f"/api/academics/transcript?student_id={student_two_id}")
    assert own.status_code == 200
    payload = own.get_json()
    assert payload["student"]["register_number"] == "JU-TR-001"
    assert payload["courses"][0]["earned_marks"] == 80.0
    assert payload["courses"][0]["percentage"] == 80.0
    assert payload["cgpa_estimate"] == 8.0
    verification_path = payload["verification_path"]
    verification_code = payload["verification_code"]
    verified = client.get(verification_path)
    assert verified.status_code == 200
    assert verified.get_json()["valid"] is True
    invalid = client.get("/api/academics/transcript/verify/not-a-valid-code")
    assert invalid.status_code == 404

    client.post("/api/auth/logout")
    assert client.post("/api/auth/login", json={
        "email": "admin-transcript@joyuniversity.edu.in",
        "password": "TestPassword123!",
    }).status_code == 200
    other = client.get(f"/api/academics/transcript?student_id={student_two_id}")
    assert other.status_code == 200
    assert other.get_json()["student"]["register_number"] == "JU-TR-002"
    assert other.get_json()["cgpa_estimate"] is None

    with app.app_context():
        issued = TranscriptVerification.query.filter_by(verification_code=verification_code).first()
        issued.revoked = True
        db.session.commit()
    revoked = client.get(verification_path)
    assert revoked.status_code == 404


def test_early_warning_detection_and_remediation_lifecycle(client, app):
    with app.app_context():
        admin_user = make_user("Early Warning Admin", "admin-warning@joyuniversity.edu.in", "admin")
        faculty_user = make_user("Warning Faculty", "faculty-warning@joyuniversity.edu.in", "faculty")
        faculty = Faculty(user_id=faculty_user.id, employee_number="FAC-WARN-001")
        student_user = make_user("At Risk Student", "student-warning@joyuniversity.edu.in", "student")
        student = Student(user_id=student_user.id, register_number="JU-WARN-001")
        course = Course(code="WARN101", title="Warning Course", credits=3)
        semester = Semester(name="Semester 1", academic_year="2026-2027", number=1)
        db.session.add_all([faculty, student, course, semester])
        db.session.flush()
        db.session.add(Enrollment(
            student_id=student.id, course_id=course.id,
            semester_id=semester.id, faculty_id=faculty.id,
        ))
        sessions = []
        for index in range(4):
            session = AttendanceSession(
                course_id=course.id, faculty_id=faculty.id,
                token_hash=f"warning-session-{index}",
                expires_at=datetime.utcnow() + timedelta(days=1),
            )
            db.session.add(session)
            sessions.append(session)
        assessment = Assessment(
            course_id=course.id, semester_id=semester.id,
            title="Low-score test", assessment_type="internal", max_marks=100,
        )
        db.session.add(assessment)
        db.session.flush()
        db.session.add(AttendanceRecord(session_id=sessions[0].id, student_id=student.id))
        db.session.add(Mark(assessment_id=assessment.id, student_id=student.id, score=40))
        student_id, course_id = student.id, course.id
        db.session.commit()

    assert client.post("/api/auth/login", json={
        "email": "admin-warning@joyuniversity.edu.in",
        "password": "TestPassword123!",
    }).status_code == 200
    warning_response = client.get("/api/admin/early-warnings")
    assert warning_response.status_code == 200
    warning = warning_response.get_json()["warnings"][0]
    assert warning["attendance_percentage"] == 25.0
    assert warning["academic_percentage"] == 40.0
    assert len(warning["reasons"]) == 2

    created = client.post("/api/admin/remediations", json={
        "student_id": student_id, "course_id": course_id,
        "reason": "Attendance below threshold and assessment score low",
        "notes": "Schedule a support meeting",
    })
    assert created.status_code == 201
    plan_id = created.get_json()["remediation_id"]
    duplicate = client.post("/api/admin/remediations", json={
        "student_id": student_id, "course_id": course_id,
        "reason": "Duplicate active plan",
    })
    assert duplicate.status_code == 409

    updated = client.patch(f"/api/admin/remediations/{plan_id}", json={
        "status": "In Progress", "notes": "Meeting scheduled",
    })
    assert updated.status_code == 200
    listed = client.get("/api/admin/remediations").get_json()["remediations"]
    assert listed[0]["status"] == "In Progress"
    assert listed[0]["notes"] == "Meeting scheduled"
    assert client.patch(f"/api/admin/remediations/{plan_id}", json={"status": "Completed"}).status_code == 200
    allowed_after_completion = client.post("/api/admin/remediations", json={
        "student_id": student_id, "course_id": course_id,
        "reason": "Follow-up plan",
    })
    assert allowed_after_completion.status_code == 201

    client.post("/api/auth/logout")
    assert client.post("/api/auth/login", json={
        "email": "student-warning@joyuniversity.edu.in",
        "password": "TestPassword123!",
    }).status_code == 200
    denied = client.get("/api/admin/early-warnings")
    assert denied.status_code == 403

def test_production_startup_requires_explicit_environment(monkeypatch):
    from app import create_app

    for key in ("DATABASE_URL", "SECRET_KEY", "FRONTEND_ORIGIN"):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv("FLASK_ENV", "production")

    with pytest.raises(RuntimeError, match="Missing required production environment variables"):
        create_app()


def test_production_startup_does_not_create_schema(monkeypatch):
    from app import create_app

    monkeypatch.setenv("FLASK_ENV", "production")
    monkeypatch.setenv("DATABASE_URL", "sqlite://")
    monkeypatch.setenv("SECRET_KEY", "production-test-secret")
    monkeypatch.setenv("FRONTEND_ORIGIN", "https://apms.example.edu")

    create_all_called = False

    def unexpected_create_all(*args, **kwargs):
        nonlocal create_all_called
        create_all_called = True
        raise AssertionError("Production startup must not create database tables")

    monkeypatch.setattr(db, "create_all", unexpected_create_all)
    application = create_app()

    assert application.config["SESSION_COOKIE_SECURE"] is True
    assert create_all_called is False

