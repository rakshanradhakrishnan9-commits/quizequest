"""End-to-end integration and unit tests for QuizQuest."""

from __future__ import annotations

import http.client
import json
import os
import sys
import tempfile
import threading
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import app  # noqa: E402
import db  # noqa: E402


class ApiClient:
    """Lightweight HTTP client preserving session cookies across requests."""

    def __init__(self, host: str, port: int):
        self.host = host
        self.port = port
        self.cookies: dict[str, str] = {}

    def request(self, method: str, path: str, body: dict | None = None) -> tuple[int, dict | str, dict]:
        conn = http.client.HTTPConnection(self.host, self.port, timeout=10)
        headers: dict[str, str] = {}
        if self.cookies:
            headers["Cookie"] = "; ".join(f"{k}={v}" for k, v in self.cookies.items())
        payload = None
        if body is not None:
            payload = json.dumps(body).encode("utf-8")
            headers["Content-Type"] = "application/json"

        conn.request(method, path, body=payload, headers=headers)
        resp = conn.getresponse()
        raw = resp.read().decode("utf-8")
        resp_headers = {k.lower(): v for k, v in resp.getheaders()}

        for hdr_key, hdr_val in resp.getheaders():
            if hdr_key.lower() == "set-cookie":
                pair = hdr_val.split(";", 1)[0]
                if "=" in pair:
                    ck, cv = pair.split("=", 1)
                    if cv:
                        self.cookies[ck] = cv
                    else:
                        self.cookies.pop(ck, None)

        conn.close()
        if "application/json" in resp_headers.get("content-type", ""):
            return resp.status, json.loads(raw), resp_headers
        return resp.status, raw, resp_headers


class QuizQuestIntegrationTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmpdir = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(self.tmpdir.name, "test_qq.db")
        self.server = app.make_server(host="127.0.0.1", port=0, db_path=self.db_path, seed=True)
        self.port = self.server.server_address[1]
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def tearDown(self) -> None:
        self.server.shutdown()
        self.server.server_close()
        self.tmpdir.cleanup()

    def test_static_pages_and_health(self) -> None:
        client = ApiClient("127.0.0.1", self.port)
        status, body, _ = client.request("GET", "/api/health")
        self.assertEqual(status, 200)
        self.assertEqual(body["status"], "ok")

        status, html, _ = client.request("GET", "/")
        self.assertEqual(status, 200)
        self.assertIn("QuizQuest", html)

        status, catalog, _ = client.request("GET", "/api/public/catalog")
        self.assertEqual(status, 200)
        categories = {c["category"] for c in catalog["categories"]}
        for expected in ("Programming", "DBMS", "General Knowledge", "Computer Fundamentals"):
            self.assertIn(expected, categories)

    def test_auth_and_role_authorization(self) -> None:
        learner = ApiClient("127.0.0.1", self.port)

        # Unauthenticated dashboard blocked
        status, _, _ = learner.request("GET", "/api/learner/dashboard")
        self.assertEqual(status, 401)

        # Register new learner
        status, body, _ = learner.request(
            "POST",
            "/api/auth/register",
            {"full_name": "Samira Patel", "email": "samira@example.com", "password": "Password123"},
        )
        self.assertEqual(status, 201)
        self.assertEqual(body["user"]["role"], "learner")

        # Duplicate email rejected
        status, _, _ = learner.request(
            "POST",
            "/api/auth/register",
            {"full_name": "Samira Clone", "email": "samira@example.com", "password": "Password123"},
        )
        self.assertEqual(status, 409)

        # Learner cannot access admin endpoints
        status, _, _ = learner.request("GET", "/api/admin/overview")
        self.assertEqual(status, 403)
        status, _, _ = learner.request("POST", "/api/admin/quizzes", {"title": "Hack Quiz"})
        self.assertEqual(status, 403)

    def test_admin_quiz_creation_and_learner_attempt_scoring(self) -> None:
        admin = ApiClient("127.0.0.1", self.port)
        status, _, _ = admin.request(
            "POST",
            "/api/auth/login",
            {"email": "admin@quizquest.local", "password": "Admin@123"},
        )
        self.assertEqual(status, 200)

        # Create a draft quiz
        status, created, _ = admin.request(
            "POST",
            "/api/admin/quizzes",
            {
                "title": "Python Security Quiz",
                "category": "Security",
                "description": "Tests scoring & release rules",
                "duration_minutes": 10,
                "pass_percentage": 50,
                "max_attempts": 1,
                "result_release": "immediate",
            },
        )
        self.assertEqual(status, 201)
        quiz_id = created["quiz"]["id"]

        # Empty quiz cannot be published
        status, _, _ = admin.request("POST", f"/api/admin/quizzes/{quiz_id}/status", {"status": "published"})
        self.assertEqual(status, 400)

        # Add 1 single-choice question (3 marks, -1 negative) and 1 multi-select (2 marks)
        status, q1_res, _ = admin.request(
            "POST",
            "/api/admin/questions",
            {
                "quiz_id": quiz_id,
                "prompt": "Which module provides timing-safe digest comparison?",
                "question_type": "single",
                "options": ["random", "hmac", "time", "json"],
                "correct_indices": [1],
                "default_marks": 3,
                "negative_marks": 1,
                "topic": "Security",
            },
        )
        self.assertEqual(status, 201)
        q1_id = q1_res["question"]["id"]

        status, q2_res, _ = admin.request(
            "POST",
            "/api/admin/questions",
            {
                "quiz_id": quiz_id,
                "prompt": "Select valid HTTP safe methods",
                "question_type": "multiple",
                "options": ["GET", "POST", "HEAD", "DELETE"],
                "correct_indices": [0, 2],
                "default_marks": 2,
                "negative_marks": 0,
                "topic": "HTTP",
            },
        )
        self.assertEqual(status, 201)
        q2_id = q2_res["question"]["id"]

        # Publish quiz
        status, pub_res, _ = admin.request("POST", f"/api/admin/quizzes/{quiz_id}/status", {"status": "published"})
        self.assertEqual(status, 200)
        self.assertEqual(pub_res["quiz"]["status"], "published")
        self.assertEqual(pub_res["quiz"]["total_marks"], 5.0)

        # Register learner and attempt quiz
        learner = ApiClient("127.0.0.1", self.port)
        learner.request(
            "POST",
            "/api/auth/register",
            {"full_name": "Test Learner", "email": "learner1@example.com", "password": "Password123"},
        )

        # Start attempt — verify answer keys are NOT leaked!
        status, start_res, _ = learner.request("POST", f"/api/quizzes/{quiz_id}/start")
        self.assertEqual(status, 200)
        attempt_id = start_res["attempt"]["id"]
        for q in start_res["questions"]:
            self.assertNotIn("correct_indices", q)
            self.assertNotIn("explanation", q)

        # Save answers: Q1 correct (+3), Q2 wrong (0) -> 3/5 = 60% -> Passed
        status, save1, _ = learner.request(
            "PUT",
            f"/api/attempts/{attempt_id}/answer",
            {"question_id": q1_id, "selected_indices": [1], "flagged": True},
        )
        self.assertEqual(status, 200)
        self.assertEqual(save1["answered_count"], 1)

        # Resume returns saved state
        status, resumed, _ = learner.request("POST", f"/api/quizzes/{quiz_id}/start")
        self.assertEqual(status, 200)
        self.assertEqual(resumed["attempt"]["id"], attempt_id)
        self.assertEqual(resumed["questions"][0]["selected_indices"], [1])
        self.assertTrue(resumed["questions"][0]["flagged"])

        learner.request(
            "PUT",
            f"/api/attempts/{attempt_id}/answer",
            {"question_id": q2_id, "selected_indices": [0, 1]},
        )

        # Submit and verify automatic scoring
        status, result, _ = learner.request("POST", f"/api/attempts/{attempt_id}/submit")
        self.assertEqual(status, 200)
        self.assertEqual(result["attempt"]["earned_marks"], 3.0)
        self.assertEqual(result["attempt"]["total_marks"], 5.0)
        self.assertEqual(result["attempt"]["percentage"], 60.0)
        self.assertTrue(result["attempt"]["passed"])
        self.assertEqual(len(result["breakdown"]), 2)

        # Double-submit blocked
        status, _, _ = learner.request("POST", f"/api/attempts/{attempt_id}/submit")
        self.assertEqual(status, 409)

        # Max attempts = 1 enforced
        status, _, _ = learner.request("POST", f"/api/quizzes/{quiz_id}/start")
        self.assertEqual(status, 400)

        # Dashboard reflects progress
        status, dash, _ = learner.request("GET", "/api/learner/dashboard")
        self.assertEqual(status, 200)
        self.assertEqual(dash["stats"]["quizzes_completed"], 1)
        self.assertEqual(dash["stats"]["avg_percentage"], 60.0)

        # CSV Export includes submission
        status, csv_text, hdrs = admin.request("GET", f"/api/admin/attempts/export?quiz_id={quiz_id}")
        self.assertEqual(status, 200)
        self.assertIn("text/csv", hdrs["content-type"])
        self.assertIn("Test Learner", csv_text)
        self.assertIn("60.0%", csv_text)

    def test_manual_result_release_workflow(self) -> None:
        admin = ApiClient("127.0.0.1", self.port)
        admin.request("POST", "/api/auth/login", {"email": "admin@quizquest.local", "password": "Admin@123"})

        _, qz, _ = admin.request(
            "POST",
            "/api/admin/quizzes",
            {"title": "Manual Exam", "duration_minutes": 15, "result_release": "manual"},
        )
        qid = qz["quiz"]["id"]
        _, q_res, _ = admin.request(
            "POST",
            "/api/admin/questions",
            {
                "quiz_id": qid,
                "prompt": "2 + 2 = ?",
                "question_type": "single",
                "options": ["3", "4"],
                "correct_indices": [1],
                "default_marks": 5,
            },
        )
        admin.request("POST", f"/api/admin/quizzes/{qid}/status", {"status": "published"})

        learner = ApiClient("127.0.0.1", self.port)
        learner.request("POST", "/api/auth/login", {"email": "alex@quizquest.local", "password": "Learner@123"})
        _, started, _ = learner.request("POST", f"/api/quizzes/{qid}/start")
        att_id = started["attempt"]["id"]
        learner.request(
            "PUT",
            f"/api/attempts/{att_id}/answer",
            {"question_id": q_res["question"]["id"], "selected_indices": [1]},
        )

        # Before admin release, score is pending
        status, pending_res, _ = learner.request("POST", f"/api/attempts/{att_id}/submit")
        self.assertEqual(status, 200)
        self.assertEqual(pending_res["attempt"]["result_visibility"], "pending")
        self.assertIsNone(pending_res["attempt"]["percentage"])
        self.assertEqual(pending_res["breakdown"], [])

        # Admin releases results -> learner now sees full breakdown & 100%
        status, _, _ = admin.request("POST", f"/api/admin/quizzes/{qid}/release-results", {"released": True})
        self.assertEqual(status, 200)

        status, released_res, _ = learner.request("GET", f"/api/attempts/{att_id}/result")
        self.assertEqual(status, 200)
        self.assertEqual(released_res["attempt"]["result_visibility"], "full")
        self.assertEqual(released_res["attempt"]["percentage"], 100.0)
        self.assertEqual(len(released_res["breakdown"]), 1)

    def test_score_only_and_negative_marking_floor_and_csv_safety(self) -> None:
        import services

        conn = db.get_connection(self.db_path)
        try:
            admin = conn.execute("SELECT id FROM users WHERE role = 'admin'").fetchone()
            learner = conn.execute("SELECT id FROM users WHERE email = 'alex@quizquest.local'").fetchone()

            qz = services.create_quiz(
                conn,
                admin["id"],
                {
                    "title": "=HYPERLINK(\"http://evil\", \"Click\")",
                    "duration_minutes": 5,
                    "pass_percentage": 50,
                    "result_release": "score_only",
                },
            )
            qid = qz["quiz"]["id"]
            q1 = services.create_question(
                conn,
                admin["id"],
                {
                    "prompt": "Wrong answer deducts 1 mark",
                    "question_type": "single",
                    "options": ["Wrong", "Right"],
                    "correct_indices": [1],
                    "default_marks": 2,
                    "negative_marks": 1,
                },
                quiz_id=qid,
            )
            services.set_quiz_status(conn, qid, "published")

            started = services.start_or_resume_attempt(conn, learner["id"], qid)
            att_id = started["attempt"]["id"]
            services.save_attempt_answer(conn, learner["id"], att_id, q1["id"], [0])  # wrong -> -1 floored to 0
            res = services.submit_attempt(conn, learner["id"], att_id)
            self.assertEqual(res["attempt"]["earned_marks"], 0.0)
            self.assertEqual(res["attempt"]["percentage"], 0.0)
            self.assertFalse(res["attempt"]["passed"])
            self.assertEqual(res["attempt"]["result_visibility"], "score_only")
            self.assertEqual(res["breakdown"], [])

            csv_out = services.export_attempts_csv(conn, quiz_id=qid)
            self.assertIn("'=HYPERLINK", csv_out)
        finally:
            conn.close()


if __name__ == "__main__":
    unittest.main(verbosity=2)
