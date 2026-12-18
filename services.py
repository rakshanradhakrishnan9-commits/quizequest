"""Business logic, validation, scoring engine, and analytics for QuizQuest."""

from __future__ import annotations

import csv
import io
import json
import re
import sqlite3
from datetime import datetime, timezone

from auth import create_session, hash_password, verify_password
from db import utc_now_iso

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


class ServiceError(Exception):
    """Domain error carrying an HTTP status code."""

    def __init__(self, message: str, status_code: int = 400):
        super().__init__(message)
        self.message = message
        self.status_code = status_code


def _parse_iso(ts: str | None) -> datetime | None:
    if not ts:
        return None
    try:
        dt = datetime.fromisoformat(ts)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt
    except ValueError:
        return None


def _quiz_availability(quiz_row: sqlite3.Row, now: datetime | None = None) -> tuple[str, bool]:
    """Return (availability_state, is_attemptable) for a published quiz."""
    if quiz_row["status"] != "published":
        return quiz_row["status"], False
    now = now or datetime.now(timezone.utc)
    avail_from = _parse_iso(quiz_row["available_from"])
    avail_until = _parse_iso(quiz_row["available_until"])
    if avail_from and now < avail_from:
        return "upcoming", False
    if avail_until and now > avail_until:
        return "closed", False
    return "available", True


def _format_quiz_summary(row: sqlite3.Row) -> dict:
    avail_state, is_open = _quiz_availability(row)
    return {
        "id": row["id"],
        "title": row["title"],
        "description": row["description"],
        "category": row["category"],
        "duration_minutes": row["duration_minutes"],
        "pass_percentage": row["pass_percentage"],
        "max_attempts": row["max_attempts"],
        "status": row["status"],
        "availability_state": avail_state,
        "is_open": is_open,
        "available_from": row["available_from"],
        "available_until": row["available_until"],
        "result_release": row["result_release"],
        "results_released": bool(row["results_released"]),
        "question_count": row["question_count"],
        "total_marks": round(float(row["total_marks"] or 0.0), 2),
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }


def _results_visibility_mode(quiz_row: sqlite3.Row, is_admin: bool = False) -> str:
    """Determine visibility: 'full', 'score_only', or 'pending'."""
    if is_admin:
        return "full"
    mode = quiz_row["result_release"]
    if mode == "immediate":
        return "full"
    if mode == "score_only":
        return "score_only"
    if mode == "manual":
        return "full" if quiz_row["results_released"] else "pending"
    return "full"


# ---------------------------------------------------------------------------
# Authentication Services
# ---------------------------------------------------------------------------


def register_user(conn: sqlite3.Connection, full_name: str, email: str, password: str) -> dict:
    """Register a new learner account and create an active session."""
    full_name = (full_name or "").strip()
    email = (email or "").strip().lower()
    password = password or ""

    if len(full_name) < 2 or len(full_name) > 80:
        raise ServiceError("Full name must be between 2 and 80 characters.", 400)
    if not EMAIL_RE.match(email):
        raise ServiceError("Please enter a valid email address.", 400)
    if len(password) < 6:
        raise ServiceError("Password must be at least 6 characters long.", 400)

    existing = conn.execute("SELECT id FROM users WHERE email = ?", (email,)).fetchone()
    if existing:
        raise ServiceError("An account with this email already exists.", 409)

    now = utc_now_iso()
    cur = conn.execute(
        "INSERT INTO users (full_name, email, password_hash, role, created_at) VALUES (?, ?, ?, 'learner', ?)",
        (full_name, email, hash_password(password), now),
    )
    conn.commit()
    user_id = cur.lastrowid
    token = create_session(conn, user_id)
    user = {
        "id": user_id,
        "full_name": full_name,
        "email": email,
        "role": "learner",
        "created_at": now,
    }
    return {"user": user, "token": token}


def login_user(conn: sqlite3.Connection, email: str, password: str) -> dict:
    """Authenticate an existing user by email and password."""
    email = (email or "").strip().lower()
    password = password or ""
    if not email or not password:
        raise ServiceError("Email and password are required.", 400)

    row = conn.execute(
        "SELECT id, full_name, email, password_hash, role, created_at FROM users WHERE email = ?",
        (email,),
    ).fetchone()
    if not row or not verify_password(password, row["password_hash"]):
        raise ServiceError("Invalid email or password.", 401)

    token = create_session(conn, row["id"])
    user = {
        "id": row["id"],
        "full_name": row["full_name"],
        "email": row["email"],
        "role": row["role"],
        "created_at": row["created_at"],
    }
    return {"user": user, "token": token}


# ---------------------------------------------------------------------------
# Scoring & Attempt Lifecycle
# ---------------------------------------------------------------------------


def _grade_attempt_in_db(conn: sqlite3.Connection, attempt_id: int, force_timeout: bool = False) -> None:
    """Evaluate all answers for an attempt and persist the final score."""
    attempt = conn.execute("SELECT * FROM attempts WHERE id = ?", (attempt_id,)).fetchone()
    if not attempt or attempt["status"] == "submitted":
        return

    quiz = conn.execute("SELECT * FROM quizzes WHERE id = ?", (attempt["quiz_id"],)).fetchone()
    q_rows = conn.execute(
        """
        SELECT qq.question_id, qq.marks, qq.negative_marks, q.question_type, q.correct_indices_json
        FROM quiz_questions qq
        JOIN questions q ON q.id = qq.question_id
        WHERE qq.quiz_id = ?
        ORDER BY qq.sort_order ASC, qq.id ASC
        """,
        (attempt["quiz_id"],),
    ).fetchall()

    ans_rows = conn.execute(
        "SELECT question_id, selected_indices_json FROM attempt_answers WHERE attempt_id = ?",
        (attempt_id,),
    ).fetchall()
    ans_map = {r["question_id"]: json.loads(r["selected_indices_json"]) for r in ans_rows}

    total_marks = 0.0
    raw_earned = 0.0
    correct_count = 0

    for qr in q_rows:
        qid = qr["question_id"]
        marks = float(qr["marks"])
        neg = float(qr["negative_marks"])
        total_marks += marks

        correct_set = set(json.loads(qr["correct_indices_json"]))
        selected_list = ans_map.get(qid, [])
        selected_set = set(selected_list)

        if not selected_set:
            is_correct = 0
            awarded = 0.0
        elif selected_set == correct_set:
            is_correct = 1
            awarded = marks
            correct_count += 1
        else:
            is_correct = 0
            awarded = -neg if neg > 0 else 0.0

        raw_earned += awarded

        # Ensure attempt_answers row exists for every question so review is complete
        conn.execute(
            """
            INSERT INTO attempt_answers (attempt_id, question_id, selected_indices_json, flagged, is_correct, marks_awarded)
            VALUES (?, ?, ?, 0, ?, ?)
            ON CONFLICT(attempt_id, question_id) DO UPDATE SET
                is_correct = excluded.is_correct,
                marks_awarded = excluded.marks_awarded
            """,
            (attempt_id, qid, json.dumps(selected_list), is_correct, round(awarded, 2)),
        )

    earned_marks = max(0.0, round(raw_earned, 2))
    total_marks = round(total_marks, 2)
    percentage = round((earned_marks / total_marks) * 100.0, 1) if total_marks > 0 else 0.0
    passed = 1 if percentage >= float(quiz["pass_percentage"]) else 0

    now_dt = datetime.now(timezone.utc).replace(microsecond=0)
    started_dt = _parse_iso(attempt["started_at"]) or now_dt
    elapsed = max(0, int((now_dt - started_dt).total_seconds()))
    max_sec = int(quiz["duration_minutes"]) * 60
    if max_sec > 0 and (force_timeout or elapsed > max_sec):
        elapsed = max_sec

    conn.execute(
        """
        UPDATE attempts
        SET status = 'submitted',
            submitted_at = ?,
            time_taken_seconds = ?,
            total_marks = ?,
            earned_marks = ?,
            percentage = ?,
            passed = ?,
            correct_count = ?,
            total_questions = ?
        WHERE id = ?
        """,
        (
            now_dt.isoformat(),
            elapsed,
            total_marks,
            earned_marks,
            percentage,
            passed,
            correct_count,
            len(q_rows),
            attempt_id,
        ),
    )
    conn.commit()


def _finalize_expired_in_progress(conn: sqlite3.Connection, user_id: int, quiz_id: int | None = None) -> None:
    """Auto-submit any in-progress attempts whose timer has already elapsed."""
    query = """
        SELECT a.id, a.started_at, q.duration_minutes
        FROM attempts a
        JOIN quizzes q ON q.id = a.quiz_id
        WHERE a.user_id = ? AND a.status = 'in_progress'
    """
    params: list = [user_id]
    if quiz_id is not None:
        query += " AND a.quiz_id = ?"
        params.append(quiz_id)

    rows = conn.execute(query, params).fetchall()
    now = datetime.now(timezone.utc)
    for row in rows:
        duration_sec = int(row["duration_minutes"]) * 60
        if duration_sec <= 0:
            continue
        started = _parse_iso(row["started_at"])
        if started and (now - started).total_seconds() >= duration_sec:
            _grade_attempt_in_db(conn, row["id"], force_timeout=True)


def _fetch_quiz_questions_for_attempt(conn: sqlite3.Connection, quiz_id: int, attempt_id: int) -> list[dict]:
    rows = conn.execute(
        """
        SELECT qq.question_id, qq.sort_order, qq.marks, qq.negative_marks,
               q.prompt, q.question_type, q.options_json, q.topic, q.difficulty,
               aa.selected_indices_json, aa.flagged
        FROM quiz_questions qq
        JOIN questions q ON q.id = qq.question_id
        LEFT JOIN attempt_answers aa ON aa.attempt_id = ? AND aa.question_id = qq.question_id
        WHERE qq.quiz_id = ?
        ORDER BY qq.sort_order ASC, qq.id ASC
        """,
        (attempt_id, quiz_id),
    ).fetchall()
    result = []
    for idx, r in enumerate(rows, start=1):
        result.append(
            {
                "number": idx,
                "question_id": r["question_id"],
                "prompt": r["prompt"],
                "question_type": r["question_type"],
                "options": json.loads(r["options_json"]),
                "marks": float(r["marks"]),
                "negative_marks": float(r["negative_marks"]),
                "topic": r["topic"],
                "difficulty": r["difficulty"],
                "selected_indices": json.loads(r["selected_indices_json"]) if r["selected_indices_json"] else [],
                "flagged": bool(r["flagged"]) if r["flagged"] is not None else False,
            }
        )
    return result


# ---------------------------------------------------------------------------
# Public Catalog (Home & Quizzes Discovery)
# ---------------------------------------------------------------------------


def get_public_catalog(conn: sqlite3.Connection) -> dict:
    """Return published quizzes, subject category summaries, and aggregate stats."""
    quiz_rows = conn.execute(
        """
        SELECT q.*,
               COUNT(qq.id) AS question_count,
               COALESCE(SUM(qq.marks), 0) AS total_marks
        FROM quizzes q
        LEFT JOIN quiz_questions qq ON qq.quiz_id = q.id
        WHERE q.status = 'published'
        GROUP BY q.id
        ORDER BY q.created_at DESC, q.id DESC
        """
    ).fetchall()

    quizzes = [_format_quiz_summary(r) for r in quiz_rows]
    cat_counts: dict[str, dict] = {}
    for q in quizzes:
        cat = q["category"]
        entry = cat_counts.setdefault(cat, {"category": cat, "quiz_count": 0, "question_count": 0})
        entry["quiz_count"] += 1
        entry["question_count"] += q["question_count"]

    stats_row = conn.execute(
        """
        SELECT
            (SELECT COUNT(*) FROM quizzes WHERE status = 'published') AS published_quizzes,
            (SELECT COUNT(*) FROM questions) AS total_questions,
            (SELECT COUNT(*) FROM attempts WHERE status = 'submitted') AS total_attempts
        """
    ).fetchone()

    return {
        "quizzes": quizzes,
        "categories": list(cat_counts.values()),
        "platform_stats": dict(stats_row),
    }


# ---------------------------------------------------------------------------
# Learner Endpoints Logic
# ---------------------------------------------------------------------------


def get_learner_dashboard(conn: sqlite3.Connection, user_id: int) -> dict:
    """Return progress metrics, score trend, and available published quizzes for a learner."""
    _finalize_expired_in_progress(conn, user_id)

    quiz_rows = conn.execute(
        """
        SELECT q.*,
               COUNT(qq.id) AS question_count,
               COALESCE(SUM(qq.marks), 0) AS total_marks
        FROM quizzes q
        LEFT JOIN quiz_questions qq ON qq.quiz_id = q.id
        WHERE q.status = 'published'
        GROUP BY q.id
        ORDER BY q.updated_at DESC, q.id DESC
        """
    ).fetchall()

    attempt_rows = conn.execute(
        """
        SELECT a.*, q.title AS quiz_title, q.category AS quiz_category,
               q.result_release, q.results_released
        FROM attempts a
        JOIN quizzes q ON q.id = a.quiz_id
        WHERE a.user_id = ?
        ORDER BY a.started_at ASC, a.id ASC
        """,
        (user_id,),
    ).fetchall()

    in_progress_by_quiz: dict[int, int] = {}
    submitted_by_quiz: dict[int, list[sqlite3.Row]] = {}
    visible_submitted: list[sqlite3.Row] = []
    all_submitted: list[sqlite3.Row] = []
    score_trend: list[dict] = []

    for ar in attempt_rows:
        if ar["status"] == "in_progress":
            in_progress_by_quiz[ar["quiz_id"]] = ar["id"]
            continue
        all_submitted.append(ar)
        submitted_by_quiz.setdefault(ar["quiz_id"], []).append(ar)
        vis = _results_visibility_mode(ar, is_admin=False)
        if vis != "pending":
            visible_submitted.append(ar)
            score_trend.append(
                {
                    "attempt_id": ar["id"],
                    "quiz_id": ar["quiz_id"],
                    "quiz_title": ar["quiz_title"],
                    "percentage": float(ar["percentage"]),
                    "earned_marks": float(ar["earned_marks"]),
                    "total_marks": float(ar["total_marks"]),
                    "passed": bool(ar["passed"]),
                    "submitted_at": ar["submitted_at"],
                }
            )

    quizzes_payload = []
    completed_quiz_ids = set()
    for qr in quiz_rows:
        summary = _format_quiz_summary(qr)
        qid = qr["id"]
        subs = submitted_by_quiz.get(qid, [])
        if subs:
            completed_quiz_ids.add(qid)

        best_pct = None
        best_score = None
        last_attempt_id = subs[-1]["id"] if subs else None
        vis = _results_visibility_mode(qr, is_admin=False)
        if subs and vis != "pending":
            best_row = max(subs, key=lambda r: (float(r["percentage"]), float(r["earned_marks"])))
            best_pct = float(best_row["percentage"])
            best_score = f"{best_row['earned_marks']:g} / {best_row['total_marks']:g}"

        in_prog_id = in_progress_by_quiz.get(qid)
        attempts_used = len(subs)
        max_att = int(qr["max_attempts"])
        attempts_exhausted = max_att > 0 and attempts_used >= max_att

        summary.update(
            {
                "attempts_used": attempts_used,
                "in_progress_attempt_id": in_prog_id,
                "last_attempt_id": last_attempt_id,
                "best_percentage": best_pct,
                "best_score_label": best_score,
                "attempts_exhausted": attempts_exhausted,
                "learner_status": (
                    "in_progress"
                    if in_prog_id
                    else ("completed" if subs else "not_started")
                ),
            }
        )
        quizzes_payload.append(summary)

    total_published = len(quiz_rows)
    completed_count = len([q for q in quizzes_payload if q["attempts_used"] > 0])
    completion_rate = round((completed_count / total_published) * 100.0, 1) if total_published > 0 else 0.0

    avg_pct = (
        round(sum(float(r["percentage"]) for r in visible_submitted) / len(visible_submitted), 1)
        if visible_submitted
        else 0.0
    )
    best_pct_overall = (
        round(max(float(r["percentage"]) for r in visible_submitted), 1)
        if visible_submitted
        else 0.0
    )
    total_marks_earned = round(sum(float(r["earned_marks"]) for r in visible_submitted), 2)
    passed_attempts = sum(1 for r in visible_submitted if r["passed"])

    return {
        "stats": {
            "quizzes_available": total_published,
            "quizzes_completed": completed_count,
            "completion_rate": completion_rate,
            "total_attempts": len(all_submitted),
            "passed_attempts": passed_attempts,
            "avg_percentage": avg_pct,
            "best_percentage": best_pct_overall,
            "total_marks_earned": total_marks_earned,
        },
        "score_trend": score_trend[-12:],
        "quizzes": quizzes_payload,
    }


def get_learner_history(conn: sqlite3.Connection, user_id: int, search: str = "", quiz_id: int | None = None) -> list[dict]:
    """Return searchable attempt history for a learner."""
    _finalize_expired_in_progress(conn, user_id)
    query = """
        SELECT a.*, q.title AS quiz_title, q.category AS quiz_category,
               q.pass_percentage, q.result_release, q.results_released
        FROM attempts a
        JOIN quizzes q ON q.id = a.quiz_id
        WHERE a.user_id = ?
    """
    params: list = [user_id]
    if quiz_id is not None:
        query += " AND a.quiz_id = ?"
        params.append(quiz_id)
    if search:
        like = f"%{search.strip()}%"
        query += " AND (q.title LIKE ? OR q.category LIKE ?)"
        params.extend([like, like])
    query += " ORDER BY a.started_at DESC, a.id DESC"

    rows = conn.execute(query, params).fetchall()
    items = []
    for r in rows:
        vis = _results_visibility_mode(r, is_admin=False)
        is_sub = r["status"] == "submitted"
        show_score = is_sub and vis != "pending"
        items.append(
            {
                "id": r["id"],
                "quiz_id": r["quiz_id"],
                "quiz_title": r["quiz_title"],
                "quiz_category": r["quiz_category"],
                "status": r["status"],
                "started_at": r["started_at"],
                "submitted_at": r["submitted_at"],
                "time_taken_seconds": r["time_taken_seconds"],
                "total_questions": r["total_questions"],
                "correct_count": r["correct_count"] if show_score else None,
                "earned_marks": float(r["earned_marks"]) if show_score else None,
                "total_marks": float(r["total_marks"]),
                "percentage": float(r["percentage"]) if show_score else None,
                "passed": bool(r["passed"]) if show_score else None,
                "result_visibility": vis if is_sub else "in_progress",
            }
        )
    return items


def start_or_resume_attempt(conn: sqlite3.Connection, user_id: int, quiz_id: int) -> dict:
    """Start a new quiz attempt or resume an existing in-progress attempt."""
    quiz = conn.execute(
        """
        SELECT q.*, COUNT(qq.id) AS question_count, COALESCE(SUM(qq.marks), 0) AS total_marks
        FROM quizzes q
        LEFT JOIN quiz_questions qq ON qq.quiz_id = q.id
        WHERE q.id = ?
        GROUP BY q.id
        """,
        (quiz_id,),
    ).fetchone()
    if not quiz:
        raise ServiceError("Quiz not found.", 404)

    avail_state, is_open = _quiz_availability(quiz)
    if not is_open:
        raise ServiceError(f"This quiz is currently {avail_state} and cannot be attempted.", 400)
    if quiz["question_count"] <= 0:
        raise ServiceError("This quiz has no questions configured yet.", 400)

    _finalize_expired_in_progress(conn, user_id, quiz_id=quiz_id)

    existing_in_prog = conn.execute(
        "SELECT * FROM attempts WHERE user_id = ? AND quiz_id = ? AND status = 'in_progress' ORDER BY id DESC LIMIT 1",
        (user_id, quiz_id),
    ).fetchone()

    if existing_in_prog:
        attempt = existing_in_prog
    else:
        submitted_cnt = conn.execute(
            "SELECT COUNT(*) AS cnt FROM attempts WHERE user_id = ? AND quiz_id = ? AND status = 'submitted'",
            (user_id, quiz_id),
        ).fetchone()["cnt"]
        if quiz["max_attempts"] > 0 and submitted_cnt >= quiz["max_attempts"]:
            raise ServiceError("You have reached the maximum number of attempts for this quiz.", 400)

        now_iso = utc_now_iso()
        cur = conn.execute(
            """
            INSERT INTO attempts
                (quiz_id, user_id, status, started_at, total_marks, total_questions)
            VALUES (?, ?, 'in_progress', ?, ?, ?)
            """,
            (quiz_id, user_id, now_iso, round(float(quiz["total_marks"]), 2), quiz["question_count"]),
        )
        conn.commit()
        attempt = conn.execute("SELECT * FROM attempts WHERE id = ?", (cur.lastrowid,)).fetchone()

    started_dt = _parse_iso(attempt["started_at"]) or datetime.now(timezone.utc)
    duration_sec = int(quiz["duration_minutes"]) * 60
    elapsed_sec = max(0, int((datetime.now(timezone.utc) - started_dt).total_seconds()))
    remaining_sec = max(0, duration_sec - elapsed_sec) if duration_sec > 0 else 0

    questions = _fetch_quiz_questions_for_attempt(conn, quiz_id, attempt["id"])
    return {
        "attempt": {
            "id": attempt["id"],
            "quiz_id": quiz_id,
            "status": attempt["status"],
            "started_at": attempt["started_at"],
            "duration_minutes": quiz["duration_minutes"],
            "remaining_seconds": remaining_sec,
            "total_marks": float(attempt["total_marks"]),
            "total_questions": attempt["total_questions"],
        },
        "quiz": _format_quiz_summary(quiz),
        "questions": questions,
    }


def save_attempt_answer(
    conn: sqlite3.Connection,
    user_id: int,
    attempt_id: int,
    question_id: int,
    selected_indices: list[int],
    flagged: bool | None = None,
) -> dict:
    """Save or update a learner's selected answer and/or review flag during an attempt."""
    attempt = conn.execute("SELECT * FROM attempts WHERE id = ?", (attempt_id,)).fetchone()
    if not attempt:
        raise ServiceError("Attempt not found.", 404)
    if attempt["user_id"] != user_id:
        raise ServiceError("You are not authorized to modify this attempt.", 403)
    if attempt["status"] != "in_progress":
        raise ServiceError("This attempt has already been submitted.", 409)

    q_link = conn.execute(
        """
        SELECT q.question_type, q.options_json
        FROM quiz_questions qq
        JOIN questions q ON q.id = qq.question_id
        WHERE qq.quiz_id = ? AND qq.question_id = ?
        """,
        (attempt["quiz_id"], question_id),
    ).fetchone()
    if not q_link:
        raise ServiceError("Question does not belong to this quiz.", 400)

    options = json.loads(q_link["options_json"])
    if not isinstance(selected_indices, list):
        raise ServiceError("selected_indices must be a list.", 400)

    clean_indices: list[int] = []
    for idx in selected_indices:
        if not isinstance(idx, int) or idx < 0 or idx >= len(options):
            raise ServiceError("Invalid option index selected.", 400)
        if idx not in clean_indices:
            clean_indices.append(idx)
    clean_indices.sort()

    if q_link["question_type"] in ("single", "true_false") and len(clean_indices) > 1:
        clean_indices = [clean_indices[-1]]

    existing = conn.execute(
        "SELECT flagged FROM attempt_answers WHERE attempt_id = ? AND question_id = ?",
        (attempt_id, question_id),
    ).fetchone()
    flag_val = (1 if flagged else 0) if flagged is not None else (existing["flagged"] if existing else 0)

    conn.execute(
        """
        INSERT INTO attempt_answers (attempt_id, question_id, selected_indices_json, flagged)
        VALUES (?, ?, ?, ?)
        ON CONFLICT(attempt_id, question_id) DO UPDATE SET
            selected_indices_json = excluded.selected_indices_json,
            flagged = excluded.flagged
        """,
        (attempt_id, question_id, json.dumps(clean_indices), flag_val),
    )
    conn.commit()

    answered_cnt = conn.execute(
        "SELECT COUNT(*) AS cnt FROM attempt_answers WHERE attempt_id = ? AND selected_indices_json != '[]'",
        (attempt_id,),
    ).fetchone()["cnt"]

    return {
        "saved": True,
        "question_id": question_id,
        "selected_indices": clean_indices,
        "flagged": bool(flag_val),
        "answered_count": answered_cnt,
        "total_questions": attempt["total_questions"],
    }


def submit_attempt(conn: sqlite3.Connection, user_id: int, attempt_id: int) -> dict:
    """Validate, automatically grade, and finalize a learner's quiz attempt."""
    attempt = conn.execute("SELECT * FROM attempts WHERE id = ?", (attempt_id,)).fetchone()
    if not attempt:
        raise ServiceError("Attempt not found.", 404)
    if attempt["user_id"] != user_id:
        raise ServiceError("You are not authorized to submit this attempt.", 403)
    if attempt["status"] == "submitted":
        raise ServiceError("This attempt has already been submitted.", 409)

    _grade_attempt_in_db(conn, attempt_id, force_timeout=False)
    return get_attempt_result(conn, user_id, attempt_id, is_admin=False)


def get_attempt_result(conn: sqlite3.Connection, viewer_user_id: int, attempt_id: int, is_admin: bool = False) -> dict:
    """Return graded result details respecting quiz result release settings."""
    row = conn.execute(
        """
        SELECT a.*, q.title AS quiz_title, q.description AS quiz_description,
               q.category AS quiz_category, q.duration_minutes, q.pass_percentage,
               q.result_release, q.results_released,
               u.full_name AS learner_name, u.email AS learner_email
        FROM attempts a
        JOIN quizzes q ON q.id = a.quiz_id
        JOIN users u ON u.id = a.user_id
        WHERE a.id = ?
        """,
        (attempt_id,),
    ).fetchone()
    if not row:
        raise ServiceError("Attempt not found.", 404)
    if not is_admin and row["user_id"] != viewer_user_id:
        raise ServiceError("You are not authorized to view this result.", 403)

    if row["status"] == "in_progress":
        # Check if expired and auto-grade
        duration_sec = int(row["duration_minutes"]) * 60
        started = _parse_iso(row["started_at"])
        if duration_sec > 0 and started and (datetime.now(timezone.utc) - started).total_seconds() >= duration_sec:
            _grade_attempt_in_db(conn, attempt_id, force_timeout=True)
            return get_attempt_result(conn, viewer_user_id, attempt_id, is_admin=is_admin)
        raise ServiceError("Attempt is still in progress.", 400)

    vis = _results_visibility_mode(row, is_admin=is_admin)
    base_attempt = {
        "id": row["id"],
        "quiz_id": row["quiz_id"],
        "quiz_title": row["quiz_title"],
        "quiz_description": row["quiz_description"],
        "quiz_category": row["quiz_category"],
        "learner_name": row["learner_name"],
        "learner_email": row["learner_email"],
        "status": row["status"],
        "started_at": row["started_at"],
        "submitted_at": row["submitted_at"],
        "time_taken_seconds": row["time_taken_seconds"],
        "total_questions": row["total_questions"],
        "pass_percentage": float(row["pass_percentage"]),
        "result_release": row["result_release"],
        "results_released": bool(row["results_released"]),
        "result_visibility": vis,
    }

    if vis == "pending":
        base_attempt.update(
            {
                "earned_marks": None,
                "total_marks": float(row["total_marks"]),
                "percentage": None,
                "passed": None,
                "correct_count": None,
            }
        )
        return {"attempt": base_attempt, "breakdown": []}

    base_attempt.update(
        {
            "earned_marks": float(row["earned_marks"]),
            "total_marks": float(row["total_marks"]),
            "percentage": float(row["percentage"]),
            "passed": bool(row["passed"]),
            "correct_count": row["correct_count"],
        }
    )

    if vis == "score_only":
        return {"attempt": base_attempt, "breakdown": []}

    q_rows = conn.execute(
        """
        SELECT qq.question_id, qq.sort_order, qq.marks, qq.negative_marks,
               q.prompt, q.question_type, q.options_json, q.correct_indices_json,
               q.explanation, q.topic,
               aa.selected_indices_json, aa.is_correct, aa.marks_awarded
        FROM quiz_questions qq
        JOIN questions q ON q.id = qq.question_id
        LEFT JOIN attempt_answers aa ON aa.attempt_id = ? AND aa.question_id = qq.question_id
        WHERE qq.quiz_id = ?
        ORDER BY qq.sort_order ASC, qq.id ASC
        """,
        (attempt_id, row["quiz_id"]),
    ).fetchall()

    breakdown = []
    for idx, qr in enumerate(q_rows, start=1):
        breakdown.append(
            {
                "number": idx,
                "question_id": qr["question_id"],
                "prompt": qr["prompt"],
                "question_type": qr["question_type"],
                "options": json.loads(qr["options_json"]),
                "correct_indices": json.loads(qr["correct_indices_json"]),
                "selected_indices": json.loads(qr["selected_indices_json"]) if qr["selected_indices_json"] else [],
                "is_correct": bool(qr["is_correct"]),
                "marks": float(qr["marks"]),
                "negative_marks": float(qr["negative_marks"]),
                "marks_awarded": float(qr["marks_awarded"] or 0.0),
                "explanation": qr["explanation"],
                "topic": qr["topic"],
            }
        )

    return {"attempt": base_attempt, "breakdown": breakdown}


# ---------------------------------------------------------------------------
# Administrator Endpoints Logic
# ---------------------------------------------------------------------------


def get_admin_overview(conn: sqlite3.Connection) -> dict:
    """Return high-level participation, quiz, and score analytics for administrators."""
    counts = conn.execute(
        """
        SELECT
            (SELECT COUNT(*) FROM quizzes) AS total_quizzes,
            (SELECT COUNT(*) FROM quizzes WHERE status = 'published') AS published_quizzes,
            (SELECT COUNT(*) FROM questions) AS total_questions,
            (SELECT COUNT(*) FROM users WHERE role = 'learner') AS total_learners,
            (SELECT COUNT(*) FROM attempts WHERE status = 'submitted') AS total_attempts,
            (SELECT COALESCE(ROUND(AVG(percentage), 1), 0) FROM attempts WHERE status = 'submitted') AS avg_percentage,
            (SELECT COALESCE(ROUND(AVG(passed) * 100.0, 1), 0) FROM attempts WHERE status = 'submitted') AS pass_rate
        """
    ).fetchone()

    per_quiz = conn.execute(
        """
        SELECT q.id, q.title, q.category, q.status, q.result_release, q.results_released,
               COUNT(CASE WHEN a.status = 'submitted' THEN 1 END) AS attempts_count,
               COALESCE(ROUND(AVG(CASE WHEN a.status = 'submitted' THEN a.percentage END), 1), 0) AS avg_percentage,
               COALESCE(ROUND(AVG(CASE WHEN a.status = 'submitted' THEN a.passed END) * 100.0, 1), 0) AS pass_rate
        FROM quizzes q
        LEFT JOIN attempts a ON a.quiz_id = q.id
        GROUP BY q.id
        ORDER BY attempts_count DESC, q.id DESC
        """
    ).fetchall()

    return {
        "metrics": dict(counts),
        "quiz_participation": [
            {
                "id": r["id"],
                "title": r["title"],
                "category": r["category"],
                "status": r["status"],
                "result_release": r["result_release"],
                "results_released": bool(r["results_released"]),
                "attempts_count": r["attempts_count"],
                "avg_percentage": float(r["avg_percentage"]),
                "pass_rate": float(r["pass_rate"]),
            }
            for r in per_quiz
        ],
    }


def list_admin_quizzes(conn: sqlite3.Connection, status: str = "", search: str = "") -> list[dict]:
    """List all quizzes (draft, published, archived) with counts for admin."""
    query = """
        SELECT q.*,
               COUNT(DISTINCT qq.id) AS question_count,
               COALESCE((SELECT SUM(marks) FROM quiz_questions WHERE quiz_id = q.id), 0) AS total_marks,
               (SELECT COUNT(*) FROM attempts a WHERE a.quiz_id = q.id AND a.status = 'submitted') AS submitted_attempts
        FROM quizzes q
        LEFT JOIN quiz_questions qq ON qq.quiz_id = q.id
        WHERE 1=1
    """
    params: list = []
    if status in ("draft", "published", "archived"):
        query += " AND q.status = ?"
        params.append(status)
    if search:
        like = f"%{search.strip()}%"
        query += " AND (q.title LIKE ? OR q.category LIKE ? OR q.description LIKE ?)"
        params.extend([like, like, like])
    query += " GROUP BY q.id ORDER BY q.updated_at DESC, q.id DESC"

    rows = conn.execute(query, params).fetchall()
    result = []
    for r in rows:
        item = _format_quiz_summary(r)
        item["submitted_attempts"] = r["submitted_attempts"]
        result.append(item)
    return result


def get_admin_quiz_detail(conn: sqlite3.Connection, quiz_id: int) -> dict:
    """Return quiz settings and all ordered questions with answer keys."""
    row = conn.execute(
        """
        SELECT q.*, COUNT(qq.id) AS question_count, COALESCE(SUM(qq.marks), 0) AS total_marks
        FROM quizzes q
        LEFT JOIN quiz_questions qq ON qq.quiz_id = q.id
        WHERE q.id = ?
        GROUP BY q.id
        """,
        (quiz_id,),
    ).fetchone()
    if not row:
        raise ServiceError("Quiz not found.", 404)

    q_rows = conn.execute(
        """
        SELECT qq.id AS link_id, qq.question_id, qq.sort_order, qq.marks, qq.negative_marks,
               q.prompt, q.question_type, q.options_json, q.correct_indices_json,
               q.explanation, q.topic, q.difficulty
        FROM quiz_questions qq
        JOIN questions q ON q.id = qq.question_id
        WHERE qq.quiz_id = ?
        ORDER BY qq.sort_order ASC, qq.id ASC
        """,
        (quiz_id,),
    ).fetchall()

    questions = [
        {
            "link_id": qr["link_id"],
            "id": qr["question_id"],
            "sort_order": qr["sort_order"],
            "prompt": qr["prompt"],
            "question_type": qr["question_type"],
            "options": json.loads(qr["options_json"]),
            "correct_indices": json.loads(qr["correct_indices_json"]),
            "marks": float(qr["marks"]),
            "negative_marks": float(qr["negative_marks"]),
            "explanation": qr["explanation"],
            "topic": qr["topic"],
            "difficulty": qr["difficulty"],
        }
        for qr in q_rows
    ]
    return {"quiz": _format_quiz_summary(row), "questions": questions}


def _validate_quiz_payload(payload: dict) -> dict:
    title = (payload.get("title") or "").strip()
    if len(title) < 3 or len(title) > 150:
        raise ServiceError("Quiz title must be between 3 and 150 characters.", 400)

    description = (payload.get("description") or "").strip()
    category = (payload.get("category") or "General").strip() or "General"

    try:
        duration = int(payload.get("duration_minutes", 15))
    except (TypeError, ValueError):
        raise ServiceError("Duration must be an integer number of minutes.", 400)
    if duration < 1 or duration > 360:
        raise ServiceError("Duration must be between 1 and 360 minutes.", 400)

    try:
        pass_pct = float(payload.get("pass_percentage", 50.0))
    except (TypeError, ValueError):
        raise ServiceError("Pass percentage must be a number.", 400)
    if pass_pct < 0 or pass_pct > 100:
        raise ServiceError("Pass percentage must be between 0 and 100.", 400)

    try:
        max_attempts = int(payload.get("max_attempts", 0))
    except (TypeError, ValueError):
        raise ServiceError("Max attempts must be an integer (0 for unlimited).", 400)
    if max_attempts < 0 or max_attempts > 100:
        raise ServiceError("Max attempts must be between 0 and 100.", 400)

    result_release = payload.get("result_release", "immediate")
    if result_release not in ("immediate", "score_only", "manual"):
        raise ServiceError("Invalid result release setting.", 400)

    avail_from = (payload.get("available_from") or "").strip() or None
    avail_until = (payload.get("available_until") or "").strip() or None
    if avail_from and _parse_iso(avail_from) is None:
        raise ServiceError("Invalid available_from timestamp.", 400)
    if avail_until and _parse_iso(avail_until) is None:
        raise ServiceError("Invalid available_until timestamp.", 400)
    if avail_from and avail_until and _parse_iso(avail_until) <= _parse_iso(avail_from):
        raise ServiceError("available_until must be after available_from.", 400)

    return {
        "title": title,
        "description": description,
        "category": category,
        "duration_minutes": duration,
        "pass_percentage": round(pass_pct, 1),
        "max_attempts": max_attempts,
        "result_release": result_release,
        "available_from": avail_from,
        "available_until": avail_until,
    }


def create_quiz(conn: sqlite3.Connection, admin_id: int, payload: dict) -> dict:
    """Create a new quiz in draft status."""
    data = _validate_quiz_payload(payload)
    now = utc_now_iso()
    results_released = 1 if data["result_release"] == "immediate" else 0
    cur = conn.execute(
        """
        INSERT INTO quizzes
            (title, description, category, duration_minutes, pass_percentage, max_attempts,
             status, available_from, available_until, result_release, results_released,
             created_by, created_at, updated_at)
        VALUES (?, ?, ?, ?, ?, ?, 'draft', ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            data["title"],
            data["description"],
            data["category"],
            data["duration_minutes"],
            data["pass_percentage"],
            data["max_attempts"],
            data["available_from"],
            data["available_until"],
            data["result_release"],
            results_released,
            admin_id,
            now,
            now,
        ),
    )
    conn.commit()
    return get_admin_quiz_detail(conn, cur.lastrowid)


def update_quiz(conn: sqlite3.Connection, quiz_id: int, payload: dict) -> dict:
    """Update quiz metadata and settings."""
    existing = conn.execute("SELECT * FROM quizzes WHERE id = ?", (quiz_id,)).fetchone()
    if not existing:
        raise ServiceError("Quiz not found.", 404)

    data = _validate_quiz_payload(payload)
    results_released = existing["results_released"]
    if data["result_release"] == "immediate":
        results_released = 1
    elif data["result_release"] == "manual" and existing["result_release"] != "manual":
        results_released = 0

    conn.execute(
        """
        UPDATE quizzes
        SET title = ?, description = ?, category = ?, duration_minutes = ?,
            pass_percentage = ?, max_attempts = ?, available_from = ?, available_until = ?,
            result_release = ?, results_released = ?, updated_at = ?
        WHERE id = ?
        """,
        (
            data["title"],
            data["description"],
            data["category"],
            data["duration_minutes"],
            data["pass_percentage"],
            data["max_attempts"],
            data["available_from"],
            data["available_until"],
            data["result_release"],
            results_released,
            utc_now_iso(),
            quiz_id,
        ),
    )
    conn.commit()
    return get_admin_quiz_detail(conn, quiz_id)


def set_quiz_status(conn: sqlite3.Connection, quiz_id: int, status: str) -> dict:
    """Transition a quiz between draft, published, and archived."""
    if status not in ("draft", "published", "archived"):
        raise ServiceError("Invalid quiz status.", 400)
    quiz = conn.execute("SELECT id FROM quizzes WHERE id = ?", (quiz_id,)).fetchone()
    if not quiz:
        raise ServiceError("Quiz not found.", 404)

    if status == "published":
        q_cnt = conn.execute("SELECT COUNT(*) AS cnt FROM quiz_questions WHERE quiz_id = ?", (quiz_id,)).fetchone()["cnt"]
        if q_cnt == 0:
            raise ServiceError("Add at least one question before publishing a quiz.", 400)

    conn.execute(
        "UPDATE quizzes SET status = ?, updated_at = ? WHERE id = ?",
        (status, utc_now_iso(), quiz_id),
    )
    conn.commit()
    return get_admin_quiz_detail(conn, quiz_id)


def release_quiz_results(conn: sqlite3.Connection, quiz_id: int, released: bool = True) -> dict:
    """Release or withhold results for a manual-release quiz."""
    quiz = conn.execute("SELECT id FROM quizzes WHERE id = ?", (quiz_id,)).fetchone()
    if not quiz:
        raise ServiceError("Quiz not found.", 404)
    conn.execute(
        "UPDATE quizzes SET results_released = ?, updated_at = ? WHERE id = ?",
        (1 if released else 0, utc_now_iso(), quiz_id),
    )
    conn.commit()
    return get_admin_quiz_detail(conn, quiz_id)


def delete_quiz(conn: sqlite3.Connection, quiz_id: int) -> None:
    """Delete a quiz permanently."""
    cur = conn.execute("DELETE FROM quizzes WHERE id = ?", (quiz_id,))
    conn.commit()
    if cur.rowcount == 0:
        raise ServiceError("Quiz not found.", 404)


# ---------------------------------------------------------------------------
# Question Bank & Quiz Question Mapping
# ---------------------------------------------------------------------------


def _validate_question_payload(payload: dict) -> dict:
    prompt = (payload.get("prompt") or "").strip()
    if len(prompt) < 3:
        raise ServiceError("Question prompt must be at least 3 characters.", 400)

    qtype = payload.get("question_type", "single")
    if qtype not in ("single", "multiple", "true_false"):
        raise ServiceError("Question type must be single, multiple, or true_false.", 400)

    raw_options = payload.get("options")
    if qtype == "true_false" and (not raw_options or len(raw_options) != 2):
        raw_options = ["True", "False"]
    if not isinstance(raw_options, list) or len(raw_options) < 2:
        raise ServiceError("At least 2 answer options are required.", 400)

    options = [str(o).strip() for o in raw_options if str(o).strip()]
    if len(options) < 2:
        raise ServiceError("Answer options cannot be blank.", 400)

    correct_indices = payload.get("correct_indices")
    if not isinstance(correct_indices, list) or len(correct_indices) == 0:
        raise ServiceError("Select at least one correct answer option.", 400)

    clean_correct: list[int] = []
    for idx in correct_indices:
        if not isinstance(idx, int) or idx < 0 or idx >= len(options):
            raise ServiceError("Correct option index is out of range.", 400)
        if idx not in clean_correct:
            clean_correct.append(idx)
    clean_correct.sort()

    if qtype in ("single", "true_false") and len(clean_correct) != 1:
        raise ServiceError("Single-choice and True/False questions require exactly 1 correct answer.", 400)

    try:
        marks = float(payload.get("default_marks", payload.get("marks", 1.0)))
        neg_marks = float(payload.get("negative_marks", 0.0))
    except (TypeError, ValueError):
        raise ServiceError("Marks and negative marks must be numeric.", 400)

    if marks <= 0 or marks > 100:
        raise ServiceError("Marks must be greater than 0 and at most 100.", 400)
    if neg_marks < 0 or neg_marks > marks:
        raise ServiceError("Negative marks must be between 0 and the question's marks.", 400)

    difficulty = payload.get("difficulty", "medium")
    if difficulty not in ("easy", "medium", "hard"):
        difficulty = "medium"

    return {
        "prompt": prompt,
        "question_type": qtype,
        "options": options,
        "correct_indices": clean_correct,
        "default_marks": round(marks, 2),
        "negative_marks": round(neg_marks, 2),
        "explanation": (payload.get("explanation") or "").strip(),
        "topic": (payload.get("topic") or "General").strip() or "General",
        "difficulty": difficulty,
    }


def list_question_bank(conn: sqlite3.Connection, search: str = "", topic: str = "", qtype: str = "") -> list[dict]:
    """List reusable questions in the centralized bank with usage counts."""
    query = """
        SELECT q.*, COUNT(qq.id) AS quiz_usage_count
        FROM questions q
        LEFT JOIN quiz_questions qq ON qq.question_id = q.id
        WHERE 1=1
    """
    params: list = []
    if search:
        like = f"%{search.strip()}%"
        query += " AND (q.prompt LIKE ? OR q.topic LIKE ?)"
        params.extend([like, like])
    if topic:
        query += " AND q.topic = ?"
        params.append(topic.strip())
    if qtype in ("single", "multiple", "true_false"):
        query += " AND q.question_type = ?"
        params.append(qtype)
    query += " GROUP BY q.id ORDER BY q.id DESC"

    rows = conn.execute(query, params).fetchall()
    return [
        {
            "id": r["id"],
            "prompt": r["prompt"],
            "question_type": r["question_type"],
            "options": json.loads(r["options_json"]),
            "correct_indices": json.loads(r["correct_indices_json"]),
            "default_marks": float(r["default_marks"]),
            "negative_marks": float(r["negative_marks"]),
            "explanation": r["explanation"],
            "topic": r["topic"],
            "difficulty": r["difficulty"],
            "quiz_usage_count": r["quiz_usage_count"],
            "created_at": r["created_at"],
        }
        for r in rows
    ]


def create_question(conn: sqlite3.Connection, admin_id: int, payload: dict, quiz_id: int | None = None) -> dict:
    """Add a question to the Question Bank and optionally attach it to a quiz."""
    data = _validate_question_payload(payload)
    if quiz_id is not None:
        exists = conn.execute("SELECT id FROM quizzes WHERE id = ?", (quiz_id,)).fetchone()
        if not exists:
            raise ServiceError("Target quiz not found.", 404)

    now = utc_now_iso()
    cur = conn.execute(
        """
        INSERT INTO questions
            (prompt, question_type, options_json, correct_indices_json,
             default_marks, negative_marks, explanation, topic, difficulty, created_by, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            data["prompt"],
            data["question_type"],
            json.dumps(data["options"]),
            json.dumps(data["correct_indices"]),
            data["default_marks"],
            data["negative_marks"],
            data["explanation"],
            data["topic"],
            data["difficulty"],
            admin_id,
            now,
        ),
    )
    qid = cur.lastrowid

    if quiz_id is not None:
        max_order = conn.execute(
            "SELECT COALESCE(MAX(sort_order), 0) AS m FROM quiz_questions WHERE quiz_id = ?",
            (quiz_id,),
        ).fetchone()["m"]
        conn.execute(
            """
            INSERT INTO quiz_questions (quiz_id, question_id, sort_order, marks, negative_marks)
            VALUES (?, ?, ?, ?, ?)
            """,
            (quiz_id, qid, max_order + 1, data["default_marks"], data["negative_marks"]),
        )
        conn.execute("UPDATE quizzes SET updated_at = ? WHERE id = ?", (now, quiz_id))

    conn.commit()
    return {
        "id": qid,
        "prompt": data["prompt"],
        "question_type": data["question_type"],
        "options": data["options"],
        "correct_indices": data["correct_indices"],
        "default_marks": data["default_marks"],
        "negative_marks": data["negative_marks"],
        "explanation": data["explanation"],
        "topic": data["topic"],
        "difficulty": data["difficulty"],
        "created_at": now,
    }


def update_question(conn: sqlite3.Connection, question_id: int, payload: dict) -> dict:
    """Update an existing question in the Question Bank (and sync quiz_questions marks if provided)."""
    existing = conn.execute("SELECT id FROM questions WHERE id = ?", (question_id,)).fetchone()
    if not existing:
        raise ServiceError("Question not found.", 404)

    data = _validate_question_payload(payload)
    conn.execute(
        """
        UPDATE questions
        SET prompt = ?, question_type = ?, options_json = ?, correct_indices_json = ?,
            default_marks = ?, negative_marks = ?, explanation = ?, topic = ?, difficulty = ?
        WHERE id = ?
        """,
        (
            data["prompt"],
            data["question_type"],
            json.dumps(data["options"]),
            json.dumps(data["correct_indices"]),
            data["default_marks"],
            data["negative_marks"],
            data["explanation"],
            data["topic"],
            data["difficulty"],
            question_id,
        ),
    )
    if payload.get("sync_quiz_marks"):
        conn.execute(
            "UPDATE quiz_questions SET marks = ?, negative_marks = ? WHERE question_id = ?",
            (data["default_marks"], data["negative_marks"], question_id),
        )
    conn.commit()
    return {"id": question_id, **data}


def delete_question(conn: sqlite3.Connection, question_id: int) -> None:
    """Delete a question from the Question Bank."""
    cur = conn.execute("DELETE FROM questions WHERE id = ?", (question_id,))
    conn.commit()
    if cur.rowcount == 0:
        raise ServiceError("Question not found.", 404)


def attach_question_to_quiz(
    conn: sqlite3.Connection,
    quiz_id: int,
    question_id: int,
    marks: float | None = None,
    negative_marks: float | None = None,
) -> dict:
    """Link an existing Question Bank item to a quiz."""
    quiz = conn.execute("SELECT id FROM quizzes WHERE id = ?", (quiz_id,)).fetchone()
    if not quiz:
        raise ServiceError("Quiz not found.", 404)
    q = conn.execute("SELECT id, default_marks, negative_marks FROM questions WHERE id = ?", (question_id,)).fetchone()
    if not q:
        raise ServiceError("Question not found.", 404)

    m = float(marks) if marks is not None else float(q["default_marks"])
    nm = float(negative_marks) if negative_marks is not None else float(q["negative_marks"])
    if m <= 0 or nm < 0 or nm > m:
        raise ServiceError("Invalid marks configuration.", 400)

    max_order = conn.execute(
        "SELECT COALESCE(MAX(sort_order), 0) AS m FROM quiz_questions WHERE quiz_id = ?",
        (quiz_id,),
    ).fetchone()["m"]

    conn.execute(
        """
        INSERT INTO quiz_questions (quiz_id, question_id, sort_order, marks, negative_marks)
        VALUES (?, ?, ?, ?, ?)
        ON CONFLICT(quiz_id, question_id) DO UPDATE SET
            marks = excluded.marks,
            negative_marks = excluded.negative_marks
        """,
        (quiz_id, question_id, max_order + 1, round(m, 2), round(nm, 2)),
    )
    conn.execute("UPDATE quizzes SET updated_at = ? WHERE id = ?", (utc_now_iso(), quiz_id))
    conn.commit()
    return get_admin_quiz_detail(conn, quiz_id)


def detach_question_from_quiz(conn: sqlite3.Connection, quiz_id: int, question_id: int) -> dict:
    """Remove a question from a quiz without deleting it from the Question Bank."""
    conn.execute("DELETE FROM quiz_questions WHERE quiz_id = ? AND question_id = ?", (quiz_id, question_id))
    conn.execute("UPDATE quizzes SET updated_at = ? WHERE id = ?", (utc_now_iso(), quiz_id))
    conn.commit()
    return get_admin_quiz_detail(conn, quiz_id)


# ---------------------------------------------------------------------------
# Admin Score Records & CSV Export
# ---------------------------------------------------------------------------


def list_admin_attempts(
    conn: sqlite3.Connection,
    quiz_id: int | None = None,
    search: str = "",
    passed: str = "",
) -> list[dict]:
    """Return searchable score records across all learners and quizzes."""
    query = """
        SELECT a.*, q.title AS quiz_title, q.category AS quiz_category,
               u.full_name AS learner_name, u.email AS learner_email
        FROM attempts a
        JOIN quizzes q ON q.id = a.quiz_id
        JOIN users u ON u.id = a.user_id
        WHERE a.status = 'submitted'
    """
    params: list = []
    if quiz_id is not None:
        query += " AND a.quiz_id = ?"
        params.append(quiz_id)
    if passed == "true":
        query += " AND a.passed = 1"
    elif passed == "false":
        query += " AND a.passed = 0"
    if search:
        like = f"%{search.strip()}%"
        query += " AND (u.full_name LIKE ? OR u.email LIKE ? OR q.title LIKE ?)"
        params.extend([like, like, like])
    query += " ORDER BY a.submitted_at DESC, a.id DESC"

    rows = conn.execute(query, params).fetchall()
    return [
        {
            "id": r["id"],
            "quiz_id": r["quiz_id"],
            "quiz_title": r["quiz_title"],
            "quiz_category": r["quiz_category"],
            "learner_name": r["learner_name"],
            "learner_email": r["learner_email"],
            "submitted_at": r["submitted_at"],
            "time_taken_seconds": r["time_taken_seconds"],
            "earned_marks": float(r["earned_marks"]),
            "total_marks": float(r["total_marks"]),
            "percentage": float(r["percentage"]),
            "passed": bool(r["passed"]),
            "correct_count": r["correct_count"],
            "total_questions": r["total_questions"],
        }
        for r in rows
    ]


def _csv_safe(value: object) -> str:
    """Neutralize potential CSV formula injection for spreadsheet safety."""
    text = str(value if value is not None else "")
    if text and text[0] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + text
    return text


def export_attempts_csv(conn: sqlite3.Connection, quiz_id: int | None = None) -> str:
    """Generate a CSV report of submitted quiz attempts."""
    records = list_admin_attempts(conn, quiz_id=quiz_id)
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(
        [
            "Attempt ID",
            "Quiz Title",
            "Category",
            "Learner Name",
            "Learner Email",
            "Submitted At (UTC)",
            "Time Taken (s)",
            "Correct",
            "Total Questions",
            "Earned Marks",
            "Total Marks",
            "Percentage",
            "Result",
        ]
    )
    for r in records:
        writer.writerow(
            [
                r["id"],
                _csv_safe(r["quiz_title"]),
                _csv_safe(r["quiz_category"]),
                _csv_safe(r["learner_name"]),
                _csv_safe(r["learner_email"]),
                _csv_safe(r["submitted_at"]),
                r["time_taken_seconds"],
                r["correct_count"],
                r["total_questions"],
                r["earned_marks"],
                r["total_marks"],
                f"{r['percentage']}%",
                "Passed" if r["passed"] else "Failed",
            ]
        )
    return buf.getvalue()
