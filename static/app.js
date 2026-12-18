/* QuizQuest — Educational Quiz & Score Management Platform */
(() => {
  "use strict";

  const appEl = document.getElementById("app");
  const modalRoot = document.getElementById("modal-root");
  const toastRoot = document.getElementById("toast-container");

  const FEATURED_CATEGORIES = [
    {
      name: "Programming",
      subtitle: "Python, Java, C",
      description: "Syntax, data structures, memory basics, and object-oriented programming.",
      icon: "code",
    },
    {
      name: "DBMS",
      subtitle: "SQL, Database Concepts",
      description: "Relational keys, SQL clauses, normalization, and ACID transactions.",
      icon: "db",
    },
    {
      name: "General Knowledge",
      subtitle: "Science, History & World",
      description: "Computing milestones, everyday science, geography, and general trivia.",
      icon: "globe",
    },
    {
      name: "Computer Fundamentals",
      subtitle: "Hardware, OS & Binary",
      description: "CPU architecture, memory hierarchy, binary systems, and OS basics.",
      icon: "cpu",
    },
  ];

  const state = {
    user: null,
    view: "home", // home | quizzes | about | auth | dashboard | history | runner | result | admin-overview | admin-quizzes | admin-quiz-detail | admin-bank | admin-results
    authTab: "login",
    pendingQuizStart: null,
    catalog: { quizzes: [], categories: [], platform_stats: {} },
    catalogCategory: "All",
    catalogSearch: "",
    dashboard: null,
    history: [],
    historySearch: "",
    quizSearch: "",
    quizFilter: "all",
    runner: null,
    resultData: null,
    adminOverview: null,
    adminQuizzes: [],
    adminQuizFilter: "",
    adminQuizSearch: "",
    adminQuizDetail: null,
    adminQuestions: [],
    bankSearch: "",
    bankType: "",
    adminAttempts: [],
    attemptSearch: "",
    attemptQuizId: "",
    attemptPassed: "",
  };

  function esc(str) {
    if (str === null || str === undefined) return "";
    return String(str)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function toast(msg, type = "info") {
    const el = document.createElement("div");
    el.className = `toast ${type}`;
    el.textContent = msg;
    toastRoot.appendChild(el);
    setTimeout(() => el.remove(), 3200);
  }

  async function api(path, opts = {}) {
    const config = {
      method: opts.method || "GET",
      headers: { ...(opts.headers || {}) },
      credentials: "same-origin",
    };
    if (opts.body !== undefined) {
      config.headers["Content-Type"] = "application/json";
      config.body = JSON.stringify(opts.body);
    }
    const res = await fetch(path, config);
    const text = await res.text();
    let data = {};
    try {
      data = text ? JSON.parse(text) : {};
    } catch {
      data = { error: text || "Unexpected server response" };
    }
    if (!res.ok) {
      const err = new Error(data.error || `Request failed (${res.status})`);
      err.status = res.status;
      throw err;
    }
    return data;
  }

  function formatDuration(seconds) {
    const s = Math.max(0, Number(seconds) || 0);
    const m = Math.floor(s / 60);
    const rem = s % 60;
    return `${String(m).padStart(2, "0")}:${String(rem).padStart(2, "0")}`;
  }

  function formatDate(iso) {
    if (!iso) return "—";
    try {
      const d = new Date(iso);
      return d.toLocaleString(undefined, {
        month: "short",
        day: "numeric",
        hour: "2-digit",
        minute: "2-digit",
      });
    } catch {
      return iso;
    }
  }

  function stopRunnerTimer() {
    if (state.runner && state.runner.timerId) {
      clearInterval(state.runner.timerId);
      state.runner.timerId = null;
    }
  }

  function closeModal() {
    modalRoot.innerHTML = "";
  }

  function showModal(title, bodyHtml) {
    modalRoot.innerHTML = `
      <div class="modal-backdrop" id="modal-backdrop">
        <div class="modal-card" role="dialog" aria-modal="true">
          <div class="modal-header">
            <h3>${esc(title)}</h3>
            <button class="btn btn-ghost btn-sm" id="modal-close-btn" aria-label="Close">✕</button>
          </div>
          ${bodyHtml}
        </div>
      </div>
    `;
    document.getElementById("modal-close-btn").onclick = closeModal;
    document.getElementById("modal-backdrop").onclick = (e) => {
      if (e.target.id === "modal-backdrop") closeModal();
    };
  }

  // -------------------------------------------------------------------------
  // Simple Crafted SVG Icons & Educational Illustration
  // -------------------------------------------------------------------------
  function brandLogoSvg() {
    return `
      <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
        <rect x="4" y="3" width="16" height="18" rx="3" />
        <path d="M8.5 11.5l2.5 2.5 4.5-5" stroke="#8fc1a9" />
        <line x1="8.5" y1="17" x2="15.5" y2="17" />
      </svg>
    `;
  }

  function categoryIconSvg(kind) {
    if (kind === "code") {
      return `<svg width="21" height="21" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><polyline points="16 18 22 12 16 6"/><polyline points="8 6 2 12 8 18"/><line x1="14" y1="4" x2="10" y2="20"/></svg>`;
    }
    if (kind === "db") {
      return `<svg width="21" height="21" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><ellipse cx="12" cy="5" rx="8" ry="3"/><path d="M4 5v14c0 1.66 3.58 3 8 3s8-1.34 8-3V5"/><path d="M4 12c0 1.66 3.58 3 8 3s8-1.34 8-3"/></svg>`;
    }
    if (kind === "globe") {
      return `<svg width="21" height="21" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="9"/><path d="M3.6 9h16.8"/><path d="M3.6 15h16.8"/><path d="M12 3a14.5 14.5 0 0 0 0 18"/><path d="M12 3a14.5 14.5 0 0 1 0 18"/></svg>`;
    }
    return `<svg width="21" height="21" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><rect x="6" y="6" width="12" height="12" rx="2"/><rect x="9" y="9" width="6" height="6"/><line x1="9" y1="2" x2="9" y2="6"/><line x1="15" y1="2" x2="15" y2="6"/><line x1="9" y1="18" x2="9" y2="22"/><line x1="15" y1="18" x2="15" y2="22"/><line x1="2" y1="9" x2="6" y2="9"/><line x1="2" y1="15" x2="6" y2="15"/><line x1="18" y1="9" x2="22" y2="9"/><line x1="18" y1="15" x2="22" y2="15"/></svg>`;
  }

  function heroIllustrationSvg() {
    return `
      <svg viewBox="0 0 420 290" style="width:100%;height:auto;display:block;" role="img" aria-label="Quiz sheet and score progress illustration">
        <!-- Warm desk surface -->
        <rect x="18" y="246" width="384" height="12" rx="6" fill="#dfd5c3" />
        <!-- Back card: score analytics sheet -->
        <rect x="206" y="28" width="176" height="196" rx="12" fill="#fffdf9" stroke="#cfc3ae" stroke-width="2" />
        <text x="224" y="56" font-size="12" font-weight="700" fill="#1b2a4a">Score Overview</text>
        <line x1="224" y1="68" x2="362" y2="68" stroke="#e2d9c8" stroke-width="1.5" />
        <!-- Mini bars -->
        <rect x="232" y="136" width="20" height="58" rx="4" fill="#c5d6cd" />
        <rect x="262" y="114" width="20" height="80" rx="4" fill="#4e7a66" />
        <rect x="292" y="124" width="20" height="70" rx="4" fill="#c5d6cd" />
        <rect x="322" y="92" width="20" height="102" rx="4" fill="#1b2a4a" />
        <line x1="224" y1="195" x2="362" y2="195" stroke="#cfc3ae" stroke-width="1.5" />
        <rect x="224" y="205" width="76" height="8" rx="4" fill="#e7efea" />
        <!-- Main quiz clipboard card -->
        <rect x="36" y="42" width="204" height="206" rx="14" fill="#fffdf9" stroke="#1b2a4a" stroke-width="2" />
        <rect x="98" y="31" width="80" height="20" rx="7" fill="#1b2a4a" />
        <circle cx="138" cy="41" r="3" fill="#faf7f2" />
        <text x="56" y="76" font-size="13" font-weight="700" fill="#1b2a4a">Quiz #04 · DBMS</text>
        <!-- Option rows -->
        <rect x="54" y="92" width="168" height="32" rx="7" fill="#e7efea" stroke="#4e7a66" stroke-width="1.5" />
        <circle cx="71" cy="108" r="8" fill="#4e7a66" />
        <path d="M67.5 108l2.5 2.5 4.5-4.5" fill="none" stroke="#fffdf9" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" />
        <rect x="88" y="104" width="110" height="8" rx="4" fill="#1b2a4a" />

        <rect x="54" y="134" width="168" height="32" rx="7" fill="#f7f4ed" stroke="#e2d9c8" stroke-width="1.5" />
        <circle cx="71" cy="150" r="8" fill="#fffdf9" stroke="#cfc3ae" stroke-width="1.5" />
        <rect x="88" y="146" width="94" height="8" rx="4" fill="#9aa5b5" />

        <rect x="54" y="176" width="168" height="32" rx="7" fill="#f7f4ed" stroke="#e2d9c8" stroke-width="1.5" />
        <circle cx="71" cy="192" r="8" fill="#fffdf9" stroke="#cfc3ae" stroke-width="1.5" />
        <rect x="88" y="188" width="118" height="8" rx="4" fill="#9aa5b5" />
        <!-- Progress bar inside quiz sheet -->
        <rect x="54" y="222" width="168" height="8" rx="4" fill="#eae2d3" />
        <rect x="54" y="222" width="122" height="8" rx="4" fill="#4e7a66" />
        <!-- Score badge -->
        <circle cx="348" cy="54" r="24" fill="#4e7a66" stroke="#fffdf9" stroke-width="3" />
        <text x="348" y="58" text-anchor="middle" font-size="12" font-weight="700" fill="#fffdf9">92%</text>
      </svg>
    `;
  }

  // -------------------------------------------------------------------------
  // Boot & Navigation
  // -------------------------------------------------------------------------
  async function boot() {
    try {
      const [meRes, catRes] = await Promise.allSettled([api("/api/auth/me"), api("/api/public/catalog")]);
      if (meRes.status === "fulfilled") {
        state.user = meRes.value.user;
      }
      if (catRes.status === "fulfilled") {
        state.catalog = catRes.value;
      }
    } catch {
      state.user = null;
    }
    state.view = "home";
    render();
  }

  async function refreshPublicCatalog() {
    try {
      state.catalog = await api("/api/public/catalog");
    } catch {
      // keep existing catalog on transient failure
    }
  }

  async function goToDashboard() {
    if (!state.user) {
      await navigate("auth");
      return;
    }
    if (state.user.role === "admin") {
      await navigate("admin-overview");
    } else {
      await navigate("dashboard");
    }
  }

  async function navigate(view, param = null) {
    const viewChanged = state.view !== view;
    if (state.view === "runner" && view !== "runner") {
      stopRunnerTimer();
      state.runner = null;
    }

    if (view === "dashboard" && !state.user) {
      view = "auth";
    }

    state.view = view;

    try {
      if (view === "home") {
        await refreshPublicCatalog();
      } else if (view === "quizzes") {
        await refreshPublicCatalog();
        if (state.user) {
          state.dashboard = await api("/api/learner/dashboard");
        }
      } else if (view === "about") {
        await refreshPublicCatalog();
      } else if (view === "dashboard") {
        state.dashboard = await api("/api/learner/dashboard");
      } else if (view === "history") {
        const q = encodeURIComponent(state.historySearch || "");
        const res = await api(`/api/learner/history?search=${q}`);
        state.history = res.attempts;
      } else if (view === "result" && param) {
        state.resultData = await api(`/api/attempts/${param}/result`);
      } else if (view === "admin-overview") {
        state.adminOverview = await api("/api/admin/overview");
      } else if (view === "admin-quizzes") {
        const res = await api(
          `/api/admin/quizzes?status=${encodeURIComponent(state.adminQuizFilter)}&search=${encodeURIComponent(state.adminQuizSearch)}`
        );
        state.adminQuizzes = res.quizzes;
      } else if (view === "admin-quiz-detail" && param) {
        state.adminQuizDetail = await api(`/api/admin/quizzes/${param}`);
      } else if (view === "admin-bank") {
        const res = await api(
          `/api/admin/questions?search=${encodeURIComponent(state.bankSearch)}&type=${encodeURIComponent(state.bankType)}`
        );
        state.adminQuestions = res.questions;
      } else if (view === "admin-results") {
        const [attRes, qRes] = await Promise.all([
          api(
            `/api/admin/attempts?quiz_id=${encodeURIComponent(state.attemptQuizId)}&search=${encodeURIComponent(
              state.attemptSearch
            )}&passed=${encodeURIComponent(state.attemptPassed)}`
          ),
          api("/api/admin/quizzes"),
        ]);
        state.adminAttempts = attRes.attempts;
        state.adminQuizzes = qRes.quizzes;
      }
    } catch (err) {
      toast(err.message, "error");
      if (err.status === 401) {
        state.user = null;
        state.view = "auth";
      }
    }
    render();
    if (viewChanged) window.scrollTo(0, 0);
  }

  // -------------------------------------------------------------------------
  // Navigation Bar & Footer
  // -------------------------------------------------------------------------
  function renderTopbar() {
    const u = state.user;
    const isDashActive =
      ["dashboard", "history", "result", "admin-overview", "admin-quizzes", "admin-quiz-detail", "admin-bank", "admin-results"].includes(
        state.view
      );

    let rightSide = `<button class="btn btn-primary btn-sm" id="topbar-signin-btn">Sign In</button>`;
    if (u) {
      const initials = u.full_name
        .split(/\s+/)
        .slice(0, 2)
        .map((p) => p[0] || "")
        .join("")
        .toUpperCase();
      rightSide = `
        <div class="user-menu">
          <div class="user-pill">
            <span class="avatar">${esc(initials)}</span>
            <span class="user-name">${esc(u.full_name)}</span>
            <span class="role-tag ${u.role === "admin" ? "admin" : ""}">${esc(u.role)}</span>
          </div>
          <button class="btn btn-secondary btn-sm" id="logout-btn">Sign Out</button>
        </div>
      `;
    }

    return `
      <header class="topbar">
        <div class="topbar-inner">
          <button type="button" class="brand" id="brand-home">
            <span class="brand-mark">${brandLogoSvg()}</span>
            <span>QuizQuest</span>
          </button>
          <nav class="nav-links" aria-label="Main navigation">
            <button class="nav-btn ${state.view === "home" ? "active" : ""}" data-nav="home">Home</button>
            <button class="nav-btn ${state.view === "quizzes" ? "active" : ""}" data-nav="quizzes">Quizzes</button>
            <button class="nav-btn ${state.view === "about" ? "active" : ""}" data-nav="about">About</button>
            <button class="nav-btn ${isDashActive ? "active" : ""}" id="nav-dashboard-btn">Dashboard</button>
          </nav>
          ${rightSide}
        </div>
      </header>
    `;
  }

  function renderAdminSubnav() {
    if (!state.user || state.user.role !== "admin") return "";
    const tabs = [
      { id: "admin-overview", label: "Overview" },
      { id: "admin-quizzes", label: "Manage Quizzes" },
      { id: "admin-bank", label: "Question Bank" },
      { id: "admin-results", label: "Score Records" },
      { id: "dashboard", label: "My Learner Progress" },
    ];
    return `
      <div class="pill-row" style="margin-bottom:20px;">
        ${tabs
          .map(
            (t) => `
          <button type="button" class="filter-pill ${
            state.view === t.id || (t.id === "admin-quizzes" && state.view === "admin-quiz-detail") ? "active" : ""
          }" data-nav="${t.id}">${t.label}</button>
        `
          )
          .join("")}
      </div>
    `;
  }

  function renderFooter() {
    return `
      <footer class="site-footer">
        <div class="footer-inner">
          <div class="footer-col">
            <div class="brand" style="margin-bottom:8px;">
              <span class="brand-mark">${brandLogoSvg()}</span>
              <span>QuizQuest</span>
            </div>
            <p class="section-sub" style="max-width:340px;">
              Online Quiz and Score Management System designed for clear assessments, automatic scoring, and transparent progress tracking.
            </p>
          </div>
          <div class="footer-col">
            <h4>Navigation</h4>
            <div class="footer-links">
              <button type="button" class="footer-link-btn" data-footer-nav="home">Home</button>
              <button type="button" class="footer-link-btn" data-footer-nav="quizzes">Explore Quizzes</button>
              <button type="button" class="footer-link-btn" data-footer-nav="about">About QuizQuest</button>
              <button type="button" class="footer-link-btn" id="footer-dash-btn">Dashboard</button>
            </div>
          </div>
          <div class="footer-col">
            <h4>Subject Categories</h4>
            <div class="footer-links">
              ${FEATURED_CATEGORIES.map(
                (c) =>
                  `<button type="button" class="footer-link-btn" data-footer-cat="${esc(c.name)}">${esc(c.name)}</button>`
              ).join("")}
            </div>
          </div>
        </div>
        <div class="footer-bottom">
          <span>QuizQuest · Online Quiz &amp; Score Management System</span>
          <span>Built with Python, SQLite &amp; Vanilla Web Standards</span>
        </div>
      </footer>
    `;
  }

  // -------------------------------------------------------------------------
  // Homepage
  // -------------------------------------------------------------------------
  function renderHome() {
    const quizzes = state.catalog.quizzes || [];
    const catStats = new Map((state.catalog.categories || []).map((c) => [c.category, c]));
    const pStats = state.catalog.platform_stats || {};
    const recentQuizzes = quizzes.slice(0, 6);

    const categoryCardsHtml = FEATURED_CATEGORIES.map((cat) => {
      const info = catStats.get(cat.name) || { quiz_count: 0, question_count: 0 };
      return `
        <button type="button" class="category-card" data-open-cat="${esc(cat.name)}">
          <div>
            <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:12px;">
              <span class="category-icon">${categoryIconSvg(cat.icon)}</span>
              <span class="badge badge-neutral">${info.quiz_count} quiz${info.quiz_count === 1 ? "" : "zes"}</span>
            </div>
            <h3>${esc(cat.name)}</h3>
            <p class="category-topics" style="font-weight:600;color:var(--navy);margin-bottom:4px;">${esc(cat.subtitle)}</p>
            <p class="category-topics">${esc(cat.description)}</p>
          </div>
          <div class="category-foot">
            <span>${info.question_count} questions ready</span>
            <span>Browse →</span>
          </div>
        </button>
      `;
    }).join("");

    const recentCardsHtml = recentQuizzes.length
      ? recentQuizzes
          .map(
            (q) => `
          <article class="quiz-card">
            <div>
              <div style="display:flex;align-items:center;justify-content:space-between;gap:8px;flex-wrap:wrap;">
                <span class="badge badge-primary">${esc(q.category)}</span>
                <span class="badge badge-neutral">${q.duration_minutes} min</span>
              </div>
              <h3>${esc(q.title)}</h3>
              <p class="quiz-desc">${esc(q.description || "Objective quiz with automatic score calculation.")}</p>
            </div>
            <div>
              <div class="meta-row" style="margin-bottom:12px;">
                <span>${q.question_count} Questions</span>
                <span>${q.total_marks} Marks</span>
                <span>Pass ${q.pass_percentage}%</span>
              </div>
              <div class="card-footer">
                <span style="font-size:0.8rem;color:var(--text-subtle);">${
                  q.result_release === "immediate" ? "Instant review" : "Auto-scored"
                }</span>
                <button class="btn btn-primary btn-sm" data-home-start="${q.id}">Start Quiz</button>
              </div>
            </div>
          </article>
        `
          )
          .join("")
      : `<div class="card empty-state" style="grid-column:1/-1;">No published quizzes yet.</div>`;

    appEl.innerHTML = `
      <div class="site-shell">
        ${renderTopbar()}
        <main>
          <section class="home-hero-wrap">
            <div class="home-hero">
              <div>
                <span class="hero-eyebrow">QuizQuest Educational Platform</span>
                <h1 class="hero-heading">Ready to test what you know?</h1>
                <p class="hero-copy">
                  QuizQuest brings structured quizzes, instant objective evaluation, and clear score history together in one calm workspace—helping learners track progress and educators manage assessments without paper registers.
                </p>
                <div class="hero-actions">
                  <button class="btn btn-primary btn-lg" id="hero-explore-btn">Explore Quizzes</button>
                  <button class="btn btn-secondary btn-lg" id="hero-dash-btn">${
                    state.user ? "Open My Dashboard" : "Sign In / Demo"
                  }</button>
                </div>
                <div class="hero-meta-strip">
                  <span><strong>${pStats.published_quizzes ?? quizzes.length}</strong> Published Quizzes</span>
                  <span><strong>${pStats.total_questions ?? 0}</strong> Question Bank Items</span>
                  <span><strong>${pStats.total_attempts ?? 0}</strong> Recorded Attempts</span>
                </div>
              </div>
              <div class="hero-illustration">
                ${heroIllustrationSvg()}
              </div>
            </div>
          </section>

          <section class="section-band">
            <div class="section-band-inner">
              <div class="section-head">
                <div>
                  <h2 class="section-title">Browse by Subject Category</h2>
                  <p class="section-sub">Pick a core subject area to practice topic-focused multiple-choice quizzes.</p>
                </div>
                <button class="btn btn-secondary btn-sm" id="home-all-cats-btn">View All Quizzes</button>
              </div>
              <div class="category-grid">${categoryCardsHtml}</div>
            </div>
          </section>

          <section class="container">
            <div class="section-head">
              <div>
                <h2 class="section-title">Recently Added Quizzes</h2>
                <p class="section-sub">Jump directly into an available assessment and review your score immediately after submission.</p>
              </div>
              <button class="btn btn-ghost btn-sm" id="home-see-more-btn">See All (${quizzes.length}) →</button>
            </div>
            <div class="quiz-grid">${recentCardsHtml}</div>
          </section>
        </main>
        ${renderFooter()}
      </div>
    `;

    bindCommonChrome();
    document.getElementById("hero-explore-btn").onclick = () => {
      state.catalogCategory = "All";
      navigate("quizzes");
    };
    document.getElementById("hero-dash-btn").onclick = () => goToDashboard();
    document.getElementById("home-all-cats-btn").onclick = () => {
      state.catalogCategory = "All";
      navigate("quizzes");
    };
    document.getElementById("home-see-more-btn").onclick = () => {
      state.catalogCategory = "All";
      navigate("quizzes");
    };
    appEl.querySelectorAll("[data-open-cat]").forEach((btn) => {
      btn.onclick = () => {
        state.catalogCategory = btn.dataset.openCat;
        navigate("quizzes");
      };
    });
    appEl.querySelectorAll("[data-home-start]").forEach((btn) => {
      btn.onclick = () => handleStartOrPromptLogin(Number(btn.dataset.homeStart));
    });
  }

  // -------------------------------------------------------------------------
  // Public / Authenticated Quizzes Catalog Page
  // -------------------------------------------------------------------------
  function renderQuizzesCatalog() {
    const publicQuizzes = state.catalog.quizzes || [];
    const learnerMap = new Map(
      ((state.user && state.dashboard?.quizzes) || []).map((q) => [q.id, q])
    );

    const allCats = ["All"];
    FEATURED_CATEGORIES.forEach((c) => {
      if (!allCats.includes(c.name)) allCats.push(c.name);
    });
    publicQuizzes.forEach((q) => {
      if (q.category && !allCats.includes(q.category)) allCats.push(q.category);
    });

    const search = state.catalogSearch.toLowerCase();
    const filtered = publicQuizzes.filter((q) => {
      const matchCat = state.catalogCategory === "All" || q.category === state.catalogCategory;
      const matchSearch =
        !search ||
        q.title.toLowerCase().includes(search) ||
        q.category.toLowerCase().includes(search) ||
        q.description.toLowerCase().includes(search);
      return matchCat && matchSearch;
    });

    const cardsHtml = filtered.length
      ? filtered
          .map((q) => {
            const lq = learnerMap.get(q.id);
            let statusBadge = `<span class="badge badge-neutral">${q.duration_minutes} min</span>`;
            if (lq?.learner_status === "in_progress") {
              statusBadge = `<span class="badge badge-warning">In Progress</span>`;
            } else if (lq?.learner_status === "completed") {
              statusBadge =
                lq.best_percentage !== null
                  ? `<span class="badge badge-success">Best: ${lq.best_percentage}%</span>`
                  : `<span class="badge badge-primary">Submitted</span>`;
            }

            let actionBtn = `<button class="btn btn-primary btn-sm" data-cat-start="${q.id}">Start Quiz</button>`;
            if (lq) {
              if (!lq.is_open) {
                actionBtn = `<button class="btn btn-secondary btn-sm" disabled>${esc(lq.availability_state)}</button>`;
              } else if (lq.in_progress_attempt_id) {
                actionBtn = `<button class="btn btn-primary btn-sm" data-cat-start="${q.id}">Resume</button>`;
              } else if (lq.attempts_exhausted) {
                actionBtn = `<button class="btn btn-secondary btn-sm" data-view-result="${lq.last_attempt_id}">View Result</button>`;
              } else if (lq.attempts_used > 0) {
                actionBtn = `
                  <div style="display:flex;gap:6px;">
                    <button class="btn btn-secondary btn-sm" data-view-result="${lq.last_attempt_id}">Result</button>
                    <button class="btn btn-primary btn-sm" data-cat-start="${q.id}">Retake</button>
                  </div>`;
              }
            }

            return `
              <article class="quiz-card">
                <div>
                  <div style="display:flex;align-items:center;justify-content:space-between;gap:8px;flex-wrap:wrap;">
                    <span class="badge badge-primary">${esc(q.category)}</span>
                    ${statusBadge}
                  </div>
                  <h3>${esc(q.title)}</h3>
                  <p class="quiz-desc">${esc(q.description || "Objective assessment with automated grading.")}</p>
                </div>
                <div>
                  <div class="meta-row" style="margin-bottom:12px;">
                    <span>${q.duration_minutes} min</span>
                    <span>${q.question_count} Qs (${q.total_marks} marks)</span>
                    <span>Pass ${q.pass_percentage}%</span>
                  </div>
                  <div class="card-footer">
                    <span style="font-size:0.8rem;color:var(--text-subtle);">${
                      q.max_attempts > 0 ? `Max ${q.max_attempts} attempts` : "Unlimited attempts"
                    }</span>
                    ${actionBtn}
                  </div>
                </div>
              </article>
            `;
          })
          .join("")
      : `<div class="card empty-state" style="grid-column:1/-1;">No quizzes match this category or search term.</div>`;

    appEl.innerHTML = `
      <div class="site-shell">
        ${renderTopbar()}
        <main class="container">
          <div class="page-header">
            <div>
              <h1 class="page-title">Explore Quizzes</h1>
              <p class="page-subtitle">Choose a subject category or search for an assessment to begin.</p>
            </div>
            <input class="input search-input" id="cat-search-input" placeholder="Search quizzes or topics..." value="${esc(
              state.catalogSearch
            )}" />
          </div>

          <div class="pill-row">
            ${allCats
              .map(
                (cat) => `
              <button type="button" class="filter-pill ${
                state.catalogCategory === cat ? "active" : ""
              }" data-pick-cat="${esc(cat)}">${esc(cat)}</button>
            `
              )
              .join("")}
          </div>

          <div class="quiz-grid">${cardsHtml}</div>
        </main>
        ${renderFooter()}
      </div>
    `;

    bindCommonChrome();
    document.getElementById("cat-search-input").oninput = (e) => {
      state.catalogSearch = e.target.value;
      renderQuizzesCatalog();
      const inp = document.getElementById("cat-search-input");
      inp.focus();
      inp.setSelectionRange(inp.value.length, inp.value.length);
    };
    appEl.querySelectorAll("[data-pick-cat]").forEach((b) => {
      b.onclick = () => {
        state.catalogCategory = b.dataset.pickCat;
        renderQuizzesCatalog();
      };
    });
    appEl.querySelectorAll("[data-cat-start]").forEach((b) => {
      b.onclick = () => handleStartOrPromptLogin(Number(b.dataset.catStart));
    });
    appEl.querySelectorAll("[data-view-result]").forEach((b) => {
      b.onclick = () => navigate("result", Number(b.dataset.viewResult));
    });
  }

  // -------------------------------------------------------------------------
  // About Page
  // -------------------------------------------------------------------------
  function renderAbout() {
    const pStats = state.catalog.platform_stats || {};
    appEl.innerHTML = `
      <div class="site-shell">
        ${renderTopbar()}
        <main class="container">
          <div class="card" style="margin-bottom:20px;">
            <span class="hero-eyebrow">About QuizQuest</span>
            <h1 class="page-title" style="margin-bottom:8px;">Built to replace manual quiz sheets &amp; scattered spreadsheets.</h1>
            <p class="page-subtitle" style="max-width:740px;">
              QuizQuest is a centralized Online Quiz and Score Management System that connects quiz authoring, timed participation, objective evaluation, and score reporting inside one fast, browser-based platform.
            </p>
          </div>

          <div class="about-grid">
            <div class="card-beige">
              <h3 style="margin-top:0;">Why QuizQuest?</h3>
              <p class="section-sub">
                Manual checking takes time and creates inconsistent records across notebooks and separate files. QuizQuest stores reusable questions once and applies consistent marking rules to every submission.
              </p>
            </div>
            <div class="card-beige">
              <h3 style="margin-top:0;">For Learners</h3>
              <p class="section-sub">
                Track completion progress, view score progression charts, resume in-progress attempts safely, and inspect immediate feedback when enabled.
              </p>
            </div>
            <div class="card-beige">
              <h3 style="margin-top:0;">For Administrators</h3>
              <p class="section-sub">
                Manage a reusable Question Bank, control quiz publishing and result release modes, review learner participation, and export CSV score reports.
              </p>
            </div>
          </div>

          <div class="card" style="margin-top:20px;display:flex;flex-wrap:wrap;justify-content:space-between;align-items:center;gap:16px;">
            <div>
              <strong>Platform Snapshot</strong>
              <div class="section-sub">${pStats.published_quizzes ?? 0} published quizzes · ${
      pStats.total_questions ?? 0
    } reusable questions · ${pStats.total_attempts ?? 0} scored submissions</div>
            </div>
            <div style="display:flex;gap:10px;">
              <button class="btn btn-primary" id="about-explore-btn">Explore Quizzes</button>
              <button class="btn btn-secondary" id="about-dash-btn">Open Dashboard</button>
            </div>
          </div>
        </main>
        ${renderFooter()}
      </div>
    `;

    bindCommonChrome();
    document.getElementById("about-explore-btn").onclick = () => navigate("quizzes");
    document.getElementById("about-dash-btn").onclick = () => goToDashboard();
  }

  // -------------------------------------------------------------------------
  // Prompt Login if Visitor Clicks Start Quiz
  // -------------------------------------------------------------------------
  function handleStartOrPromptLogin(quizId) {
    if (state.user) {
      launchQuizAttempt(quizId);
      return;
    }
    state.pendingQuizStart = quizId;
    showModal(
      "Sign In to Start Quiz",
      `
      <p style="margin-top:0;color:var(--text-muted);font-size:0.92rem;">
        Sign in or use a demo account so QuizQuest can save your answers and record your score.
      </p>
      <form id="quick-login-form" class="form-grid" style="grid-template-columns:1fr;margin-bottom:14px;">
        <div class="form-field">
          <label class="form-label">Email</label>
          <input class="input" name="email" type="email" required placeholder="you@example.com" />
        </div>
        <div class="form-field">
          <label class="form-label">Password</label>
          <input class="input" name="password" type="password" required minlength="6" placeholder="Password" />
        </div>
        <div id="ql-err" style="color:var(--danger);font-size:0.85rem;"></div>
        <button class="btn btn-primary" type="submit">Sign In &amp; Start Quiz</button>
      </form>
      <div class="demo-box" style="margin-top:10px;padding-top:12px;">
        <div class="demo-box-title">Or Try Instantly</div>
        <div style="display:flex;gap:8px;flex-wrap:wrap;">
          <button class="btn btn-secondary btn-sm" id="ql-demo-learner" type="button">Demo Learner (Alex)</button>
          <button class="btn btn-ghost btn-sm" id="ql-go-register" type="button">Create New Account</button>
        </div>
      </div>
    `
    );

    const finishLogin = async (email, password) => {
      const res = await api("/api/auth/login", { method: "POST", body: { email, password } });
      state.user = res.user;
      closeModal();
      const targetQuiz = state.pendingQuizStart;
      state.pendingQuizStart = null;
      if (targetQuiz) {
        await launchQuizAttempt(targetQuiz);
      } else {
        await goToDashboard();
      }
    };

    document.getElementById("quick-login-form").onsubmit = async (e) => {
      e.preventDefault();
      const fd = new FormData(e.target);
      try {
        await finishLogin(fd.get("email"), fd.get("password"));
      } catch (err) {
        document.getElementById("ql-err").textContent = err.message;
      }
    };
    document.getElementById("ql-demo-learner").onclick = async () => {
      try {
        await finishLogin("alex@quizquest.local", "Learner@123");
      } catch (err) {
        toast(err.message, "error");
      }
    };
    document.getElementById("ql-go-register").onclick = () => {
      closeModal();
      state.authTab = "register";
      navigate("auth");
    };
  }

  // -------------------------------------------------------------------------
  // Auth View
  // -------------------------------------------------------------------------
  function renderAuth() {
    const isLogin = state.authTab === "login";
    appEl.innerHTML = `
      <div class="site-shell">
        ${renderTopbar()}
        <main class="auth-shell">
          <section class="auth-hero">
            <span class="hero-eyebrow">Learner &amp; Admin Access</span>
            <h1>Sign in to track your scores and quiz progress.</h1>
            <p>
              Access your personal dashboard, resume saved quiz attempts, or manage quizzes and question banks as an administrator.
            </p>
            <div class="feature-list">
              <div class="feature-item">
                <span class="feature-dot">1</span>
                <div>
                  <strong>Real-time Attempt Progress</strong>
                  <div class="page-subtitle">Live countdown timer, question navigator palette, and auto-saved answers.</div>
                </div>
              </div>
              <div class="feature-item">
                <span class="feature-dot">2</span>
                <div>
                  <strong>Automated Objective Scoring</strong>
                  <div class="page-subtitle">Consistent marking rules with instant results, percentage trends, and pass/fail status.</div>
                </div>
              </div>
              <div class="feature-item">
                <span class="feature-dot">3</span>
                <div>
                  <strong>Centralized Question Bank &amp; CSV Export</strong>
                  <div class="page-subtitle">Create reusable questions, control result release, and export clean score records.</div>
                </div>
              </div>
            </div>
          </section>

          <section class="auth-card">
            <div class="tab-switch">
              <button type="button" class="${isLogin ? "active" : ""}" id="tab-login">Sign In</button>
              <button type="button" class="${!isLogin ? "active" : ""}" id="tab-register">Create Account</button>
            </div>

            <form id="auth-form" class="form-grid" style="grid-template-columns:1fr;">
              ${
                !isLogin
                  ? `
                <div class="form-field">
                  <label class="form-label" for="auth-name">Full Name</label>
                  <input class="input" id="auth-name" name="full_name" placeholder="e.g. Jordan Taylor" required minlength="2" />
                </div>`
                  : ""
              }
              <div class="form-field">
                <label class="form-label" for="auth-email">Email Address</label>
                <input class="input" id="auth-email" name="email" type="email" placeholder="you@example.com" required />
              </div>
              <div class="form-field">
                <label class="form-label" for="auth-pass">Password</label>
                <input class="input" id="auth-pass" name="password" type="password" placeholder="${
                  isLogin ? "Enter your password" : "At least 6 characters"
                }" required minlength="6" />
              </div>
              <div id="auth-error" style="color:var(--danger);font-size:0.86rem;min-height:18px;"></div>
              <button class="btn btn-primary" type="submit" id="auth-submit-btn">
                ${isLogin ? "Sign In to QuizQuest" : "Create Learner Account"}
              </button>
            </form>

            <div class="demo-box">
              <div class="demo-box-title">Quick Demo Access</div>
              <div style="display:flex;gap:8px;flex-wrap:wrap;">
                <button class="btn btn-secondary btn-sm" id="demo-learner-btn" type="button">Demo Learner (Alex)</button>
                <button class="btn btn-secondary btn-sm" id="demo-admin-btn" type="button">Demo Admin (Dr. Maya)</button>
              </div>
            </div>
          </section>
        </main>
        ${renderFooter()}
      </div>
    `;

    bindCommonChrome();
    document.getElementById("tab-login").onclick = () => {
      state.authTab = "login";
      renderAuth();
    };
    document.getElementById("tab-register").onclick = () => {
      state.authTab = "register";
      renderAuth();
    };

    document.getElementById("auth-form").onsubmit = async (e) => {
      e.preventDefault();
      const errEl = document.getElementById("auth-error");
      const btn = document.getElementById("auth-submit-btn");
      errEl.textContent = "";
      btn.disabled = true;

      const fd = new FormData(e.target);
      try {
        if (isLogin) {
          const res = await api("/api/auth/login", {
            method: "POST",
            body: { email: fd.get("email"), password: fd.get("password") },
          });
          state.user = res.user;
          toast(`Welcome back, ${res.user.full_name}!`, "success");
        } else {
          const res = await api("/api/auth/register", {
            method: "POST",
            body: {
              full_name: fd.get("full_name"),
              email: fd.get("email"),
              password: fd.get("password"),
            },
          });
          state.user = res.user;
          toast("Account created!", "success");
        }
        await goToDashboard();
      } catch (err) {
        errEl.textContent = err.message;
        btn.disabled = false;
      }
    };

    const quickLogin = async (email, password) => {
      try {
        const res = await api("/api/auth/login", { method: "POST", body: { email, password } });
        state.user = res.user;
        toast(`Signed in as ${res.user.full_name}`, "success");
        await goToDashboard();
      } catch (err) {
        toast(err.message, "error");
      }
    };
    document.getElementById("demo-learner-btn").onclick = () => quickLogin("alex@quizquest.local", "Learner@123");
    document.getElementById("demo-admin-btn").onclick = () => quickLogin("admin@quizquest.local", "Admin@123");
  }

  // -------------------------------------------------------------------------
  // Learner Dashboard & Progress Charts
  // -------------------------------------------------------------------------
  function renderScoreTrendSvg(trend) {
    if (!trend || trend.length === 0) {
      return `<div class="empty-state" style="padding:20px;">Complete your first quiz to see your score progression chart here.</div>`;
    }
    const width = 460;
    const height = 148;
    const padL = 32;
    const padR = 12;
    const padT = 14;
    const padB = 26;
    const plotW = width - padL - padR;
    const plotH = height - padT - padB;
    const barGap = 8;
    const count = trend.length;
    const barW = Math.min(36, Math.max(14, (plotW - barGap * (count - 1)) / count));
    const totalBarsW = count * barW + (count - 1) * barGap;
    const startX = padL + (plotW - totalBarsW) / 2;

    const bars = trend
      .map((item, i) => {
        const x = startX + i * (barW + barGap);
        const h = Math.max(4, (item.percentage / 100) * plotH);
        const y = padT + (plotH - h);
        const color = item.passed ? "#4e7a66" : "#9a6720";
        return `
          <g>
            <title>${esc(item.quiz_title)}: ${item.percentage}% (${item.earned_marks}/${item.total_marks})</title>
            <rect x="${x.toFixed(1)}" y="${y.toFixed(1)}" width="${barW.toFixed(1)}" height="${h.toFixed(1)}" rx="5" fill="${color}" />
            <text x="${(x + barW / 2).toFixed(1)}" y="${Math.max(10, y - 4).toFixed(1)}" text-anchor="middle" font-size="10" font-weight="700" fill="#1b2a4a">${Math.round(
          item.percentage
        )}%</text>
            <text x="${(x + barW / 2).toFixed(1)}" y="${height - 8}" text-anchor="middle" font-size="10" fill="#6e7a8c">#${i + 1}</text>
          </g>
        `;
      })
      .join("");

    return `
      <svg viewBox="0 0 ${width} ${height}" style="width:100%;height:auto;display:block;" role="img" aria-label="Score progression chart">
        <line x1="${padL}" y1="${padT}" x2="${width - padR}" y2="${padT}" stroke="#e2d9c8" stroke-dasharray="3 3" />
        <line x1="${padL}" y1="${padT + plotH / 2}" x2="${width - padR}" y2="${padT + plotH / 2}" stroke="#e2d9c8" stroke-dasharray="3 3" />
        <line x1="${padL}" y1="${padT + plotH}" x2="${width - padR}" y2="${padT + plotH}" stroke="#cfc3ae" />
        <text x="4" y="${padT + 4}" font-size="10" fill="#6e7a8c">100%</text>
        <text x="8" y="${padT + plotH / 2 + 4}" font-size="10" fill="#6e7a8c">50%</text>
        <text x="14" y="${padT + plotH + 3}" font-size="10" fill="#6e7a8c">0%</text>
        ${bars}
      </svg>
    `;
  }

  function renderLearnerDashboard() {
    const data = state.dashboard || { stats: {}, score_trend: [], quizzes: [] };
    const s = data.stats;
    const search = state.quizSearch.toLowerCase();
    const filtered = (data.quizzes || []).filter((q) => {
      const matchText =
        !search ||
        q.title.toLowerCase().includes(search) ||
        q.category.toLowerCase().includes(search) ||
        q.description.toLowerCase().includes(search);
      const matchStatus = state.quizFilter === "all" || q.learner_status === state.quizFilter;
      return matchText && matchStatus;
    });

    const cardsHtml = filtered.length
      ? filtered
          .map((q) => {
            let statusBadge = `<span class="badge badge-neutral">Not Started</span>`;
            if (q.learner_status === "in_progress") {
              statusBadge = `<span class="badge badge-warning">In Progress</span>`;
            } else if (q.learner_status === "completed") {
              statusBadge =
                q.best_percentage !== null
                  ? `<span class="badge badge-success">Best: ${q.best_percentage}% (${esc(q.best_score_label)})</span>`
                  : `<span class="badge badge-teal">Submitted (Pending Release)</span>`;
            }

            let actionBtn = "";
            if (!q.is_open) {
              actionBtn = `<button class="btn btn-secondary btn-sm" disabled>${esc(
                q.availability_state === "upcoming" ? "Opens Later" : "Closed"
              )}</button>`;
            } else if (q.in_progress_attempt_id) {
              actionBtn = `<button class="btn btn-teal btn-sm" data-start-quiz="${q.id}">Resume Attempt</button>`;
            } else if (q.attempts_exhausted) {
              actionBtn = `<button class="btn btn-secondary btn-sm" data-view-result="${q.last_attempt_id}">View Result</button>`;
            } else if (q.attempts_used > 0) {
              actionBtn = `
                <div style="display:flex;gap:6px;">
                  <button class="btn btn-secondary btn-sm" data-view-result="${q.last_attempt_id}">Result</button>
                  <button class="btn btn-primary btn-sm" data-start-quiz="${q.id}">Retake</button>
                </div>`;
            } else {
              actionBtn = `<button class="btn btn-primary btn-sm" data-start-quiz="${q.id}">Start Quiz</button>`;
            }

            const attemptLimit = q.max_attempts > 0 ? `${q.attempts_used}/${q.max_attempts} attempts` : `${q.attempts_used} attempts`;

            return `
              <article class="quiz-card">
                <div>
                  <div style="display:flex;align-items:center;justify-content:space-between;gap:8px;flex-wrap:wrap;">
                    <span class="badge badge-primary">${esc(q.category)}</span>
                    ${statusBadge}
                  </div>
                  <h3>${esc(q.title)}</h3>
                  <p class="quiz-desc">${esc(q.description || "Objective assessment with automated scoring.")}</p>
                </div>
                <div>
                  <div class="meta-row" style="margin-bottom:12px;">
                    <span>${q.duration_minutes} min</span>
                    <span>${q.question_count} Qs (${q.total_marks} marks)</span>
                    <span>Pass ${q.pass_percentage}%</span>
                  </div>
                  <div class="card-footer">
                    <span style="font-size:0.8rem;color:var(--text-subtle);">${attemptLimit}</span>
                    ${actionBtn}
                  </div>
                </div>
              </article>
            `;
          })
          .join("")
      : `<div class="card empty-state" style="grid-column:1/-1;">No quizzes match your current filter.</div>`;

    appEl.innerHTML = `
      <div class="site-shell">
        ${renderTopbar()}
        <main class="container">
          ${renderAdminSubnav()}
          <div class="page-header">
            <div>
              <h1 class="page-title">Welcome back, ${esc(state.user.full_name)}</h1>
              <p class="page-subtitle">Track your quiz completion progress, monitor scores, and launch available assessments.</p>
            </div>
            <button class="btn btn-secondary" id="goto-history-btn">View Full Score History</button>
          </div>

          <section class="kpi-grid">
            <div class="kpi-card">
              <div class="kpi-label">Quizzes Completed</div>
              <div class="kpi-value">${s.quizzes_completed ?? 0} <span style="font-size:1rem;color:var(--text-subtle);">/ ${
      s.quizzes_available ?? 0
    }</span></div>
              <div class="kpi-sub">${s.completion_rate ?? 0}% overall completion</div>
            </div>
            <div class="kpi-card">
              <div class="kpi-label">Average Score</div>
              <div class="kpi-value">${s.avg_percentage ?? 0}%</div>
              <div class="kpi-sub">${s.passed_attempts ?? 0} of ${s.total_attempts ?? 0} attempts passed</div>
            </div>
            <div class="kpi-card">
              <div class="kpi-label">Best Score</div>
              <div class="kpi-value" style="color:var(--success);">${s.best_percentage ?? 0}%</div>
              <div class="kpi-sub">Personal peak performance</div>
            </div>
            <div class="kpi-card">
              <div class="kpi-label">Total Marks Earned</div>
              <div class="kpi-value">${s.total_marks_earned ?? 0}</div>
              <div class="kpi-sub">Across released submissions</div>
            </div>
          </section>

          <section class="progress-banner">
            <div class="card">
              <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:10px;">
                <strong>Overall Quiz Progress</strong>
                <span class="badge badge-primary">${s.completion_rate ?? 0}% Complete</span>
              </div>
              <div class="progress-track" style="margin-bottom:12px;">
                <div class="progress-fill" style="width:${Math.min(100, s.completion_rate ?? 0)}%;"></div>
              </div>
              <p class="page-subtitle" style="margin-bottom:14px;">
                You have completed <strong>${s.quizzes_completed ?? 0}</strong> of <strong>${
      s.quizzes_available ?? 0
    }</strong> published quizzes with <strong>${s.total_attempts ?? 0}</strong> total submissions.
              </p>
              <div style="display:flex;gap:8px;flex-wrap:wrap;">
                ${(data.score_trend || [])
                  .slice(-3)
                  .reverse()
                  .map(
                    (t) => `
                  <button class="btn btn-secondary btn-sm" data-view-result="${t.attempt_id}">
                    ${esc(t.quiz_title.slice(0, 22))}${t.quiz_title.length > 22 ? "…" : ""} · <strong>${t.percentage}%</strong>
                  </button>`
                  )
                  .join("")}
              </div>
            </div>
            <div class="card">
              <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:8px;">
                <strong>Recent Score Progression</strong>
                <span style="font-size:0.78rem;color:var(--text-subtle);">Hover bars for details</span>
              </div>
              ${renderScoreTrendSvg(data.score_trend)}
            </div>
          </section>

          <section>
            <div class="toolbar">
              <h2 style="margin:0;font-size:1.2rem;">Available Quizzes</h2>
              <div class="filter-group">
                <input class="input search-input" id="quiz-search-input" placeholder="Search quizzes or topics..." value="${esc(
                  state.quizSearch
                )}" />
                <select class="select" id="quiz-status-filter" style="width:auto;">
                  <option value="all" ${state.quizFilter === "all" ? "selected" : ""}>All Statuses</option>
                  <option value="not_started" ${state.quizFilter === "not_started" ? "selected" : ""}>Not Started</option>
                  <option value="in_progress" ${state.quizFilter === "in_progress" ? "selected" : ""}>In Progress</option>
                  <option value="completed" ${state.quizFilter === "completed" ? "selected" : ""}>Completed</option>
                </select>
              </div>
            </div>
            <div class="quiz-grid">${cardsHtml}</div>
          </section>
        </main>
        ${renderFooter()}
      </div>
    `;

    bindCommonChrome();
    document.getElementById("goto-history-btn").onclick = () => navigate("history");
    document.getElementById("quiz-search-input").oninput = (e) => {
      state.quizSearch = e.target.value;
      renderLearnerDashboard();
      const inp = document.getElementById("quiz-search-input");
      inp.focus();
      inp.setSelectionRange(inp.value.length, inp.value.length);
    };
    document.getElementById("quiz-status-filter").onchange = (e) => {
      state.quizFilter = e.target.value;
      renderLearnerDashboard();
    };
    appEl.querySelectorAll("[data-start-quiz]").forEach((btn) => {
      btn.onclick = () => launchQuizAttempt(Number(btn.dataset.startQuiz));
    });
    appEl.querySelectorAll("[data-view-result]").forEach((btn) => {
      btn.onclick = () => navigate("result", Number(btn.dataset.viewResult));
    });
  }

  // -------------------------------------------------------------------------
  // Learner Quiz Runner
  // -------------------------------------------------------------------------
  async function launchQuizAttempt(quizId) {
    try {
      const payload = await api(`/api/quizzes/${quizId}/start`, { method: "POST" });
      stopRunnerTimer();
      state.runner = {
        attempt: payload.attempt,
        quiz: payload.quiz,
        questions: payload.questions,
        currentIdx: 0,
        remainingSeconds: payload.attempt.remaining_seconds,
        timerId: null,
        saveState: "All answers saved",
      };
      state.view = "runner";
      state.runner.timerId = setInterval(() => {
        if (!state.runner) return;
        state.runner.remainingSeconds = Math.max(0, state.runner.remainingSeconds - 1);
        const timerEl = document.getElementById("runner-timer");
        if (timerEl) {
          timerEl.textContent = `⏱ ${formatDuration(state.runner.remainingSeconds)}`;
          timerEl.className = `timer-pill ${
            state.runner.remainingSeconds <= 30 ? "danger" : state.runner.remainingSeconds <= 120 ? "warn" : ""
          }`;
        }
        if (state.runner.remainingSeconds === 0 && state.runner.attempt.duration_minutes > 0) {
          stopRunnerTimer();
          toast("Time is up! Submitting your answers...", "info");
          submitCurrentAttempt(true);
        }
      }, 1000);
      render();
      window.scrollTo(0, 0);
    } catch (err) {
      toast(err.message, "error");
    }
  }

  async function persistQuestionAnswer(question) {
    if (!state.runner) return;
    const statusEl = document.getElementById("save-indicator");
    if (statusEl) statusEl.textContent = "Saving...";
    try {
      await api(`/api/attempts/${state.runner.attempt.id}/answer`, {
        method: "PUT",
        body: {
          question_id: question.question_id,
          selected_indices: question.selected_indices,
          flagged: question.flagged,
        },
      });
      if (statusEl) statusEl.textContent = "✓ Saved";
    } catch (err) {
      if (statusEl) statusEl.textContent = "Save failed";
      toast(err.message, "error");
    }
  }

  async function submitCurrentAttempt(auto = false) {
    if (!state.runner) return;
    const attemptId = state.runner.attempt.id;
    stopRunnerTimer();
    try {
      const res = await api(`/api/attempts/${attemptId}/submit`, { method: "POST" });
      state.runner = null;
      state.resultData = res;
      state.view = "result";
      closeModal();
      toast(auto ? "Attempt auto-submitted." : "Quiz submitted and scored!", "success");
      render();
      window.scrollTo(0, 0);
    } catch (err) {
      toast(err.message, "error");
    }
  }

  function renderRunner() {
    const r = state.runner;
    if (!r) return;
    const q = r.questions[r.currentIdx];
    const total = r.questions.length;
    const answeredCount = r.questions.filter((item) => item.selected_indices.length > 0).length;
    const flaggedCount = r.questions.filter((item) => item.flagged).length;
    const progressPct = total > 0 ? Math.round((answeredCount / total) * 100) : 0;
    const letters = ["A", "B", "C", "D", "E", "F"];

    const typeLabel =
      q.question_type === "multiple"
        ? "Multiple Select (choose all that apply)"
        : q.question_type === "true_false"
        ? "True / False"
        : "Single Choice";

    appEl.innerHTML = `
      <header class="runner-header">
        <div class="runner-header-inner">
          <div>
            <div style="font-weight:700;font-size:1.05rem;color:var(--navy);">${esc(r.quiz.title)}</div>
            <div style="font-size:0.82rem;color:var(--text-muted);">
              Progress: <strong>${answeredCount} of ${total}</strong> answered (${progressPct}%) ·
              <span id="save-indicator">${esc(r.saveState)}</span>
            </div>
          </div>
          <div style="flex:1;max-width:260px;min-width:140px;">
            <div class="progress-track">
              <div class="progress-fill" style="width:${progressPct}%;"></div>
            </div>
          </div>
          <div style="display:flex;align-items:center;gap:10px;">
            <span id="runner-timer" class="timer-pill ${
              r.remainingSeconds <= 30 ? "danger" : r.remainingSeconds <= 120 ? "warn" : ""
            }">⏱ ${formatDuration(r.remainingSeconds)}</span>
            <button class="btn btn-primary" id="open-submit-modal">Finish &amp; Submit</button>
          </div>
        </div>
      </header>

      <div class="runner-layout">
        <section class="card">
          <div style="display:flex;justify-content:space-between;align-items:center;gap:10px;flex-wrap:wrap;margin-bottom:12px;">
            <div style="display:flex;gap:8px;align-items:center;flex-wrap:wrap;">
              <span class="badge badge-primary">Question ${r.currentIdx + 1} of ${total}</span>
              <span class="badge badge-neutral">${typeLabel}</span>
              <span class="badge badge-navy">+${q.marks} mark${q.marks === 1 ? "" : "s"}${
      q.negative_marks > 0 ? ` · -${q.negative_marks} wrong` : ""
    }</span>
            </div>
            <button class="btn btn-sm ${q.flagged ? "btn-navy" : "btn-secondary"}" id="flag-q-btn">
              ${q.flagged ? "★ Flagged for Review" : "☆ Flag for Review"}
            </button>
          </div>

          <h2 style="margin:6px 0 4px;font-size:1.2rem;line-height:1.45;">${esc(q.prompt)}</h2>

          <div class="option-list">
            ${q.options
              .map((opt, idx) => {
                const isSel = q.selected_indices.includes(idx);
                return `
                  <button type="button" class="option-btn ${isSel ? "selected" : ""}" data-opt-idx="${idx}">
                    <span class="option-key">${letters[idx] || idx + 1}</span>
                    <span>${esc(opt)}</span>
                  </button>
                `;
              })
              .join("")}
          </div>

          <div style="display:flex;justify-content:space-between;align-items:center;gap:10px;padding-top:14px;border-top:1px solid var(--border);">
            <button class="btn btn-secondary" id="prev-q-btn" ${r.currentIdx === 0 ? "disabled" : ""}>← Previous</button>
            <button class="btn btn-ghost btn-sm" id="clear-q-btn">Clear Selection</button>
            ${
              r.currentIdx < total - 1
                ? `<button class="btn btn-primary" id="next-q-btn">Next →</button>`
                : `<button class="btn btn-navy" id="next-submit-btn">Review &amp; Submit →</button>`
            }
          </div>
        </section>

        <aside class="card">
          <div style="display:flex;justify-content:space-between;align-items:center;">
            <strong style="color:var(--navy);">Question Navigator</strong>
            <span style="font-size:0.8rem;color:var(--text-subtle);">${answeredCount}/${total}</span>
          </div>
          <div class="palette-grid">
            ${r.questions
              .map((item, idx) => {
                const classes = ["palette-btn"];
                if (item.selected_indices.length > 0) classes.push("answered");
                if (idx === r.currentIdx) classes.push("current");
                if (item.flagged) classes.push("flagged");
                return `<button type="button" class="${classes.join(" ")}" data-jump-idx="${idx}">${idx + 1}</button>`;
              })
              .join("")}
          </div>
          <div style="font-size:0.8rem;color:var(--text-muted);display:grid;gap:4px;margin-top:8px;">
            <div>Answered: <strong>${answeredCount}</strong></div>
            <div>Unanswered: <strong>${total - answeredCount}</strong></div>
            <div>Flagged: <strong>${flaggedCount}</strong></div>
            <div style="margin-top:6px;color:var(--text-subtle);">Shortcuts: keys 1–4 select, ←/→ move</div>
          </div>
          <button class="btn btn-ghost btn-sm" id="exit-runner-btn" style="width:100%;margin-top:12px;">Save &amp; Exit for Later</button>
        </aside>
      </div>
    `;

    appEl.querySelectorAll("[data-opt-idx]").forEach((btn) => {
      btn.onclick = () => {
        const idx = Number(btn.dataset.optIdx);
        if (q.question_type === "multiple") {
          if (q.selected_indices.includes(idx)) {
            q.selected_indices = q.selected_indices.filter((x) => x !== idx);
          } else {
            q.selected_indices = [...q.selected_indices, idx].sort((a, b) => a - b);
          }
        } else {
          q.selected_indices = [idx];
        }
        renderRunner();
        persistQuestionAnswer(q);
      };
    });

    document.getElementById("flag-q-btn").onclick = () => {
      q.flagged = !q.flagged;
      renderRunner();
      persistQuestionAnswer(q);
    };

    document.getElementById("clear-q-btn").onclick = () => {
      q.selected_indices = [];
      renderRunner();
      persistQuestionAnswer(q);
    };

    const prevBtn = document.getElementById("prev-q-btn");
    if (prevBtn) {
      prevBtn.onclick = () => {
        if (r.currentIdx > 0) {
          r.currentIdx -= 1;
          renderRunner();
        }
      };
    }

    const nextBtn = document.getElementById("next-q-btn");
    if (nextBtn) {
      nextBtn.onclick = () => {
        if (r.currentIdx < total - 1) {
          r.currentIdx += 1;
          renderRunner();
        }
      };
    }

    const openSubmitConfirm = () => {
      const unanswered = total - answeredCount;
      showModal(
        "Submit Quiz Attempt?",
        `
        <p style="margin-top:0;color:var(--text-muted);">Once submitted, your answers are evaluated and recorded.</p>
        <div class="kpi-grid" style="grid-template-columns:repeat(3,1fr);margin-bottom:18px;">
          <div class="kpi-card"><div class="kpi-label">Answered</div><div class="kpi-value" style="font-size:1.3rem;">${answeredCount}</div></div>
          <div class="kpi-card"><div class="kpi-label">Unanswered</div><div class="kpi-value" style="font-size:1.3rem;color:${
            unanswered > 0 ? "var(--warning)" : "var(--navy)"
          };">${unanswered}</div></div>
          <div class="kpi-card"><div class="kpi-label">Flagged</div><div class="kpi-value" style="font-size:1.3rem;">${flaggedCount}</div></div>
        </div>
        <div style="display:flex;justify-content:flex-end;gap:10px;">
          <button class="btn btn-secondary" id="cancel-submit-btn">Continue Quiz</button>
          <button class="btn btn-primary" id="confirm-submit-btn">Submit Now</button>
        </div>
      `
      );
      document.getElementById("cancel-submit-btn").onclick = closeModal;
      document.getElementById("confirm-submit-btn").onclick = () => submitCurrentAttempt(false);
    };

    document.getElementById("open-submit-modal").onclick = openSubmitConfirm;
    const nextSubmit = document.getElementById("next-submit-btn");
    if (nextSubmit) nextSubmit.onclick = openSubmitConfirm;

    appEl.querySelectorAll("[data-jump-idx]").forEach((btn) => {
      btn.onclick = () => {
        r.currentIdx = Number(btn.dataset.jumpIdx);
        renderRunner();
      };
    });

    document.getElementById("exit-runner-btn").onclick = () => {
      toast("Progress saved. You can resume from your dashboard.", "info");
      navigate("dashboard");
    };
  }

  window.addEventListener("keydown", (e) => {
    if (state.view !== "runner" || !state.runner || modalRoot.innerHTML.trim() !== "") return;
    if (["INPUT", "TEXTAREA", "SELECT"].includes(document.activeElement?.tagName)) return;
    const r = state.runner;
    const q = r.questions[r.currentIdx];
    if (e.key === "ArrowRight" && r.currentIdx < r.questions.length - 1) {
      r.currentIdx += 1;
      renderRunner();
    } else if (e.key === "ArrowLeft" && r.currentIdx > 0) {
      r.currentIdx -= 1;
      renderRunner();
    } else if (/^[1-6]$/.test(e.key)) {
      const idx = Number(e.key) - 1;
      if (idx < q.options.length) {
        if (q.question_type === "multiple") {
          q.selected_indices = q.selected_indices.includes(idx)
            ? q.selected_indices.filter((x) => x !== idx)
            : [...q.selected_indices, idx].sort((a, b) => a - b);
        } else {
          q.selected_indices = [idx];
        }
        renderRunner();
        persistQuestionAnswer(q);
      }
    }
  });

  // -------------------------------------------------------------------------
  // Result & Score Breakdown View
  // -------------------------------------------------------------------------
  function renderScoreRing(pct, passed) {
    const r = 44;
    const circ = 2 * Math.PI * r;
    const offset = circ - (Math.min(100, Math.max(0, pct)) / 100) * circ;
    const stroke = passed ? "#4e7a66" : "#9a6720";
    return `
      <svg width="112" height="112" viewBox="0 0 112 112" role="img" aria-label="Score ${pct}%">
        <circle cx="56" cy="56" r="${r}" fill="none" stroke="#eae2d3" stroke-width="10" />
        <circle cx="56" cy="56" r="${r}" fill="none" stroke="${stroke}" stroke-width="10"
          stroke-linecap="round" stroke-dasharray="${circ.toFixed(2)}" stroke-dashoffset="${offset.toFixed(2)}"
          transform="rotate(-90 56 56)" />
        <text x="56" y="61" text-anchor="middle" font-size="20" font-weight="800" fill="#1b2a4a">${pct}%</text>
      </svg>
    `;
  }

  function renderResultView() {
    const data = state.resultData;
    if (!data) return;
    const a = data.attempt;
    const vis = a.result_visibility;

    let heroContent = "";
    if (vis === "pending") {
      heroContent = `
        <div>
          <span class="badge badge-warning">Pending Release</span>
          <h2 style="margin:8px 0 6px;">${esc(a.quiz_title)}</h2>
          <p class="page-subtitle">
            Your submission was recorded at <strong>${formatDate(a.submitted_at)}</strong>
            (Time taken: <strong>${formatDuration(a.time_taken_seconds)}</strong>).
            Results for this quiz are released manually by the administrator.
          </p>
        </div>
      `;
    } else {
      heroContent = `
        <div style="display:flex;align-items:center;gap:22px;flex-wrap:wrap;">
          ${renderScoreRing(a.percentage, a.passed)}
          <div>
            <span class="badge ${a.passed ? "badge-success" : "badge-danger"}">
              ${a.passed ? "PASSED" : "DID NOT PASS"} (Required: ${a.pass_percentage}%)
            </span>
            <h2 style="margin:8px 0 4px;">${esc(a.quiz_title)}</h2>
            <div class="meta-row">
              <span>Score: <strong>${a.earned_marks} / ${a.total_marks}</strong> marks</span>
              <span>Correct: <strong>${a.correct_count} / ${a.total_questions}</strong> questions</span>
              <span>Time: <strong>${formatDuration(a.time_taken_seconds)}</strong></span>
              <span>Submitted: ${formatDate(a.submitted_at)}</span>
            </div>
          </div>
        </div>
      `;
    }

    const breakdownHtml =
      vis === "full"
        ? (data.breakdown || [])
            .map((item) => {
              const optsHtml = item.options
                .map((opt, idx) => {
                  const picked = item.selected_indices.includes(idx);
                  const correct = item.correct_indices.includes(idx);
                  let cls = "review-opt";
                  let tag = "";
                  if (correct) {
                    cls += " is-correct";
                    tag = picked ? "✓ Your Answer (Correct)" : "✓ Correct Answer";
                  } else if (picked) {
                    cls += " is-wrong-pick";
                    tag = "✕ Your Answer";
                  }
                  return `<div class="${cls}"><span>${esc(opt)}</span><span style="font-weight:600;font-size:0.8rem;">${tag}</span></div>`;
                })
                .join("");
              return `
                <div class="review-item ${item.is_correct ? "correct" : "wrong"}">
                  <div style="display:flex;justify-content:space-between;gap:10px;align-items:center;flex-wrap:wrap;">
                    <strong>Q${item.number}. ${esc(item.prompt)}</strong>
                    <span class="badge ${item.is_correct ? "badge-success" : "badge-danger"}">
                      ${item.marks_awarded > 0 ? "+" : ""}${item.marks_awarded} / ${item.marks} marks
                    </span>
                  </div>
                  ${optsHtml}
                  ${
                    item.explanation
                      ? `<div style="margin-top:10px;padding:8px 12px;background:var(--surface-beige);border-radius:8px;font-size:0.86rem;color:var(--text-muted);"><strong>Explanation:</strong> ${esc(
                          item.explanation
                        )}</div>`
                      : ""
                  }
                </div>
              `;
            })
            .join("")
        : vis === "score_only"
        ? `<div class="card empty-state">This quiz is configured for <strong>Score Only</strong> immediate feedback. Detailed answer keys are hidden.</div>`
        : "";

    appEl.innerHTML = `
      <div class="site-shell">
        ${renderTopbar()}
        <main class="container">
          <div class="page-header">
            <div>
              <h1 class="page-title">Quiz Result</h1>
              <p class="page-subtitle">Learner: ${esc(a.learner_name)} (${esc(a.learner_email)})</p>
            </div>
            <div style="display:flex;gap:8px;">
              <button class="btn btn-secondary" id="res-back-btn">← Back</button>
              <button class="btn btn-primary" id="res-history-btn">Score History</button>
            </div>
          </div>
          <section class="card result-hero">${heroContent}</section>
          <section>${breakdownHtml}</section>
        </main>
        ${renderFooter()}
      </div>
    `;

    bindCommonChrome();
    document.getElementById("res-back-btn").onclick = () =>
      navigate(state.user.role === "admin" ? "admin-results" : "dashboard");
    document.getElementById("res-history-btn").onclick = () =>
      navigate(state.user.role === "admin" ? "admin-results" : "history");
  }

  // -------------------------------------------------------------------------
  // Learner Score History
  // -------------------------------------------------------------------------
  function renderLearnerHistory() {
    const rows = state.history || [];
    appEl.innerHTML = `
      <div class="site-shell">
        ${renderTopbar()}
        <main class="container">
          ${renderAdminSubnav()}
          <div class="page-header">
            <div>
              <h1 class="page-title">My Score History</h1>
              <p class="page-subtitle">Searchable record of all your quiz attempts and released scores.</p>
            </div>
            <input class="input search-input" id="history-search-input" placeholder="Search by quiz or category..." value="${esc(
              state.historySearch
            )}" />
          </div>
          <div class="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>Quiz</th>
                  <th>Category</th>
                  <th>Date</th>
                  <th>Time</th>
                  <th>Score</th>
                  <th>Status</th>
                  <th>Action</th>
                </tr>
              </thead>
              <tbody>
                ${
                  rows.length
                    ? rows
                        .map((r) => {
                          const scoreCell =
                            r.status === "in_progress"
                              ? "In Progress"
                              : r.percentage === null
                              ? "Pending Release"
                              : `<strong>${r.earned_marks}/${r.total_marks}</strong> (${r.percentage}%)`;
                          const badge =
                            r.status === "in_progress"
                              ? `<span class="badge badge-warning">In Progress</span>`
                              : r.passed === null
                              ? `<span class="badge badge-neutral">Pending</span>`
                              : r.passed
                              ? `<span class="badge badge-success">Passed</span>`
                              : `<span class="badge badge-danger">Failed</span>`;
                          const btn =
                            r.status === "in_progress"
                              ? `<button class="btn btn-teal btn-sm" data-resume-quiz="${r.quiz_id}">Resume</button>`
                              : `<button class="btn btn-secondary btn-sm" data-view-result="${r.id}">View Result</button>`;
                          return `
                            <tr>
                              <td><strong>${esc(r.quiz_title)}</strong></td>
                              <td>${esc(r.quiz_category)}</td>
                              <td>${formatDate(r.submitted_at || r.started_at)}</td>
                              <td>${r.status === "in_progress" ? "—" : formatDuration(r.time_taken_seconds)}</td>
                              <td>${scoreCell}</td>
                              <td>${badge}</td>
                              <td>${btn}</td>
                            </tr>
                          `;
                        })
                        .join("")
                    : `<tr><td colspan="7" class="empty-state">No quiz attempts found yet.</td></tr>`
                }
              </tbody>
            </table>
          </div>
        </main>
        ${renderFooter()}
      </div>
    `;

    bindCommonChrome();
    let timer = null;
    document.getElementById("history-search-input").oninput = (e) => {
      state.historySearch = e.target.value;
      clearTimeout(timer);
      timer = setTimeout(() => navigate("history"), 200);
    };
    appEl.querySelectorAll("[data-view-result]").forEach((b) => {
      b.onclick = () => navigate("result", Number(b.dataset.viewResult));
    });
    appEl.querySelectorAll("[data-resume-quiz]").forEach((b) => {
      b.onclick = () => launchQuizAttempt(Number(b.dataset.resumeQuiz));
    });
  }

  // -------------------------------------------------------------------------
  // Administrator Views
  // -------------------------------------------------------------------------
  function renderAdminOverview() {
    const ov = state.adminOverview || { metrics: {}, quiz_participation: [] };
    const m = ov.metrics;
    appEl.innerHTML = `
      <div class="site-shell">
        ${renderTopbar()}
        <main class="container">
          ${renderAdminSubnav()}
          <div class="page-header">
            <div>
              <h1 class="page-title">Administrator Overview</h1>
              <p class="page-subtitle">Monitor quiz participation, average scores, question bank size, and score release controls.</p>
            </div>
            <div style="display:flex;gap:8px;flex-wrap:wrap;">
              <button class="btn btn-secondary" id="ov-bank-btn">Question Bank</button>
              <button class="btn btn-primary" id="ov-new-quiz-btn">+ New Quiz</button>
            </div>
          </div>

          <section class="kpi-grid">
            <div class="kpi-card"><div class="kpi-label">Published Quizzes</div><div class="kpi-value">${
              m.published_quizzes ?? 0
            } <span style="font-size:1rem;color:var(--text-subtle);">/ ${m.total_quizzes ?? 0}</span></div></div>
            <div class="kpi-card"><div class="kpi-label">Question Bank</div><div class="kpi-value">${m.total_questions ?? 0}</div></div>
            <div class="kpi-card"><div class="kpi-label">Registered Learners</div><div class="kpi-value">${m.total_learners ?? 0}</div></div>
            <div class="kpi-card"><div class="kpi-label">Total Submissions</div><div class="kpi-value">${m.total_attempts ?? 0}</div></div>
            <div class="kpi-card"><div class="kpi-label">Platform Avg Score</div><div class="kpi-value">${m.avg_percentage ?? 0}%</div></div>
            <div class="kpi-card"><div class="kpi-label">Overall Pass Rate</div><div class="kpi-value" style="color:var(--success);">${
              m.pass_rate ?? 0
            }%</div></div>
          </section>

          <section class="table-wrap">
            <div style="padding:14px 16px;border-bottom:1px solid var(--border);display:flex;justify-content:space-between;align-items:center;">
              <strong style="color:var(--navy);">Quiz Participation Summary</strong>
              <a class="btn btn-secondary btn-sm" href="/api/admin/attempts/export">Export All Scores (CSV)</a>
            </div>
            <table>
              <thead>
                <tr>
                  <th>Quiz Title</th>
                  <th>Status</th>
                  <th>Release Mode</th>
                  <th>Submissions</th>
                  <th>Avg Score</th>
                  <th>Pass Rate</th>
                  <th>Actions</th>
                </tr>
              </thead>
              <tbody>
                ${(ov.quiz_participation || [])
                  .map(
                    (q) => `
                  <tr>
                    <td><strong>${esc(q.title)}</strong><div style="font-size:0.78rem;color:var(--text-subtle);">${esc(
                      q.category
                    )}</div></td>
                    <td><span class="badge ${
                      q.status === "published" ? "badge-success" : q.status === "draft" ? "badge-warning" : "badge-neutral"
                    }">${esc(q.status)}</span></td>
                    <td>${esc(q.result_release)}${
                      q.result_release === "manual"
                        ? q.results_released
                          ? ' <span class="badge badge-teal">Released</span>'
                          : ' <span class="badge badge-warning">Locked</span>'
                        : ""
                    }</td>
                    <td>${q.attempts_count}</td>
                    <td>${q.avg_percentage}%</td>
                    <td>${q.pass_rate}%</td>
                    <td>
                      <div style="display:flex;gap:6px;flex-wrap:wrap;">
                        <button class="btn btn-secondary btn-sm" data-manage-quiz="${q.id}">Manage</button>
                        ${
                          q.result_release === "manual"
                            ? `<button class="btn btn-teal btn-sm" data-toggle-release="${q.id}" data-released="${
                                q.results_released ? "0" : "1"
                              }">${q.results_released ? "Hide" : "Release"}</button>`
                            : ""
                        }
                      </div>
                    </td>
                  </tr>`
                  )
                  .join("")}
              </tbody>
            </table>
          </section>
        </main>
        ${renderFooter()}
      </div>
    `;

    bindCommonChrome();
    document.getElementById("ov-new-quiz-btn").onclick = () => openQuizFormModal();
    document.getElementById("ov-bank-btn").onclick = () => navigate("admin-bank");
    appEl.querySelectorAll("[data-manage-quiz]").forEach((b) => {
      b.onclick = () => navigate("admin-quiz-detail", Number(b.dataset.manageQuiz));
    });
    appEl.querySelectorAll("[data-toggle-release]").forEach((b) => {
      b.onclick = async () => {
        try {
          await api(`/api/admin/quizzes/${b.dataset.toggleRelease}/release-results`, {
            method: "POST",
            body: { released: b.dataset.released === "1" },
          });
          toast("Result release updated.", "success");
          await navigate("admin-overview");
        } catch (err) {
          toast(err.message, "error");
        }
      };
    });
  }

  function openQuizFormModal(existing = null) {
    const q = existing || {
      title: "",
      category: "Programming",
      description: "",
      duration_minutes: 15,
      pass_percentage: 60,
      max_attempts: 0,
      result_release: "immediate",
      available_from: "",
      available_until: "",
    };
    showModal(
      existing ? "Edit Quiz Settings" : "Create New Quiz",
      `
      <form id="quiz-modal-form" class="form-grid">
        <div class="form-field full">
          <label class="form-label">Quiz Title</label>
          <input class="input" name="title" value="${esc(q.title)}" required minlength="3" placeholder="e.g. Midterm Web Quiz" />
        </div>
        <div class="form-field">
          <label class="form-label">Category / Subject</label>
          <input class="input" name="category" value="${esc(q.category)}" required />
        </div>
        <div class="form-field">
          <label class="form-label">Duration (minutes)</label>
          <input class="input" name="duration_minutes" type="number" min="1" max="360" value="${q.duration_minutes}" required />
        </div>
        <div class="form-field">
          <label class="form-label">Pass Percentage (%)</label>
          <input class="input" name="pass_percentage" type="number" min="0" max="100" step="1" value="${q.pass_percentage}" required />
        </div>
        <div class="form-field">
          <label class="form-label">Max Attempts (0 = unlimited)</label>
          <input class="input" name="max_attempts" type="number" min="0" max="100" value="${q.max_attempts}" required />
        </div>
        <div class="form-field full">
          <label class="form-label">Result Release Mode</label>
          <select class="select" name="result_release">
            <option value="immediate" ${q.result_release === "immediate" ? "selected" : ""}>Immediate (Score + Answer Review)</option>
            <option value="score_only" ${q.result_release === "score_only" ? "selected" : ""}>Score Only (Hide Answer Key)</option>
            <option value="manual" ${q.result_release === "manual" ? "selected" : ""}>Manual Release by Admin</option>
          </select>
        </div>
        <div class="form-field full">
          <label class="form-label">Description</label>
          <textarea class="textarea" name="description" rows="3" placeholder="Instructions or topics covered...">${esc(
            q.description
          )}</textarea>
        </div>
        <div class="form-field full" style="display:flex;flex-direction:row;justify-content:flex-end;gap:10px;">
          <button type="button" class="btn btn-secondary" id="qz-cancel-btn">Cancel</button>
          <button type="submit" class="btn btn-primary">${existing ? "Save Changes" : "Create & Add Questions"}</button>
        </div>
      </form>
    `
    );
    document.getElementById("qz-cancel-btn").onclick = closeModal;
    document.getElementById("quiz-modal-form").onsubmit = async (e) => {
      e.preventDefault();
      const fd = new FormData(e.target);
      const body = {
        title: fd.get("title"),
        category: fd.get("category"),
        description: fd.get("description"),
        duration_minutes: Number(fd.get("duration_minutes")),
        pass_percentage: Number(fd.get("pass_percentage")),
        max_attempts: Number(fd.get("max_attempts")),
        result_release: fd.get("result_release"),
      };
      try {
        if (existing) {
          await api(`/api/admin/quizzes/${existing.id}`, { method: "PUT", body });
          closeModal();
          toast("Quiz settings updated.", "success");
          await navigate(state.view === "admin-quiz-detail" ? "admin-quiz-detail" : "admin-quizzes", existing.id);
        } else {
          const detail = await api("/api/admin/quizzes", { method: "POST", body });
          closeModal();
          toast("Quiz created as draft!", "success");
          await navigate("admin-quiz-detail", detail.quiz.id);
        }
      } catch (err) {
        toast(err.message, "error");
      }
    };
  }

  function renderAdminQuizzes() {
    const quizzes = state.adminQuizzes || [];
    appEl.innerHTML = `
      <div class="site-shell">
        ${renderTopbar()}
        <main class="container">
          ${renderAdminSubnav()}
          <div class="page-header">
            <div>
              <h1 class="page-title">Manage Quizzes</h1>
              <p class="page-subtitle">Create, edit, publish, archive, and configure assessment rules.</p>
            </div>
            <button class="btn btn-primary" id="new-quiz-btn">+ Create Quiz</button>
          </div>

          <div class="toolbar">
            <div class="filter-group">
              <select class="select" id="adm-qz-status" style="width:auto;">
                <option value="" ${state.adminQuizFilter === "" ? "selected" : ""}>All Statuses</option>
                <option value="published" ${state.adminQuizFilter === "published" ? "selected" : ""}>Published</option>
                <option value="draft" ${state.adminQuizFilter === "draft" ? "selected" : ""}>Draft</option>
                <option value="archived" ${state.adminQuizFilter === "archived" ? "selected" : ""}>Archived</option>
              </select>
              <input class="input search-input" id="adm-qz-search" placeholder="Search quizzes..." value="${esc(
                state.adminQuizSearch
              )}" />
            </div>
          </div>

          <div class="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>Title</th>
                  <th>Questions / Marks</th>
                  <th>Duration</th>
                  <th>Status</th>
                  <th>Attempts</th>
                  <th>Actions</th>
                </tr>
              </thead>
              <tbody>
                ${
                  quizzes.length
                    ? quizzes
                        .map(
                          (q) => `
                    <tr>
                      <td>
                        <strong>${esc(q.title)}</strong>
                        <div style="font-size:0.78rem;color:var(--text-subtle);">${esc(q.category)} · Pass ${
                            q.pass_percentage
                          }% · ${esc(q.result_release)}</div>
                      </td>
                      <td>${q.question_count} Qs · ${q.total_marks} marks</td>
                      <td>${q.duration_minutes} min</td>
                      <td><span class="badge ${
                        q.status === "published" ? "badge-success" : q.status === "draft" ? "badge-warning" : "badge-neutral"
                      }">${esc(q.status)}</span></td>
                      <td>${q.submitted_attempts ?? 0}</td>
                      <td>
                        <div style="display:flex;gap:6px;flex-wrap:wrap;">
                          <button class="btn btn-secondary btn-sm" data-open-quiz="${q.id}">Questions &amp; Edit</button>
                          ${
                            q.status !== "published"
                              ? `<button class="btn btn-teal btn-sm" data-set-status="${q.id}" data-status="published">Publish</button>`
                              : `<button class="btn btn-secondary btn-sm" data-set-status="${q.id}" data-status="archived">Archive</button>`
                          }
                          <button class="btn btn-ghost btn-sm" style="color:var(--danger);" data-del-quiz="${q.id}">Delete</button>
                        </div>
                      </td>
                    </tr>`
                        )
                        .join("")
                    : `<tr><td colspan="6" class="empty-state">No quizzes found.</td></tr>`
                }
              </tbody>
            </table>
          </div>
        </main>
        ${renderFooter()}
      </div>
    `;

    bindCommonChrome();
    document.getElementById("new-quiz-btn").onclick = () => openQuizFormModal();
    document.getElementById("adm-qz-status").onchange = (e) => {
      state.adminQuizFilter = e.target.value;
      navigate("admin-quizzes");
    };
    let t = null;
    document.getElementById("adm-qz-search").oninput = (e) => {
      state.adminQuizSearch = e.target.value;
      clearTimeout(t);
      t = setTimeout(() => navigate("admin-quizzes"), 200);
    };
    appEl.querySelectorAll("[data-open-quiz]").forEach((b) => {
      b.onclick = () => navigate("admin-quiz-detail", Number(b.dataset.openQuiz));
    });
    appEl.querySelectorAll("[data-set-status]").forEach((b) => {
      b.onclick = async () => {
        try {
          await api(`/api/admin/quizzes/${b.dataset.setStatus}/status`, {
            method: "POST",
            body: { status: b.dataset.status },
          });
          toast(`Quiz marked as ${b.dataset.status}.`, "success");
          navigate("admin-quizzes");
        } catch (err) {
          toast(err.message, "error");
        }
      };
    });
    appEl.querySelectorAll("[data-del-quiz]").forEach((b) => {
      b.onclick = async () => {
        if (!confirm("Delete this quiz and its attempt history?")) return;
        try {
          await api(`/api/admin/quizzes/${b.dataset.delQuiz}`, { method: "DELETE" });
          toast("Quiz deleted.", "success");
          navigate("admin-quizzes");
        } catch (err) {
          toast(err.message, "error");
        }
      };
    });
  }

  function openQuestionModal({ quizId = null, existing = null, onSaved = null }) {
    const q = existing || {
      prompt: "",
      question_type: "single",
      options: ["", "", "", ""],
      correct_indices: [0],
      default_marks: 2,
      negative_marks: 0,
      topic: "General",
      difficulty: "medium",
      explanation: "",
    };
    let qtype = q.question_type;
    let options = [...q.options];
    let correct = new Set(q.correct_indices);

    function renderFormBody() {
      const isTF = qtype === "true_false";
      if (isTF) {
        options = ["True", "False"];
        if (correct.size !== 1) correct = new Set([0]);
      }
      showModal(
        existing ? "Edit Question" : quizId ? "Add New Question to Quiz" : "Add Question to Bank",
        `
        <form id="q-modal-form" class="form-grid">
          <div class="form-field full">
            <label class="form-label">Question Prompt</label>
            <textarea class="textarea" name="prompt" rows="2" required minlength="3">${esc(q.prompt)}</textarea>
          </div>
          <div class="form-field">
            <label class="form-label">Question Type</label>
            <select class="select" name="question_type" id="qm-type">
              <option value="single" ${qtype === "single" ? "selected" : ""}>Single Choice (MCQ)</option>
              <option value="multiple" ${qtype === "multiple" ? "selected" : ""}>Multiple Select</option>
              <option value="true_false" ${qtype === "true_false" ? "selected" : ""}>True / False</option>
            </select>
          </div>
          <div class="form-field">
            <label class="form-label">Topic</label>
            <input class="input" name="topic" value="${esc(q.topic)}" />
          </div>
          <div class="form-field">
            <label class="form-label">Marks</label>
            <input class="input" name="default_marks" type="number" min="0.5" max="100" step="0.5" value="${q.default_marks}" required />
          </div>
          <div class="form-field">
            <label class="form-label">Negative Marks (if wrong)</label>
            <input class="input" name="negative_marks" type="number" min="0" max="100" step="0.25" value="${q.negative_marks}" required />
          </div>
          <div class="form-field full">
            <label class="form-label">Answer Options (tick correct answer${qtype === "multiple" ? "s" : ""})</label>
            <div id="qm-options" style="display:grid;gap:8px;">
              ${options
                .map(
                  (opt, idx) => `
                <div style="display:flex;align-items:center;gap:8px;">
                  <input type="${qtype === "multiple" ? "checkbox" : "radio"}" name="correct_pick" value="${idx}" ${
                    correct.has(idx) ? "checked" : ""
                  } />
                  <input class="input qm-opt-text" data-idx="${idx}" value="${esc(opt)}" ${isTF ? "readonly" : ""} placeholder="Option ${
                    idx + 1
                  }" required />
                </div>`
                )
                .join("")}
            </div>
            ${
              !isTF && options.length < 6
                ? `<button type="button" class="btn btn-ghost btn-sm" id="qm-add-opt" style="align-self:flex-start;margin-top:4px;">+ Add Option</button>`
                : ""
            }
          </div>
          <div class="form-field full">
            <label class="form-label">Explanation (shown after grading)</label>
            <textarea class="textarea" name="explanation" rows="2">${esc(q.explanation)}</textarea>
          </div>
          <div class="form-field full" style="display:flex;flex-direction:row;justify-content:flex-end;gap:10px;">
            <button type="button" class="btn btn-secondary" id="qm-cancel">Cancel</button>
            <button type="submit" class="btn btn-primary">Save Question</button>
          </div>
        </form>
      `
      );

      document.getElementById("qm-cancel").onclick = closeModal;
      document.getElementById("qm-type").onchange = (e) => {
        qtype = e.target.value;
        q.prompt = document.querySelector('#q-modal-form [name="prompt"]').value;
        if (qtype !== "true_false" && options.length === 2 && options[0] === "True") {
          options = ["", "", "", ""];
        }
        renderFormBody();
      };
      const addOptBtn = document.getElementById("qm-add-opt");
      if (addOptBtn) {
        addOptBtn.onclick = () => {
          document.querySelectorAll(".qm-opt-text").forEach((inp) => {
            options[Number(inp.dataset.idx)] = inp.value;
          });
          options.push("");
          renderFormBody();
        };
      }
      document.getElementById("q-modal-form").onsubmit = async (e) => {
        e.preventDefault();
        const fd = new FormData(e.target);
        const optTexts = Array.from(document.querySelectorAll(".qm-opt-text")).map((i) => i.value.trim());
        const picks = Array.from(document.querySelectorAll('#q-modal-form [name="correct_pick"]:checked')).map((i) =>
          Number(i.value)
        );
        const body = {
          prompt: fd.get("prompt"),
          question_type: fd.get("question_type"),
          topic: fd.get("topic"),
          default_marks: Number(fd.get("default_marks")),
          negative_marks: Number(fd.get("negative_marks")),
          options: optTexts,
          correct_indices: picks,
          explanation: fd.get("explanation"),
          sync_quiz_marks: true,
        };
        if (quizId) body.quiz_id = quizId;
        try {
          if (existing) {
            await api(`/api/admin/questions/${existing.id}`, { method: "PUT", body });
          } else {
            await api("/api/admin/questions", { method: "POST", body });
          }
          closeModal();
          toast("Question saved!", "success");
          if (onSaved) await onSaved();
        } catch (err) {
          toast(err.message, "error");
        }
      };
    }

    renderFormBody();
  }

  async function openImportFromBankModal(quizId, existingIds) {
    try {
      const res = await api("/api/admin/questions");
      const avail = res.questions.filter((q) => !existingIds.has(q.id));
      showModal(
        "Import from Question Bank",
        avail.length
          ? `
          <div style="display:grid;gap:10px;">
            ${avail
              .map(
                (q) => `
              <div class="card" style="padding:12px 14px;display:flex;justify-content:space-between;align-items:center;gap:12px;">
                <div>
                  <div style="font-weight:600;color:var(--navy);">${esc(q.prompt)}</div>
                  <div style="font-size:0.78rem;color:var(--text-subtle);">${esc(q.topic)} · ${esc(
                  q.question_type
                )} · ${q.default_marks} marks</div>
                </div>
                <button class="btn btn-primary btn-sm" data-attach-qid="${q.id}">+ Add</button>
              </div>
            `
              )
              .join("")}
          </div>
        `
          : `<p class="empty-state">All Question Bank items are already attached to this quiz.</p>`
      );

      modalRoot.querySelectorAll("[data-attach-qid]").forEach((b) => {
        b.onclick = async () => {
          try {
            await api(`/api/admin/quizzes/${quizId}/questions`, {
              method: "POST",
              body: { question_id: Number(b.dataset.attachQid) },
            });
            b.textContent = "Added";
            b.disabled = true;
            toast("Question added to quiz.", "success");
            state.adminQuizDetail = await api(`/api/admin/quizzes/${quizId}`);
            renderAdminQuizDetail();
          } catch (err) {
            toast(err.message, "error");
          }
        };
      });
    } catch (err) {
      toast(err.message, "error");
    }
  }

  function renderAdminQuizDetail() {
    const detail = state.adminQuizDetail;
    if (!detail) return;
    const qz = detail.quiz;
    const questions = detail.questions || [];

    appEl.innerHTML = `
      <div class="site-shell">
        ${renderTopbar()}
        <main class="container">
          ${renderAdminSubnav()}
          <div class="page-header">
            <div>
              <div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap;margin-bottom:4px;">
                <button class="btn btn-ghost btn-sm" id="back-quizzes-btn">← All Quizzes</button>
                <span class="badge ${
                  qz.status === "published" ? "badge-success" : qz.status === "draft" ? "badge-warning" : "badge-neutral"
                }">${esc(qz.status)}</span>
                <span class="badge badge-primary">${esc(qz.category)}</span>
              </div>
              <h1 class="page-title">${esc(qz.title)}</h1>
              <p class="page-subtitle">${esc(qz.description || "No description")} · ${qz.duration_minutes} min · Pass ${
      qz.pass_percentage
    }% · Release: ${esc(qz.result_release)}</p>
            </div>
            <div style="display:flex;gap:8px;flex-wrap:wrap;">
              <button class="btn btn-secondary" id="edit-qz-settings-btn">Edit Settings</button>
              ${
                qz.status !== "published"
                  ? `<button class="btn btn-teal" id="pub-qz-btn">Publish Quiz</button>`
                  : `<button class="btn btn-secondary" id="draft-qz-btn">Move to Draft</button>`
              }
            </div>
          </div>

          <div class="toolbar">
            <strong style="color:var(--navy);">Questions (${questions.length} · Total ${qz.total_marks} marks)</strong>
            <div style="display:flex;gap:8px;flex-wrap:wrap;">
              <button class="btn btn-secondary" id="import-bank-btn">+ Import from Question Bank</button>
              <button class="btn btn-primary" id="add-new-q-btn">+ New Question</button>
            </div>
          </div>

          ${
            questions.length
              ? questions
                  .map(
                    (q, idx) => `
                <div class="card" style="margin-bottom:12px;">
                  <div style="display:flex;justify-content:space-between;align-items:flex-start;gap:12px;flex-wrap:wrap;">
                    <div>
                      <div style="display:flex;gap:8px;align-items:center;margin-bottom:6px;flex-wrap:wrap;">
                        <span class="badge badge-primary">Q${idx + 1}</span>
                        <span class="badge badge-neutral">${esc(q.question_type)}</span>
                        <span class="badge badge-navy">${q.marks} marks</span>
                        <span style="font-size:0.8rem;color:var(--text-subtle);">${esc(q.topic)}</span>
                      </div>
                      <strong style="color:var(--navy);">${esc(q.prompt)}</strong>
                    </div>
                    <button class="btn btn-ghost btn-sm" style="color:var(--danger);" data-detach-q="${q.id}">Remove from Quiz</button>
                  </div>
                  <div style="margin-top:10px;display:grid;gap:4px;">
                    ${q.options
                      .map(
                        (o, oi) => `
                      <div style="font-size:0.88rem;padding:4px 8px;border-radius:6px;background:${
                        q.correct_indices.includes(oi) ? "var(--success-soft)" : "var(--surface-beige)"
                      };">
                        ${q.correct_indices.includes(oi) ? "✓" : "•"} ${esc(o)}
                      </div>`
                      )
                      .join("")}
                  </div>
                </div>`
                  )
                  .join("")
              : `<div class="card empty-state">No questions in this quiz yet. Add a new question or import from the Question Bank.</div>`
          }
        </main>
        ${renderFooter()}
      </div>
    `;

    bindCommonChrome();
    document.getElementById("back-quizzes-btn").onclick = () => navigate("admin-quizzes");
    document.getElementById("edit-qz-settings-btn").onclick = () => openQuizFormModal(qz);
    const pubBtn = document.getElementById("pub-qz-btn");
    if (pubBtn) {
      pubBtn.onclick = async () => {
        try {
          await api(`/api/admin/quizzes/${qz.id}/status`, { method: "POST", body: { status: "published" } });
          toast("Quiz published to learners!", "success");
          navigate("admin-quiz-detail", qz.id);
        } catch (err) {
          toast(err.message, "error");
        }
      };
    }
    const draftBtn = document.getElementById("draft-qz-btn");
    if (draftBtn) {
      draftBtn.onclick = async () => {
        await api(`/api/admin/quizzes/${qz.id}/status`, { method: "POST", body: { status: "draft" } });
        toast("Quiz moved to draft.", "info");
        navigate("admin-quiz-detail", qz.id);
      };
    }
    document.getElementById("add-new-q-btn").onclick = () =>
      openQuestionModal({
        quizId: qz.id,
        onSaved: () => navigate("admin-quiz-detail", qz.id),
      });
    document.getElementById("import-bank-btn").onclick = () =>
      openImportFromBankModal(qz.id, new Set(questions.map((x) => x.id)));
    appEl.querySelectorAll("[data-detach-q]").forEach((b) => {
      b.onclick = async () => {
        await api(`/api/admin/quizzes/${qz.id}/questions/${b.dataset.detachQ}`, { method: "DELETE" });
        toast("Question removed from quiz (kept in bank).", "info");
        navigate("admin-quiz-detail", qz.id);
      };
    });
  }

  function renderAdminBank() {
    const questions = state.adminQuestions || [];
    appEl.innerHTML = `
      <div class="site-shell">
        ${renderTopbar()}
        <main class="container">
          ${renderAdminSubnav()}
          <div class="page-header">
            <div>
              <h1 class="page-title">Question Bank</h1>
              <p class="page-subtitle">Centralized reusable questions shared across quizzes.</p>
            </div>
            <button class="btn btn-primary" id="bank-add-btn">+ Create Question</button>
          </div>
          <div class="toolbar">
            <div class="filter-group">
              <input class="input search-input" id="bank-search" placeholder="Search prompt or topic..." value="${esc(
                state.bankSearch
              )}" />
              <select class="select" id="bank-type" style="width:auto;">
                <option value="" ${state.bankType === "" ? "selected" : ""}>All Types</option>
                <option value="single" ${state.bankType === "single" ? "selected" : ""}>Single Choice</option>
                <option value="multiple" ${state.bankType === "multiple" ? "selected" : ""}>Multiple Select</option>
                <option value="true_false" ${state.bankType === "true_false" ? "selected" : ""}>True / False</option>
              </select>
            </div>
          </div>
          ${
            questions.length
              ? questions
                  .map(
                    (q) => `
                <div class="card" style="margin-bottom:12px;">
                  <div style="display:flex;justify-content:space-between;align-items:flex-start;gap:12px;flex-wrap:wrap;">
                    <div>
                      <div style="display:flex;gap:8px;align-items:center;margin-bottom:6px;flex-wrap:wrap;">
                        <span class="badge badge-primary">${esc(q.topic)}</span>
                        <span class="badge badge-neutral">${esc(q.question_type)}</span>
                        <span class="badge badge-navy">${q.default_marks} marks</span>
                        <span style="font-size:0.78rem;color:var(--text-subtle);">Used in ${q.quiz_usage_count} quiz(zes)</span>
                      </div>
                      <strong style="color:var(--navy);">${esc(q.prompt)}</strong>
                    </div>
                    <div style="display:flex;gap:6px;">
                      <button class="btn btn-secondary btn-sm" data-edit-q="${q.id}">Edit</button>
                      <button class="btn btn-ghost btn-sm" style="color:var(--danger);" data-del-q="${q.id}">Delete</button>
                    </div>
                  </div>
                </div>`
                  )
                  .join("")
              : `<div class="card empty-state">No questions match your filter.</div>`
          }
        </main>
        ${renderFooter()}
      </div>
    `;

    bindCommonChrome();
    document.getElementById("bank-add-btn").onclick = () =>
      openQuestionModal({ onSaved: () => navigate("admin-bank") });
    let t = null;
    document.getElementById("bank-search").oninput = (e) => {
      state.bankSearch = e.target.value;
      clearTimeout(t);
      t = setTimeout(() => navigate("admin-bank"), 200);
    };
    document.getElementById("bank-type").onchange = (e) => {
      state.bankType = e.target.value;
      navigate("admin-bank");
    };
    appEl.querySelectorAll("[data-edit-q]").forEach((b) => {
      b.onclick = () => {
        const found = questions.find((x) => x.id === Number(b.dataset.editQ));
        openQuestionModal({ existing: found, onSaved: () => navigate("admin-bank") });
      };
    });
    appEl.querySelectorAll("[data-del-q]").forEach((b) => {
      b.onclick = async () => {
        if (!confirm("Delete this question from the Question Bank and all quizzes?")) return;
        await api(`/api/admin/questions/${b.dataset.delQ}`, { method: "DELETE" });
        toast("Question deleted.", "success");
        navigate("admin-bank");
      };
    });
  }

  function renderAdminResults() {
    const attempts = state.adminAttempts || [];
    const quizzes = state.adminQuizzes || [];
    const exportHref = `/api/admin/attempts/export${
      state.attemptQuizId ? `?quiz_id=${encodeURIComponent(state.attemptQuizId)}` : ""
    }`;

    appEl.innerHTML = `
      <div class="site-shell">
        ${renderTopbar()}
        <main class="container">
          ${renderAdminSubnav()}
          <div class="page-header">
            <div>
              <h1 class="page-title">Score Records &amp; Attempt History</h1>
              <p class="page-subtitle">Search learner submissions across quizzes and export score sheets.</p>
            </div>
            <a class="btn btn-primary" href="${exportHref}">⬇ Export CSV</a>
          </div>

          <div class="toolbar">
            <div class="filter-group">
              <input class="input search-input" id="att-search" placeholder="Search learner or quiz..." value="${esc(
                state.attemptSearch
              )}" />
              <select class="select" id="att-quiz" style="width:auto;max-width:260px;">
                <option value="">All Quizzes</option>
                ${quizzes
                  .map(
                    (q) =>
                      `<option value="${q.id}" ${String(q.id) === String(state.attemptQuizId) ? "selected" : ""}>${esc(
                        q.title
                      )}</option>`
                  )
                  .join("")}
              </select>
              <select class="select" id="att-passed" style="width:auto;">
                <option value="" ${state.attemptPassed === "" ? "selected" : ""}>All Outcomes</option>
                <option value="true" ${state.attemptPassed === "true" ? "selected" : ""}>Passed Only</option>
                <option value="false" ${state.attemptPassed === "false" ? "selected" : ""}>Failed Only</option>
              </select>
            </div>
          </div>

          <div class="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>Learner</th>
                  <th>Quiz</th>
                  <th>Submitted</th>
                  <th>Score</th>
                  <th>Result</th>
                  <th>Inspect</th>
                </tr>
              </thead>
              <tbody>
                ${
                  attempts.length
                    ? attempts
                        .map(
                          (a) => `
                    <tr>
                      <td><strong>${esc(a.learner_name)}</strong><div style="font-size:0.78rem;color:var(--text-subtle);">${esc(
                            a.learner_email
                          )}</div></td>
                      <td>${esc(a.quiz_title)}</td>
                      <td>${formatDate(a.submitted_at)}</td>
                      <td><strong>${a.earned_marks}/${a.total_marks}</strong> (${a.percentage}%)</td>
                      <td><span class="badge ${a.passed ? "badge-success" : "badge-danger"}">${
                            a.passed ? "Passed" : "Failed"
                          }</span></td>
                      <td><button class="btn btn-secondary btn-sm" data-inspect-att="${a.id}">Breakdown</button></td>
                    </tr>`
                        )
                        .join("")
                    : `<tr><td colspan="6" class="empty-state">No matching submissions found.</td></tr>`
                }
              </tbody>
            </table>
          </div>
        </main>
        ${renderFooter()}
      </div>
    `;

    bindCommonChrome();
    let t = null;
    document.getElementById("att-search").oninput = (e) => {
      state.attemptSearch = e.target.value;
      clearTimeout(t);
      t = setTimeout(() => navigate("admin-results"), 200);
    };
    document.getElementById("att-quiz").onchange = (e) => {
      state.attemptQuizId = e.target.value;
      navigate("admin-results");
    };
    document.getElementById("att-passed").onchange = (e) => {
      state.attemptPassed = e.target.value;
      navigate("admin-results");
    };
    appEl.querySelectorAll("[data-inspect-att]").forEach((b) => {
      b.onclick = () => navigate("result", Number(b.dataset.inspectAtt));
    });
  }

  // -------------------------------------------------------------------------
  // Shared Bindings & Dispatcher
  // -------------------------------------------------------------------------
  function bindCommonChrome() {
    const brand = document.getElementById("brand-home");
    if (brand) brand.onclick = () => navigate("home");
    appEl.querySelectorAll("[data-nav]").forEach((btn) => {
      btn.onclick = () => navigate(btn.dataset.nav);
    });
    const dashBtn = document.getElementById("nav-dashboard-btn");
    if (dashBtn) dashBtn.onclick = () => goToDashboard();
    const signinBtn = document.getElementById("topbar-signin-btn");
    if (signinBtn) signinBtn.onclick = () => navigate("auth");

    const logoutBtn = document.getElementById("logout-btn");
    if (logoutBtn) {
      logoutBtn.onclick = async () => {
        await api("/api/auth/logout", { method: "POST" });
        state.user = null;
        toast("Signed out.", "info");
        await navigate("home");
      };
    }

    appEl.querySelectorAll("[data-footer-nav]").forEach((btn) => {
      btn.onclick = () => navigate(btn.dataset.footerNav);
    });
    const footerDash = document.getElementById("footer-dash-btn");
    if (footerDash) footerDash.onclick = () => goToDashboard();
    appEl.querySelectorAll("[data-footer-cat]").forEach((btn) => {
      btn.onclick = () => {
        state.catalogCategory = btn.dataset.footerCat;
        navigate("quizzes");
      };
    });
  }

  function render() {
    if (state.view === "home") renderHome();
    else if (state.view === "quizzes") renderQuizzesCatalog();
    else if (state.view === "about") renderAbout();
    else if (state.view === "auth") renderAuth();
    else if (state.view === "dashboard") renderLearnerDashboard();
    else if (state.view === "history") renderLearnerHistory();
    else if (state.view === "runner") renderRunner();
    else if (state.view === "result") renderResultView();
    else if (state.view === "admin-overview") renderAdminOverview();
    else if (state.view === "admin-quizzes") renderAdminQuizzes();
    else if (state.view === "admin-quiz-detail") renderAdminQuizDetail();
    else if (state.view === "admin-bank") renderAdminBank();
    else if (state.view === "admin-results") renderAdminResults();
  }

  boot();
})();
