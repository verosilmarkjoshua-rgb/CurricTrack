import re
from datetime import date, datetime, timedelta

from models.database import get_db
from repositories.scheduling_repository import SchedulingRepository
from services.advising import AdvisingService


WEEKDAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")


def parse_time(value):
    if not isinstance(value, str) or not re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d", value.strip()):
        raise ValueError("Start and end times must use HH:MM format")
    hour, minute = (int(part) for part in value.strip().split(":"))
    return hour * 60 + minute


def meeting_duration_minutes(start_time, end_time):
    start = parse_time(start_time)
    end = parse_time(end_time)
    if end <= start:
        raise ValueError("Start time must be earlier than end time")
    return end - start


def intervals_overlap(start_a, end_a, start_b, end_b):
    return parse_time(start_a) < parse_time(end_b) and parse_time(start_b) < parse_time(end_a)


class SchedulingService:
    def __init__(self, db=None):
        self.db = db or get_db()
        self.repository = SchedulingRepository(self.db)

    def ensure_student_schedule(self, student_id, academic_year, semester, created_by=None):
        if not self.db.execute(
            "SELECT 1 FROM students WHERE student_id=?", (student_id,)
        ).fetchone():
            raise ValueError("Student not found")
        self.validate_academic_year(academic_year)
        if semester not in ("First Semester", "Second Semester", "Summer"):
            raise ValueError("Invalid semester")
        schedule = self.repository.get_student_schedule(student_id, academic_year, semester)
        if schedule:
            return schedule["id"]
        cur = self.db.execute(
            "INSERT INTO student_schedules"
            "(student_id,academic_year,semester,status,created_by) "
            "VALUES(?,?,?,?,?)",
            (student_id, academic_year, semester, "draft", created_by),
        )
        self.db.commit()
        return cur.lastrowid

    def latest_eligible_subjects(self, student_id, term_id=None):
        if not self.db.execute(
            "SELECT 1 FROM students WHERE student_id=?", (student_id,)
        ).fetchone():
            raise ValueError("Student not found")
        evaluation = AdvisingService(self.db).evaluate(student_id)
        subjects = evaluation.get("eligible", [])

        if term_id is not None:
            term = self.repository.get_term(term_id)
            if term:
                semester_number = {
                    "First Semester": 1,
                    "Second Semester": 2,
                    "Summer": 3,
                }.get(term["semester"])
                matching = [
                    subject for subject in subjects
                    if int(subject.get("semester") or 0) == semester_number
                ]
                if matching:
                    subjects = matching

        if not subjects:
            subjects = evaluation.get("eligible_all_terms", [])
            if term_id is not None:
                term = self.repository.get_term(term_id)
                semester_number = {
                    "First Semester": 1,
                    "Second Semester": 2,
                    "Summer": 3,
                }.get(term["semester"]) if term else None
                if semester_number:
                    subjects = [
                        subject for subject in subjects
                        if int(subject.get("semester") or 0) == semester_number
                    ]
        return subjects

    def student_subject_hour_status(self, schedule_id, subject_code):
        schedule = self.db.execute(
            "SELECT * FROM student_schedules WHERE id=?", (schedule_id,)
        ).fetchone()
        if not schedule:
            raise ValueError("Student timetable not found")
        subject = self.db.execute(
            "SELECT * FROM subjects WHERE subject_code=?", (subject_code,)
        ).fetchone()
        if not subject:
            raise ValueError("Subject not found")
        meetings = self.db.execute(
            "SELECT start_time,end_time FROM student_schedule_meetings "
            "WHERE schedule_id=? AND subject_code=?",
            (schedule_id, subject_code),
        ).fetchall()
        scheduled = sum(
            meeting_duration_minutes(row["start_time"], row["end_time"])
            for row in meetings
        )
        required = int(round(float(subject["units"]) * 60))
        return {
            "required_minutes": required,
            "scheduled_minutes": scheduled,
            "remaining_minutes": max(required - scheduled, 0),
            "excess_minutes": max(scheduled - required, 0),
            "complete": scheduled == required,
        }

    def student_schedule_hour_status(self, schedule_id):
        schedule = self.db.execute(
            "SELECT * FROM student_schedules WHERE id=?", (schedule_id,)
        ).fetchone()
        if not schedule:
            raise ValueError("Student timetable not found")
        subject_codes = [
            row["subject_code"] for row in self.db.execute(
                "SELECT DISTINCT subject_code FROM student_schedule_meetings "
                "WHERE schedule_id=?",
                (schedule_id,),
            ).fetchall()
        ]
        return {
            code: self.student_subject_hour_status(schedule_id, code)
            for code in subject_codes
        }

    def validate_student_meeting(self, schedule_id, subject_code, day,
                                 start_time, end_time, room="", meeting_id=None,
                                 class_type="LEC", instructor="",
                                 subject_color="#168bff"):
        if day not in ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday"):
            raise ValueError("Classes can only be scheduled from Monday through Friday")
        if class_type not in ("LEC", "LAB"):
            raise ValueError("Class type must be LEC or LAB")
        if not (instructor or "").strip():
            raise ValueError("Instructor is required for this meeting")
        if not (room or "").strip():
            raise ValueError("Room or location is required for this meeting")
        duration = meeting_duration_minutes(start_time, end_time)
        schedule = self.db.execute(
            "SELECT * FROM student_schedules WHERE id=?", (schedule_id,)
        ).fetchone()
        if not schedule:
            raise ValueError("Student timetable not found")
        subject = self.db.execute(
            "SELECT * FROM subjects WHERE subject_code=?", (subject_code,)
        ).fetchone()
        if not subject:
            raise ValueError("Subject not found")

        meetings = self.db.execute(
            "SELECT * FROM student_schedule_meetings WHERE schedule_id=?",
            (schedule_id,),
        ).fetchall()
        subject_scheduled = 0
        for row in meetings:
            if meeting_id is not None and int(row["id"]) == int(meeting_id):
                continue
            if row["subject_code"] == subject_code:
                subject_scheduled += meeting_duration_minutes(row["start_time"], row["end_time"])
            if row["day_of_week"] == day and intervals_overlap(
                start_time, end_time, row["start_time"], row["end_time"]
            ):
                raise ValueError(
                    "This meeting overlaps another subject in the student's timetable"
                )

        required = int(round(float(subject["units"]) * 60))
        if subject_scheduled + duration > required:
            raise ValueError(
                "This meeting would exceed the subject's weekly limit of %d minutes "
                "(currently scheduled: %d minutes; remaining: %d minutes)" %
                (required, subject_scheduled, max(required - subject_scheduled, 0))
            )

        room = (room or "").strip()
        if room:
            room_conflicts = self.db.execute(
                "SELECT m.*, s.student_id, sub.title "
                "FROM student_schedule_meetings m "
                "JOIN student_schedules s ON s.id=m.schedule_id "
                "JOIN subjects sub ON sub.subject_code=m.subject_code "
                "WHERE s.academic_year=? AND s.semester=? "
                "AND lower(m.room)=lower(?) AND m.day_of_week=?",
                (schedule["academic_year"], schedule["semester"], room, day),
            ).fetchall()
            for row in room_conflicts:
                if meeting_id is not None and int(row["id"]) == int(meeting_id):
                    continue
                if intervals_overlap(start_time, end_time, row["start_time"], row["end_time"]):
                    if row["student_id"] != schedule["student_id"]:
                        raise ValueError(
                            "The selected room is already occupied during this time"
                        )

        instructor = (instructor or "").strip()
        if instructor:
            instructor_conflicts = self.db.execute(
                "SELECT m.*, s.student_id "
                "FROM student_schedule_meetings m "
                "JOIN student_schedules s ON s.id=m.schedule_id "
                "WHERE s.academic_year=? AND s.semester=? "
                "AND lower(m.instructor)=lower(?) AND m.day_of_week=?",
                (schedule["academic_year"], schedule["semester"], instructor, day),
            ).fetchall()
            for row in instructor_conflicts:
                if meeting_id is not None and int(row["id"]) == int(meeting_id):
                    continue
                if intervals_overlap(start_time, end_time, row["start_time"], row["end_time"]):
                    if row["student_id"] != schedule["student_id"]:
                        raise ValueError(
                            "The instructor is already assigned to another class at this time"
                        )

        return duration

    def create_student_meeting(self, schedule_id, subject_code, day,
                               start_time, end_time, room="", class_type="LEC",
                               instructor="", subject_color="#168bff"):
        resolved_color = self.repository.get_schedule_subject_color(
            schedule_id, subject_code
        )
        if subject_color and subject_color != "#168bff":
            resolved_color = subject_color
        self.validate_student_meeting(
            schedule_id, subject_code, day, start_time, end_time, room,
            class_type=class_type, instructor=instructor, subject_color=resolved_color
        )
        cur = self.db.execute(
            "INSERT INTO student_schedule_meetings"
            "(schedule_id,subject_code,day_of_week,start_time,end_time,class_type,instructor,room,subject_color) "
            "VALUES(?,?,?,?,?,?,?,?,?)",
            (schedule_id, subject_code, day, start_time, end_time,
             class_type, instructor.strip(), room.strip(), resolved_color),
        )
        self.db.execute(
            "UPDATE student_schedule_meetings SET subject_color=? "
            "WHERE schedule_id=? AND subject_code=?",
            (resolved_color, schedule_id, subject_code),
        )
        self.db.execute(
            "INSERT INTO student_schedule_subjects"
            "(schedule_id,subject_code,subject_color) VALUES(?,?,?) "
            "ON CONFLICT(schedule_id,subject_code) DO UPDATE SET "
            "subject_color=excluded.subject_color,updated_at=CURRENT_TIMESTAMP",
            (schedule_id, subject_code, resolved_color),
        )
        self.db.execute(
            "UPDATE student_schedules SET status='draft',updated_at=CURRENT_TIMESTAMP "
            "WHERE id=?",
            (schedule_id,),
        )
        self.db.commit()
        return cur.lastrowid

    def update_student_meeting(self, meeting_id, subject_code, day,
                               start_time, end_time, room="", class_type="LEC",
                               instructor="", subject_color=None):
        row = self.db.execute(
            "SELECT * FROM student_schedule_meetings WHERE id=?", (meeting_id,)
        ).fetchone()
        if not row:
            raise ValueError("Meeting not found")
        self.validate_student_meeting(
            row["schedule_id"], subject_code, day, start_time, end_time,
            room, meeting_id, class_type, instructor,
            subject_color or row["subject_color"],
        )
        resolved_color = (
            subject_color
            or self.repository.get_schedule_subject_color(row["schedule_id"], subject_code)
            or row["subject_color"]
        )
        self.db.execute(
            "UPDATE student_schedule_meetings "
            "SET subject_code=?,day_of_week=?,start_time=?,end_time=?,class_type=?,"
            "instructor=?,room=?,subject_color=?,"
            "updated_at=CURRENT_TIMESTAMP WHERE id=?",
            (subject_code, day, start_time, end_time, class_type,
             instructor.strip(), room.strip(), resolved_color, meeting_id),
        )
        self.db.execute(
            "UPDATE student_schedule_meetings SET subject_color=? "
            "WHERE schedule_id=? AND subject_code=?",
            (resolved_color, row["schedule_id"], subject_code),
        )
        self.db.execute(
            "INSERT INTO student_schedule_subjects"
            "(schedule_id,subject_code,subject_color) VALUES(?,?,?) "
            "ON CONFLICT(schedule_id,subject_code) DO UPDATE SET "
            "subject_color=excluded.subject_color,updated_at=CURRENT_TIMESTAMP",
            (row["schedule_id"], subject_code, resolved_color),
        )
        self.db.execute(
            "UPDATE student_schedules SET status='draft',updated_at=CURRENT_TIMESTAMP "
            "WHERE id=?",
            (row["schedule_id"],),
        )
        self.db.commit()

    def delete_student_meeting(self, meeting_id):
        row = self.db.execute(
            "SELECT schedule_id FROM student_schedule_meetings WHERE id=?", (meeting_id,)
        ).fetchone()
        if not row:
            raise ValueError("Meeting not found")
        self.db.execute(
            "DELETE FROM student_schedule_meetings WHERE id=?", (meeting_id,)
        )
        self.db.execute(
            "UPDATE student_schedules SET status='draft',updated_at=CURRENT_TIMESTAMP "
            "WHERE id=?",
            (row["schedule_id"],),
        )
        self.db.commit()

    def update_subject_color(self, schedule_id, subject_code, subject_color):
        if not re.fullmatch(r"#[0-9A-Fa-f]{6}", subject_color or ""):
            raise ValueError("Subject color must use a valid hexadecimal color")
        if not self.db.execute(
            "SELECT 1 FROM subjects WHERE subject_code=?", (subject_code,)
        ).fetchone():
            raise ValueError("Subject not found")
        self.db.execute(
            "UPDATE student_schedule_meetings SET subject_color=? "
            "WHERE schedule_id=? AND subject_code=?",
            (subject_color, schedule_id, subject_code),
        )
        self.db.execute(
            "INSERT INTO student_schedule_subjects"
            "(schedule_id,subject_code,subject_color) VALUES(?,?,?) "
            "ON CONFLICT(schedule_id,subject_code) DO UPDATE SET "
            "subject_color=excluded.subject_color,updated_at=CURRENT_TIMESTAMP",
            (schedule_id, subject_code, subject_color),
        )
        self.db.execute(
            "UPDATE student_schedules SET status='draft',updated_at=CURRENT_TIMESTAMP "
            "WHERE id=?",
            (schedule_id,),
        )
        self.db.commit()

    def student_schedule_conflicts(self, schedule_id):
        meetings = self.repository.list_student_schedule_meetings(schedule_id=schedule_id)
        conflicts = []
        seen = set()
        for index, left in enumerate(meetings):
            for right in meetings[index + 1:]:
                if left["day_of_week"] != right["day_of_week"]:
                    continue
                if intervals_overlap(
                    left["start_time"], left["end_time"],
                    right["start_time"], right["end_time"],
                ):
                    key = (
                        left["day_of_week"],
                        left["subject_code"],
                        right["subject_code"],
                        left["start_time"],
                        left["end_time"],
                        right["start_time"],
                        right["end_time"],
                    )
                    if key in seen:
                        continue
                    seen.add(key)
                    conflicts.append({
                        "day": left["day_of_week"],
                        "subjects": sorted(set((left["subject_code"], right["subject_code"]))),
                        "left": "%s-%s" % (left["start_time"], left["end_time"]),
                        "right": "%s-%s" % (right["start_time"], right["end_time"]),
                    })
        return conflicts

    def save_student_schedule_draft(self, schedule_id):
        schedule = self.db.execute(
            "SELECT * FROM student_schedules WHERE id=?", (schedule_id,)
        ).fetchone()
        if not schedule:
            raise ValueError("Student timetable not found")
        weekend = self.db.execute(
            "SELECT 1 FROM student_schedule_meetings "
            "WHERE schedule_id=? AND day_of_week IN ('Saturday','Sunday') LIMIT 1",
            (schedule_id,),
        ).fetchone()
        if weekend:
            raise ValueError("Saturday and Sunday are unavailable for class scheduling")
        conflicts = self.student_schedule_conflicts(schedule_id)
        if conflicts:
            conflict = conflicts[0]
            raise ValueError(
                "This meeting overlaps another subject in the student's timetable on %s "
                "(%s and %s)" %
                (conflict["day"], conflict["left"], conflict["right"])
            )
        
        self.db.execute(
            "UPDATE student_schedules SET status='draft',published_at=NULL,"
            "eligibility_checked_at=CURRENT_TIMESTAMP,"
            "updated_at=CURRENT_TIMESTAMP WHERE id=?",
            (schedule_id,),
        )
        self.db.commit()

    def publish_student_schedule(self, schedule_id, term_id=None):
        schedule = self.db.execute(
            "SELECT * FROM student_schedules WHERE id=?", (schedule_id,)
        ).fetchone()
        if not schedule:
            raise ValueError("Student timetable not found")

        term = None
        if term_id is not None:
            term = self.repository.get_term(term_id)
            if term and (
                term["academic_year"] != schedule["academic_year"]
                or term["semester"] != schedule["semester"]
            ):
                raise ValueError("The timetable and selected academic term do not match")

        weekend = self.db.execute(
            "SELECT 1 FROM student_schedule_meetings "
            "WHERE schedule_id=? AND day_of_week IN ('Saturday','Sunday') LIMIT 1",
            (schedule_id,),
        ).fetchone()
        if weekend:
            raise ValueError("Classes can only be scheduled from Monday through Friday")

        conflicts = self.student_schedule_conflicts(schedule_id)
        if conflicts:
            conflict = conflicts[0]
            raise ValueError(
                "The timetable has conflicting subjects on %s: %s" %
                (conflict["day"], ", ".join(conflict["subjects"]))
            )

        subject_codes = [
            row["subject_code"] for row in self.db.execute(
                "SELECT DISTINCT subject_code FROM student_schedule_meetings "
                "WHERE schedule_id=?",
                (schedule_id,),
            ).fetchall()
        ]
        if not subject_codes:
            raise ValueError("Add at least one subject to the timetable before publishing")

        incomplete_meeting = self.db.execute(
            "SELECT id,subject_code,class_type,instructor,room "
            "FROM student_schedule_meetings "
            "WHERE schedule_id=? "
            "AND (TRIM(COALESCE(class_type,''))='' "
            "OR TRIM(COALESCE(instructor,''))='' "
            "OR TRIM(COALESCE(room,''))='' "
            "OR class_type NOT IN ('LEC','LAB')) "
            "LIMIT 1",
            (schedule_id,),
        ).fetchone()
        if incomplete_meeting:
            missing_fields = []
            if not (incomplete_meeting["class_type"] or "").strip() or incomplete_meeting["class_type"] not in ("LEC","LAB"):
                missing_fields.append("class type")
            if not (incomplete_meeting["instructor"] or "").strip():
                missing_fields.append("instructor")
            if not (incomplete_meeting["room"] or "").strip():
                missing_fields.append("room")
            raise ValueError(
                "Meeting information is incomplete for %s. Missing: %s."
                % (incomplete_meeting["subject_code"], ", ".join(missing_fields))
            )

        eligible = self.latest_eligible_subjects(
            schedule["student_id"],
            term_id,
        )
        eligible_codes = {subject["subject_code"] for subject in eligible}
        ineligible = sorted(set(subject_codes) - eligible_codes)
        if ineligible:
            raise ValueError(
                "This subject is no longer eligible for the selected student: %s" %
                ", ".join(ineligible)
            )

        for subject_code in subject_codes:
            status = self.student_subject_hour_status(schedule_id, subject_code)
            if status["excess_minutes"] > 0:
                raise ValueError(
                    "The subject schedule exceeds the required weekly hours"
                )
            if not status["complete"]:
                raise ValueError(
                    "The subject requires %d weekly minutes, but only %d minutes are scheduled"
                    % (status["required_minutes"], status["scheduled_minutes"])
                )

        self.db.execute(
            "UPDATE student_schedules "
            "SET status='published',eligibility_checked_at=CURRENT_TIMESTAMP,"
            "published_at=CURRENT_TIMESTAMP,updated_at=CURRENT_TIMESTAMP "
            "WHERE id=?",
            (schedule_id,),
        )
        self.db.commit()

    def validate_academic_year(self, value):
        if not re.fullmatch(r"\d{4}-\d{4}", value or ""):
            raise ValueError("Academic year must use YYYY-YYYY format")
        start, end = (int(part) for part in value.split("-"))
        if end != start + 1:
            raise ValueError("Academic year must cover consecutive years")

    def create_term(self, academic_year, semester, start_date, end_date, created_by=None, status="active"):
        self.validate_academic_year(academic_year)
        if semester not in ("First Semester", "Second Semester", "Summer"):
            raise ValueError("Invalid semester")
        try:
            start = date.fromisoformat(start_date)
            end = date.fromisoformat(end_date)
        except (TypeError, ValueError):
            raise ValueError("Term dates must use YYYY-MM-DD format")
        if end <= start:
            raise ValueError("End date must be later than start date")
        if self.db.execute(
            "SELECT 1 FROM academic_terms WHERE academic_year=? AND semester=?",
            (academic_year, semester),
        ).fetchone():
            raise ValueError("This academic year and semester already exist")
        cur = self.db.execute(
            "INSERT INTO academic_terms(academic_year,semester,start_date,end_date,status,created_by) "
            "VALUES(?,?,?,?,?,?)",
            (academic_year, semester, start_date, end_date, status, created_by),
        )
        self.db.commit()
        return cur.lastrowid

    def update_term(self, term_id, academic_year=None, semester=None, start_date=None, end_date=None, status=None):
        row = self.repository.get_term(term_id)
        if not row:
            raise ValueError("Academic term not found")
        values = {
            "academic_year": academic_year if academic_year is not None else row["academic_year"],
            "semester": semester if semester is not None else row["semester"],
            "start_date": start_date if start_date is not None else row["start_date"],
            "end_date": end_date if end_date is not None else row["end_date"],
            "status": status if status is not None else row["status"],
        }
        self.validate_academic_year(values["academic_year"])
        if values["semester"] not in ("First Semester", "Second Semester", "Summer"):
            raise ValueError("Invalid semester")
        start = date.fromisoformat(values["start_date"])
        end = date.fromisoformat(values["end_date"])
        if end <= start:
            raise ValueError("End date must be later than start date")
        duplicate = self.db.execute(
            "SELECT id FROM academic_terms WHERE academic_year=? AND semester=? AND id<>?",
            (values["academic_year"], values["semester"], term_id),
        ).fetchone()
        if duplicate:
            raise ValueError("This academic year and semester already exist")
        if values["status"] not in ("draft", "active", "archived"):
            raise ValueError("Invalid term status")
        self.db.execute(
            "UPDATE academic_terms SET academic_year=?,semester=?,start_date=?,end_date=?,"
            "status=?,updated_at=CURRENT_TIMESTAMP WHERE id=?",
            (values["academic_year"], values["semester"], values["start_date"], values["end_date"],
             values["status"], term_id),
        )
        self.db.commit()


    def delete_term(self, term_id):
        term = self.repository.get_term(term_id)
        if not term:
            raise ValueError("Academic term not found")

        offerings = self.db.execute(
            "SELECT COUNT(*) FROM subject_offerings WHERE term_id=?", (term_id,)
        ).fetchone()[0]
        student_schedules = self.db.execute(
            "SELECT COUNT(*) FROM student_schedules WHERE academic_year=? AND semester=?",
            (term["academic_year"], term["semester"]),
        ).fetchone()[0]

        if offerings or student_schedules:
            raise ValueError(
                "This academic term already has subject offerings or student schedules. "
                "Archive it instead of deleting it to protect academic records."
            )

        self.db.execute("DELETE FROM academic_terms WHERE id=?", (term_id,))
        self.db.commit()


    def create_offering(self, term_id, subject_code, color="#168bff", status="draft"):
        if not self.repository.get_term(term_id):
            raise ValueError("Academic term not found")
        subject = self.db.execute(
            "SELECT * FROM subjects WHERE subject_code=?", (subject_code,)
        ).fetchone()
        if not subject:
            raise ValueError("Subject not found")
        if status not in ("draft", "published", "archived"):
            raise ValueError("Invalid offering status")
        if self.db.execute(
            "SELECT 1 FROM subject_offerings WHERE term_id=? AND subject_code=?",
            (term_id, subject_code),
        ).fetchone():
            raise ValueError("This subject is already offered in the selected term")
        cur = self.db.execute(
            "INSERT INTO subject_offerings(term_id,subject_code,color,status) VALUES(?,?,?,?)",
            (term_id, subject_code, color, status),
        )
        self.db.commit()
        return cur.lastrowid

    def create_section(self, offering_id, section_code):
        offering = self.repository.get_offering(offering_id)
        if not offering:
            raise ValueError("Subject offering not found")
        section_code = (section_code or "").strip().upper()
        if not section_code:
            raise ValueError("Section code is required")
        if len(section_code) > 40:
            raise ValueError("Section code must be 40 characters or fewer")
        if self.db.execute(
            "SELECT 1 FROM class_sections WHERE offering_id=? AND section_code=? COLLATE NOCASE",
            (offering_id, section_code),
        ).fetchone():
            raise ValueError("This section already exists for the subject offering")
        cur = self.db.execute(
            "INSERT INTO class_sections(offering_id,section_code,status) VALUES(?,?,'draft')",
            (offering_id, section_code),
        )
        self.db.commit()
        return cur.lastrowid

    def update_section(self, section_id, section_code, status=None):
        section = self.repository.get_section(section_id)
        if not section:
            raise ValueError("Section not found")
        section_code = (section_code or "").strip().upper()
        if not section_code:
            raise ValueError("Section code is required")
        if len(section_code) > 40:
            raise ValueError("Section code must be 40 characters or fewer")
        status = status or section["status"]
        if status not in ("draft", "published", "archived"):
            raise ValueError("Invalid section status")
        if status == "published":
            hours = self.section_hour_status(section_id)
            if not hours["complete"]:
                raise ValueError(
                    "The section must schedule exactly %d weekly minutes before publishing" %
                    hours["required_minutes"]
                )
            self.db.execute(
                "UPDATE subject_offerings SET status='published',updated_at=CURRENT_TIMESTAMP WHERE id=?",
                (section["offering_id"],),
            )
        self.db.execute(
            "UPDATE class_sections SET section_code=?,status=?,updated_at=CURRENT_TIMESTAMP WHERE id=?",
            (section_code, status, section_id),
        )
        self.db.commit()

    def delete_section(self, section_id):
        if not self.repository.get_section(section_id):
            raise ValueError("Section not found")
        if self.db.execute(
            "SELECT 1 FROM student_section_assignments WHERE section_id=? LIMIT 1",
            (section_id,),
        ).fetchone():
            raise ValueError("A section with assigned students cannot be deleted")
        self.db.execute("DELETE FROM class_sections WHERE id=?", (section_id,))
        self.db.commit()

    def section_hour_status(self, section_id):
        section = self.repository.get_section(section_id)
        if not section:
            raise ValueError("Section not found")
        scheduled = sum(
            meeting_duration_minutes(row["start_time"], row["end_time"])
            for row in self.repository.list_meetings(section_id=section_id)
        )
        required = int(round(float(section["units"]) * 60))
        return {
            "required_minutes": required,
            "scheduled_minutes": scheduled,
            "remaining_minutes": max(required - scheduled, 0),
            "excess_minutes": max(scheduled - required, 0),
            "complete": scheduled == required,
        }

    def offering_hour_status(self, offering_id):
        sections = self.repository.list_sections(offering_id=offering_id)
        if not sections:
            raise ValueError("Create a section before scheduling meetings")
        return self.section_hour_status(sections[0]["id"])

    def validate_meeting(self, section_id, day, start_time, end_time, room="", meeting_id=None):
        if day not in WEEKDAYS:
            raise ValueError("Invalid weekday")
        duration = meeting_duration_minutes(start_time, end_time)
        section = self.repository.get_section(section_id)
        if not section:
            raise ValueError("Section not found")
        meetings = self.repository.list_meetings(section_id=section_id)
        scheduled_minutes = 0
        for row in meetings:
            if meeting_id is not None and int(row["id"]) == int(meeting_id):
                continue
            scheduled_minutes += meeting_duration_minutes(row["start_time"], row["end_time"])
            if row["day_of_week"] == day and intervals_overlap(start_time, end_time, row["start_time"], row["end_time"]):
                raise ValueError("This meeting overlaps another meeting for the same section")
        required_minutes = int(round(float(section["units"]) * 60))
        if scheduled_minutes + duration > required_minutes:
            raise ValueError(
                "This meeting would exceed the section's weekly limit of %d minutes "
                "(currently scheduled: %d minutes; remaining: %d minutes)" %
                (required_minutes, scheduled_minutes, required_minutes - scheduled_minutes)
            )
        room = (room or "").strip()
        if room:
            all_meetings = self.repository.list_meetings(term_id=section["term_id"])
            for row in all_meetings:
                if meeting_id is not None and int(row["id"]) == int(meeting_id):
                    continue
                if (row["day_of_week"] == day
                        and (row["room"] or "").strip().lower() == room.lower()
                        and intervals_overlap(start_time, end_time, row["start_time"], row["end_time"])
                        and int(row["section_id"]) != int(section_id)):
                    raise ValueError("The selected room is already occupied during this time")
        return duration

    def _demote_incomplete_published_section(self, section_id):
        section = self.repository.get_section(section_id)
        if section["status"] == "published" and not self.section_hour_status(section_id)["complete"]:
            self.db.execute(
                "UPDATE class_sections SET status='draft',updated_at=CURRENT_TIMESTAMP WHERE id=?",
                (section_id,),
            )

    def create_meeting(self, section_id, day, start_time, end_time, room=""):
        section = self.repository.get_section(section_id)
        if not section:
            raise ValueError("Section not found")
        self.validate_meeting(section_id, day, start_time, end_time, room)
        cur = self.db.execute(
            "INSERT INTO class_meetings(offering_id,section_id,day_of_week,start_time,end_time,room) "
            "VALUES(?,?,?,?,?,?)",
            (section["offering_id"], section_id, day, start_time, end_time, room.strip()),
        )
        self._demote_incomplete_published_section(section_id)
        self.db.commit()
        return cur.lastrowid

    def update_meeting(self, meeting_id, day, start_time, end_time, room=""):
        row = self.db.execute("SELECT * FROM class_meetings WHERE id=?", (meeting_id,)).fetchone()
        if not row:
            raise ValueError("Meeting not found")
        self.validate_meeting(row["section_id"], day, start_time, end_time, room, meeting_id)
        self.db.execute(
            "UPDATE class_meetings SET day_of_week=?,start_time=?,end_time=?,room=?,"
            "updated_at=CURRENT_TIMESTAMP WHERE id=?",
            (day, start_time, end_time, room.strip(), meeting_id),
        )
        self._demote_incomplete_published_section(row["section_id"])
        self.db.commit()

    def delete_meeting(self, meeting_id):
        row = self.db.execute(
            "SELECT section_id FROM class_meetings WHERE id=?", (meeting_id,)
        ).fetchone()
        if not row:
            raise ValueError("Meeting not found")
        self.db.execute("DELETE FROM class_meetings WHERE id=?", (meeting_id,))
        self._demote_incomplete_published_section(row["section_id"])
        self.db.commit()

    def publish_offering(self, offering_id):
        sections = self.repository.list_sections(offering_id=offering_id)
        if len(sections) != 1:
            raise ValueError("Publish an individual section; subject offerings can contain multiple sections")
        return self.publish_section(sections[0]["id"])

    def publish_section(self, section_id):
        status = self.section_hour_status(section_id)
        if not status["complete"]:
            if status["scheduled_minutes"] < status["required_minutes"]:
                raise ValueError("The section requires %d weekly minutes, but only %d minutes are scheduled" %
                                 (status["required_minutes"], status["scheduled_minutes"]))
            raise ValueError("The section schedule exceeds the required weekly hours")
        self.db.execute(
            "UPDATE class_sections SET status='published',updated_at=CURRENT_TIMESTAMP WHERE id=?",
            (section_id,),
        )
        section = self.repository.get_section(section_id)
        self.db.execute(
            "UPDATE subject_offerings SET status='published',updated_at=CURRENT_TIMESTAMP WHERE id=?",
            (section["offering_id"],),
        )
        self.db.commit()

    def eligibility_reason(self, student_id, section_id):
        section = self.repository.get_section(section_id)
        if not section:
            return "Section not found"
        if section["status"] != "published":
            return "The section is not published"
        if not self.section_hour_status(section_id)["complete"]:
            return "The section schedule does not meet its required weekly hours"
        if not self.db.execute("SELECT 1 FROM students WHERE student_id=?", (student_id,)).fetchone():
            return "Student not found"
        result = AdvisingService(self.db).evaluate(student_id)
        completed = set(result["completed"])
        active = set(s["subject_code"] for s in result["current_subjects"])
        code = section["subject_code"]
        if code in completed:
            return "This subject has already been completed"
        if code in active:
            return "This subject is already enrolled or ongoing"
        prereqs = self.db.execute(
            "SELECT prerequisite_code FROM prerequisites WHERE subject_code=?", (code,)
        ).fetchall()
        missing = sorted(row["prerequisite_code"] for row in prereqs if row["prerequisite_code"] not in completed)
        if missing:
            return "Prerequisites not satisfied: " + ", ".join(missing)
        return ""

    def student_assignment_conflicts(self, student_id, section_ids):
        meetings = []
        for section_id in section_ids:
            for row in self.repository.list_meetings(section_id=section_id):
                meetings.append((row["section_id"], row["subject_code"], row["section_code"],
                                 row["day_of_week"], row["start_time"], row["end_time"]))
        conflicts = []
        for index, left in enumerate(meetings):
            for right in meetings[index + 1:]:
                if left[0] != right[0] and left[3] == right[3]:
                    if intervals_overlap(left[4], left[5], right[4], right[5]):
                        conflicts.append({
                            "day": left[3],
                            "subjects": sorted({
                                "%s %s" % (left[1], left[2]),
                                "%s %s" % (right[1], right[2]),
                            }),
                            "left": left[4] + "-" + left[5],
                            "right": right[4] + "-" + right[5],
                        })
        unique = []
        seen = set()
        for item in conflicts:
            key = (item["day"], tuple(item["subjects"]))
            if key not in seen:
                seen.add(key)
                unique.append(item)
        return unique

    def assign_student_to_section(self, student_id, section_id, assigned_by):
        reason = self.eligibility_reason(student_id, section_id)
        if reason:
            raise ValueError(reason)
        section = self.repository.get_section(section_id)
        existing = [
            row["section_id"]
            for row in self.repository.list_assignments(student_id, term_id=section["term_id"])
        ]
        if section_id in existing:
            raise ValueError("This section is already assigned to the student")
        for existing_section_id in existing:
            existing_section = self.repository.get_section(existing_section_id)
            if existing_section["subject_code"] == section["subject_code"]:
                raise ValueError("The student is already assigned to another section of this subject in the term")
        selected = existing + [section_id]
        conflicts = self.student_assignment_conflicts(student_id, selected)
        if conflicts:
            conflict = conflicts[0]
            raise ValueError("The student's sections overlap on %s (%s and %s)" %
                             (conflict["day"], conflict["left"], conflict["right"]))
        cur = self.db.execute(
            "INSERT INTO student_section_assignments(student_id,section_id,assigned_by) "
            "VALUES(?,?,?)",
            (student_id, section_id, assigned_by),
        )
        self.db.commit()
        return cur.lastrowid

    def remove_section_assignment(self, student_id, section_id):
        cur = self.db.execute(
            "DELETE FROM student_section_assignments WHERE student_id=? AND section_id=?",
            (student_id, section_id),
        )
        self.db.commit()
        if cur.rowcount == 0:
            raise ValueError("Assignment not found")

    def replace_section_assignments(self, student_id, term_id, section_ids, assigned_by):
        sections = []
        seen_subjects = set()
        for section_id in section_ids:
            section = self.repository.get_section(section_id)
            if not section or int(section["term_id"]) != int(term_id):
                raise ValueError("A section does not belong to the selected term")
            reason = self.eligibility_reason(student_id, section_id)
            if reason:
                raise ValueError(reason)
            if section["subject_code"] in seen_subjects:
                raise ValueError(
                    "A student can only be assigned to one section of a subject in the term"
                )
            seen_subjects.add(section["subject_code"])
            sections.append(section_id)
        conflicts = self.student_assignment_conflicts(student_id, sections)
        if conflicts:
            conflict = conflicts[0]
            raise ValueError("Selected sections conflict on %s: %s" %
                             (conflict["day"], ", ".join(conflict["subjects"])))
        self.db.execute(
            "DELETE FROM student_section_assignments WHERE student_id=? AND section_id IN "
            "(SELECT cs.id FROM class_sections cs "
            "JOIN subject_offerings o ON o.id=cs.offering_id WHERE o.term_id=?)",
            (student_id, term_id),
        )
        for section_id in sections:
            self.db.execute(
                "INSERT INTO student_section_assignments(student_id,section_id,assigned_by) "
                "VALUES(?,?,?)",
                (student_id, section_id, assigned_by),
            )
        self.db.commit()

    def calendar_for_student(self, student_id, term_id):
        return self.repository.list_assignments(student_id, term_id=term_id, published_only=True)
