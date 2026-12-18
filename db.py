"""SQLite database initialization, connection helpers, and seed data for QuizQuest."""

from __future__ import annotations

import json
import os
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path

from auth import hash_password

DEFAULT_DB_PATH = str(Path(__file__).resolve().parent / "quizquest.db")


def utc_now_iso() -> str:
    """Return the current UTC timestamp in ISO-8601 format (seconds precision)."""
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def get_connection(db_path: str | None = None) -> sqlite3.Connection:
    """Open a configured SQLite connection with foreign keys and row dict access."""
    path = db_path or os.environ.get("QUIZQUEST_DB_PATH") or DEFAULT_DB_PATH
    conn = sqlite3.connect(path, timeout=15.0, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    conn.execute("PRAGMA journal_mode = WAL;")
    conn.execute("PRAGMA synchronous = NORMAL;")
    return conn


SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    full_name TEXT NOT NULL,
    email TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    role TEXT NOT NULL CHECK(role IN ('admin', 'learner')),
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS sessions (
    token TEXT PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    expires_at TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS quizzes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    title TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    category TEXT NOT NULL DEFAULT 'General',
    duration_minutes INTEGER NOT NULL DEFAULT 15,
    pass_percentage REAL NOT NULL DEFAULT 50.0,
    max_attempts INTEGER NOT NULL DEFAULT 0,
    status TEXT NOT NULL DEFAULT 'draft' CHECK(status IN ('draft', 'published', 'archived')),
    available_from TEXT,
    available_until TEXT,
    result_release TEXT NOT NULL DEFAULT 'immediate' CHECK(result_release IN ('immediate', 'score_only', 'manual')),
    results_released INTEGER NOT NULL DEFAULT 0,
    created_by INTEGER REFERENCES users(id) ON DELETE SET NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS questions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    prompt TEXT NOT NULL,
    question_type TEXT NOT NULL DEFAULT 'single' CHECK(question_type IN ('single', 'multiple', 'true_false')),
    options_json TEXT NOT NULL,
    correct_indices_json TEXT NOT NULL,
    default_marks REAL NOT NULL DEFAULT 1.0,
    negative_marks REAL NOT NULL DEFAULT 0.0,
    explanation TEXT NOT NULL DEFAULT '',
    topic TEXT NOT NULL DEFAULT 'General',
    difficulty TEXT NOT NULL DEFAULT 'medium' CHECK(difficulty IN ('easy', 'medium', 'hard')),
    created_by INTEGER REFERENCES users(id) ON DELETE SET NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS quiz_questions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    quiz_id INTEGER NOT NULL REFERENCES quizzes(id) ON DELETE CASCADE,
    question_id INTEGER NOT NULL REFERENCES questions(id) ON DELETE CASCADE,
    sort_order INTEGER NOT NULL DEFAULT 0,
    marks REAL NOT NULL DEFAULT 1.0,
    negative_marks REAL NOT NULL DEFAULT 0.0,
    UNIQUE(quiz_id, question_id)
);

CREATE TABLE IF NOT EXISTS attempts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    quiz_id INTEGER NOT NULL REFERENCES quizzes(id) ON DELETE CASCADE,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    status TEXT NOT NULL DEFAULT 'in_progress' CHECK(status IN ('in_progress', 'submitted')),
    started_at TEXT NOT NULL,
    submitted_at TEXT,
    time_taken_seconds INTEGER NOT NULL DEFAULT 0,
    total_marks REAL NOT NULL DEFAULT 0.0,
    earned_marks REAL NOT NULL DEFAULT 0.0,
    percentage REAL NOT NULL DEFAULT 0.0,
    passed INTEGER NOT NULL DEFAULT 0,
    correct_count INTEGER NOT NULL DEFAULT 0,
    total_questions INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS attempt_answers (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    attempt_id INTEGER NOT NULL REFERENCES attempts(id) ON DELETE CASCADE,
    question_id INTEGER NOT NULL REFERENCES questions(id) ON DELETE CASCADE,
    selected_indices_json TEXT NOT NULL DEFAULT '[]',
    flagged INTEGER NOT NULL DEFAULT 0,
    is_correct INTEGER NOT NULL DEFAULT 0,
    marks_awarded REAL NOT NULL DEFAULT 0.0,
    UNIQUE(attempt_id, question_id)
);

CREATE INDEX IF NOT EXISTS idx_sessions_user ON sessions(user_id);
CREATE INDEX IF NOT EXISTS idx_quizzes_status ON quizzes(status);
CREATE INDEX IF NOT EXISTS idx_quiz_questions_quiz ON quiz_questions(quiz_id, sort_order);
CREATE INDEX IF NOT EXISTS idx_attempts_user ON attempts(user_id, quiz_id);
CREATE INDEX IF NOT EXISTS idx_attempts_quiz ON attempts(quiz_id);
"""


def init_db(db_path: str | None = None, seed: bool = True) -> None:
    """Create tables if missing and optionally populate initial sample data."""
    conn = get_connection(db_path)
    try:
        conn.executescript(SCHEMA_SQL)
        conn.commit()
        if seed:
            _seed_initial_data(conn)
            _ensure_subject_category_quizzes(conn)
    finally:
        conn.close()


def _seed_initial_data(conn: sqlite3.Connection) -> None:
    """Populate demo users, question bank, quizzes, and sample attempts if DB is empty."""
    existing = conn.execute("SELECT COUNT(*) AS cnt FROM users").fetchone()["cnt"]
    if existing > 0:
        return

    now = utc_now_iso()
    earlier_1 = (datetime.now(timezone.utc) - timedelta(days=3)).replace(microsecond=0).isoformat()
    earlier_2 = (datetime.now(timezone.utc) - timedelta(days=1)).replace(microsecond=0).isoformat()

    # Demo accounts: Admin and Learner
    cur = conn.execute(
        "INSERT INTO users (full_name, email, password_hash, role, created_at) VALUES (?, ?, ?, ?, ?)",
        ("Dr. Maya Lin (Admin)", "admin@quizquest.local", hash_password("Admin@123"), "admin", earlier_1),
    )
    admin_id = cur.lastrowid

    cur = conn.execute(
        "INSERT INTO users (full_name, email, password_hash, role, created_at) VALUES (?, ?, ?, ?, ?)",
        ("Alex Rivera", "alex@quizquest.local", hash_password("Learner@123"), "learner", earlier_1),
    )
    alex_id = cur.lastrowid

    cur = conn.execute(
        "INSERT INTO users (full_name, email, password_hash, role, created_at) VALUES (?, ?, ?, ?, ?)",
        ("Priya Nair", "priya@quizquest.local", hash_password("Learner@123"), "learner", earlier_2),
    )
    priya_id = cur.lastrowid

    # Seed reusable Question Bank
    bank_questions = [
        # Quiz 1: Web & HTTP Fundamentals
        {
            "prompt": "Which HTTP status code indicates that a resource was successfully created on the server?",
            "question_type": "single",
            "options": ["200 OK", "201 Created", "204 No Content", "304 Not Modified"],
            "correct": [1],
            "marks": 2.0,
            "negative_marks": 0.0,
            "explanation": "HTTP 201 Created indicates that the request succeeded and led to the creation of one or more new resources.",
            "topic": "Web Fundamentals",
            "difficulty": "easy",
        },
        {
            "prompt": "Which of the following HTTP methods are considered idempotent by specification? (Select all that apply)",
            "question_type": "multiple",
            "options": ["GET", "POST", "PUT", "DELETE"],
            "correct": [0, 2, 3],
            "marks": 3.0,
            "negative_marks": 0.0,
            "explanation": "GET, PUT, and DELETE are idempotent: repeating the same request leaves the server in the same state, unlike POST.",
            "topic": "Web Fundamentals",
            "difficulty": "medium",
        },
        {
            "prompt": "True or False: Marking a session cookie as HttpOnly prevents client-side JavaScript from reading it via document.cookie.",
            "question_type": "true_false",
            "options": ["True", "False"],
            "correct": [0],
            "marks": 2.0,
            "negative_marks": 0.0,
            "explanation": "HttpOnly cookies are inaccessible to JavaScript's Document.cookie API, mitigating XSS session theft.",
            "topic": "Web Security",
            "difficulty": "easy",
        },
        {
            "prompt": "What does the browser's SameSite=Lax cookie attribute primarily defend against?",
            "question_type": "single",
            "options": [
                "SQL Injection",
                "Cross-Site Request Forgery (CSRF)",
                "DNS Cache Poisoning",
                "Buffer Overflow",
            ],
            "correct": [1],
            "marks": 2.0,
            "negative_marks": 0.0,
            "explanation": "SameSite restricts when cookies are sent with cross-site requests, helping prevent CSRF attacks.",
            "topic": "Web Security",
            "difficulty": "medium",
        },
        {
            "prompt": "Which HTML5 element is specifically intended to represent the dominant, unique content of a document's body?",
            "question_type": "single",
            "options": ["<section>", "<main>", "<article>", "<aside>"],
            "correct": [1],
            "marks": 1.0,
            "negative_marks": 0.0,
            "explanation": "The <main> landmark identifies the primary content unique to the document.",
            "topic": "Web Fundamentals",
            "difficulty": "easy",
        },
        # Quiz 2: Python & SQLite Essentials
        {
            "prompt": "Which SQLite PRAGMA enables enforcement of FOREIGN KEY constraints on a connection?",
            "question_type": "single",
            "options": [
                "PRAGMA wal_mode = ON;",
                "PRAGMA foreign_keys = ON;",
                "PRAGMA strict_refs = TRUE;",
                "PRAGMA integrity_check = ON;",
            ],
            "correct": [1],
            "marks": 2.0,
            "negative_marks": 0.0,
            "explanation": "SQLite requires PRAGMA foreign_keys = ON per connection to enforce foreign key constraints.",
            "topic": "Databases",
            "difficulty": "easy",
        },
        {
            "prompt": "Why should parameterized queries (? placeholders) always be used instead of string concatenation in SQLite?",
            "question_type": "single",
            "options": [
                "They automatically compress database rows",
                "They prevent SQL injection by separating SQL structure from data values",
                "They bypass transaction locking",
                "They allow tables without primary keys",
            ],
            "correct": [1],
            "marks": 2.0,
            "negative_marks": 0.0,
            "explanation": "Parameter binding ensures user input is treated strictly as literal data, preventing SQL injection.",
            "topic": "Databases",
            "difficulty": "easy",
        },
        {
            "prompt": "In Python's hashlib, which function is designed specifically for password key derivation with a salt and iteration count?",
            "question_type": "single",
            "options": ["hashlib.md5", "hashlib.sha1", "hashlib.pbkdf2_hmac", "hashlib.crc32"],
            "correct": [2],
            "marks": 2.0,
            "negative_marks": 0.0,
            "explanation": "PBKDF2-HMAC applies a salt and many iterations to slow down brute-force password cracking.",
            "topic": "Python Security",
            "difficulty": "medium",
        },
        {
            "prompt": "True or False: Enabling SQLite WAL (Write-Ahead Logging) mode allows concurrent readers while a write transaction is in progress.",
            "question_type": "true_false",
            "options": ["True", "False"],
            "correct": [0],
            "marks": 2.0,
            "negative_marks": 0.0,
            "explanation": "WAL mode significantly improves read/write concurrency in multi-threaded web servers.",
            "topic": "Databases",
            "difficulty": "medium",
        },
        {
            "prompt": "Which of the following are benefits of storing reusable questions in a centralized question bank? (Select all that apply)",
            "question_type": "multiple",
            "options": [
                "Consistent marking rules across quizzes",
                "Reduced repetitive authoring effort",
                "Automatic live video proctoring",
                "Easier updates and categorization by topic",
            ],
            "correct": [0, 1, 3],
            "marks": 2.0,
            "negative_marks": 0.0,
            "explanation": "A centralized bank improves consistency, reusability, and topic organization; live video proctoring is outside QuizQuest's scope.",
            "topic": "System Design",
            "difficulty": "easy",
        },
        # Quiz 3: Data Structures & Algorithms Quick Check
        {
            "prompt": "What is the average-case time complexity of looking up a key in a hash table (Python dict)?",
            "question_type": "single",
            "options": ["O(1)", "O(log n)", "O(n)", "O(n log n)"],
            "correct": [0],
            "marks": 2.0,
            "negative_marks": 0.5,
            "explanation": "Hash tables achieve O(1) expected lookup time via direct hash indexing.",
            "topic": "Algorithms",
            "difficulty": "easy",
        },
        {
            "prompt": "Which traversal order of a Binary Search Tree (BST) yields keys in non-decreasing sorted order?",
            "question_type": "single",
            "options": ["Pre-order", "In-order", "Post-order", "Level-order (BFS)"],
            "correct": [1],
            "marks": 2.0,
            "negative_marks": 0.5,
            "explanation": "In-order traversal visits Left subtree -> Node -> Right subtree, producing sorted keys in a BST.",
            "topic": "Algorithms",
            "difficulty": "easy",
        },
        {
            "prompt": "Which data structure operates strictly on a First-In, First-Out (FIFO) basis?",
            "question_type": "single",
            "options": ["Stack", "Queue", "Priority Heap", "Disjoint Set"],
            "correct": [1],
            "marks": 2.0,
            "negative_marks": 0.5,
            "explanation": "A Queue removes elements in the exact order they were inserted (FIFO).",
            "topic": "Data Structures",
            "difficulty": "easy",
        },
        {
            "prompt": "True or False: Binary search requires the input collection to be sorted (or monotonic) prior to searching.",
            "question_type": "true_false",
            "options": ["True", "False"],
            "correct": [0],
            "marks": 2.0,
            "negative_marks": 0.0,
            "explanation": "Binary search halves the search space using ordering comparisons, which requires sorted data.",
            "topic": "Algorithms",
            "difficulty": "easy",
        },
    ]

    q_ids: list[int] = []
    for item in bank_questions:
        cur = conn.execute(
            """
            INSERT INTO questions
                (prompt, question_type, options_json, correct_indices_json,
                 default_marks, negative_marks, explanation, topic, difficulty, created_by, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                item["prompt"],
                item["question_type"],
                json.dumps(item["options"]),
                json.dumps(item["correct"]),
                item["marks"],
                item["negative_marks"],
                item["explanation"],
                item["topic"],
                item["difficulty"],
                admin_id,
                earlier_1,
            ),
        )
        q_ids.append(cur.lastrowid)

    # Create Quizzes
    quizzes_spec = [
        {
            "title": "Web Technologies & HTTP Fundamentals",
            "description": "Assess your understanding of HTTP status codes, idempotency, browser security cookies, and semantic HTML.",
            "category": "Web Development",
            "duration_minutes": 10,
            "pass_percentage": 60.0,
            "max_attempts": 0,
            "status": "published",
            "result_release": "immediate",
            "results_released": 1,
            "question_slice": slice(0, 5),
        },
        {
            "title": "Python & SQLite Backend Essentials",
            "description": "Core concepts for secure, fast Python and SQLite web backends: foreign keys, parameterized SQL, PBKDF2, and WAL mode.",
            "category": "Backend Engineering",
            "duration_minutes": 10,
            "pass_percentage": 60.0,
            "max_attempts": 3,
            "status": "published",
            "result_release": "immediate",
            "results_released": 1,
            "question_slice": slice(5, 10),
        },
        {
            "title": "Data Structures & Algorithms Check",
            "description": "Timed objective assessment with negative marking (-0.5 on incorrect MCQ) and score-only immediate feedback.",
            "category": "Computer Science",
            "duration_minutes": 8,
            "pass_percentage": 50.0,
            "max_attempts": 2,
            "status": "published",
            "result_release": "score_only",
            "results_released": 0,
            "question_slice": slice(10, 14),
        },
        {
            "title": "QuizQuest Architecture Review (Draft)",
            "description": "Internal review quiz demonstrating draft status before publishing to learners.",
            "category": "System Design",
            "duration_minutes": 12,
            "pass_percentage": 70.0,
            "max_attempts": 1,
            "status": "draft",
            "result_release": "manual",
            "results_released": 0,
            "question_slice": slice(8, 10),
        },
    ]

    quiz_ids: list[int] = []
    for spec in quizzes_spec:
        cur = conn.execute(
            """
            INSERT INTO quizzes
                (title, description, category, duration_minutes, pass_percentage, max_attempts,
                 status, available_from, available_until, result_release, results_released,
                 created_by, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, NULL, NULL, ?, ?, ?, ?, ?)
            """,
            (
                spec["title"],
                spec["description"],
                spec["category"],
                spec["duration_minutes"],
                spec["pass_percentage"],
                spec["max_attempts"],
                spec["status"],
                spec["result_release"],
                spec["results_released"],
                admin_id,
                earlier_1,
                now,
            ),
        )
        qz_id = cur.lastrowid
        quiz_ids.append(qz_id)

        selected_qids = q_ids[spec["question_slice"]]
        for order, qid in enumerate(selected_qids, start=1):
            q_row = conn.execute(
                "SELECT default_marks, negative_marks FROM questions WHERE id = ?", (qid,)
            ).fetchone()
            conn.execute(
                """
                INSERT INTO quiz_questions (quiz_id, question_id, sort_order, marks, negative_marks)
                VALUES (?, ?, ?, ?, ?)
                """,
                (qz_id, qid, order, q_row["default_marks"], q_row["negative_marks"]),
            )

    # Seed realistic historical attempts so progress charts & admin overview have rich data immediately
    # Attempt 1: Alex scored 8/10 (80%) on Quiz 1 (earlier_1)
    _seed_completed_attempt(
        conn,
        quiz_id=quiz_ids[0],
        user_id=alex_id,
        started_at=earlier_1,
        duration_sec=245,
        answers_by_idx=[
            (q_ids[0], [1], True, 2.0),
            (q_ids[1], [0, 2], False, 0.0),  # missed one option
            (q_ids[2], [0], True, 2.0),
            (q_ids[3], [1], True, 2.0),
            (q_ids[4], [1], True, 1.0),
        ],
        total_marks=10.0,
        pass_pct=60.0,
    )
    # Attempt 2: Alex scored 10/10 (100%) on Quiz 1 (earlier_2) showing improvement
    _seed_completed_attempt(
        conn,
        quiz_id=quiz_ids[0],
        user_id=alex_id,
        started_at=earlier_2,
        duration_sec=190,
        answers_by_idx=[
            (q_ids[0], [1], True, 2.0),
            (q_ids[1], [0, 2, 3], True, 3.0),
            (q_ids[2], [0], True, 2.0),
            (q_ids[3], [1], True, 2.0),
            (q_ids[4], [1], True, 1.0),
        ],
        total_marks=10.0,
        pass_pct=60.0,
    )
    # Attempt 3: Priya scored 8/10 (80%) on Quiz 2
    _seed_completed_attempt(
        conn,
        quiz_id=quiz_ids[1],
        user_id=priya_id,
        started_at=earlier_2,
        duration_sec=310,
        answers_by_idx=[
            (q_ids[5], [1], True, 2.0),
            (q_ids[6], [1], True, 2.0),
            (q_ids[7], [2], True, 2.0),
            (q_ids[8], [1], False, 0.0),
            (q_ids[9], [0, 1, 3], True, 2.0),
        ],
        total_marks=10.0,
        pass_pct=60.0,
    )

    conn.commit()


def _seed_completed_attempt(
    conn: sqlite3.Connection,
    quiz_id: int,
    user_id: int,
    started_at: str,
    duration_sec: int,
    answers_by_idx: list[tuple[int, list[int], bool, float]],
    total_marks: float,
    pass_pct: float,
) -> None:
    earned = round(sum(a[3] for a in answers_by_idx), 2)
    pct = round((earned / total_marks) * 100.0, 1) if total_marks > 0 else 0.0
    passed = 1 if pct >= pass_pct else 0
    correct_count = sum(1 for a in answers_by_idx if a[2])
    submitted_dt = datetime.fromisoformat(started_at) + timedelta(seconds=duration_sec)
    cur = conn.execute(
        """
        INSERT INTO attempts
            (quiz_id, user_id, status, started_at, submitted_at, time_taken_seconds,
             total_marks, earned_marks, percentage, passed, correct_count, total_questions)
        VALUES (?, ?, 'submitted', ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            quiz_id,
            user_id,
            started_at,
            submitted_dt.isoformat(),
            duration_sec,
            total_marks,
            earned,
            pct,
            passed,
            correct_count,
            len(answers_by_idx),
        ),
    )
    attempt_id = cur.lastrowid
    for qid, sel, is_ok, awarded in answers_by_idx:
        conn.execute(
            """
            INSERT INTO attempt_answers
                (attempt_id, question_id, selected_indices_json, flagged, is_correct, marks_awarded)
            VALUES (?, ?, ?, 0, ?, ?)
            """,
            (attempt_id, qid, json.dumps(sel), 1 if is_ok else 0, awarded),
        )


def _ensure_subject_category_quizzes(conn: sqlite3.Connection) -> None:
    """Ensure the four core subject categories each have at least one published quiz."""
    admin_row = conn.execute("SELECT id FROM users WHERE role = 'admin' ORDER BY id ASC LIMIT 1").fetchone()
    admin_id = admin_row["id"] if admin_row else None
    now = utc_now_iso()

    category_specs = [
        {
            "category": "Programming",
            "title": "Programming Essentials: Python, Java & C",
            "description": "Test core syntax, memory behavior, object-oriented basics, and control flow across Python, Java, and C.",
            "duration_minutes": 10,
            "pass_percentage": 60.0,
            "questions": [
                {
                    "prompt": "In Python, which data structure is immutable after creation?",
                    "question_type": "single",
                    "options": ["list", "dict", "tuple", "set"],
                    "correct": [2],
                    "marks": 2.0,
                    "explanation": "Tuples cannot be modified in place after creation, unlike lists, sets, or dictionaries.",
                    "topic": "Python",
                },
                {
                    "prompt": "In C, which operator is used to obtain the memory address of a variable?",
                    "question_type": "single",
                    "options": ["*", "&", "->", "%"],
                    "correct": [1],
                    "marks": 2.0,
                    "explanation": "The unary & (address-of) operator returns the memory address of a variable.",
                    "topic": "C Programming",
                },
                {
                    "prompt": "In Java, which keyword prevents a class from being subclassed?",
                    "question_type": "single",
                    "options": ["static", "abstract", "final", "private"],
                    "correct": [2],
                    "marks": 2.0,
                    "explanation": "Declaring a Java class as final prevents any other class from extending it.",
                    "topic": "Java",
                },
                {
                    "prompt": "True or False: In Python, a function without an explicit return statement returns None.",
                    "question_type": "true_false",
                    "options": ["True", "False"],
                    "correct": [0],
                    "marks": 2.0,
                    "explanation": "Python functions implicitly return None when execution reaches the end without a return value.",
                    "topic": "Python",
                },
            ],
        },
        {
            "category": "DBMS",
            "title": "DBMS & SQL Foundations",
            "description": "Practice relational keys, SQL queries, normalization forms, and transaction ACID properties.",
            "duration_minutes": 10,
            "pass_percentage": 60.0,
            "questions": [
                {
                    "prompt": "Which SQL clause is used to filter grouped rows created by GROUP BY?",
                    "question_type": "single",
                    "options": ["WHERE", "HAVING", "ORDER BY", "DISTINCT"],
                    "correct": [1],
                    "marks": 2.0,
                    "explanation": "WHERE filters individual rows before grouping, whereas HAVING filters groups after aggregation.",
                    "topic": "SQL",
                },
                {
                    "prompt": "What does the 'A' in database transaction ACID properties stand for?",
                    "question_type": "single",
                    "options": ["Availability", "Atomicity", "Authorization", "Aggregation"],
                    "correct": [1],
                    "marks": 2.0,
                    "explanation": "Atomicity guarantees that a transaction executes as an all-or-nothing unit.",
                    "topic": "Database Concepts",
                },
                {
                    "prompt": "Which normal form eliminates partial dependencies on a composite primary key?",
                    "question_type": "single",
                    "options": ["1NF", "2NF", "3NF", "BCNF"],
                    "correct": [1],
                    "marks": 2.0,
                    "explanation": "Second Normal Form (2NF) removes partial dependencies where non-key attributes depend on part of a composite key.",
                    "topic": "Normalization",
                },
                {
                    "prompt": "True or False: A PRIMARY KEY column in SQL can contain NULL values.",
                    "question_type": "true_false",
                    "options": ["True", "False"],
                    "correct": [1],
                    "marks": 2.0,
                    "explanation": "Primary keys uniquely identify every row and must always be NOT NULL and unique.",
                    "topic": "Database Concepts",
                },
            ],
        },
        {
            "category": "General Knowledge",
            "title": "General Knowledge & Tech History",
            "description": "Broaden your awareness across computing milestones, science, and everyday world facts.",
            "duration_minutes": 8,
            "pass_percentage": 50.0,
            "questions": [
                {
                    "prompt": "Who is widely credited with inventing the World Wide Web in 1989?",
                    "question_type": "single",
                    "options": ["Vint Cerf", "Tim Berners-Lee", "Alan Turing", "Grace Hopper"],
                    "correct": [1],
                    "marks": 2.0,
                    "explanation": "Sir Tim Berners-Lee proposed and built the World Wide Web while working at CERN.",
                    "topic": "Tech History",
                },
                {
                    "prompt": "Which chemical element has the symbol 'Au' on the periodic table?",
                    "question_type": "single",
                    "options": ["Silver", "Aluminum", "Gold", "Argon"],
                    "correct": [2],
                    "marks": 2.0,
                    "explanation": "'Au' comes from the Latin word 'aurum', meaning gold.",
                    "topic": "Science",
                },
                {
                    "prompt": "Which planet in our solar system is known for having the most prominent ring system?",
                    "question_type": "single",
                    "options": ["Mars", "Saturn", "Venus", "Mercury"],
                    "correct": [1],
                    "marks": 2.0,
                    "explanation": "Saturn's bright rings of ice and rock are the most extensive in the solar system.",
                    "topic": "Astronomy",
                },
                {
                    "prompt": "True or False: Mount Everest is located in the Himalayas on the border of Nepal and China (Tibet).",
                    "question_type": "true_false",
                    "options": ["True", "False"],
                    "correct": [0],
                    "marks": 2.0,
                    "explanation": "Earth's highest peak sits on the Mahalangur Himal border between Nepal and Tibet.",
                    "topic": "Geography",
                },
            ],
        },
        {
            "category": "Computer Fundamentals",
            "title": "Computer Fundamentals & Architecture",
            "description": "Review CPU components, binary numbers, memory hierarchy, and operating system fundamentals.",
            "duration_minutes": 10,
            "pass_percentage": 60.0,
            "questions": [
                {
                    "prompt": "How many bits make up one byte?",
                    "question_type": "single",
                    "options": ["4 bits", "8 bits", "16 bits", "32 bits"],
                    "correct": [1],
                    "marks": 2.0,
                    "explanation": "One standard byte consists of 8 binary bits.",
                    "topic": "Binary & Data",
                },
                {
                    "prompt": "Which type of computer memory is volatile and loses its contents when power is turned off?",
                    "question_type": "single",
                    "options": ["ROM", "SSD", "RAM", "Flash Drive"],
                    "correct": [2],
                    "marks": 2.0,
                    "explanation": "RAM (Random Access Memory) is volatile memory used for active programs and data.",
                    "topic": "Memory Hierarchy",
                },
                {
                    "prompt": "Which CPU unit performs arithmetic calculations and logical comparisons?",
                    "question_type": "single",
                    "options": ["Control Unit (CU)", "Arithmetic Logic Unit (ALU)", "Cache Controller", "DMA Engine"],
                    "correct": [1],
                    "marks": 2.0,
                    "explanation": "The Arithmetic Logic Unit (ALU) executes integer math and bitwise/logical operations.",
                    "topic": "Architecture",
                },
                {
                    "prompt": "True or False: An operating system kernel manages hardware resources such as CPU scheduling and memory allocation.",
                    "question_type": "true_false",
                    "options": ["True", "False"],
                    "correct": [0],
                    "marks": 2.0,
                    "explanation": "The OS kernel mediates access to CPU, memory, and I/O devices across processes.",
                    "topic": "Operating Systems",
                },
            ],
        },
    ]

    inserted_any = False
    for spec in category_specs:
        exists = conn.execute(
            "SELECT id FROM quizzes WHERE category = ? AND status = 'published' LIMIT 1",
            (spec["category"],),
        ).fetchone()
        if exists:
            continue

        cur = conn.execute(
            """
            INSERT INTO quizzes
                (title, description, category, duration_minutes, pass_percentage, max_attempts,
                 status, available_from, available_until, result_release, results_released,
                 created_by, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, 0, 'published', NULL, NULL, 'immediate', 1, ?, ?, ?)
            """,
            (
                spec["title"],
                spec["description"],
                spec["category"],
                spec["duration_minutes"],
                spec["pass_percentage"],
                admin_id,
                now,
                now,
            ),
        )
        qz_id = cur.lastrowid
        for order, q in enumerate(spec["questions"], start=1):
            q_cur = conn.execute(
                """
                INSERT INTO questions
                    (prompt, question_type, options_json, correct_indices_json,
                     default_marks, negative_marks, explanation, topic, difficulty, created_by, created_at)
                VALUES (?, ?, ?, ?, ?, 0.0, ?, ?, 'easy', ?, ?)
                """,
                (
                    q["prompt"],
                    q["question_type"],
                    json.dumps(q["options"]),
                    json.dumps(q["correct"]),
                    q["marks"],
                    q["explanation"],
                    q["topic"],
                    admin_id,
                    now,
                ),
            )
            conn.execute(
                """
                INSERT INTO quiz_questions (quiz_id, question_id, sort_order, marks, negative_marks)
                VALUES (?, ?, ?, ?, 0.0)
                """,
                (qz_id, q_cur.lastrowid, order, q["marks"]),
            )
        inserted_any = True

    if inserted_any:
        conn.commit()
