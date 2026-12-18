"""HTTP server, API router, and static asset server for QuizQuest."""

from __future__ import annotations

import argparse
import gzip
import json
import mimetypes
import os
import re
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import auth
import db
import services

STATIC_DIR = Path(__file__).resolve().parent / "static"


class QuizQuestHandler(BaseHTTPRequestHandler):
    """Thread-safe HTTP handler serving the QuizQuest SPA and JSON API."""

    db_path: str | None = None
    protocol_version = "HTTP/1.1"

    def log_message(self, format: str, *args) -> None:
        # Keep console output clean unless QUIZQUEST_VERBOSE=1
        if os.environ.get("QUIZQUEST_VERBOSE") == "1":
            super().log_message(format, *args)

    def _read_json_body(self) -> dict:
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError as exc:
            raise services.ServiceError("Invalid Content-Length header.", 400) from exc
        if length <= 0:
            return {}
        if length > 2_000_000:
            raise services.ServiceError("Request body too large.", 413)
        raw = self.rfile.read(length)
        try:
            data = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise services.ServiceError("Invalid JSON payload.", 400) from exc
        if not isinstance(data, dict):
            raise services.ServiceError("JSON body must be an object.", 400)
        return data

    def _send_bytes(
        self,
        status: int,
        body: bytes,
        content_type: str,
        extra_headers: list[tuple[str, str]] | None = None,
        compress: bool = True,
    ) -> None:
        accept_enc = self.headers.get("Accept-Encoding", "")
        use_gzip = compress and "gzip" in accept_enc and len(body) >= 512
        payload = gzip.compress(body, compresslevel=5) if use_gzip else body

        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(payload)))
        self.send_header("X-Content-Type-Options", "nosniff")
        if use_gzip:
            self.send_header("Content-Encoding", "gzip")
        if extra_headers:
            for k, v in extra_headers:
                self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(payload)

    def _send_json(
        self,
        status: int,
        data: dict | list,
        extra_headers: list[tuple[str, str]] | None = None,
    ) -> None:
        body = json.dumps(data, separators=(",", ":")).encode("utf-8")
        headers = [("Cache-Control", "no-store")]
        if extra_headers:
            headers.extend(extra_headers)
        self._send_bytes(status, body, "application/json; charset=utf-8", headers)

    def _current_user(self, conn) -> dict | None:
        token = auth.extract_session_token(self.headers)
        return auth.get_user_by_token(conn, token) if token else None

    def _require_auth(self, conn) -> dict:
        user = self._current_user(conn)
        if not user:
            raise services.ServiceError("Authentication required.", 401)
        return user

    def _require_admin(self, conn) -> dict:
        user = self._require_auth(conn)
        if user["role"] != "admin":
            raise services.ServiceError("Administrator privileges required.", 403)
        return user

    def do_GET(self) -> None:
        self._dispatch("GET")

    def do_HEAD(self) -> None:
        self._dispatch("HEAD")

    def do_POST(self) -> None:
        self._dispatch("POST")

    def do_PUT(self) -> None:
        self._dispatch("PUT")

    def do_DELETE(self) -> None:
        self._dispatch("DELETE")

    def _dispatch(self, method: str) -> None:
        parsed = urlparse(self.path)
        path = parsed.path
        qs = parse_qs(parsed.query, keep_blank_values=False)

        if path.startswith("/api/"):
            conn = db.get_connection(self.db_path)
            try:
                self._handle_api(method, path, qs, conn)
            except services.ServiceError as exc:
                self._send_json(exc.status_code, {"error": exc.message})
            except Exception as exc:  # noqa: BLE001
                self._send_json(500, {"error": f"Internal server error: {exc}"})
            finally:
                conn.close()
            return

        if method in ("GET", "HEAD"):
            self._serve_static(path)
        else:
            self._send_json(405, {"error": "Method not allowed."})

    def _serve_static(self, req_path: str) -> None:
        rel = req_path.lstrip("/") or "index.html"
        target = (STATIC_DIR / rel).resolve()
        if not str(target).startswith(str(STATIC_DIR.resolve())) or not target.is_file():
            target = STATIC_DIR / "index.html"

        if not target.is_file():
            self._send_bytes(HTTPStatus.NOT_FOUND, b"Not Found", "text/plain; charset=utf-8")
            return

        mime, _ = mimetypes.guess_type(str(target))
        content_type = mime or "application/octet-stream"
        if content_type.startswith("text/") or content_type in ("application/javascript", "application/json"):
            content_type += "; charset=utf-8"

        cache_ctrl = "no-cache" if target.name == "index.html" else "public, max-age=300"
        data = target.read_bytes()
        self._send_bytes(200, data, content_type, [("Cache-Control", cache_ctrl)])

    @staticmethod
    def _q_str(qs: dict, key: str, default: str = "") -> str:
        vals = qs.get(key)
        return vals[0] if vals else default

    @staticmethod
    def _q_int(qs: dict, key: str) -> int | None:
        vals = qs.get(key)
        if not vals or not vals[0]:
            return None
        try:
            return int(vals[0])
        except ValueError as exc:
            raise services.ServiceError(f"Query parameter '{key}' must be an integer.", 400) from exc

    def _handle_api(self, method: str, path: str, qs: dict, conn) -> None:
        if method == "GET" and path == "/api/health":
            self._send_json(200, {"status": "ok", "service": "QuizQuest"})
            return

        if method == "GET" and path == "/api/public/catalog":
            self._send_json(200, services.get_public_catalog(conn))
            return

        # --- Auth ---
        if method == "POST" and path == "/api/auth/register":
            body = self._read_json_body()
            res = services.register_user(
                conn,
                body.get("full_name", ""),
                body.get("email", ""),
                body.get("password", ""),
            )
            cookie = auth.build_session_cookie_header(res["token"])
            self._send_json(201, {"user": res["user"]}, [("Set-Cookie", cookie)])
            return

        if method == "POST" and path == "/api/auth/login":
            body = self._read_json_body()
            res = services.login_user(conn, body.get("email", ""), body.get("password", ""))
            cookie = auth.build_session_cookie_header(res["token"])
            self._send_json(200, {"user": res["user"]}, [("Set-Cookie", cookie)])
            return

        if method == "POST" and path == "/api/auth/logout":
            token = auth.extract_session_token(self.headers)
            if token:
                auth.delete_session(conn, token)
            self._send_json(200, {"logged_out": True}, [("Set-Cookie", auth.build_clear_cookie_header())])
            return

        if method == "GET" and path == "/api/auth/me":
            user = self._require_auth(conn)
            self._send_json(200, {"user": user})
            return

        # --- Learner ---
        if method == "GET" and path == "/api/learner/dashboard":
            user = self._require_auth(conn)
            self._send_json(200, services.get_learner_dashboard(conn, user["id"]))
            return

        if method == "GET" and path == "/api/learner/history":
            user = self._require_auth(conn)
            attempts = services.get_learner_history(
                conn,
                user["id"],
                search=self._q_str(qs, "search"),
                quiz_id=self._q_int(qs, "quiz_id"),
            )
            self._send_json(200, {"attempts": attempts})
            return

        m = re.fullmatch(r"/api/quizzes/(\d+)/start", path)
        if m and method == "POST":
            user = self._require_auth(conn)
            data = services.start_or_resume_attempt(conn, user["id"], int(m.group(1)))
            self._send_json(200, data)
            return

        m = re.fullmatch(r"/api/attempts/(\d+)/answer", path)
        if m and method == "PUT":
            user = self._require_auth(conn)
            body = self._read_json_body()
            qid = body.get("question_id")
            if not isinstance(qid, int):
                raise services.ServiceError("question_id must be an integer.", 400)
            res = services.save_attempt_answer(
                conn,
                user["id"],
                int(m.group(1)),
                qid,
                body.get("selected_indices", []),
                flagged=body.get("flagged"),
            )
            self._send_json(200, res)
            return

        m = re.fullmatch(r"/api/attempts/(\d+)/submit", path)
        if m and method == "POST":
            user = self._require_auth(conn)
            res = services.submit_attempt(conn, user["id"], int(m.group(1)))
            self._send_json(200, res)
            return

        m = re.fullmatch(r"/api/attempts/(\d+)/result", path)
        if m and method == "GET":
            user = self._require_auth(conn)
            res = services.get_attempt_result(
                conn,
                user["id"],
                int(m.group(1)),
                is_admin=(user["role"] == "admin"),
            )
            self._send_json(200, res)
            return

        # --- Admin ---
        if method == "GET" and path == "/api/admin/overview":
            self._require_admin(conn)
            self._send_json(200, services.get_admin_overview(conn))
            return

        if method == "GET" and path == "/api/admin/quizzes":
            self._require_admin(conn)
            quizzes = services.list_admin_quizzes(
                conn,
                status=self._q_str(qs, "status"),
                search=self._q_str(qs, "search"),
            )
            self._send_json(200, {"quizzes": quizzes})
            return

        if method == "POST" and path == "/api/admin/quizzes":
            admin = self._require_admin(conn)
            body = self._read_json_body()
            detail = services.create_quiz(conn, admin["id"], body)
            self._send_json(201, detail)
            return

        m = re.fullmatch(r"/api/admin/quizzes/(\d+)", path)
        if m:
            self._require_admin(conn)
            quiz_id = int(m.group(1))
            if method == "GET":
                self._send_json(200, services.get_admin_quiz_detail(conn, quiz_id))
                return
            if method == "PUT":
                body = self._read_json_body()
                self._send_json(200, services.update_quiz(conn, quiz_id, body))
                return
            if method == "DELETE":
                services.delete_quiz(conn, quiz_id)
                self._send_json(200, {"deleted": True})
                return

        m = re.fullmatch(r"/api/admin/quizzes/(\d+)/status", path)
        if m and method == "POST":
            self._require_admin(conn)
            body = self._read_json_body()
            detail = services.set_quiz_status(conn, int(m.group(1)), body.get("status", ""))
            self._send_json(200, detail)
            return

        m = re.fullmatch(r"/api/admin/quizzes/(\d+)/release-results", path)
        if m and method == "POST":
            self._require_admin(conn)
            body = self._read_json_body()
            detail = services.release_quiz_results(conn, int(m.group(1)), bool(body.get("released", True)))
            self._send_json(200, detail)
            return

        if method == "GET" and path == "/api/admin/questions":
            self._require_admin(conn)
            questions = services.list_question_bank(
                conn,
                search=self._q_str(qs, "search"),
                topic=self._q_str(qs, "topic"),
                qtype=self._q_str(qs, "type"),
            )
            self._send_json(200, {"questions": questions})
            return

        if method == "POST" and path == "/api/admin/questions":
            admin = self._require_admin(conn)
            body = self._read_json_body()
            quiz_id = body.get("quiz_id")
            if quiz_id is not None and not isinstance(quiz_id, int):
                raise services.ServiceError("quiz_id must be an integer.", 400)
            q = services.create_question(conn, admin["id"], body, quiz_id=quiz_id)
            self._send_json(201, {"question": q})
            return

        m = re.fullmatch(r"/api/admin/questions/(\d+)", path)
        if m:
            self._require_admin(conn)
            qid = int(m.group(1))
            if method == "PUT":
                body = self._read_json_body()
                self._send_json(200, {"question": services.update_question(conn, qid, body)})
                return
            if method == "DELETE":
                services.delete_question(conn, qid)
                self._send_json(200, {"deleted": True})
                return

        m = re.fullmatch(r"/api/admin/quizzes/(\d+)/questions", path)
        if m and method == "POST":
            self._require_admin(conn)
            body = self._read_json_body()
            qid = body.get("question_id")
            if not isinstance(qid, int):
                raise services.ServiceError("question_id must be an integer.", 400)
            detail = services.attach_question_to_quiz(
                conn,
                int(m.group(1)),
                qid,
                marks=body.get("marks"),
                negative_marks=body.get("negative_marks"),
            )
            self._send_json(200, detail)
            return

        m = re.fullmatch(r"/api/admin/quizzes/(\d+)/questions/(\d+)", path)
        if m and method == "DELETE":
            self._require_admin(conn)
            detail = services.detach_question_from_quiz(conn, int(m.group(1)), int(m.group(2)))
            self._send_json(200, detail)
            return

        if method == "GET" and path == "/api/admin/attempts":
            self._require_admin(conn)
            records = services.list_admin_attempts(
                conn,
                quiz_id=self._q_int(qs, "quiz_id"),
                search=self._q_str(qs, "search"),
                passed=self._q_str(qs, "passed"),
            )
            self._send_json(200, {"attempts": records})
            return

        if method == "GET" and path == "/api/admin/attempts/export":
            self._require_admin(conn)
            csv_text = services.export_attempts_csv(conn, quiz_id=self._q_int(qs, "quiz_id"))
            self._send_bytes(
                200,
                csv_text.encode("utf-8"),
                "text/csv; charset=utf-8",
                [
                    ("Content-Disposition", 'attachment; filename="quizquest_scores.csv"'),
                    ("Cache-Control", "no-store"),
                ],
            )
            return

        self._send_json(404, {"error": f"API endpoint not found: {method} {path}"})


def make_server(host: str = "127.0.0.1", port: int = 8080, db_path: str | None = None, seed: bool = True) -> ThreadingHTTPServer:
    """Initialize SQLite DB and create a configured ThreadingHTTPServer."""
    db.init_db(db_path=db_path, seed=seed)

    class BoundHandler(QuizQuestHandler):
        pass

    BoundHandler.db_path = db_path
    return ThreadingHTTPServer((host, port), BoundHandler)


def main() -> None:
    parser = argparse.ArgumentParser(description="QuizQuest — Online Quiz and Score Management System")
    parser.add_argument("--host", default=os.environ.get("QUIZQUEST_HOST", "127.0.0.1"))
    parser.add_argument("--port", type=int, default=int(os.environ.get("QUIZQUEST_PORT", "8080")))
    parser.add_argument("--db", default=os.environ.get("QUIZQUEST_DB_PATH", db.DEFAULT_DB_PATH))
    args = parser.parse_args()

    server = make_server(host=args.host, port=args.port, db_path=args.db, seed=True)
    print(f"QuizQuest server running at http://{args.host}:{server.server_address[1]}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down QuizQuest server...")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
