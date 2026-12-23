/* ==========================================================================
   ScoGuide — Landing Page, 4-Step Onboarding Wizard, Authenticated Dashboard,
   Guest Info Chat, Explorer & Concours
   ========================================================================== */
(() => {
  const VIEWS = [
    "dashboard",
    "onboarding",
    "chat",
    "universites-etat",
    "universites-privees",
    "ipes",
    "concours",
    "profile",
    "admin",
    "admin-rag",
  ];
  const DASH_TABS = ["overview", "cursus", "schools"];

  let currentUser = null;
  let activeView = "dashboard";
  let wizardStep = 1;
  let presetsCache = [];
  let domainsCache = [];
  let selectedDomains = new Set();
  let lastProfile = null;
  let lastAnalysis = null;
  let activeInstCategory = "all";
  let dashInstPage = 1;
  const DASH_INST_PER_PAGE = 6;
  let pubUnivLoaded = false;
  let pubUnivCache = [];
  let pubUnivPage = 1;
  let pubUnivSearchTimer = null;
  let privUnivLoaded = false;
  let privUnivCache = [];
  let privUnivPage = 1;
  let privUnivSearchTimer = null;
  let ipesLoaded = false;
  let ipesFiltersLoaded = false;
  let ipesCache = [];
  let ipesPage = 1;
  let ipesTotal = 0;
  let ipesTotalPages = 1;
  let ipesSearchTimer = null;
  let concoursLoaded = false;
  let concoursCache = [];
  let concoursPage = 1;
  const WORKSPACE_PER_PAGE = 6;

  // Coques principales (Landing Page publique vs Espace Applicatif)
  const landingScreen = document.getElementById("landing-screen");
  const appShell = document.getElementById("app-shell");
  const toastContainer = document.getElementById("sg-toast-container");
  const sidebarBackLandingBtn = document.getElementById("sidebar-back-landing-btn");
  const navLockDash = document.getElementById("nav-lock-dash");
  const navLockWizard = document.getElementById("nav-lock-wizard");
  const guestChatBanner = document.getElementById("guest-chat-banner");

  // Gates & Dashboard Ready
  const dashGuestGate = document.getElementById("dash-guest-gate");
  const dashEmptyGate = document.getElementById("dash-empty-gate");
  const dashEmptyTitle = document.getElementById("dash-empty-title");
  const dashReadyContent = document.getElementById("dash-ready-content");
  const dashGreeting = document.getElementById("dash-greeting");
  const dashProfilePills = document.getElementById("dash-profile-pills");

  // Wizard elements
  const wizardGuestGate = document.getElementById("wizard-guest-gate");
  const wizardMainCard = document.getElementById("wizard-main-card");
  const wizardPrevBtn = document.getElementById("wizard-prev-btn");
  const wizardNextBtn = document.getElementById("wizard-next-btn");
  const runAnalysisBtn = document.getElementById("run-analysis-btn");
  const wizardProgressFill = document.getElementById("wizard-progress-fill");
  const wizardLiveAvg = document.getElementById("wizard-live-avg");
  const wizardSummaryBox = document.getElementById("wizard-summary-box");
  const bulletinDropzone = document.getElementById("bulletin-dropzone");

  // Form controls
  const presetSelect = document.getElementById("dash-preset-select");
  const seriesSelect = document.getElementById("prof-series-select");
  const bulletinInput = document.getElementById("bulletin-file-input");
  const importBulletinBtn = document.getElementById("import-bulletin-btn");
  const parseFeedbackEl = document.getElementById("dash-parse-feedback");
  const profileForm = document.getElementById("orientation-profile-form");
  const levelInput = document.getElementById("prof-level");
  const systemInput = document.getElementById("prof-system");
  const seriesInput = document.getElementById("prof-series");
  const prevAvgInput = document.getElementById("prof-prev-avg");
  const villeInput = document.getElementById("prof-ville");
  const mobilityInput = document.getElementById("prof-mobility");
  const budgetInput = document.getElementById("prof-budget");
  const budgetDisplay = document.getElementById("prof-budget-display");
  const trackInput = document.getElementById("prof-track");
  const interestsInput = document.getElementById("prof-interests");
  const domainChipsEl = document.getElementById("dash-domain-chips");
  const subjectsTbody = document.getElementById("subjects-tbody");
  const addSubjectBtn = document.getElementById("add-subject-btn");

  // KPI & Dashboard results
  const kpiTopScore = document.getElementById("kpi-top-score");
  const kpiTopCursus = document.getElementById("kpi-top-cursus");
  const kpiAvg = document.getElementById("kpi-avg");
  const kpiPole = document.getElementById("kpi-pole");
  const kpiSchools = document.getElementById("kpi-schools");
  const kpiSchoolsSub = document.getElementById("kpi-schools-sub");
  const kpiEmp = document.getElementById("kpi-emp");
  const kpiTrajectory = document.getElementById("kpi-trajectory");
  const levelGuidanceEl = document.getElementById("analysis-level-guidance");
  const groupBarsEl = document.getElementById("group-bars-container");
  const hiddenInsightsEl = document.getElementById("hidden-insights-container");
  const cursusContainer = document.getElementById("recommended-cursus-container");
  const institutionsContainer = document.getElementById("recommended-institutions-container");
  const instCategoryPills = document.getElementById("inst-category-pills");

  // Concours
  const concoursPills = document.getElementById("concours-level-pills");
  const concoursGrid = document.getElementById("concours-grid");

  function esc(str) {
    return String(str ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  function formatFcfa(val) {
    return `${(Number(val) || 0).toLocaleString("fr-FR")} FCFA`;
  }

  function showToast(message, type = "info") {
    if (!toastContainer || !message) return;
    const toast = document.createElement("div");
    toast.className = `sg-toast ${type}`;
    toast.textContent = message;
    toastContainer.appendChild(toast);
    window.setTimeout(() => {
      toast.style.opacity = "0";
      toast.style.transition = "opacity 0.2s ease";
      window.setTimeout(() => toast.remove(), 220);
    }, 3400);
  }

  function renderScoreRing(score) {
    const pct = Math.max(0, Math.min(100, Number(score) || 0));
    const r = 21;
    const circ = 2 * Math.PI * r;
    const offset = circ * (1 - pct / 100);
    return `
      <div class="score-ring-wrap" aria-label="Score ${Math.round(pct)}%">
        <svg viewBox="0 0 54 54">
          <circle class="score-ring-bg" cx="27" cy="27" r="${r}"></circle>
          <circle class="score-ring-fg" cx="27" cy="27" r="${r}" stroke-dasharray="${circ.toFixed(1)}" stroke-dashoffset="${offset.toFixed(1)}"></circle>
        </svg>
        <span class="score-ring-text">${Math.round(pct)}%</span>
      </div>
    `;
  }

  function syncChoiceCards() {
    document.querySelectorAll("[data-level-val]").forEach((btn) => {
      btn.classList.toggle("active", btn.getAttribute("data-level-val") === levelInput.value);
    });
    document.querySelectorAll("[data-sys-val]").forEach((btn) => {
      btn.classList.toggle("active", btn.getAttribute("data-sys-val") === systemInput.value);
    });
    document.querySelectorAll("[data-track-val]").forEach((btn) => {
      btn.classList.toggle("active", btn.getAttribute("data-track-val") === trackInput.value);
    });
  }

  // ---------------------------------------------------------------------------
  // Shell Mode & Clean Django URL Sync (History API + popstate)
  // ---------------------------------------------------------------------------
  const ROUTE_TO_PATH = {
    landing: "/",
    dashboard: "/dashboard/",
    onboarding: "/onboarding/",
    chat: "/chat/",
    explorer: "/universites/",
    "universites-etat": "/universites-etat/",
    "universites-privees": "/universites-privees/",
    ipes: "/ipes/",
    concours: "/concours/",
    profile: "/profil/",
    admin: "/administration/",
    "admin-rag": "/administration/rag/",
  };

  const ROUTE_TO_TITLE = {
    landing: "ScoGuide — Orientation Scolaire & Post-Bac au Cameroun",
    dashboard: "Mon Tableau de Bord — ScoGuide",
    onboarding: "Mon Bilan d'Orientation — ScoGuide",
    chat: "Assistant d'Orientation — ScoGuide",
    explorer: "Universités d'État & IPES MINESUP — ScoGuide",
    "universites-etat": "Universités d'État — ScoGuide",
    "universites-privees": "Universités privées — ScoGuide",
    ipes: "IPES agréés MINESUP — ScoGuide",
    concours: "Grands Concours Nationaux — ScoGuide",
    profile: "Mon Profil & Compte — ScoGuide",
    admin: "Tableau de bord Administrateur — ScoGuide",
    "admin-rag": "Base de connaissances & Indexation — ScoGuide",
  };

  function resolveRouteFromPath(pathname) {
    const clean = (pathname || "/").replace(/\/+$/, "") || "/";
    if (clean === "/dashboard") return "dashboard";
    if (clean === "/onboarding") return "onboarding";
    if (clean === "/chat") return "chat";
    if (clean === "/universites" || clean === "/universites-etat") return "universites-etat";
    if (clean === "/universites-privees") return "universites-privees";
    if (clean === "/ipes") return "ipes";
    if (clean === "/concours") return "concours";
    if (clean === "/profil") return "profile";
    if (clean === "/administration/rag") return "admin-rag";
    if (clean === "/administration") return "admin";
    return "landing";
  }

  function syncBrowserUrl(routeKey, pushState = true) {
    const targetPath = ROUTE_TO_PATH[routeKey] || "/";
    const targetTitle = ROUTE_TO_TITLE[routeKey] || ROUTE_TO_TITLE.landing;
    document.title = targetTitle;
    if (!pushState || !window.history || !window.history.pushState) return;
    if (window.location.pathname !== targetPath) {
      window.history.pushState({ route: routeKey }, targetTitle, targetPath);
    }
  }

  const PUBLIC_PAGES = ["landing", "explorer", "concours"];
  let activePublicPage = "landing";
  let pubExpCategory = "public";
  let pubExpPage = 1;
  let pubPublicPage = 1;
  let pubPrivatePage = 1;
  let pubPublicAllCache = [];
  let pubExpFiltersLoaded = false;
  let pubExpSearchTimer = null;
  let pubConcCache = [];
  let pubConcLevel = "";
  let pubConcPage = 1;
  let activeBgLoads = 0;
  const PUB_PER_PAGE = 6;

  function beginPublicLoading() {
    activeBgLoads += 1;
    window.ScoGuideLoader?.start();
  }

  function endPublicLoading() {
    activeBgLoads = Math.max(0, activeBgLoads - 1);
    window.ScoGuideLoader?.stop();
  }

  function renderImGridSkeleton(gridEl, count = 6) {
    if (!gridEl) return;
    const cards = [];
    for (let i = 0; i < count; i += 1) {
      cards.push(`
        <div class="im-skeleton-card" aria-hidden="true">
          <div class="im-sk-head">
            <div class="im-sk-circle"></div>
            <div class="im-sk-lines">
              <div class="im-sk-line w-70"></div>
              <div class="im-sk-line w-40"></div>
            </div>
          </div>
          <div class="im-sk-banner">
            <div class="im-sk-line w-45"></div>
            <div class="im-sk-line w-85"></div>
          </div>
          <div class="im-sk-body">
            <div class="im-sk-line w-60"></div>
            <div class="im-sk-tags">
              <span class="im-sk-pill"></span>
              <span class="im-sk-pill"></span>
              <span class="im-sk-pill"></span>
            </div>
          </div>
        </div>
      `);
    }
    gridEl.innerHTML = cards.join("");
  }

  function syncPublicHeaderNav(pageName) {
    document.querySelectorAll("[data-public-page], [data-public-nav]").forEach((el) => {
      const target = el.getAttribute("data-public-page") || el.getAttribute("data-public-nav");
      if (el.classList.contains("im-nav-link")) {
        el.classList.toggle("active", target === pageName);
      }
    });
  }

  function showPublicPage(pageName, opts = {}) {
    const page = PUBLIC_PAGES.includes(pageName) ? pageName : "landing";
    const pushState = opts.pushState !== false;
    activePublicPage = page;

    landingScreen.classList.remove("hidden");
    appShell.classList.add("hidden");
    document.documentElement.classList.add("landing-active");
    document.body.classList.add("landing-active");

    PUBLIC_PAGES.forEach((p) => {
      const el = document.getElementById(`public-page-${p}`);
      if (el) el.classList.toggle("hidden", p !== page);
    });

    syncPublicHeaderNav(page);
    syncBrowserUrl(page, pushState);
    window.scrollTo({ top: 0, behavior: "instant" });
    window.requestAnimationFrame(updateLandingScrollUi);

    if (page === "explorer") {
      loadPublicExplorerData();
    } else if (page === "concours") {
      loadPublicConcoursData(pubConcLevel);
    }
  }

  function showLanding(opts = {}) {
    showPublicPage("landing", opts);
  }

  function showApp(targetView, opts = {}) {
    const pushState = opts.pushState !== false;
    let requested = targetView || (currentUser ? "dashboard" : "chat");
    if (requested === "explorer") requested = "universites-etat";

    // En mode invité (non connecté), les pages Annuaire et Concours restent
    // dans le portail public cohérent (header + pages propres + footer, SANS sidebar dashboard).
    const isEstabRoute = ["universites-etat", "universites-privees", "ipes"].includes(requested);
    if (!currentUser && (isEstabRoute || requested === "concours")) {
      if (isEstabRoute) {
        pubExpCategory = requested === "universites-privees" ? "private" : requested === "ipes" ? "ipes" : "public";
        const catSel = document.getElementById("pub-exp-cat-select");
        if (catSel) catSel.value = pubExpCategory;
        showPublicPage("explorer", { pushState });
      } else {
        showPublicPage("concours", { pushState });
      }
      return;
    }

    landingScreen.classList.add("hidden");
    appShell.classList.remove("hidden");
    document.documentElement.classList.remove("landing-active");
    document.body.classList.remove("landing-active");
    window.requestAnimationFrame(updateLandingScrollUi);

    updateGuestIndicators();
    switchView(requested, { pushState });
  }

  function updateGuestIndicators() {
    const isGuest = !currentUser;
    const isAdmin = Boolean(currentUser && currentUser.role === "admin");
    appShell.classList.toggle("guest-chat-mode", isGuest);
    appShell.classList.toggle("admin-mode", isAdmin);
    navLockDash?.classList.toggle("hidden", !isGuest);
    navLockWizard?.classList.toggle("hidden", !isGuest);
    guestChatBanner?.classList.toggle("hidden", !isGuest);
    sidebarBackLandingBtn?.classList.toggle("hidden", !isGuest);
    document.getElementById("topbar-guest-nav")?.classList.toggle("hidden", !isGuest);
    document.getElementById("topbar-register-btn")?.classList.toggle("hidden", !isGuest);
    document.getElementById("pub-conc-sync-btn")?.classList.toggle("hidden", !isAdmin);
  }

  function syncDashboardState() {
    if (!currentUser) {
      dashGuestGate.classList.remove("hidden");
      dashEmptyGate.classList.add("hidden");
      dashReadyContent.classList.add("hidden");
      return;
    }
    dashGuestGate.classList.add("hidden");
    if (lastAnalysis && lastAnalysis.kpis) {
      dashEmptyGate.classList.add("hidden");
      dashReadyContent.classList.remove("hidden");
    } else {
      const firstName = (currentUser.full_name || "Étudiant").split(" ")[0];
      dashEmptyTitle.textContent = `Bienvenue ${firstName} ! Complète ton bilan en 4 étapes rapides`;
      dashEmptyGate.classList.remove("hidden");
      dashReadyContent.classList.add("hidden");
    }
  }

  function syncWizardAuthState() {
    if (!currentUser) {
      wizardGuestGate.classList.remove("hidden");
      wizardMainCard.classList.add("hidden");
    } else {
      wizardGuestGate.classList.add("hidden");
      wizardMainCard.classList.remove("hidden");
    }
  }

  function syncProfilePageState() {
    const guestGate = document.getElementById("profile-page-guest-gate");
    const readyWrap = document.getElementById("profile-page-ready");
    if (!guestGate || !readyWrap) return;

    if (!currentUser) {
      guestGate.classList.remove("hidden");
      readyWrap.classList.add("hidden");
      return;
    }

    guestGate.classList.add("hidden");
    readyWrap.classList.remove("hidden");

    const name = (currentUser.full_name || "Utilisateur").trim();
    const parts = name.split(/\s+/).filter(Boolean);
    const initials = parts.length > 1 ? (parts[0][0] + parts[parts.length - 1][0]).toUpperCase() : name.slice(0, 2).toUpperCase();
    const isAdmin = currentUser.role === "admin";

    const avatarEl = document.getElementById("prof-page-avatar");
    const nameEl = document.getElementById("prof-page-name");
    const roleEl = document.getElementById("prof-page-role");
    const emailEl = document.getElementById("prof-page-email");
    const pillsEl = document.getElementById("prof-page-pills");
    const fullnameInput = document.getElementById("prof-page-fullname");
    const emailInput = document.getElementById("prof-page-email-input");
    const bacInput = document.getElementById("prof-page-bac-input");

    if (avatarEl) avatarEl.textContent = initials || "U";
    if (nameEl) nameEl.textContent = name;
    if (roleEl) {
      roleEl.textContent = isAdmin ? "Administrateur" : "Compte utilisateur";
      roleEl.className = isAdmin ? "st-pill-mint" : "st-pill-neutral";
    }
    if (emailEl) emailEl.textContent = currentUser.email || "";
    if (fullnameInput) fullnameInput.value = name;
    if (emailInput) emailInput.value = currentUser.email || "";
    if (bacInput) bacInput.value = currentUser.bac_series || "";

    if (pillsEl) {
      const createdDate = currentUser.created_at
        ? new Date(currentUser.created_at).toLocaleDateString("fr-FR", { day: "2-digit", month: "long", year: "numeric" })
        : "";
      const convCount = Number(currentUser.conversation_count || 0);
      pillsEl.innerHTML = [
        currentUser.bac_series ? `<span class="meta-tag public">${esc(currentUser.bac_series)}</span>` : "",
        `<span class="meta-tag">${convCount} discussion${convCount > 1 ? "s" : ""}</span>`,
        createdDate ? `<span class="meta-tag">Inscrit le ${esc(createdDate)}</span>` : "",
      ]
        .filter(Boolean)
        .join("");
    }
  }

  function switchView(viewName, opts = {}) {
    if (viewName === "explorer") viewName = "universites-etat";
    if (!VIEWS.includes(viewName)) viewName = currentUser ? (currentUser.role === "admin" ? "admin" : "dashboard") : "chat";
    // Un administrateur gère le système : il n'utilise pas les vues étudiantes (recommandations / bilan / chat élève)
    if (currentUser && currentUser.role === "admin" && ["dashboard", "onboarding", "chat"].includes(viewName)) {
      viewName = "admin";
    }
    activeView = viewName;
    syncBrowserUrl(viewName, opts.pushState !== false);

    VIEWS.forEach((v) => {
      const el = document.getElementById(`view-${v}`);
      if (el) el.classList.toggle("hidden", v !== viewName);
    });

    document.querySelectorAll("[data-view]").forEach((btn) => {
      btn.classList.toggle("active", btn.getAttribute("data-view") === viewName);
    });
    document.getElementById("open-profile-btn")?.classList.toggle("active", viewName === "profile");

    const VIEW_HEADINGS = {
      dashboard: "Tableau de bord",
      onboarding: "Mon bilan d'orientation",
      chat: "Assistant d'orientation",
      "universites-etat": "Universités d'État",
      "universites-privees": "Universités privées",
      ipes: "IPES agréés MINESUP",
      concours: "Concours nationaux",
      profile: "Mon profil",
      admin: "Administration Plateforme",
      "admin-rag": "Base de connaissances",
    };
    const topbarHeading = document.getElementById("topbar-view-heading");
    if (topbarHeading) {
      topbarHeading.textContent = VIEW_HEADINGS[viewName] || "Tableau de bord";
    }

    if (appShell.classList.contains("sidebar-open")) {
      appShell.classList.remove("sidebar-open");
    }

    if (viewName === "dashboard") {
      syncDashboardState();
    } else if (viewName === "onboarding") {
      syncWizardAuthState();
      setWizardStep(1);
    } else if (viewName === "profile") {
      syncProfilePageState();
    } else if (viewName === "admin") {
      syncAdminDashboardState();
    } else if (viewName === "admin-rag") {
      syncAdminRagState();
    } else if (viewName === "universites-etat" && !pubUnivLoaded) {
      loadPubUnivData(true);
    } else if (viewName === "universites-privees" && !privUnivLoaded) {
      loadPrivUnivData(true);
    } else if (viewName === "ipes" && !ipesLoaded) {
      loadIpesPageData(true);
    } else if (viewName === "concours" && !concoursLoaded) {
      loadConcoursData("");
    }
    window.requestAnimationFrame(updateLandingScrollUi);
  }

  function switchDashTab(tabName) {
    if (!DASH_TABS.includes(tabName)) tabName = "overview";
    DASH_TABS.forEach((t) => {
      const panel = document.getElementById(`dash-panel-${t}`);
      if (panel) panel.classList.toggle("hidden", t !== tabName);
    });
    document.querySelectorAll("[data-dash-tab]").forEach((btn) => {
      btn.classList.toggle("active", btn.getAttribute("data-dash-tab") === tabName);
    });
  }

  window.ScoGuideSwitchView = (viewName) => {
    showApp(viewName);
  };

  // ---------------------------------------------------------------------------
  // 4-Step Onboarding Wizard Logic
  // ---------------------------------------------------------------------------
  function setWizardStep(step) {
    wizardStep = Math.max(1, Math.min(4, Number(step) || 1));

    document.querySelectorAll(".wizard-step").forEach((el) => {
      el.classList.toggle("hidden", Number(el.getAttribute("data-step")) !== wizardStep);
    });

    document.querySelectorAll(".step-dot").forEach((btn) => {
      const n = Number(btn.getAttribute("data-step-jump"));
      btn.classList.toggle("active", n === wizardStep);
      btn.classList.toggle("done", n < wizardStep);
    });

    wizardPrevBtn.classList.toggle("hidden", wizardStep === 1);
    wizardNextBtn.classList.toggle("hidden", wizardStep === 4);
    runAnalysisBtn.classList.toggle("hidden", wizardStep !== 4);
    if (wizardProgressFill) {
      wizardProgressFill.style.width = `${wizardStep * 25}%`;
    }
    const stepCounterEl = document.getElementById("wizard-step-counter");
    if (stepCounterEl) {
      stepCounterEl.textContent = `Étape ${wizardStep} sur 4`;
    }

    if (wizardStep === 2) updateLiveWeightedAverage();
    if (wizardStep === 4) renderWizardSummary();
  }

  function validateWizardStep(step) {
    if (step === 1) {
      if (!levelInput?.value || !systemInput?.value) {
        showParseFeedback("Veuillez sélectionner votre niveau actuel et votre sous-système éducatif.", true);
        return false;
      }
      if (!seriesInput || seriesInput.value.trim().length < 2) {
        showParseFeedback("Veuillez indiquer votre série ou classe exacte (ex. Terminale C, Bac D, GCE Science) avant de continuer.", true);
        seriesInput?.focus();
        return false;
      }
      const rawPrev = (prevAvgInput?.value || "").trim();
      if (rawPrev !== "") {
        const val = parseFloat(rawPrev);
        if (Number.isNaN(val) || val < 0 || val > 20) {
          showParseFeedback("La moyenne antérieure doit être comprise entre 0 et 20.", true);
          prevAvgInput?.focus();
          return false;
        }
      }
      return true;
    }

    if (step === 2) {
      const rows = Array.from(subjectsTbody.querySelectorAll("tr"));
      for (const tr of rows) {
        const matiere = (tr.querySelector(".sub-matiere")?.value || "").trim();
        const noteEl = tr.querySelector(".sub-note");
        const intervalEl = tr.querySelector(".sub-interval");
        const coefEl = tr.querySelector(".sub-coef");
        const rawNote = (noteEl?.value || "").trim();
        const rawInterval = (intervalEl?.value || "").trim();
        const rawCoef = (coefEl?.value || "").trim();
        const hasGrade = gradeInputMode === "interval" ? rawInterval !== "" || rawNote !== "" : rawNote !== "" || rawInterval !== "";

        if (hasGrade) {
          if (!matiere) {
            showParseFeedback("Veuillez renseigner le nom de chaque matière notée.", true);
            tr.querySelector(".sub-matiere")?.focus();
            return false;
          }
          const resolvedNote = gradeInputMode === "interval"
            ? (rawInterval !== "" ? parseFloat(rawInterval) : parseFloat(rawNote))
            : (rawNote !== "" ? parseFloat(rawNote) : parseFloat(rawInterval));
          if (Number.isNaN(resolvedNote) || resolvedNote < 0 || resolvedNote > 20) {
            showParseFeedback(`La note de « ${matiere} » doit être comprise entre 0 et 20.`, true);
            (gradeInputMode === "interval" ? intervalEl : noteEl)?.focus();
            return false;
          }
          if (rawCoef !== "") {
            const coef = parseFloat(rawCoef);
            if (Number.isNaN(coef) || coef <= 0 || coef > 12) {
              showParseFeedback(`Le coefficient de « ${matiere} » doit être compris entre 0,5 et 12 (ou laissé vide).`, true);
              coefEl?.focus();
              return false;
            }
          }
        }
      }

      if (!collectSubjects().length) {
        showParseFeedback("Veuillez indiquer au moins une matière avec sa note (/20) ou son intervalle estimé (ou importer votre bulletin).", true);
        (gradeInputMode === "interval"
          ? subjectsTbody.querySelector(".sub-interval")
          : subjectsTbody.querySelector(".sub-note"))?.focus();
        return false;
      }
      return true;
    }

    if (step === 3) {
      const hasInterests = (interestsInput?.value || "").trim().length >= 3;
      if (selectedDomains.size === 0 && !hasInterests) {
        showParseFeedback("Veuillez sélectionner au moins un domaine qui vous attire ou décrire vos centres d'intérêt avant de continuer.", true);
        interestsInput?.focus();
        return false;
      }
      return true;
    }

    if (step === 4) {
      if (!villeInput || villeInput.value.trim().length < 2) {
        showParseFeedback("Veuillez renseigner votre ville de résidence ou cible avant de générer vos recommandations.", true);
        villeInput?.focus();
        return false;
      }
      const budget = parseInt(budgetInput?.value || "0", 10);
      if (Number.isNaN(budget) || budget < 50000) {
        showParseFeedback("Veuillez sélectionner un budget annuel valide (minimum 50 000 FCFA).", true);
        budgetInput?.focus();
        return false;
      }
      return true;
    }

    return true;
  }

  function tryGoToWizardStep(targetStep) {
    const dest = Math.max(1, Math.min(4, Number(targetStep) || 1));
    if (dest <= wizardStep) {
      hideParseFeedback();
      setWizardStep(dest);
      return true;
    }
    for (let s = wizardStep; s < dest; s += 1) {
      if (s !== wizardStep) setWizardStep(s);
      if (!validateWizardStep(s)) {
        return false;
      }
    }
    hideParseFeedback();
    setWizardStep(dest);
    return true;
  }

  function updateLiveWeightedAverage() {
    const subs = collectSubjects();
    if (!subs.length) {
      wizardLiveAvg.textContent = "— / 20";
      return null;
    }
    let num = 0;
    let den = 0;
    subs.forEach((s) => {
      num += s.note * s.coef;
      den += s.coef;
    });
    const avg = den > 0 ? num / den : 0;
    wizardLiveAvg.textContent = `${avg.toFixed(2)} / 20`;
    return avg;
  }

  function renderWizardSummary() {
    const subs = collectSubjects();
    const avg = updateLiveWeightedAverage();
    const budget = parseInt(budgetInput.value, 10) || 500000;
    const domTxt = selectedDomains.size ? Array.from(selectedDomains).join(", ") : "Détectés automatiquement via tes notes";
    wizardSummaryBox.innerHTML = `
      <strong>Récapitulatif avant analyse :</strong><br/>
      • <strong>Scolarité :</strong> ${esc(seriesInput.value || levelInput.options[levelInput.selectedIndex].text)} (${esc(systemInput.value)})<br/>
      • <strong>Notes :</strong> ${subs.length} matière(s) saisie(s)${avg !== null ? ` · Moyenne pondérée : <strong>${avg.toFixed(2)}/20</strong>` : ""}<br/>
      • <strong>Préférences :</strong> ${esc(domTxt)}<br/>
      • <strong>Budget &amp; localisation :</strong> max ${esc(formatFcfa(budget))}/an · ${esc(villeInput.value || "Tout le Cameroun")}
    `;
  }

  // ---------------------------------------------------------------------------
  // Flexible Subject Table (notes exactes OU par intervalle + coefs optionnels)
  // ---------------------------------------------------------------------------
  let gradeInputMode = "exact"; // "exact" | "interval"

  const GRADE_INTERVALS = [
    { value: "19", label: "18 – 20 · Excellent (A+)" },
    { value: "17", label: "16 – 18 · Très Bien (A)" },
    { value: "15", label: "14 – 16 · Bien (B)" },
    { value: "13", label: "12 – 14 · Assez Bien (C)" },
    { value: "11", label: "10 – 12 · Passable (D)" },
    { value: "9", label: "8 – 10 · Insuffisant (E)" },
    { value: "6.5", label: "< 8 · En difficulté (F)" },
  ];

  function noteToIntervalValue(note) {
    const n = parseFloat(note);
    if (Number.isNaN(n)) return "";
    if (n >= 18) return "19";
    if (n >= 16) return "17";
    if (n >= 14) return "15";
    if (n >= 12) return "13";
    if (n >= 10) return "11";
    if (n >= 8) return "9";
    return "6.5";
  }

  function setGradeInputMode(mode) {
    gradeInputMode = mode === "interval" ? "interval" : "exact";
    document.querySelectorAll("[data-grade-mode]").forEach((btn) => {
      btn.classList.toggle("active", btn.getAttribute("data-grade-mode") === gradeInputMode);
    });
    const thNote = document.getElementById("th-note-col");
    if (thNote) {
      thNote.textContent = gradeInputMode === "interval" ? "Intervalle de note" : "Note /20";
    }
    Array.from(subjectsTbody.querySelectorAll("tr")).forEach((tr) => {
      const noteEl = tr.querySelector(".sub-note");
      const intEl = tr.querySelector(".sub-interval");
      if (noteEl && intEl) {
        if (gradeInputMode === "interval" && !intEl.value && noteEl.value !== "") {
          intEl.value = noteToIntervalValue(noteEl.value);
        } else if (gradeInputMode === "exact" && noteEl.value === "" && intEl.value !== "") {
          noteEl.value = intEl.value;
        }
        noteEl.classList.toggle("hidden", gradeInputMode === "interval");
        intEl.classList.toggle("hidden", gradeInputMode !== "interval");
      }
    });
    updateLiveWeightedAverage();
  }

  function addSubjectRow(sub = { matiere: "", note: "", coef: "", groupe: "1er Groupe (Sciences)" }) {
    const noteVal = sub.note === 0 || (sub.note !== "" && sub.note !== null && sub.note !== undefined) ? sub.note : "";
    const coefVal = sub.coef !== "" && sub.coef !== null && sub.coef !== undefined ? sub.coef : "";
    const intVal = noteVal !== "" ? noteToIntervalValue(noteVal) : "";
    const intervalOpts = [
      `<option value="">— Intervalle —</option>`,
      ...GRADE_INTERVALS.map(
        (g) => `<option value="${g.value}"${g.value === intVal ? " selected" : ""}>${esc(g.label)}</option>`
      ),
    ].join("");

    const tr = document.createElement("tr");
    tr.innerHTML = `
      <td><input type="text" class="sub-matiere" placeholder="Ex. Mathématiques, TP, Anglais…" value="${esc(sub.matiere || "")}" /></td>
      <td style="width:${gradeInputMode === "interval" ? "185px" : "130px"};">
        <input type="number" class="sub-note${gradeInputMode === "interval" ? " hidden" : ""}" min="0" max="20" step="0.01" placeholder="Ex. 14" value="${esc(noteVal)}" />
        <select class="sub-interval${gradeInputMode === "interval" ? "" : " hidden"}" aria-label="Intervalle de note">${intervalOpts}</select>
      </td>
      <td style="width:110px;"><input type="number" class="sub-coef" min="0.5" max="12" step="0.5" placeholder="Optionnel" value="${esc(coefVal)}" /></td>
      <td style="width:205px;"><input type="text" class="sub-groupe" placeholder="Ex. 1er Groupe / Ens. Pro" value="${esc(sub.groupe || "Général")}" /></td>
      <td style="width:36px;text-align:center;"><button type="button" class="sub-del-btn" title="Retirer">&times;</button></td>
    `;
    tr.querySelector(".sub-del-btn").addEventListener("click", () => {
      if (subjectsTbody.children.length > 1) {
        tr.remove();
        updateLiveWeightedAverage();
      }
    });
    const noteInput = tr.querySelector(".sub-note");
    const intervalSelect = tr.querySelector(".sub-interval");
    noteInput.addEventListener("input", () => {
      intervalSelect.value = noteToIntervalValue(noteInput.value);
      updateLiveWeightedAverage();
    });
    intervalSelect.addEventListener("change", () => {
      noteInput.value = intervalSelect.value;
      updateLiveWeightedAverage();
    });
    tr.querySelector(".sub-coef").addEventListener("input", updateLiveWeightedAverage);
    subjectsTbody.appendChild(tr);
  }

  function setSubjects(list) {
    subjectsTbody.innerHTML = "";
    (list && list.length ? list : [{ matiere: "", note: "", coef: "", groupe: "1er Groupe" }]).forEach((s) =>
      addSubjectRow(s)
    );
    updateLiveWeightedAverage();
  }

  function collectSubjects() {
    const items = [];
    Array.from(subjectsTbody.querySelectorAll("tr")).forEach((tr) => {
      const matiere = (tr.querySelector(".sub-matiere")?.value || "").trim();
      const rawNote = (tr.querySelector(".sub-note")?.value || "").trim();
      const rawInterval = (tr.querySelector(".sub-interval")?.value || "").trim();
      const rawCoef = (tr.querySelector(".sub-coef")?.value || "").trim();

      const resolvedRaw = gradeInputMode === "interval"
        ? (rawInterval !== "" ? rawInterval : rawNote)
        : (rawNote !== "" ? rawNote : rawInterval);
      const note = resolvedRaw === "" ? NaN : parseFloat(resolvedRaw);
      // Coefficient strictement optionnel : vaut 1 par défaut si non renseigné
      const parsedCoef = rawCoef === "" ? 1 : parseFloat(rawCoef);
      const coef = !Number.isNaN(parsedCoef) && parsedCoef > 0 ? parsedCoef : 1;
      const groupe = (tr.querySelector(".sub-groupe")?.value || "Général").trim() || "Général";
      if (matiere && !Number.isNaN(note) && note >= 0 && note <= 20) {
        items.push({ matiere, note, coef, groupe });
      }
    });
    return items;
  }

  function subjectsForSeriesName(seriesLabel) {
    const s = (seriesLabel || "").toLowerCase();
    const mk = (arr) => arr.map(([matiere, groupe]) => ({ matiere, note: "", coef: "", groupe }));
    if (s.includes("gce") && (s.includes("s1") || s.includes("s3") || s.includes("computer") || s.includes("science"))) {
      return mk([
        ["Mathematics", "Core Sciences"],
        ["Physics", "Core Sciences"],
        ["Chemistry", "Core Sciences"],
        ["Computer Science / ICT", "Technology"],
        ["English Language", "Languages"],
      ]);
    }
    if (s.includes("gce") && (s.includes("s2") || s.includes("s4") || s.includes("s5"))) {
      return mk([
        ["Biology", "Core Sciences"],
        ["Chemistry", "Core Sciences"],
        ["Physics / Mathematics", "Core Sciences"],
        ["Food Science / Geography", "Applied Sciences"],
        ["English Language", "Languages"],
      ]);
    }
    if (s.includes("gce") && (s.includes("c1") || s.includes("c2") || s.includes("c3") || s.includes("accounting"))) {
      return mk([
        ["Accounting", "Commercial"],
        ["Economics", "Commercial"],
        ["Mathematics / Management", "Commercial"],
        ["Commerce / Office Practice", "Commercial"],
        ["English Language", "Languages"],
      ]);
    }
    if (s.includes("gce") && s.includes("tvee")) {
      return mk([
        ["Technical Practical / Workshop", "Technical & Practical"],
        ["Engineering Drawing / Specialty", "Technical & Practical"],
        ["Mathematics", "General"],
        ["Physics / Applied Science", "General"],
        ["English Language", "Languages"],
      ]);
    }
    if (s.includes("gce") && (s.includes("a1") || s.includes("a2") || s.includes("a3") || s.includes("a4") || s.includes("o-level"))) {
      return mk([
        ["English Literature / Language", "Arts & Humanities"],
        ["History / Geography", "Arts & Humanities"],
        ["Economics / Law / Philosophy", "Social Sciences"],
        ["French", "Languages"],
        ["Mathematics", "General"],
      ]);
    }
    if (s.includes("esf") || s.includes("home economics")) {
      return mk([
        ["Économie Sociale & Familiale", "Enseignement Professionnel"],
        ["Nutrition & Puériculture", "Enseignement Professionnel"],
        ["Sciences Physiques & Chimie", "Sciences"],
        ["Biologie / Hygiène", "Sciences"],
        ["Français", "Enseignement Général"],
        ["Anglais", "Enseignement Général"],
      ]);
    }
    if (s.includes("ho ") || s.includes("hot") || s.includes("hôtellerie") || s.includes("ih ")) {
      return mk([
        ["Travaux Pratiques (Hôtellerie / Mode)", "Enseignement Professionnel"],
        ["Technologie Professionnelle", "Enseignement Professionnel"],
        ["Gestion & Accueil", "Gestion"],
        ["Français", "Langues"],
        ["Anglais", "Langues"],
      ]);
    }
    if (s.includes("cg ") || s.includes("g2") || s.includes("aca") || s.includes("g1") || s.includes("acc") || s.includes("g3") || s.includes("fig")) {
      return mk([
        ["Comptabilité & Gestion", "Enseignement Professionnel"],
        ["Économie & Droit", "Enseignement Professionnel"],
        ["Commerce / Communication / Fiscalité", "Enseignement Professionnel"],
        ["Informatique de Gestion", "Enseignement Professionnel"],
        ["Mathématiques Appliquées", "Enseignement Général"],
        ["Français", "Enseignement Général"],
        ["Anglais", "Enseignement Général"],
      ]);
    }
    if (s.includes("f4") || s.includes("génie civil") || s.includes("cma")) {
      return mk([
        ["Travaux Pratiques / Atelier", "Enseignement Professionnel"],
        ["Dessin Technique & Construction", "Enseignement Professionnel"],
        ["Topographie / Matériaux", "Enseignement Professionnel"],
        ["Mathématiques", "Enseignement Général"],
        ["Physique", "Enseignement Général"],
        ["Français / Anglais", "Enseignement Général"],
      ]);
    }
    if (/\b(f1|f2|f3|f5|f6|ma|mavelec|mem|mise|e)\b/.test(s)) {
      return mk([
        ["Travaux Pratiques / Atelier", "Enseignement Professionnel"],
        ["Technologie Industrielle (Méca / Élec / Froid)", "Enseignement Professionnel"],
        ["Dessin Industriel / Schéma", "Enseignement Professionnel"],
        ["Mathématiques", "Sciences"],
        ["Physique / Chimie", "Sciences"],
        ["Informatique", "Technologies"],
        ["Français / Anglais", "Langues"],
      ]);
    }
    if (s.includes("f7") || s.includes("f8")) {
      return mk([
        ["Biologie / Sciences Médico-Sociales", "Enseignement Professionnel"],
        ["Chimie / Travaux Pratiques Labo", "Enseignement Professionnel"],
        ["Mathématiques", "Sciences"],
        ["Physique", "Sciences"],
        ["Français", "Langues"],
        ["Anglais", "Langues"],
      ]);
    }
    if (s.includes("série b") || s.includes("ses")) {
      return mk([
        ["Sciences Économiques & Sociales", "1er Groupe (Éco & Social)"],
        ["Mathématiques", "1er Groupe (Éco & Social)"],
        ["Histoire-Géographie", "2e Groupe (Lettres & Humaines)"],
        ["Français / Philosophie", "2e Groupe (Lettres & Humaines)"],
        ["Anglais", "2e Groupe (Lettres & Humaines)"],
      ]);
    }
    if (/\bsérie\s*a[1-5]|\babi\b/.test(s)) {
      return mk([
        ["Français / Littérature", "1er Groupe (Lettres)"],
        ["Philosophie", "1er Groupe (Lettres)"],
        ["Anglais", "1er Groupe (Lettres)"],
        ["Langue Vivante 2 / Classique", "1er Groupe (Lettres)"],
        ["Histoire-Géographie", "2e Groupe (Sciences Humaines)"],
        ["Mathématiques", "2e Groupe (Complémentaire)"],
      ]);
    }
    if (s.includes("série ti")) {
      return mk([
        ["Informatique & Algorithmique", "1er Groupe (Tech & Sciences)"],
        ["Systèmes & Réseaux", "1er Groupe (Tech & Sciences)"],
        ["Mathématiques", "1er Groupe (Tech & Sciences)"],
        ["Physique", "1er Groupe (Tech & Sciences)"],
        ["Anglais", "2e Groupe (Lettres & Langues)"],
        ["Français / Philosophie", "2e Groupe (Lettres & Langues)"],
      ]);
    }
    if (s.includes("série c") || s.includes("série s")) {
      return mk([
        ["Mathématiques", "1er Groupe (Sciences)"],
        ["Physique", "1er Groupe (Sciences)"],
        ["Chimie", "1er Groupe (Sciences)"],
        ["Informatique", "1er Groupe (Sciences)"],
        ["SVT", "1er Groupe (Sciences)"],
        ["Français / Philosophie", "2e Groupe (Lettres & Langues)"],
        ["Anglais", "2e Groupe (Lettres & Langues)"],
      ]);
    }
    if (s.includes("3ème") || s.includes("bepc")) {
      return mk([
        ["Mathématiques", "Sciences"],
        ["Physique-Chimie / PCT", "Sciences"],
        ["SVT", "Sciences"],
        ["Informatique", "Technologies"],
        ["Français", "Langues & Lettres"],
        ["Anglais", "Langues & Lettres"],
        ["Histoire-Géographie / ECM", "Sciences Humaines"],
      ]);
    }
    if (s.includes("cap") || s.includes("minefop")) {
      return mk([
        ["Travaux Pratiques / Métier", "Pratique & Professionnel"],
        ["Technologie du Métier", "Pratique & Professionnel"],
        ["Mathématiques / Calcul Pro", "Enseignement Général"],
        ["Français / Communication", "Enseignement Général"],
      ]);
    }
    // Défaut scientifique (Série D)
    return mk([
      ["SVT", "1er Groupe (Sciences)"],
      ["Chimie", "1er Groupe (Sciences)"],
      ["Mathématiques", "1er Groupe (Sciences)"],
      ["Physique", "1er Groupe (Sciences)"],
      ["Informatique", "1er Groupe (Sciences)"],
      ["Français / Philosophie", "2e Groupe (Lettres & Langues)"],
      ["Anglais", "2e Groupe (Lettres & Langues)"],
    ]);
  }

  function renderDomainChips() {
    domainChipsEl.innerHTML = "";
    domainsCache.forEach((d) => {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "domain-chip" + (selectedDomains.has(d.label) ? " selected" : "");
      btn.textContent = d.label;
      btn.addEventListener("click", () => {
        if (selectedDomains.has(d.label)) selectedDomains.delete(d.label);
        else selectedDomains.add(d.label);
        btn.classList.toggle("selected", selectedDomains.has(d.label));
      });
      domainChipsEl.appendChild(btn);
    });
  }

  function applyPreset(presetId) {
    const preset = presetsCache.find((p) => p.id === presetId);
    if (!preset) return;
    levelInput.value = preset.level || "terminale_bac";
    systemInput.value = preset.system || "francophone";
    seriesInput.value = preset.series || "";
    syncChoiceCards();
    // Prépare uniquement les intitulés et groupes de matières, sans aucune note ni coefficient pré-rempli
    const blankSubjects = (preset.subjects || []).map((s) => ({
      matiere: s.matiere || "",
      note: "",
      coef: "",
      groupe: s.groupe || "Général",
    }));
    setSubjects(blankSubjects);
  }

  function populateProfileForm(profile) {
    if (!profile || typeof profile !== "object") return;
    if (profile.level) levelInput.value = profile.level;
    if (profile.system) systemInput.value = profile.system;
    if (profile.series !== undefined) {
      seriesInput.value = profile.series;
      if (seriesSelect) {
        const matchOpt = Array.from(seriesSelect.options).find((o) => o.value === profile.series);
        seriesSelect.value = matchOpt ? profile.series : (profile.series ? "__custom__" : "");
      }
    }
    if (profile.moyenne_anterieure !== undefined && profile.moyenne_anterieure !== null && profile.moyenne_anterieure !== "") {
      prevAvgInput.value = profile.moyenne_anterieure;
    }
    if (profile.ville !== undefined) villeInput.value = profile.ville;
    if (profile.mobility) mobilityInput.value = profile.mobility;
    if (profile.budget_max_fcfa !== undefined) {
      budgetInput.value = profile.budget_max_fcfa;
      budgetDisplay.textContent = formatFcfa(profile.budget_max_fcfa);
    }
    if (profile.preferred_track) trackInput.value = profile.preferred_track;
    syncChoiceCards();
    if (profile.interests_text !== undefined) interestsInput.value = profile.interests_text;
    if (Array.isArray(profile.preferred_domains)) {
      selectedDomains = new Set(profile.preferred_domains);
      renderDomainChips();
    }
    if (Array.isArray(profile.subjects) && profile.subjects.length) {
      setSubjects(profile.subjects);
    }
  }

  function collectProfilePayload() {
    return {
      level: levelInput.value,
      system: systemInput.value,
      series: seriesInput.value.trim(),
      moyenne_anterieure: prevAvgInput.value ? parseFloat(prevAvgInput.value) : null,
      ville: villeInput.value.trim(),
      mobility: mobilityInput.value,
      budget_max_fcfa: parseInt(budgetInput.value, 10) || 500000,
      preferred_track: trackInput.value,
      interests_text: interestsInput.value.trim(),
      preferred_domains: Array.from(selectedDomains),
      subjects: collectSubjects(),
    };
  }

  function showParseFeedback(msg, isError = false) {
    parseFeedbackEl.textContent = msg;
    parseFeedbackEl.classList.toggle("error", isError);
    parseFeedbackEl.classList.remove("hidden");
  }

  function hideParseFeedback() {
    parseFeedbackEl.textContent = "";
    parseFeedbackEl.classList.add("hidden");
  }

  // ---------------------------------------------------------------------------
  // Bulletin Import (Authenticated Only)
  // ---------------------------------------------------------------------------
  async function handleBulletinFile(file) {
    if (!file) return;
    parseFeedbackEl.classList.remove("hidden", "error");
    parseFeedbackEl.classList.add("is-loading");
    parseFeedbackEl.innerHTML = `<span class="sg-btn-spinner" aria-hidden="true"></span><span>Analyse du bulletin « ${esc(file.name)} » en cours…</span>`;
    bulletinDropzone?.classList.add("is-loading");
    const prevBtnHtml = importBulletinBtn?.innerHTML || "Choisir un fichier";
    if (importBulletinBtn) {
      importBulletinBtn.disabled = true;
      importBulletinBtn.innerHTML = `<span class="sg-btn-spinner" aria-hidden="true"></span><span>Extraction…</span>`;
    }

    const formData = new FormData();
    formData.append("file", file);
    try {
      const res = await fetch("/api/orientation/parse-bulletin", {
        method: "POST",
        body: formData,
      });
      const data = await res.json();
      parseFeedbackEl.classList.remove("is-loading");
      if (!res.ok || !data.ok) {
        showParseFeedback(data.error || "Impossible de lire ce bulletin.", true);
        return;
      }
      if (data.series || data.classe) seriesInput.value = data.series || data.classe;
      if (data.moyenne_anterieure) prevAvgInput.value = data.moyenne_anterieure;
      if (Array.isArray(data.subjects) && data.subjects.length) setSubjects(data.subjects);
      showParseFeedback(`${data.subjects.length} matière(s) extraites (${data.source}). Vérifiez puis passez à l'étape suivante.`);
      showToast(`${data.subjects.length} matières importées depuis votre bulletin.`, "success");
    } catch {
      parseFeedbackEl.classList.remove("is-loading");
      showParseFeedback("Erreur réseau lors de l'import du bulletin.", true);
    } finally {
      bulletinDropzone?.classList.remove("is-loading");
      if (importBulletinBtn) {
        importBulletinBtn.disabled = false;
        importBulletinBtn.innerHTML = prevBtnHtml;
      }
      bulletinInput.value = "";
    }
  }

  // ---------------------------------------------------------------------------
  // Render Authenticated Dashboard (KPIs + 3 Clean Sub-tabs)
  // ---------------------------------------------------------------------------
  function renderDashboard(profile, analysis) {
    if (!analysis || !analysis.kpis) return;
    lastProfile = profile || lastProfile;
    lastAnalysis = analysis;

    const firstName = currentUser ? (currentUser.full_name || "Étudiant").split(" ")[0] : "Mon";
    dashGreeting.textContent = currentUser ? `Bonjour ${firstName}, voici ton bilan ScoGuide` : "Mon bilan d'orientation";

    const k = analysis.kpis;
    dashProfilePills.innerHTML = `
      ${lastProfile?.series ? `<span class="meta-tag public">${esc(lastProfile.series)}</span>` : ""}
      <span class="meta-tag">${esc(k.ville_cible)}</span>
      <span class="meta-tag">${esc(formatFcfa(k.budget_max_fcfa))}/an</span>
      <span class="meta-tag">${esc(k.trajectory_label)}</span>
    `;

    kpiTopScore.textContent = `${k.top_match_score} / 100`;
    kpiTopCursus.textContent = k.top_cursus_name || "Cursus optimal";
    kpiAvg.textContent = `${k.effective_avg} / 20`;
    kpiPole.textContent = `${k.dominant_pole} (${k.dominant_pole_avg}/20)`;
    kpiSchools.textContent = `${k.budget_compatible_institutions} / ${k.compatible_institutions}`;
    kpiSchoolsSub.textContent = `${k.public_options} Public · ${k.ipes_options} IPES`;
    kpiEmp.textContent = `${k.employability_index}%`;
    kpiTrajectory.textContent = k.trajectory_label || "Trajectoire analysée";

    // Sub-tab 1 : Group Bars & Hidden Insights
    const acad = analysis.academic_analysis || {};
    levelGuidanceEl.textContent = acad.level_guidance || "";
    groupBarsEl.innerHTML = "";
    const barItems = (acad.group_stats && acad.group_stats.length)
      ? acad.group_stats.map((g) => ({
          label: `${g.groupe} (${g.nb_matieres} mat.)`,
          avg: g.moyenne,
          delta: g.ecart_vs_generale,
        }))
      : (acad.pole_stats || []).map((p) => ({
          label: p.label,
          avg: p.moyenne,
          delta: p.ecart_vs_generale,
        }));

    barItems.forEach((item) => {
      const pct = Math.max(5, Math.min(100, (item.avg / 20) * 100));
      const deltaClass = item.delta >= 0.8 ? "pos" : item.delta <= -0.8 ? "neg" : "";
      const deltaTxt = `${item.delta >= 0 ? "+" : ""}${item.delta} pts`;
      const div = document.createElement("div");
      div.className = "group-bar-item";
      div.innerHTML = `
        <div class="group-bar-top">
          <strong>${esc(item.label)}</strong>
          <span><strong>${esc(item.avg)}/20</strong> <span class="delta-pill ${deltaClass}">${esc(deltaTxt)}</span></span>
        </div>
        <div class="group-bar-track">
          <div class="group-bar-fill ${item.avg < 10 ? "warn" : ""}" style="width:${pct.toFixed(1)}%"></div>
        </div>
      `;
      groupBarsEl.appendChild(div);
    });

    hiddenInsightsEl.innerHTML = "";
    const insights = acad.hidden_insights || [];
    if (!insights.length) {
      hiddenInsightsEl.innerHTML = `
        <div class="insight-item strength">
          <strong>Profil homogène</strong>
          <p>Tes notes sont régulières autour de ${esc(acad.effective_avg)}/20. Tes centres d'intérêt et ton budget guident le choix optimal.</p>
        </div>
      `;
    } else {
      insights.forEach((ins) => {
        const div = document.createElement("div");
        div.className = `insight-item ${esc(ins.type || "strength")}`;
        div.innerHTML = `<strong>${esc(ins.titre)}</strong><p>${esc(ins.detail)}</p>`;
        hiddenInsightsEl.appendChild(div);
      });
    }

    // Sub-tab 2 : Cursus XAI
    cursusContainer.innerHTML = "";
    (analysis.recommended_cursus || []).forEach((c, idx) => {
      const dims = c.dimensions || {};
      const dimMeta = [
        ["Académique", dims.academique],
        ["Trajectoire", dims.trajectoire],
        ["Intérêts", dims.interets_nlp],
        ["Budget", dims.budget],
        ["Proximité", dims.proximite],
        ["Employabilité", dims.employabilite],
      ];
      const card = document.createElement("article");
      card.className = `cursus-card${idx === 0 ? " top-choice" : ""}`;
      card.innerHTML = `
        <div class="cursus-card-top">
          <div>
            <span class="cursus-rank">${idx === 0 ? "★ Meilleure recommandation #1" : `Recommandation #${idx + 1}`}</span>
            <h4>${esc(c.nom)}</h4>
          </div>
          ${renderScoreRing(c.score)}
        </div>
        <div class="cursus-entry">${esc(c.recommended_entry)}</div>
        <div class="dim-bars">
          ${dimMeta
            .map(
              ([lbl, val]) => `
            <div class="dim-bar-row">
              <div class="dim-bar-label"><span>${esc(lbl)}</span><strong>${esc(val)}%</strong></div>
              <div class="dim-bar-track"><div class="dim-bar-fill" style="width:${Math.min(100, Number(val) || 0)}%"></div></div>
            </div>
          `
            )
            .join("")}
        </div>
        <ul class="xai-justifications">
          ${(c.justifications || []).map((j) => `<li>${esc(j)}</li>`).join("")}
        </ul>
        <div class="inst-actions">
          <button type="button" class="btn-primary-sg cursus-chat-btn">Approfondir avec le conseiller</button>
        </div>
      `;
      card.querySelector(".cursus-chat-btn").addEventListener("click", () => {
        if (window.ScoGuideApp) window.ScoGuideApp.openChatWithPrompt(c.chat_prompt);
      });
      cursusContainer.appendChild(card);
    });

    // Sub-tab 3 : Institutions
    dashInstPage = 1;
    renderRecommendedInstitutions();
    syncDashboardState();
  }

  function renderRecommendedInstitutions() {
    if (!lastAnalysis) return;
    institutionsContainer.innerHTML = "";
    const allInst = lastAnalysis.recommended_institutions || [];
    const filtered =
      activeInstCategory === "all"
        ? allInst
        : allInst.filter((inst) => inst.category === activeInstCategory);

    const rangeEl = document.getElementById("dash-inst-range");
    const pagerBot = document.getElementById("dash-inst-pager-bottom");

    if (!filtered.length) {
      if (rangeEl) rangeEl.textContent = "0 établissement";
      renderPager(pagerBot, 1, 1, () => {});
      institutionsContainer.innerHTML = `<p class="inst-desc">Aucun établissement dans cette catégorie. Ajuste ta mobilité ou ton budget dans ton bilan.</p>`;
      return;
    }

    const totalPages = Math.max(1, Math.ceil(filtered.length / DASH_INST_PER_PAGE));
    dashInstPage = Math.min(dashInstPage, totalPages);
    const startIdx = (dashInstPage - 1) * DASH_INST_PER_PAGE;
    const slice = filtered.slice(startIdx, startIdx + DASH_INST_PER_PAGE);

    if (rangeEl) {
      rangeEl.textContent = `Affichage ${startIdx + 1}–${startIdx + slice.length} sur ${filtered.length} établissement(s)`;
    }

    slice.forEach((inst) => {
      const card = document.createElement("article");
      card.className = "inst-card";
      card.innerHTML = `
        <div>
          <div class="inst-card-head">
            <h4>${esc(inst.nom)}</h4>
            <span class="score-badge" style="font-size:13.5px;padding:4px 9px;">${esc(inst.score)}%</span>
          </div>
          <div class="inst-meta-tags" style="margin:8px 0;">
            <span class="meta-tag ${inst.category === "public" ? "public" : "ipes"}">${esc(inst.category_label)}</span>
            <span class="meta-tag">${esc(inst.ville)} · ${esc(inst.proximity_label)}</span>
            <span class="meta-tag ${inst.budget_compatible ? "budget-ok" : "budget-warn"}">${esc(inst.budget_label)}</span>
          </div>
          <p class="inst-desc"><strong>Frais :</strong> ${esc(inst.frais_indicatifs)}</p>
          <p class="inst-desc" style="margin-top:4px;">${esc(inst.justification)}</p>
        </div>
        <div class="inst-actions">
          ${inst.ipes_id ? `<button type="button" class="btn-outline-sg inst-fiche-btn">Fiche officielle</button>` : ""}
          <button type="button" class="btn-primary-sg inst-chat-btn" style="padding:7px 13px;font-size:12.5px;">Poser une question</button>
        </div>
      `;
      const ficheBtn = card.querySelector(".inst-fiche-btn");
      if (ficheBtn) {
        ficheBtn.addEventListener("click", () => {
          if (window.ScoGuideApp) window.ScoGuideApp.openIpesModal(inst.ipes_id);
        });
      }
      card.querySelector(".inst-chat-btn").addEventListener("click", () => {
        if (window.ScoGuideApp) window.ScoGuideApp.openChatWithPrompt(inst.chat_prompt);
      });
      institutionsContainer.appendChild(card);
    });

    const onPage = (pg) => {
      dashInstPage = pg;
      renderRecommendedInstitutions();
      document.getElementById("dash-panel-schools")?.scrollIntoView({ behavior: "smooth", block: "start" });
    };
    renderPager(pagerBot, dashInstPage, totalPages, onPage);
  }

  async function submitOrientationWizard(e) {
    e.preventDefault();
    if (!currentUser) {
      window.ScoGuideApp?.openAuthModal("register");
      return;
    }
    hideParseFeedback();
    for (let s = 1; s <= 4; s += 1) {
      if (!validateWizardStep(s)) {
        setWizardStep(s);
        return;
      }
    }
    const payload = collectProfilePayload();
    runAnalysisBtn.disabled = true;
    const prevHtml = runAnalysisBtn.innerHTML;
    runAnalysisBtn.innerHTML = `<span class="sg-btn-spinner" aria-hidden="true"></span><span>Analyse de votre profil en cours…</span>`;
    try {
      const res = await fetch("/api/orientation/analyze", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      const data = await res.json();
      if (!res.ok) {
        showParseFeedback(data.error || "Erreur lors de l'analyse.", true);
        return;
      }
      renderDashboard(data.profile || payload, data.analysis);
      switchDashTab("overview");
      showApp("dashboard");
      showToast("Bilan d'orientation généré et sauvegardé sur votre compte !", "success");
    } catch {
      showParseFeedback("Erreur réseau lors de la génération du bilan.", true);
    } finally {
      runAnalysisBtn.disabled = false;
      runAnalysisBtn.innerHTML = prevHtml;
    }
  }

  // ---------------------------------------------------------------------------
  // Unified Imobbis-Style Card Builders (Public Portal & Authenticated Space)
  // ---------------------------------------------------------------------------
  const PIN_SVG = `<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M21 10c0 7-9 13-9 13s-9-6-9-13a9 9 0 0 1 18 0z"></path><circle cx="12" cy="10" r="3"></circle></svg>`;

  function monogram(text, fallback = "SG") {
    const clean = (text || "").replace(/[()]/g, " ").trim();
    if (!clean) return fallback;
    if (clean.length <= 4 && /^[A-Za-z0-9'-]+$/.test(clean)) return clean.toUpperCase();
    const parts = clean.split(/[\s'-]+/).filter((w) => w.length > 2 && !/^(DE|DU|DES|LA|LE|LES|ET|OF|THE|AND|FOR|IN|EN)$/i.test(w));
    return (parts.slice(0, 3).map((w) => w[0]).join("") || clean.slice(0, 3)).toUpperCase();
  }

  function cleanDisplayTitle(raw) {
    const str = (raw || "").trim().replace(/^\(/, "");
    if (!str) return "";
    // Convertit les titres tout en MAJUSCULES en casse lisible tout en préservant les sigles courts
    const letters = str.replace(/[^A-Za-zÀ-ÖØ-öø-ÿ]/g, "");
    const upperRatio = letters ? (letters.replace(/[^A-ZÀ-ÖØ-Þ]/g, "").length / letters.length) : 0;
    if (upperRatio < 0.72) return str;
    const smallWords = new Set(["de", "du", "des", "d", "l", "la", "le", "les", "et", "en", "à", "au", "aux", "pour", "of", "and", "in", "for", "the"]);
    return str
      .split(/(\s+|\(|\)|-|\/|')/)
      .map((tok, idx) => {
        if (!tok || /^[\s()\-/']+$/.test(tok)) return tok;
        if (tok.length <= 5 && /^[A-Z0-9]+$/.test(tok) && idx > 0) return tok;
        const low = tok.toLowerCase();
        if (idx > 0 && smallWords.has(low)) return low;
        return low.charAt(0).toUpperCase() + low.slice(1);
      })
      .join("");
  }

  function shortLabel(item) {
    const txt = String(item || "").trim();
    const paren = txt.match(/\(([A-Z0-9][A-Za-z0-9\-']{1,12})\b/);
    if (paren) return paren[1];
    return txt.split("—")[0].split("(")[0].trim().slice(0, 32);
  }

  function openUniversityDetailModal(u) {
    const modal = document.getElementById("ipes-modal");
    const titleEl = document.getElementById("modal-title");
    const bodyEl = document.getElementById("modal-body");
    if (!modal || !titleEl || !bodyEl) return;

    titleEl.textContent = `${u.nom}${u.sigle ? ` (${u.sigle})` : ""}`;
    const facs = (u.facultes || []).map((f) => `<li>${esc(f)}</li>`).join("");
    const schools = (u.grandes_ecoles_instituts || []).map((g) => `<li>${esc(g)}</li>`).join("");
    bodyEl.innerHTML = `
      <div class="st-fiche-kpis">
        <div>
          <span class="st-fiche-kpi-lbl">Ville</span>
          <span class="st-fiche-kpi-val">${esc(u.ville || "—")}</span>
        </div>
        <div>
          <span class="st-fiche-kpi-lbl">Frais annuels</span>
          <span class="st-fiche-kpi-val mono">50 000 FCFA</span>
        </div>
        <div>
          <span class="st-fiche-kpi-lbl">Système</span>
          <span class="st-fiche-kpi-val">${esc(u.systeme || "LMD")}</span>
        </div>
        <div>
          <span class="st-fiche-kpi-lbl">Région</span>
          <span class="st-fiche-kpi-val">${esc(u.region || "Cameroun")}</span>
        </div>
      </div>
      <div class="st-fiche-panel">
        <div class="st-card-head-line" style="margin-bottom:12px;">
          <span style="font-size:12px;font-weight:500;color:var(--st-on-surface-variant);">Repères d'admission</span>
          <span class="st-mono" style="font-size:12px;color:var(--st-primary);">Université d'État • MINESUP</span>
        </div>
        <div class="st-fiche-grid-2">
          <div class="st-fiche-tile">
            <span>Facultés</span>
            <strong class="st-mono">${(u.facultes || []).length} faculté(s)</strong>
          </div>
          <div class="st-fiche-tile">
            <span>Grandes Écoles &amp; Instituts</span>
            <strong class="st-mono">${(u.grandes_ecoles_instituts || []).length} école(s)</strong>
          </div>
          <div class="st-fiche-tile">
            <span>Diplômes requis</span>
            <strong>Baccalauréat / GCE A-Level</strong>
          </div>
          <div class="st-fiche-tile">
            <span>Portail officiel</span>
            <strong>${esc(u.site_web || "Préinscription universitaire")}</strong>
          </div>
        </div>
      </div>
      ${schools ? `<div class="modal-section"><h4>Grandes Écoles &amp; Instituts (${(u.grandes_ecoles_instituts || []).length})</h4><ul class="xai-justifications">${schools}</ul></div>` : ""}
      ${facs ? `<div class="modal-section"><h4>Facultés (${(u.facultes || []).length})</h4><ul class="xai-justifications">${facs}</ul></div>` : ""}
      <div class="modal-section" style="padding-top:14px;border-top:1px solid var(--st-outline-variant);display:flex;justify-content:flex-end;">
        <button type="button" class="st-btn-primary" id="modal-univ-ask-btn">Poser une question sur ${esc(u.sigle || u.nom)}</button>
      </div>
    `;
    modal.classList.remove("hidden");
    bodyEl.querySelector("#modal-univ-ask-btn")?.addEventListener("click", () => {
      modal.classList.add("hidden");
      window.ScoGuideApp?.openChatWithPrompt(
        `Donne-moi les facultés, grandes écoles, critères d'admission et modalités de préinscription à ${u.nom}.`
      );
    });
  }

  function buildUniversityImCard(u) {
    const card = document.createElement("article");
    card.className = "im-card";
    const sigle = (u.sigle && u.sigle.length <= 5) ? u.sigle : monogram(u.nom, "UN");
    const schools = u.grandes_ecoles_instituts || [];
    const facs = u.facultes || [];
    const highlights = schools.slice(0, 3).map(shortLabel).join(" · ") || facs.slice(0, 3).map(shortLabel).join(" · ") || "Système LMD";
    const countsLine = `${facs.length} faculté${facs.length > 1 ? "s" : ""} · ${schools.length} grande${schools.length > 1 ? "s" : ""} école${schools.length > 1 ? "s" : ""}`;

    card.innerHTML = `
      <div class="im-card-head">
        <div class="im-card-author">
          <div class="im-avatar">${esc(sigle)}</div>
          <div class="im-author-meta">
            <h3>${esc(u.nom)}</h3>
            <span class="im-badge">Université d'État</span>
          </div>
        </div>
        <span class="im-type-chip">${esc((u.systeme || "Public").split("/")[0].trim())}</span>
      </div>
      <div class="im-card-banner">
        <span class="im-banner-kicker">${esc(u.ville || "")} · ${esc(u.region || "")}</span>
        <strong class="im-clamp-1">${esc(highlights)}</strong>
      </div>
      <div class="im-card-body">
        <div class="im-card-loc-price">
          <span class="im-loc">${PIN_SVG}${esc(countsLine)}</span>
          <strong class="im-price">50 000 FCFA / an</strong>
        </div>
        <div class="im-card-tags">
          <span>Système LMD</span>
          <span>Public MINESUP</span>
          <span>${esc(u.region || "Cameroun")}</span>
        </div>
      </div>
      <div class="im-card-foot">
        <button type="button" class="im-foot-link exp-fiche-btn">Voir la fiche</button>
        <button type="button" class="im-foot-cta exp-chat-btn">En savoir plus</button>
      </div>
    `;
    card.querySelector(".exp-fiche-btn").addEventListener("click", () => openUniversityDetailModal(u));
    card.querySelector(".exp-chat-btn").addEventListener("click", () => {
      window.ScoGuideApp?.openChatWithPrompt(
        `Donne-moi les facultés, grandes écoles, critères d'admission et modalités de préinscription à ${u.nom}.`
      );
    });
    return card;
  }

  function buildIpesImCard(ip) {
    const card = document.createElement("article");
    card.className = "im-card";
    const rawSigle = (ip.sigle && ip.sigle !== "N/A") ? ip.sigle.trim() : "";
    const sigle = (rawSigle && rawSigle.length <= 4 && !/\s/.test(rawSigle)) ? rawSigle.toUpperCase() : monogram(rawSigle || ip.denomination, "IP");
    const displayName = cleanDisplayTitle(ip.denomination);
    const dipls = (ip.diplomes_offerts || []).slice(0, 3);
    const primaryDomain = (ip.domaines || [])[0] || "Formations professionnelles agréées";
    const langs = (ip.langues || []).map((l) => l.charAt(0).toUpperCase() + l.slice(1)).join(" / ") || "Français";

    card.innerHTML = `
      <div class="im-card-head">
        <div class="im-card-author">
          <div class="im-avatar">${esc(sigle)}</div>
          <div class="im-author-meta">
            <h3 title="${esc(displayName)}">${esc(displayName)}</h3>
            <span class="im-badge">IPES Agréé MINESUP</span>
          </div>
        </div>
        <span class="im-type-chip">Privé</span>
      </div>
      <div class="im-card-banner">
        <span class="im-banner-kicker">${esc(ip.ville || "")} · ${esc(ip.region || "Cameroun")}</span>
        <strong class="im-clamp-1">${esc(primaryDomain)}</strong>
      </div>
      <div class="im-card-body">
        <div class="im-card-loc-price">
          <span class="im-loc">${PIN_SVG}${esc(langs)}</span>
          <strong class="im-price">${esc(ip.ville || ip.region || "")}</strong>
        </div>
        <div class="im-card-tags">
          ${dipls.length ? dipls.map((d) => `<span>${esc(d)}</span>`).join("") : "<span>Filières agréées</span>"}
        </div>
      </div>
      <div class="im-card-foot">
        <button type="button" class="im-foot-link exp-fiche-btn">Fiche officielle</button>
        <button type="button" class="im-foot-cta exp-chat-btn">En savoir plus</button>
      </div>
    `;
    card.querySelector(".exp-fiche-btn").addEventListener("click", () => {
      window.ScoGuideApp?.openIpesModal(ip.id);
    });
    card.querySelector(".exp-chat-btn").addEventListener("click", () => {
      window.ScoGuideApp?.openChatWithPrompt(
        `Donne-moi la fiche, les formations clés, frais indicatifs et contacts de ${ip.denomination} (${ip.ville}).`
      );
    });
    return card;
  }

  function buildAgentHandoffCard({ subject, queryText, kindLabel, onReset }) {
    const box = document.createElement("div");
    box.className = "im-agent-handoff";
    const safeQ = queryText ? `« ${esc(queryText)} »` : `ce ${esc(kindLabel)}`;
    box.innerHTML = `
      <div class="im-handoff-copy">
        <span class="im-page-kicker">Recherche web temps réel disponible</span>
        <h3>Aucun résultat stocké en base pour ${safeQ}</h3>
        <p>
          Ce ${esc(kindLabel)} n'est pas encore enregistré dans notre base locale, mais <strong>le conseiller ScoGuide peut lancer une recherche web en direct</strong> (arrêtés officiels, conditions, dates et pièces).
          <strong>Souhaites-tu continuer la discussion ?</strong>
        </p>
      </div>
      <div class="im-handoff-actions">
        <button type="button" class="im-btn-pill-primary handoff-go-btn">Oui, continuer la discussion &rarr;</button>
        <button type="button" class="im-btn-ghost handoff-reset-btn">Modifier ma recherche</button>
      </div>
    `;
    box.querySelector(".handoff-go-btn").addEventListener("click", () => {
      window.ScoGuideApp?.openChatWithPrompt(subject);
    });
    box.querySelector(".handoff-reset-btn").addEventListener("click", () => {
      if (typeof onReset === "function") onReset();
    });
    return box;
  }

  function truncateClean(str, maxLen) {
    const txt = String(str || "").replace(/\s+/g, " ").trim();
    if (txt.length <= maxLen) return txt;
    return `${txt.slice(0, maxLen - 1).replace(/[\s,;:\-(/]+$/, "")}…`;
  }

  function extractConcoursCode(nom) {
    const raw = String(nom || "").trim();
    const lead = raw.match(/^([A-Z0-9']{2,6})\b/);
    if (lead) return lead[1].slice(0, 5);
    return monogram(raw, "CN");
  }

  function shortLevelPill(niveau, fallbackLabel) {
    const n = String(niveau || "").toLowerCase();
    if (n === "bepc") return "BEPC / O-Level";
    if (n === "bac") return "Bac / GCE A-Level";
    if (n === "licence") return "Licence / Master";
    return truncateClean(fallbackLabel || "Concours national", 22);
  }

  function safeHttpUrl(raw) {
    const str = String(raw || "").trim();
    if (!str) return "";
    try {
      const parsed = new URL(str);
      if (parsed.protocol === "http:" || parsed.protocol === "https:") return parsed.href;
    } catch {
      return "";
    }
    return "";
  }

  function openConcoursDetailModal(c) {
    const modal = document.getElementById("ipes-modal");
    const titleEl = document.getElementById("modal-title");
    const bodyEl = document.getElementById("modal-body");
    if (!modal || !titleEl || !bodyEl) return;

    const safeSrc = safeHttpUrl(c.source_url);
    titleEl.textContent = c.nom || "Détails du concours";
    bodyEl.innerHTML = `
      <div class="st-fiche-kpis">
        <div>
          <span class="st-fiche-kpi-lbl">Niveau</span>
          <span class="st-fiche-kpi-val">${esc(c.niveau_label || "Officiel")}</span>
        </div>
        <div>
          <span class="st-fiche-kpi-lbl">Frais de dossier</span>
          <span class="st-fiche-kpi-val mono">${esc(c.frais_dossier || "Officiel")}</span>
        </div>
        <div>
          <span class="st-fiche-kpi-lbl">Période</span>
          <span class="st-fiche-kpi-val">${esc(c.periode_habituelle || "Annuel")}</span>
        </div>
        <div>
          <span class="st-fiche-kpi-lbl">Tutelle</span>
          <span class="st-fiche-kpi-val">${esc(c.tutelle || "MINESUP")}</span>
        </div>
      </div>
      <div class="st-fiche-panel">
        <div class="st-fiche-grid-2">
          <div class="st-fiche-tile">
            <span>Séries / Diplômes acceptés</span>
            <strong>${esc(c.series || "Selon arrêté officiel")}</strong>
          </div>
          <div class="st-fiche-tile">
            <span>Centres / Ville</span>
            <strong>${esc(c.ville || "Centres nationaux")}</strong>
          </div>
        </div>
      </div>
      ${c.domaine ? `<div class="modal-section"><h4>Domaines &amp; Filières</h4><p>${esc(c.domaine)}</p></div>` : ""}
      ${c.pieces_cles ? `<div class="modal-section"><h4>Pièces clés du dossier</h4><p>${esc(c.pieces_cles)}</p></div>` : ""}
      ${safeSrc ? `<div class="modal-section"><p><strong>Source officielle :</strong> <a class="modal-link" href="${esc(safeSrc)}" target="_blank" rel="noopener noreferrer">${esc(safeSrc)}</a></p></div>` : ""}
      <div class="modal-section" style="padding-top:14px;border-top:1px solid var(--st-outline-variant);display:flex;justify-content:flex-end;">
        <button type="button" class="st-btn-primary" id="modal-conc-ask-btn">Préparer ce concours</button>
      </div>
    `;
    modal.classList.remove("hidden");
    bodyEl.querySelector("#modal-conc-ask-btn")?.addEventListener("click", () => {
      modal.classList.add("hidden");
      window.ScoGuideApp?.openChatWithPrompt(
        `Donne-moi les conditions d'admission, épreuves, calendrier actualisé et conseils de préparation pour le concours ${c.nom}.`
      );
    });
  }

  function buildConcoursImCard(c) {
    const card = document.createElement("article");
    card.className = "im-card";
    const code = extractConcoursCode(c.nom);
    const chipLabel = c.is_web_discovered ? "Veille Web" : "Concours";
    const shortTitle = truncateClean(c.nom, 72);
    const levelPill = shortLevelPill(c.niveau, c.niveau_label);
    const shortPeriod = truncateClean(c.periode_habituelle || "Session annuelle", 34);
    const shortDomain = truncateClean(c.domaine || "Grande École Nationale", 52);
    const shortSeries = truncateClean(c.series || "Toutes séries", 32);
    const shortFee = truncateClean((c.frais_dossier || "Officiel").replace(/\s*\(indicatif\)/i, ""), 22);
    const shortPieces = truncateClean(c.pieces_cles || "Dossier réglementaire officiel", 92);

    card.innerHTML = `
      <div class="im-card-head">
        <div class="im-card-author">
          <div class="im-avatar">${esc(code)}</div>
          <div class="im-author-meta">
            <h3 class="im-clamp-2" title="${esc(c.nom)}">${esc(shortTitle)}</h3>
            <span class="im-badge" title="${esc(c.niveau_label || levelPill)}">${esc(levelPill)}</span>
          </div>
        </div>
        <span class="im-type-chip">${esc(chipLabel)}</span>
      </div>
      <div class="im-card-banner">
        <span class="im-banner-kicker im-clamp-1" title="${esc(c.periode_habituelle || "")}">Période : ${esc(shortPeriod)}</span>
        <strong class="im-clamp-1" title="${esc(c.domaine || "")}">${esc(shortDomain)}</strong>
      </div>
      <div class="im-card-body">
        <div class="im-card-loc-price">
          <span class="im-loc" title="${esc(c.series || "")}">${PIN_SVG}<span class="im-ellipsis">${esc(shortSeries)}</span></span>
          <strong class="im-price" title="${esc(c.frais_dossier || "")}">${esc(shortFee)}</strong>
        </div>
        <p class="im-card-desc im-clamp-2" title="${esc(c.pieces_cles || "")}">${esc(shortPieces)}</p>
      </div>
      <div class="im-card-foot">
        <button type="button" class="im-foot-link conc-detail-btn">Voir détails</button>
        <button type="button" class="im-foot-cta conc-chat-btn">Préparer</button>
      </div>
    `;
    card.querySelector(".conc-detail-btn").addEventListener("click", () => openConcoursDetailModal(c));
    card.querySelector(".conc-chat-btn").addEventListener("click", () => {
      window.ScoGuideApp?.openChatWithPrompt(
        `Donne-moi les conditions d'admission, épreuves, calendrier actualisé et conseils de préparation pour le concours ${c.nom}.`
      );
    });
    return card;
  }

  function buildPageNumbers(currentPage, totalPages) {
    if (totalPages <= 7) {
      return Array.from({ length: totalPages }, (_, i) => i + 1);
    }
    const pages = [1];
    const start = Math.max(2, currentPage - 1);
    const end = Math.min(totalPages - 1, currentPage + 1);
    if (start > 2) pages.push("…");
    for (let p = start; p <= end; p += 1) pages.push(p);
    if (end < totalPages - 1) pages.push("…");
    pages.push(totalPages);
    return pages;
  }

  function renderPager(containerEl, currentPage, totalPages, onPageChange) {
    if (!containerEl) return;
    if (totalPages <= 1) {
      containerEl.innerHTML = "";
      return;
    }
    const tokens = buildPageNumbers(currentPage, totalPages);
    const numsHtml = tokens
      .map((tok) => {
        if (tok === "…") return `<span class="im-page-ellipsis" aria-hidden="true">…</span>`;
        const isCurrent = tok === currentPage;
        return `<button type="button" class="im-page-btn im-page-num${isCurrent ? " active" : ""}" data-pg="${tok}" ${isCurrent ? 'aria-current="page"' : ""}>${tok}</button>`;
      })
      .join("");

    containerEl.innerHTML = `
      <button type="button" class="im-page-btn" data-pg="${currentPage - 1}" ${currentPage <= 1 ? "disabled" : ""}>&larr; Précédent</button>
      <div class="im-page-numbers">${numsHtml}</div>
      <button type="button" class="im-page-btn" data-pg="${currentPage + 1}" ${currentPage >= totalPages ? "disabled" : ""}>Suivant &rarr;</button>
    `;
    containerEl.querySelectorAll("[data-pg]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const next = Number(btn.getAttribute("data-pg"));
        if (next >= 1 && next <= totalPages && next !== currentPage) onPageChange(next);
      });
    });
  }

  function openPrivateUniversityDetailModal(u) {
    const modal = document.getElementById("ipes-modal");
    const titleEl = document.getElementById("modal-title");
    const bodyEl = document.getElementById("modal-body");
    if (!modal || !titleEl || !bodyEl) return;

    titleEl.textContent = u.nom || "Université privée";
    const tracks = String(u.points_cles || "")
      .split(",")
      .map((s) => s.trim())
      .filter(Boolean);

    bodyEl.innerHTML = `
      <div class="st-fiche-kpis">
        <div>
          <span class="st-fiche-kpi-lbl">Ville(s)</span>
          <span class="st-fiche-kpi-val">${esc(u.ville || "—")}</span>
        </div>
        <div>
          <span class="st-fiche-kpi-lbl">Région</span>
          <span class="st-fiche-kpi-val">${esc(u.region || "Cameroun")}</span>
        </div>
        <div>
          <span class="st-fiche-kpi-lbl">Statut</span>
          <span class="st-fiche-kpi-val">${u.type_etab === "universite" ? "Université privée" : "Grand Institut"}</span>
        </div>
        <div>
          <span class="st-fiche-kpi-lbl">Tutelle</span>
          <span class="st-fiche-kpi-val mono">MINESUP</span>
        </div>
      </div>
      <div class="st-fiche-panel">
        <div class="st-fiche-grid-2">
          <div class="st-fiche-tile">
            <span>Catégorie officielle</span>
            <strong>${esc(u.categorie || "Établissement privé agréé")}</strong>
          </div>
          <div class="st-fiche-tile">
            <span>Implantation</span>
            <strong>${esc(u.ville || "Cameroun")} (${esc(u.region || "Cameroun")})</strong>
          </div>
        </div>
      </div>
      ${tracks.length ? `<div class="modal-section"><h4>Filières &amp; points forts</h4><ul class="xai-justifications">${tracks.map((t) => `<li>${esc(t)}</li>`).join("")}</ul></div>` : ""}
      <div class="modal-section" style="padding-top:14px;border-top:1px solid var(--st-outline-variant);display:flex;justify-content:flex-end;">
        <button type="button" class="st-btn-primary" id="modal-univ-ask-btn">Poser une question sur cet établissement</button>
      </div>
    `;
    modal.classList.remove("hidden");
    bodyEl.querySelector("#modal-univ-ask-btn")?.addEventListener("click", () => {
      modal.classList.add("hidden");
      window.ScoGuideApp?.openChatWithPrompt(
        `Donne-moi les filières, conditions d'admission, frais de scolarité indicatifs et contacts de ${u.nom} (${u.ville}).`
      );
    });
  }

  function buildPrivateUniversityImCard(u) {
    const card = document.createElement("article");
    card.className = "im-card";
    const sigleMatch = String(u.nom || "").match(/\(([A-Za-z0-9'-]{2,8})\)/);
    const sigle = sigleMatch ? sigleMatch[1].toUpperCase() : monogram(u.nom, "UP");
    const badgeLabel = u.type_etab === "universite" ? "Université privée" : "Grand Institut";
    const tags = String(u.points_cles || "")
      .split(",")
      .map((s) => s.trim())
      .filter(Boolean)
      .slice(0, 3);

    card.innerHTML = `
      <div class="im-card-head">
        <div class="im-card-author">
          <div class="im-avatar">${esc(sigle)}</div>
          <div class="im-author-meta">
            <h3 title="${esc(u.nom)}">${esc(u.nom)}</h3>
            <span class="im-badge">${esc(badgeLabel)}</span>
          </div>
        </div>
        <span class="im-type-chip">Privé</span>
      </div>
      <div class="im-card-banner">
        <span class="im-banner-kicker">${esc(u.ville || "")} · ${esc(u.region || "Cameroun")}</span>
        <strong class="im-clamp-1" title="${esc(u.categorie || "")}">${esc(u.categorie || badgeLabel)}</strong>
      </div>
      <div class="im-card-body">
        <div class="im-card-loc-price">
          <span class="im-loc">${PIN_SVG}${esc(u.region || "Cameroun")}</span>
          <strong class="im-price">${esc(u.ville || "")}</strong>
        </div>
        <div class="im-card-tags">
          ${tags.length ? tags.map((t) => `<span>${esc(truncateClean(t, 26))}</span>`).join("") : "<span>Filières reconnues</span>"}
        </div>
      </div>
      <div class="im-card-foot">
        <button type="button" class="im-foot-link exp-fiche-btn">Voir la fiche</button>
        <button type="button" class="im-foot-cta exp-chat-btn">En savoir plus</button>
      </div>
    `;
    card.querySelector(".exp-fiche-btn").addEventListener("click", () => openPrivateUniversityDetailModal(u));
    card.querySelector(".exp-chat-btn").addEventListener("click", () => {
      window.ScoGuideApp?.openChatWithPrompt(
        `Donne-moi les filières, conditions d'admission, frais de scolarité indicatifs et contacts de ${u.nom} (${u.ville}).`
      );
    });
    return card;
  }

  function syncPublicExplorerFilterControls() {
    const isIpes = pubExpCategory === "ipes";
    const isPublic = pubExpCategory === "public";
    document.getElementById("pub-exp-univ-jump")?.classList.toggle("hidden", !isPublic);
    document.getElementById("pub-exp-domain")?.classList.toggle("hidden", !isIpes);
    document.getElementById("pub-exp-diploma")?.classList.toggle("hidden", !isIpes);
    document.getElementById("pub-exp-lang")?.classList.toggle("hidden", !isIpes);

    const hasActiveFilter = Boolean(
      (document.getElementById("pub-exp-search")?.value || "").trim() ||
      (document.getElementById("pub-exp-region")?.value || "") ||
      (document.getElementById("pub-exp-univ-jump")?.value || "") ||
      (document.getElementById("pub-exp-domain")?.value || "") ||
      (document.getElementById("pub-exp-diploma")?.value || "") ||
      (document.getElementById("pub-exp-lang")?.value || "")
    );
    document.getElementById("pub-exp-reset-btn")?.classList.toggle("hidden", !hasActiveFilter);
  }

  // ---------------------------------------------------------------------------
  // Public Portal Explorer & Concours (Clean 6-Per-Page Pagination + <select>s)
  // ---------------------------------------------------------------------------
  async function loadPublicExplorerData(resetPage = false) {
    if (resetPage) {
      pubExpPage = 1;
      pubPublicPage = 1;
      pubPrivatePage = 1;
    }
    syncPublicExplorerFilterControls();

    const region = document.getElementById("pub-exp-region")?.value || "";
    const q = (document.getElementById("pub-exp-search")?.value || "").trim();
    const jumpSigle = document.getElementById("pub-exp-univ-jump")?.value || "";
    const domaine = document.getElementById("pub-exp-domain")?.value || "";
    const diplome = document.getElementById("pub-exp-diploma")?.value || "";
    const langue = document.getElementById("pub-exp-lang")?.value || "";

    const params = new URLSearchParams();
    params.set("category", pubExpCategory);
    if (region) params.set("region", region);
    if (q) params.set("q", q);
    if (pubExpCategory === "ipes") {
      if (domaine) params.set("domaine", domaine);
      if (diplome) params.set("diplome", diplome);
      if (langue) params.set("langue", langue);
      params.set("page", String(pubExpPage));
      params.set("per_page", String(PUB_PER_PAGE));
    }

    const activeGrid =
      pubExpCategory === "public"
        ? document.getElementById("pub-exp-public-grid")
        : pubExpCategory === "private"
          ? document.getElementById("pub-exp-private-grid")
          : document.getElementById("pub-exp-ipes-grid");
    document.getElementById("pub-exp-public-wrap")?.classList.toggle("hidden", pubExpCategory !== "public");
    document.getElementById("pub-exp-private-wrap")?.classList.toggle("hidden", pubExpCategory !== "private");
    document.getElementById("pub-exp-ipes-wrap")?.classList.toggle("hidden", pubExpCategory !== "ipes");
    renderImGridSkeleton(activeGrid, PUB_PER_PAGE);
    beginPublicLoading();

    try {
      const res = await fetch(`/api/orientation/universities?${params.toString()}`);
      if (!res.ok) return;
      const data = await res.json();

      // Peuple les <select> dynamiques une seule fois
      if (!pubExpFiltersLoaded) {
        pubExpFiltersLoaded = true;
        const domSel = document.getElementById("pub-exp-domain");
        const dipSel = document.getElementById("pub-exp-diploma");
        if (domSel && data.domains_list) {
          data.domains_list.forEach((d) => {
            const opt = document.createElement("option");
            opt.value = d;
            opt.textContent = d;
            domSel.appendChild(opt);
          });
        }
        if (dipSel && data.diplomas_list) {
          data.diplomas_list.forEach((d) => {
            const opt = document.createElement("option");
            opt.value = d;
            opt.textContent = d;
            dipSel.appendChild(opt);
          });
        }
      }

      if (pubExpCategory === "public" && !region && !q && !pubPublicAllCache.length) {
        pubPublicAllCache = data.public_universities || [];
        const jumpSel = document.getElementById("pub-exp-univ-jump");
        if (jumpSel && jumpSel.options.length <= 1) {
          pubPublicAllCache.forEach((u) => {
            const opt = document.createElement("option");
            opt.value = u.sigle || u.nom;
            opt.textContent = `${u.nom} (${u.ville})`;
            jumpSel.appendChild(opt);
          });
        }
      }

      document.getElementById("pub-exp-public-wrap")?.classList.toggle("hidden", pubExpCategory !== "public");
      document.getElementById("pub-exp-private-wrap")?.classList.toggle("hidden", pubExpCategory !== "private");
      document.getElementById("pub-exp-ipes-wrap")?.classList.toggle("hidden", pubExpCategory !== "ipes");

      if (pubExpCategory === "public") {
        let pubList = data.public_universities || [];
        if (jumpSigle) {
          pubList = pubList.filter((u) => (u.sigle || u.nom) === jumpSigle);
        }
        const totalPages = Math.max(1, Math.ceil(pubList.length / PUB_PER_PAGE));
        pubPublicPage = Math.min(pubPublicPage, totalPages);
        const slice = pubList.slice((pubPublicPage - 1) * PUB_PER_PAGE, pubPublicPage * PUB_PER_PAGE);

        const pubCount = document.getElementById("pub-exp-public-count");
        const pubGrid = document.getElementById("pub-exp-public-grid");
        if (pubCount) pubCount.textContent = String(pubList.length);
        if (pubGrid) {
          pubGrid.innerHTML = "";
          if (!slice.length) {
            pubGrid.appendChild(
              buildAgentHandoffCard({
                queryText: q || region,
                kindLabel: "établissement",
                subject: `Fais une recherche actualisée sur « ${q || region} » (université ou école au Cameroun) : filières, frais et modalités d'admission.`,
                onReset: () => document.getElementById("pub-exp-reset-btn")?.click(),
              })
            );
          } else {
            slice.forEach((u) => pubGrid.appendChild(buildUniversityImCard(u)));
          }
        }
        const onPubPage = (pg) => {
          pubPublicPage = pg;
          loadPublicExplorerData(false);
          document.getElementById("pub-exp-public-wrap")?.scrollIntoView({ behavior: "smooth", block: "start" });
        };
        renderPager(document.getElementById("pub-exp-public-pager-bottom"), pubPublicPage, totalPages, onPubPage);
      } else if (pubExpCategory === "private") {
        const privList = data.private_universities || [];
        const totalPages = Math.max(1, Math.ceil(privList.length / PUB_PER_PAGE));
        pubPrivatePage = Math.min(pubPrivatePage, totalPages);
        const slice = privList.slice((pubPrivatePage - 1) * PUB_PER_PAGE, pubPrivatePage * PUB_PER_PAGE);

        const privCount = document.getElementById("pub-exp-private-count");
        const privGrid = document.getElementById("pub-exp-private-grid");
        if (privCount) privCount.textContent = String(privList.length);
        if (privGrid) {
          privGrid.innerHTML = "";
          if (!slice.length) {
            privGrid.appendChild(
              buildAgentHandoffCard({
                queryText: q || region,
                kindLabel: "université privée",
                subject: `Fais une recherche actualisée sur l'université privée « ${q || region} » au Cameroun : filières, frais et conditions d'admission.`,
                onReset: () => document.getElementById("pub-exp-reset-btn")?.click(),
              })
            );
          } else {
            slice.forEach((u) => privGrid.appendChild(buildPrivateUniversityImCard(u)));
          }
        }
        const onPrivPage = (pg) => {
          pubPrivatePage = pg;
          loadPublicExplorerData(false);
          document.getElementById("pub-exp-private-wrap")?.scrollIntoView({ behavior: "smooth", block: "start" });
        };
        renderPager(document.getElementById("pub-exp-private-pager-bottom"), pubPrivatePage, totalPages, onPrivPage);
      } else {
        const ipesList = data.ipes_sample || [];
        const matched = Number(data.ipes_matched_count ?? ipesList.length);
        const totalPages = Number(data.ipes_total_pages || 1);
        const curPage = Number(data.ipes_page || 1);

        const ipesCount = document.getElementById("pub-exp-ipes-count");
        const ipesGrid = document.getElementById("pub-exp-ipes-grid");
        if (ipesCount) ipesCount.textContent = String(matched);
        if (ipesGrid) {
          ipesGrid.innerHTML = "";
          if (!ipesList.length) {
            ipesGrid.appendChild(
              buildAgentHandoffCard({
                queryText: q || domaine || region,
                kindLabel: "établissement IPES",
                subject: `Fais une recherche web actualisée sur l'IPES ou formation « ${q || domaine || region} » au Cameroun : agrément MINESUP, filières, frais et localisation.`,
                onReset: () => document.getElementById("pub-exp-reset-btn")?.click(),
              })
            );
          } else {
            ipesList.forEach((ip) => ipesGrid.appendChild(buildIpesImCard(ip)));
          }
        }
        const onPage = (pg) => {
          pubExpPage = pg;
          loadPublicExplorerData(false);
          document.getElementById("pub-exp-ipes-wrap")?.scrollIntoView({ behavior: "smooth", block: "start" });
        };
        renderPager(document.getElementById("pub-exp-ipes-pager-bottom"), curPage, totalPages, onPage);
      }
    } catch {
      // Ignore
    } finally {
      endPublicLoading();
    }
  }

  async function loadPublicConcoursData(niveau) {
    pubConcLevel = niveau || "";
    pubConcPage = 1;
    renderImGridSkeleton(document.getElementById("pub-conc-grid"), PUB_PER_PAGE);
    beginPublicLoading();
    try {
      const url = pubConcLevel ? `/api/orientation/concours?niveau=${encodeURIComponent(pubConcLevel)}` : "/api/orientation/concours";
      const res = await fetch(url);
      if (!res.ok) return;
      const data = await res.json();
      pubConcCache = data.concours || [];
      renderPublicConcours();
    } catch {
      // Ignore
    } finally {
      endPublicLoading();
    }
  }

  function renderPublicConcours() {
    const q = (document.getElementById("pub-conc-search")?.value || "").trim().toLowerCase();
    const grid = document.getElementById("pub-conc-grid");
    const countEl = document.getElementById("pub-conc-count");
    if (!grid) return;

    const filtered = pubConcCache.filter((c) => {
      if (!q) return true;
      const blob = `${c.nom} ${c.series} ${c.domaine} ${c.niveau_label} ${c.pieces_cles}`.toLowerCase();
      return blob.includes(q);
    });

    const totalPages = Math.max(1, Math.ceil(filtered.length / PUB_PER_PAGE));
    pubConcPage = Math.min(pubConcPage, totalPages);
    const slice = filtered.slice((pubConcPage - 1) * PUB_PER_PAGE, pubConcPage * PUB_PER_PAGE);

    if (countEl) countEl.textContent = String(filtered.length);
    grid.innerHTML = "";
    if (!slice.length) {
      const searchVal = (document.getElementById("pub-conc-search")?.value || "").trim();
      grid.appendChild(
        buildAgentHandoffCard({
          queryText: searchVal || pubConcLevel,
          kindLabel: "concours",
          subject: `Fais une recherche web actualisée sur le concours « ${searchVal || pubConcLevel} » au Cameroun : conditions d'admission, séries ou diplômes requis, dates d'ouverture, frais et pièces du dossier.`,
          onReset: () => {
            const s = document.getElementById("pub-conc-search");
            if (s) s.value = "";
            pubConcLevel = "";
            const lvlSel = document.getElementById("pub-conc-level-select");
            if (lvlSel) lvlSel.value = "";
            loadPublicConcoursData("");
          },
        })
      );
    } else {
      slice.forEach((c) => grid.appendChild(buildConcoursImCard(c)));
    }
    const onPubConcPage = (pg) => {
      pubConcPage = pg;
      renderPublicConcours();
      document.getElementById("public-page-concours")?.scrollIntoView({ behavior: "smooth", block: "start" });
    };
    renderPager(document.getElementById("pub-conc-pager-bottom"), pubConcPage, totalPages, onPubConcPage);
  }

  // ---------------------------------------------------------------------------
  // Authenticated Workspace : 3 Pages Établissements séparées + Concours
  // ---------------------------------------------------------------------------
  async function loadPubUnivData(resetPage = false) {
    if (resetPage) pubUnivPage = 1;
    const grid = document.getElementById("pub-univ-grid");
    const region = document.getElementById("pub-univ-region")?.value || "";
    const systeme = document.getElementById("pub-univ-system")?.value || "";
    const q = (document.getElementById("pub-univ-search")?.value || "").trim();
    document.getElementById("pub-univ-reset")?.classList.toggle("hidden", !(region || systeme || q));
    renderImGridSkeleton(grid, WORKSPACE_PER_PAGE);
    try {
      const params = new URLSearchParams({ category: "public" });
      if (region) params.set("region", region);
      if (systeme) params.set("systeme", systeme);
      if (q) params.set("q", q);
      const res = await fetch(`/api/orientation/universities?${params.toString()}`);
      if (!res.ok) return;
      const data = await res.json();
      pubUnivLoaded = true;
      pubUnivCache = data.public_universities || [];
      renderPubUniv();
    } catch {
      // Ignore
    }
  }

  function renderPubUniv() {
    const grid = document.getElementById("pub-univ-grid");
    const countEl = document.getElementById("pub-univ-count");
    if (!grid) return;
    const totalPages = Math.max(1, Math.ceil(pubUnivCache.length / WORKSPACE_PER_PAGE));
    pubUnivPage = Math.min(pubUnivPage, totalPages);
    const slice = pubUnivCache.slice((pubUnivPage - 1) * WORKSPACE_PER_PAGE, pubUnivPage * WORKSPACE_PER_PAGE);
    if (countEl) countEl.textContent = String(pubUnivCache.length);
    grid.innerHTML = "";
    if (!slice.length) {
      grid.innerHTML = `<p class="inst-desc">Aucune université d'État ne correspond à ces filtres.</p>`;
    } else {
      slice.forEach((u) => grid.appendChild(buildUniversityImCard(u)));
    }
    const onPage = (pg) => {
      pubUnivPage = pg;
      renderPubUniv();
      document.getElementById("pub-univ-section")?.scrollIntoView({ behavior: "smooth", block: "start" });
    };
    renderPager(document.getElementById("pub-univ-pager-bottom"), pubUnivPage, totalPages, onPage);
  }

  async function loadPrivUnivData(resetPage = false) {
    if (resetPage) privUnivPage = 1;
    const grid = document.getElementById("priv-univ-grid");
    const region = document.getElementById("priv-univ-region")?.value || "";
    const ptype = document.getElementById("priv-univ-type")?.value || "";
    const q = (document.getElementById("priv-univ-search")?.value || "").trim();
    document.getElementById("priv-univ-reset")?.classList.toggle("hidden", !(region || ptype || q));
    renderImGridSkeleton(grid, WORKSPACE_PER_PAGE);
    try {
      const params = new URLSearchParams({ category: "private" });
      if (region) params.set("region", region);
      if (ptype) params.set("private_type", ptype);
      if (q) params.set("q", q);
      const res = await fetch(`/api/orientation/universities?${params.toString()}`);
      if (!res.ok) return;
      const data = await res.json();
      privUnivLoaded = true;
      privUnivCache = data.private_universities || [];
      renderPrivUniv();
    } catch {
      // Ignore
    }
  }

  function renderPrivUniv() {
    const grid = document.getElementById("priv-univ-grid");
    const countEl = document.getElementById("priv-univ-count");
    if (!grid) return;
    const totalPages = Math.max(1, Math.ceil(privUnivCache.length / WORKSPACE_PER_PAGE));
    privUnivPage = Math.min(privUnivPage, totalPages);
    const slice = privUnivCache.slice((privUnivPage - 1) * WORKSPACE_PER_PAGE, privUnivPage * WORKSPACE_PER_PAGE);
    if (countEl) countEl.textContent = String(privUnivCache.length);
    grid.innerHTML = "";
    if (!slice.length) {
      grid.innerHTML = `<p class="inst-desc">Aucune université privée ne correspond à ces filtres.</p>`;
    } else {
      slice.forEach((u) => grid.appendChild(buildPrivateUniversityImCard(u)));
    }
    const onPage = (pg) => {
      privUnivPage = pg;
      renderPrivUniv();
      document.getElementById("priv-univ-section")?.scrollIntoView({ behavior: "smooth", block: "start" });
    };
    renderPager(document.getElementById("priv-univ-pager-bottom"), privUnivPage, totalPages, onPage);
  }

  async function loadIpesPageData(resetPage = false) {
    if (resetPage) ipesPage = 1;
    const grid = document.getElementById("ipes-grid");
    const region = document.getElementById("ipes-region")?.value || "";
    const domaine = document.getElementById("ipes-domain")?.value || "";
    const diplome = document.getElementById("ipes-diploma")?.value || "";
    const langue = document.getElementById("ipes-lang")?.value || "";
    const q = (document.getElementById("ipes-search")?.value || "").trim();
    document.getElementById("ipes-reset")?.classList.toggle("hidden", !(region || domaine || diplome || langue || q));
    renderImGridSkeleton(grid, WORKSPACE_PER_PAGE);
    try {
      const params = new URLSearchParams({
        category: "ipes",
        page: String(ipesPage),
        per_page: String(WORKSPACE_PER_PAGE),
      });
      if (region) params.set("region", region);
      if (domaine) params.set("domaine", domaine);
      if (diplome) params.set("diplome", diplome);
      if (langue) params.set("langue", langue);
      if (q) params.set("q", q);
      const res = await fetch(`/api/orientation/universities?${params.toString()}`);
      if (!res.ok) return;
      const data = await res.json();
      ipesLoaded = true;

      if (!ipesFiltersLoaded) {
        ipesFiltersLoaded = true;
        const domSel = document.getElementById("ipes-domain");
        const dipSel = document.getElementById("ipes-diploma");
        if (domSel && data.domains_list) {
          data.domains_list.forEach((d) => {
            const opt = document.createElement("option");
            opt.value = d;
            opt.textContent = d;
            domSel.appendChild(opt);
          });
        }
        if (dipSel && data.diplomas_list) {
          data.diplomas_list.forEach((d) => {
            const opt = document.createElement("option");
            opt.value = d;
            opt.textContent = d;
            dipSel.appendChild(opt);
          });
        }
      }

      ipesCache = data.ipes_sample || [];
      ipesTotal = Number(data.ipes_matched_count ?? ipesCache.length);
      ipesPage = Number(data.ipes_page || ipesPage);
      ipesTotalPages = Number(data.ipes_total_pages || 1);
      renderIpesPage();
    } catch {
      // Ignore
    }
  }

  function renderIpesPage() {
    const grid = document.getElementById("ipes-grid");
    const countEl = document.getElementById("ipes-count");
    if (!grid) return;
    if (countEl) countEl.textContent = String(ipesTotal);
    grid.innerHTML = "";
    if (!ipesCache.length) {
      grid.innerHTML = `<p class="inst-desc">Aucun IPES ne correspond à ces filtres.</p>`;
    } else {
      ipesCache.forEach((ip) => grid.appendChild(buildIpesImCard(ip)));
    }
    const onPage = (pg) => {
      ipesPage = pg;
      loadIpesPageData(false);
      document.getElementById("ipes-section")?.scrollIntoView({ behavior: "smooth", block: "start" });
    };
    renderPager(document.getElementById("ipes-pager-bottom"), ipesPage, ipesTotalPages, onPage);
  }

  async function loadConcoursData(niveau) {
    concoursPage = 1;
    renderImGridSkeleton(concoursGrid, WORKSPACE_PER_PAGE);
    try {
      const url = niveau ? `/api/orientation/concours?niveau=${encodeURIComponent(niveau)}` : "/api/orientation/concours";
      const res = await fetch(url);
      if (!res.ok) return;
      const data = await res.json();
      concoursLoaded = true;
      concoursCache = data.concours || [];
      renderConcours();
    } catch {
      // Ignore
    }
  }

  function renderConcours() {
    const q = (document.getElementById("concours-search-input")?.value || "").trim().toLowerCase();
    const filtered = concoursCache.filter((c) => {
      if (!q) return true;
      const blob = `${c.nom} ${c.series} ${c.domaine} ${c.niveau_label} ${c.pieces_cles}`.toLowerCase();
      return blob.includes(q);
    });

    const countEl = document.getElementById("concours-count");
    if (countEl) countEl.textContent = String(filtered.length);

    const totalPages = Math.max(1, Math.ceil(filtered.length / WORKSPACE_PER_PAGE));
    concoursPage = Math.min(concoursPage, totalPages);
    const slice = filtered.slice((concoursPage - 1) * WORKSPACE_PER_PAGE, concoursPage * WORKSPACE_PER_PAGE);

    concoursGrid.innerHTML = "";
    if (!slice.length) {
      concoursGrid.innerHTML = `<p class="inst-desc">Aucun concours ne correspond à cette recherche.</p>`;
    } else {
      slice.forEach((c) => concoursGrid.appendChild(buildConcoursImCard(c)));
    }
    const onConcPage = (pg) => {
      concoursPage = pg;
      renderConcours();
      document.getElementById("view-concours")?.scrollIntoView({ behavior: "smooth", block: "start" });
    };
    renderPager(document.getElementById("concours-pager-bottom"), concoursPage, totalPages, onConcPage);
  }

  // ---------------------------------------------------------------------------
  // Load Presets & Sync Authenticated User Journey
  // ---------------------------------------------------------------------------
  async function loadPresetsOnce() {
    if (presetsCache.length) return;
    try {
      const res = await fetch("/api/orientation/presets");
      if (!res.ok) return;
      const data = await res.json();
      presetsCache = data.presets || [];
      domainsCache = data.domains || [];

      presetSelect.innerHTML = "";
      presetsCache.forEach((p) => {
        const opt = document.createElement("option");
        opt.value = p.id;
        opt.textContent = p.label;
        presetSelect.appendChild(opt);
      });

      ["pub-univ-region", "priv-univ-region", "ipes-region", "rag-region"].forEach((selId) => {
        const sel = document.getElementById(selId);
        if (!sel) return;
        (data.regions || []).forEach((r) => {
          const opt = document.createElement("option");
          opt.value = r;
          opt.textContent = r;
          sel.appendChild(opt);
        });
      });

      renderDomainChips();
      // Ne pré-remplit pas de série par défaut : l'utilisateur choisit lui-même sa série à l'étape 1
      if (!lastProfile && !subjectsTbody.children.length) {
        setSubjects([{ matiere: "", note: "", coef: "", groupe: "1er Groupe" }]);
      }
    } catch {
      // Ignore
    }
  }

  async function loadSavedProfileFromServer() {
    try {
      const res = await fetch("/api/orientation/profile");
      if (!res.ok) return false;
      const data = await res.json();
      if (data.saved && data.profile && data.analysis) {
        populateProfileForm(data.profile);
        renderDashboard(data.profile, data.analysis);
        return true;
      }
    } catch {
      // Ignore
    }
    return false;
  }

  async function handleAuthChanged(user, eventType) {
    currentUser = user || null;
    updateGuestIndicators();
    await loadPresetsOnce();

    const currentRoute = resolveRouteFromPath(window.location.pathname);

    if (!currentUser) {
      lastProfile = null;
      lastAnalysis = null;
      if (eventType === "logout") {
        showLanding();
      } else if (eventType === "init") {
        if (currentRoute !== "landing") {
          showApp(currentRoute, { pushState: false });
        } else {
          showLanding({ pushState: false });
        }
      } else {
        syncDashboardState();
        syncWizardAuthState();
        syncProfilePageState();
        syncAdminDashboardState();
        syncAdminRagState();
      }
      return;
    }

    syncProfilePageState();
    if (activeView === "admin") syncAdminDashboardState();
    if (activeView === "admin-rag") syncAdminRagState();

    // Utilisateur connecté : pré-remplit sa série si connue
    if (currentUser.bac_series && !lastProfile) {
      seriesInput.value = currentUser.bac_series;
    }

    if (eventType === "register") {
      // Nouveau compte -> tunnel guidé étape par étape (Étape 1/4) immédiatement !
      lastProfile = null;
      lastAnalysis = null;
      showApp("onboarding");
      setWizardStep(1);
      return;
    }

    // Un compte administrateur arrive directement sur son Tableau de bord Admin
    if (currentUser.role === "admin") {
      const allowedAdminRoutes = new Set([
        "admin",
        "admin-rag",
        "universites-etat",
        "universites-privees",
        "ipes",
        "concours",
        "profile",
      ]);
      if (eventType === "init" && allowedAdminRoutes.has(currentRoute)) {
        showApp(currentRoute, { pushState: false });
      } else {
        showApp("admin");
      }
      return;
    }

    const hasSaved = await loadSavedProfileFromServer();
    if (eventType === "init" && currentRoute !== "landing") {
      showApp(currentRoute, { pushState: false });
    } else if (hasSaved) {
      showApp("dashboard");
    } else if (eventType === "login") {
      // Compte existant sans bilan -> Onboarding étape 1/4
      showApp("onboarding");
      setWizardStep(1);
    } else {
      // Init connecté sur / -> Dashboard avec CTA clair vers Onboarding
      showApp("dashboard");
    }
  }

  window.addEventListener("scoguide:auth-changed", (e) => {
    const detail = e.detail || {};
    handleAuthChanged(detail.user, detail.event || "init");
  });

  // ---------------------------------------------------------------------------
  // Global Event Wiring
  // ---------------------------------------------------------------------------
  document.addEventListener("click", (e) => {
    const target = e.target;
    if (!(target instanceof Element)) return;

    // Navigation portail public (Accueil / Universités & IPES / Concours)
    const pubPageBtn = target.closest("[data-public-page]");
    if (pubPageBtn) {
      e.preventDefault();
      const targetPage = pubPageBtn.getAttribute("data-public-page") || "landing";
      if (!currentUser || targetPage === "landing") {
        showPublicPage(targetPage);
      } else {
        showApp(targetPage);
      }
      return;
    }

    // Boutons génériques d'ouverture de modale auth
    const authTrigger = target.closest("[data-open-auth]");
    if (authTrigger) {
      const mode = authTrigger.getAttribute("data-open-auth") || "register";
      window.ScoGuideApp?.openAuthModal(mode);
      return;
    }

    // Clic sur le logo ScoGuide (Sidebar ou Topbar) :
    // Invité -> retour vers la Landing Page (/), Connecté -> Tableau de bord
    const brandHome = target.closest("[data-brand-home]");
    if (brandHome) {
      if (!currentUser) {
        showLanding();
      } else {
        showApp(currentUser.role === "admin" ? "admin" : "dashboard");
      }
      return;
    }

    // Bouton "Demander à l'IA" depuis les cartes à la une de la Landing Page
    const lpAskBtn = target.closest("[data-lp-ask]");
    if (lpAskBtn) {
      const q = lpAskBtn.getAttribute("data-lp-ask");
      if (q && window.ScoGuideApp?.openChatWithPrompt) {
        window.ScoGuideApp.openChatWithPrompt(q);
      } else {
        showApp("chat");
      }
      return;
    }

    // Boutons d'entrée depuis la Landing Page (mode invité Chat / Explorer / Concours)
    const lpBtn = target.closest("[data-lp-enter]");
    if (lpBtn) {
      showApp(lpBtn.getAttribute("data-lp-enter") || "chat");
      return;
    }

    const navBtn = target.closest("[data-view]");
    if (navBtn) {
      showApp(navBtn.getAttribute("data-view") || "dashboard");
      return;
    }

    const openBtn = target.closest("[data-open-view]");
    if (openBtn) {
      showApp(openBtn.getAttribute("data-open-view") || "dashboard");
      return;
    }

    const dashTabBtn = target.closest("[data-dash-tab]");
    if (dashTabBtn) {
      switchDashTab(dashTabBtn.getAttribute("data-dash-tab") || "overview");
      return;
    }

    const stepJumpBtn = target.closest("[data-step-jump]");
    if (stepJumpBtn) {
      tryGoToWizardStep(Number(stepJumpBtn.getAttribute("data-step-jump")));
      return;
    }

    const budgetPresetBtn = target.closest("[data-budget-val]");
    if (budgetPresetBtn) {
      const val = Number(budgetPresetBtn.getAttribute("data-budget-val")) || 500000;
      budgetInput.value = String(val);
      budgetDisplay.textContent = formatFcfa(val);
      renderWizardSummary();
      return;
    }

    const levelCard = target.closest("[data-level-val]");
    if (levelCard) {
      levelInput.value = levelCard.getAttribute("data-level-val") || "terminale_bac";
      syncChoiceCards();
      return;
    }

    const sysCard = target.closest("[data-sys-val]");
    if (sysCard) {
      systemInput.value = sysCard.getAttribute("data-sys-val") || "francophone";
      syncChoiceCards();
      return;
    }

    const trackCard = target.closest("[data-track-val]");
    if (trackCard) {
      trackInput.value = trackCard.getAttribute("data-track-val") || "equilibre";
      syncChoiceCards();
      return;
    }

    const interestChip = target.closest("[data-interest-snip]");
    if (interestChip) {
      const snip = interestChip.getAttribute("data-interest-snip") || "";
      interestsInput.value = interestsInput.value.trim() ? `${interestsInput.value.trim()} ${snip}` : snip;
      interestsInput.focus();
      return;
    }

    if (
      target.closest(".conv-item") ||
      target.closest("#reset-chat") ||
      target.closest("#topbar-reset-btn") ||
      target.closest(".prompt-item")
    ) {
      if (activeView !== "chat") showApp("chat");
    }
  });

  // Boutons Auth sur Landing, Gates et Bandeau Invité
  ["lp-login-btn", "gate-login-btn", "wiz-gate-login-btn", "prof-gate-login-btn"].forEach((id) => {
    document.getElementById(id)?.addEventListener("click", () => window.ScoGuideApp?.openAuthModal("login"));
  });
  ["lp-register-btn", "lp-cta-register", "lp-mode-register-btn", "lp-footer-register-btn", "lp-final-register-btn", "gate-register-btn", "wiz-gate-register-btn", "prof-gate-register-btn"].forEach((id) => {
    document.getElementById(id)?.addEventListener("click", () => window.ScoGuideApp?.openAuthModal("register"));
  });

  // Page dédiée Mon Profil : mise à jour identité, mot de passe et déconnexion
  function showProfileAlert(el, msg, isSuccess = false) {
    if (!el) return;
    el.textContent = msg;
    el.classList.remove("hidden", "success");
    if (isSuccess) el.classList.add("success");
  }

  document.getElementById("profile-page-form")?.addEventListener("submit", async (e) => {
    e.preventDefault();
    const fb = document.getElementById("prof-page-feedback");
    const btn = document.getElementById("prof-page-save-btn");
    const fullName = (document.getElementById("prof-page-fullname")?.value || "").trim();
    const bacSeries = (document.getElementById("prof-page-bac-input")?.value || "").trim();
    if (fb) fb.classList.add("hidden");

    if (fullName.length < 2) {
      showProfileAlert(fb, "Le nom complet doit contenir au moins 2 caractères.");
      return;
    }

    const prevHtml = btn?.innerHTML || "Enregistrer les modifications";
    if (btn) {
      btn.disabled = true;
      btn.innerHTML = `<span class="sg-btn-spinner" aria-hidden="true"></span><span>Enregistrement…</span>`;
    }
    try {
      const res = await fetch("/api/auth/me", {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ full_name: fullName, bac_series: bacSeries }),
      });
      const data = await res.json();
      if (!res.ok) {
        showProfileAlert(fb, data.error || "Impossible de mettre à jour le profil.");
        return;
      }
      currentUser = data.user;
      window.ScoGuideApp?.updateCurrentUser(data.user);
      syncProfilePageState();
      showProfileAlert(fb, "Informations personnelles mises à jour.", true);
      showToast("Profil mis à jour avec succès.", "success");
    } catch {
      showProfileAlert(fb, "Erreur réseau lors de la mise à jour.");
    } finally {
      if (btn) {
        btn.disabled = false;
        btn.innerHTML = prevHtml;
      }
    }
  });

  document.getElementById("profile-page-password-form")?.addEventListener("submit", async (e) => {
    e.preventDefault();
    const fb = document.getElementById("prof-page-pw-feedback");
    const btn = document.getElementById("prof-page-pw-btn");
    const curEl = document.getElementById("prof-page-current-pw");
    const newEl = document.getElementById("prof-page-new-pw");
    const currentPassword = curEl?.value || "";
    const newPassword = newEl?.value || "";
    if (fb) fb.classList.add("hidden");

    if (newPassword.length < 6) {
      showProfileAlert(fb, "Le nouveau mot de passe doit contenir au moins 6 caractères.");
      newEl?.focus();
      return;
    }

    const prevHtml = btn?.innerHTML || "Mettre à jour le mot de passe";
    if (btn) {
      btn.disabled = true;
      btn.innerHTML = `<span class="sg-btn-spinner" aria-hidden="true"></span><span>Mise à jour…</span>`;
    }
    try {
      const res = await fetch("/api/auth/me", {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ current_password: currentPassword, new_password: newPassword }),
      });
      const data = await res.json();
      if (!res.ok) {
        showProfileAlert(fb, data.error || "Impossible de modifier le mot de passe.");
        return;
      }
      if (curEl) curEl.value = "";
      if (newEl) newEl.value = "";
      showProfileAlert(fb, "Mot de passe modifié avec succès.", true);
      showToast("Mot de passe mis à jour.", "success");
    } catch {
      showProfileAlert(fb, "Erreur réseau lors de la mise à jour du mot de passe.");
    } finally {
      if (btn) {
        btn.disabled = false;
        btn.innerHTML = prevHtml;
      }
    }
  });

  document.getElementById("prof-page-logout-btn")?.addEventListener("click", async (e) => {
    const btn = e.currentTarget;
    const prevHtml = btn.innerHTML;
    btn.disabled = true;
    btn.innerHTML = `<span class="sg-btn-spinner" aria-hidden="true"></span><span>Déconnexion…</span>`;
    try {
      await window.ScoGuideApp?.logout();
    } finally {
      btn.disabled = false;
      btn.innerHTML = prevHtml;
    }
  });

  // ---------------------------------------------------------------------------
  // Dedicated Admin Dashboard (/administration/) — Pilotage & État Utilisateurs
  // ---------------------------------------------------------------------------
  let admSearchTimer = null;
  let admPage = 1;
  let admPerPage = 10;
  let admDetailConvs = [];
  let admDetailConvPage = 1;
  const ADM_DETAIL_CONV_PER_PAGE = 5;

  function formatDateTimeFr(iso) {
    if (!iso) return "Jamais connecté";
    const d = new Date(iso);
    if (Number.isNaN(d.getTime())) return "—";
    return d.toLocaleString("fr-FR", {
      day: "2-digit",
      month: "2-digit",
      year: "numeric",
      hour: "2-digit",
      minute: "2-digit",
    });
  }

  function showAdminFeedback(msg, isSuccess = false) {
    const el = document.getElementById("adm-feedback");
    if (!el) return;
    el.textContent = msg;
    el.classList.remove("hidden", "success");
    if (isSuccess) el.classList.add("success");
  }

  function hideAdminFeedback() {
    const el = document.getElementById("adm-feedback");
    if (!el) return;
    el.textContent = "";
    el.classList.add("hidden");
  }

  function syncAdminDashboardState() {
    const gate = document.getElementById("admin-access-gate");
    const panel = document.getElementById("admin-panel-ready");
    if (!gate || !panel) return;

    const isAdmin = Boolean(currentUser && currentUser.role === "admin");
    gate.classList.toggle("hidden", isAdmin);
    panel.classList.toggle("hidden", !isAdmin);

    if (isAdmin) {
      loadAdminOverview();
    }
  }

  function openAdminUserForm(user = null) {
    const card = document.getElementById("adm-user-form-card");
    const titleEl = document.getElementById("adm-form-title");
    const idEl = document.getElementById("adm-edit-id");
    const nameEl = document.getElementById("adm-fullname");
    const emailEl = document.getElementById("adm-email");
    const pwEl = document.getElementById("adm-password");
    const pwLbl = document.getElementById("adm-password-label");
    const roleEl = document.getElementById("adm-role");
    const bacEl = document.getElementById("adm-bac");
    const activeEl = document.getElementById("adm-active");
    if (!card) return;

    hideAdminFeedback();
    if (user) {
      titleEl.textContent = `Modifier « ${user.full_name} »`;
      idEl.value = user.id;
      nameEl.value = user.full_name || "";
      emailEl.value = user.email || "";
      pwEl.value = "";
      pwEl.required = false;
      pwLbl.textContent = "Nouveau mot de passe (laisser vide pour conserver)";
      roleEl.value = user.role || "user";
      bacEl.value = user.bac_series || "";
      activeEl.checked = Boolean(user.is_active);
    } else {
      titleEl.textContent = "Créer un nouvel utilisateur";
      idEl.value = "";
      nameEl.value = "";
      emailEl.value = "";
      pwEl.value = "";
      pwEl.required = true;
      pwLbl.textContent = "Mot de passe (6 car. min.)";
      roleEl.value = "user";
      bacEl.value = "";
      activeEl.checked = true;
    }
    card.classList.remove("hidden");
    card.scrollIntoView({ behavior: "smooth", block: "nearest" });
    nameEl?.focus();
  }

  async function inspectAdminUser(userId) {
    const card = document.getElementById("adm-user-detail-card");
    const titleEl = document.getElementById("adm-detail-title");
    const subEl = document.getElementById("adm-detail-subtitle");
    const bodyEl = document.getElementById("adm-detail-body");
    if (!card || !bodyEl) return;

    card.classList.remove("hidden");
    titleEl.textContent = "Chargement du dossier utilisateur…";
    subEl.textContent = "";
    bodyEl.innerHTML = `<div class="sg-inline-loader"><span class="sg-btn-spinner" aria-hidden="true"></span><span>Récupération de l'état complet…</span></div>`;
    card.scrollIntoView({ behavior: "smooth", block: "nearest" });

    try {
      const res = await fetch(`/api/users/${encodeURIComponent(userId)}`);
      const data = await res.json();
      if (!res.ok) {
        bodyEl.innerHTML = `<p class="inst-desc">${esc(data.error || "Impossible de charger ce compte.")}</p>`;
        return;
      }
      const u = data.user || {};
      const orient = data.orientation_profile || null;
      const convs = data.conversations || [];
      const kpis = orient?.analysis?.kpis || null;
      const topCursus = (orient?.analysis?.recommended_cursus || []).slice(0, 3);

      titleEl.textContent = `${u.full_name || "Utilisateur"} (${u.role === "admin" ? "Administrateur" : "Utilisateur simple"})`;
      subEl.textContent = `${u.email || ""} · Inscrit le ${formatDateTimeFr(u.created_at)} · Dernière connexion : ${formatDateTimeFr(u.last_login_at)}`;

      const bilanHtml = kpis
        ? `
          <div class="st-fiche-kpis">
            <div>
              <span class="st-fiche-kpi-lbl">Série / Niveau</span>
              <span class="st-fiche-kpi-val">${esc(u.bilan_series || "—")}</span>
            </div>
            <div>
              <span class="st-fiche-kpi-lbl">Moyenne calculée</span>
              <span class="st-fiche-kpi-val mono">${esc(kpis.effective_avg)} / 20</span>
            </div>
            <div>
              <span class="st-fiche-kpi-lbl">Ville &amp; Budget</span>
              <span class="st-fiche-kpi-val">${esc(kpis.ville_cible)} · ${esc(formatFcfa(kpis.budget_max_fcfa))}</span>
            </div>
            <div>
              <span class="st-fiche-kpi-lbl">Meilleure piste</span>
              <span class="st-fiche-kpi-val mono">${esc(kpis.top_cursus_name)} (${esc(kpis.top_match_score)}%)</span>
            </div>
          </div>
          ${topCursus.length ? `
            <div class="st-fiche-panel">
              <strong style="display:block;margin-bottom:8px;color:var(--st-primary);font-size:13.5px;">Top 3 filières recommandées</strong>
              <ul class="xai-justifications" style="margin:0;">
                ${topCursus.map((c) => `<li><strong>${esc(c.nom)}</strong> — ${esc(c.score)}% (${esc(c.recommended_entry)})</li>`).join("")}
              </ul>
            </div>
          ` : ""}
        `
        : `<p class="inst-desc" style="margin-bottom:14px;">Cet utilisateur n'a pas encore complété son bilan d'orientation.</p>`;

      admDetailConvs = convs;
      admDetailConvPage = 1;
      const convsHtml = convs.length
        ? `
          <div class="st-fiche-panel" style="margin-bottom:0;">
            <strong style="display:block;margin-bottom:8px;color:var(--st-primary);font-size:13.5px;">Discussions (${convs.length})</strong>
            <ul class="xai-justifications" id="adm-detail-convs-list" style="margin:0;"></ul>
            <div class="im-pagination-bottom" id="adm-detail-convs-pager"></div>
          </div>
        `
        : `<p class="inst-desc" style="margin:0;">Aucune discussion enregistrée.</p>`;

      bodyEl.innerHTML = bilanHtml + convsHtml;
      renderAdminDetailConvs();
    } catch {
      bodyEl.innerHTML = `<p class="inst-desc">Erreur réseau lors du chargement des détails.</p>`;
    }
  }

  function renderAdminDetailConvs() {
    const listEl = document.getElementById("adm-detail-convs-list");
    const pagerEl = document.getElementById("adm-detail-convs-pager");
    if (!listEl) return;
    const totalPages = Math.max(1, Math.ceil(admDetailConvs.length / ADM_DETAIL_CONV_PER_PAGE));
    admDetailConvPage = Math.min(admDetailConvPage, totalPages);
    const start = (admDetailConvPage - 1) * ADM_DETAIL_CONV_PER_PAGE;
    const slice = admDetailConvs.slice(start, start + ADM_DETAIL_CONV_PER_PAGE);
    listEl.innerHTML = slice
      .map(
        (c) =>
          `<li><strong>${esc(c.title)}</strong> — ${esc(c.message_count || 0)} message(s) · ${esc(formatDateTimeFr(c.updated_at))}</li>`
      )
      .join("");
    renderPager(pagerEl, admDetailConvPage, totalPages, (pg) => {
      admDetailConvPage = pg;
      renderAdminDetailConvs();
    });
  }

  async function loadAdminOverview(resetPage = false) {
    if (resetPage) admPage = 1;
    const tbody = document.getElementById("adm-users-tbody");
    const countEl = document.getElementById("adm-users-count");
    const rangeEl = document.getElementById("adm-users-range");
    const pagerBot = document.getElementById("adm-users-pager-bottom");
    if (!tbody || !currentUser || currentUser.role !== "admin") return;

    tbody.innerHTML = `
      <tr>
        <td colspan="6">
          <div class="sg-inline-loader" style="border:none;margin:0;">
            <span class="sg-btn-spinner" aria-hidden="true"></span>
            <span>Chargement des utilisateurs et indicateurs…</span>
          </div>
        </td>
      </tr>
    `;

    const params = new URLSearchParams();
    const q = (document.getElementById("adm-search")?.value || "").trim();
    const role = document.getElementById("adm-filter-role")?.value || "";
    const status = document.getElementById("adm-filter-status")?.value || "";
    const bilan = document.getElementById("adm-filter-bilan")?.value || "";
    const perPageVal = Number(document.getElementById("adm-per-page")?.value || admPerPage) || 10;
    admPerPage = perPageVal;
    if (q) params.set("q", q);
    if (role) params.set("role", role);
    if (status) params.set("status", status);
    if (bilan) params.set("bilan", bilan);
    params.set("page", String(admPage));
    params.set("per_page", String(admPerPage));

    try {
      const qs = params.toString() ? `?${params.toString()}` : "";
      const res = await fetch(`/api/admin/overview${qs}`);
      const data = await res.json();
      if (!res.ok) {
        showAdminFeedback(data.error || "Impossible de charger le tableau de bord administrateur.");
        tbody.innerHTML = "";
        return;
      }

      const s = data.stats || {};
      const setTxt = (id, txt) => {
        const el = document.getElementById(id);
        if (el) el.textContent = String(txt);
      };
      setTxt("adm-kpi-total", s.total_users ?? 0);
      setTxt("adm-kpi-roles", `${s.simple_user_count ?? 0} utilisateur(s) · ${s.admin_count ?? 0} admin(s)`);
      setTxt("adm-kpi-active", `${s.active_users ?? 0} actif(s)`);
      setTxt("adm-kpi-inactive", `${s.inactive_users ?? 0} désactivé(s)`);
      setTxt("adm-kpi-bilans", `${s.completed_bilans ?? 0} / ${s.simple_user_count ?? s.total_users ?? 0}`);
      setTxt("adm-kpi-bilan-rate", `${s.bilan_completion_rate ?? 0}% des élèves`);
      setTxt("adm-kpi-convs", s.total_conversations ?? 0);
      setTxt("adm-kpi-msgs", `${s.total_messages ?? 0} message(s) échangé(s)`);
      setTxt("adm-kpi-recent", `+${s.new_users_7d ?? 0} inscrit(s)`);
      setTxt("adm-kpi-active-7d", `${s.active_last_7d ?? 0} connecté(s) cette semaine`);
      setTxt("adm-kpi-concours", s.total_concours ?? 0);
      setTxt("adm-kpi-concours-sub", `${s.web_concours ?? 0} issu(s) de la veille web`);

      // Vue générale du système : Santé & Référentiel
      setTxt("adm-sys-univs", s.total_public_universities ?? 11);
      setTxt("adm-sys-ipes", s.total_ipes ?? 413);
      setTxt("adm-sys-llm", String(s.llm_provider || "offline").toUpperCase());
      const activeRate = s.total_users ? Math.round(((s.active_users || 0) / s.total_users) * 100) : 0;
      setTxt("adm-sys-active-rate", `${activeRate}% (${s.active_users ?? 0}/${s.total_users ?? 0})`);

      // Tendances des filières recommandées
      const topDomainsEl = document.getElementById("adm-top-domains-bars");
      if (topDomainsEl) {
        const topDomains = data.top_domains || [];
        if (!topDomains.length) {
          topDomainsEl.innerHTML = `<p class="inst-desc" style="margin:0;">Aucun bilan étudiant complété pour le moment.</p>`;
        } else {
          topDomainsEl.innerHTML = topDomains
            .map(
              (d) => `
                <div class="group-bar-item">
                  <div class="group-bar-top">
                    <strong>${esc(d.label)}</strong>
                    <span class="st-mono"><strong>${esc(d.count)}</strong> élève(s) (${esc(d.pct)}%)</span>
                  </div>
                  <div class="group-bar-track">
                    <div class="group-bar-fill" style="width:${Math.max(8, Math.min(100, Number(d.pct) || 0))}%"></div>
                  </div>
                </div>
              `
            )
            .join("");
        }
      }

      const users = data.users || [];
      const totalFiltered = Number(data.total ?? users.length);
      const curPage = Number(data.page || 1);
      const totalPages = Number(data.total_pages || 1);
      const perPage = Number(data.per_page || admPerPage);
      admPage = curPage;

      if (countEl) countEl.textContent = String(totalFiltered);
      if (rangeEl) {
        if (totalFiltered === 0) {
          rangeEl.textContent = "Aucun compte correspondant";
        } else {
          const fromIdx = (curPage - 1) * perPage + 1;
          const toIdx = Math.min(totalFiltered, fromIdx + users.length - 1);
          rangeEl.textContent = `Affichage ${fromIdx}–${toIdx} sur ${totalFiltered} compte(s)`;
        }
      }

      const onAdminPage = (pg) => {
        admPage = pg;
        loadAdminOverview(false);
        document.getElementById("adm-users-card")?.scrollIntoView({ behavior: "smooth", block: "start" });
      };
      renderPager(pagerBot, curPage, totalPages, onAdminPage);

      tbody.innerHTML = "";

      if (!users.length) {
        tbody.innerHTML = `
          <tr>
            <td colspan="6" style="text-align:center;padding:28px;color:var(--st-on-surface-variant);">
              Aucun utilisateur ne correspond à ces filtres.
            </td>
          </tr>
        `;
        return;
      }

      users.forEach((u) => {
        const isSelf = currentUser && u.id === currentUser.id;
        const nameParts = String(u.full_name || "U").trim().split(/\s+/).filter(Boolean);
        const initials = nameParts.length > 1
          ? (nameParts[0][0] + nameParts[nameParts.length - 1][0]).toUpperCase()
          : String(u.full_name || "U").slice(0, 2).toUpperCase();

        const bilanCell = u.bilan_completed
          ? `
            <span class="st-status-pill done"><span class="st-dot st-dot-sciences" aria-hidden="true"></span><span>Bilan complété</span></span>
            <div class="st-adm-meta-line">${esc(u.bilan_series || "—")} · <strong>${esc(u.bilan_avg ?? "—")}/20</strong></div>
            <div class="st-adm-meta-sub">${esc(u.bilan_top_cursus || "")}${u.bilan_top_score ? ` (${esc(u.bilan_top_score)}%)` : ""}</div>
          `
          : `
            <span class="st-status-pill pending">Non démarré</span>
            ${u.bac_series ? `<div class="st-adm-meta-sub">${esc(u.bac_series)}</div>` : ""}
          `;

        const tr = document.createElement("tr");
        tr.innerHTML = `
          <td>
            <div class="st-adm-user-cell">
              <span class="user-avatar-sm">${esc(initials)}</span>
              <div>
                <div class="st-adm-user-name">${esc(u.full_name)}${isSelf ? ` <span class="st-adm-self-tag">Vous</span>` : ""}</div>
                <div class="st-adm-meta-sub">${esc(u.email)}</div>
              </div>
            </div>
          </td>
          <td>
            <div class="st-adm-badges">
              <span class="${u.role === "admin" ? "st-pill-mint" : "st-pill-neutral"}">${u.role === "admin" ? "Admin" : "Utilisateur"}</span>
              <span class="st-status-pill ${u.is_active ? "active" : "inactive"}">${u.is_active ? "Actif" : "Désactivé"}</span>
            </div>
          </td>
          <td>${bilanCell}</td>
          <td>
            <div class="st-adm-meta-line st-mono">${esc(u.conversation_count || 0)} discussion(s)</div>
            <div class="st-adm-meta-sub st-mono">${esc(u.message_count || 0)} message(s)</div>
          </td>
          <td>
            <div class="st-adm-meta-line">${esc(formatDateTimeFr(u.last_login_at))}</div>
            <div class="st-adm-meta-sub">Inscrit : ${esc(formatDateTimeFr(u.created_at).split(" ")[0])}</div>
          </td>
          <td>
            <div class="st-adm-row-actions">
              <button type="button" class="st-adm-act-btn adm-inspect-btn" title="Voir l'état complet">État</button>
              <button type="button" class="st-adm-act-btn adm-edit-btn" title="Modifier le compte">Modifier</button>
              <button type="button" class="st-adm-act-btn adm-toggle-btn" title="${u.is_active ? "Désactiver ce compte" : "Réactiver ce compte"}">${u.is_active ? "Désactiver" : "Activer"}</button>
              ${!isSelf ? `<button type="button" class="st-adm-act-btn danger adm-del-btn" title="Supprimer définitivement">Supprimer</button>` : ""}
            </div>
          </td>
        `;

        tr.querySelector(".adm-inspect-btn")?.addEventListener("click", () => inspectAdminUser(u.id));
        tr.querySelector(".adm-edit-btn")?.addEventListener("click", () => openAdminUserForm(u));
        tr.querySelector(".adm-toggle-btn")?.addEventListener("click", async (e) => {
          const btn = e.currentTarget;
          btn.disabled = true;
          hideAdminFeedback();
          try {
            const r = await fetch(`/api/users/${encodeURIComponent(u.id)}`, {
              method: "PATCH",
              headers: { "Content-Type": "application/json" },
              body: JSON.stringify({ is_active: !u.is_active }),
            });
            const d = await r.json();
            if (!r.ok) {
              showAdminFeedback(d.error || "Modification impossible.");
              return;
            }
            showToast(u.is_active ? `Compte « ${u.full_name} » désactivé.` : `Compte « ${u.full_name} » réactivé.`, "success");
            await loadAdminOverview();
          } catch {
            showAdminFeedback("Erreur réseau lors de la mise à jour du statut.");
          } finally {
            btn.disabled = false;
          }
        });
        tr.querySelector(".adm-del-btn")?.addEventListener("click", async (e) => {
          const ok = window.confirm(`Supprimer définitivement le compte de ${u.full_name} (${u.email}) ainsi que son bilan et ses discussions ?`);
          if (!ok) return;
          const btn = e.currentTarget;
          btn.disabled = true;
          hideAdminFeedback();
          try {
            const r = await fetch(`/api/users/${encodeURIComponent(u.id)}`, { method: "DELETE" });
            const d = await r.json();
            if (!r.ok) {
              showAdminFeedback(d.error || "Suppression refusée.");
              return;
            }
            showToast(`Compte « ${u.full_name} » supprimé.`, "success");
            await loadAdminOverview();
          } catch {
            showAdminFeedback("Erreur réseau lors de la suppression.");
          } finally {
            btn.disabled = false;
          }
        });

        tbody.appendChild(tr);
      });
    } catch {
      showAdminFeedback("Erreur réseau lors du chargement du tableau de bord admin.");
    }
  }

  document.getElementById("adm-new-user-btn")?.addEventListener("click", () => openAdminUserForm(null));
  document.getElementById("adm-form-cancel-btn")?.addEventListener("click", () => {
    document.getElementById("adm-user-form-card")?.classList.add("hidden");
  });
  document.getElementById("adm-detail-close-btn")?.addEventListener("click", () => {
    document.getElementById("adm-user-detail-card")?.classList.add("hidden");
  });
  document.getElementById("adm-refresh-btn")?.addEventListener("click", () => loadAdminOverview(false));
  document.getElementById("adm-search")?.addEventListener("input", () => {
    window.clearTimeout(admSearchTimer);
    admSearchTimer = window.setTimeout(() => loadAdminOverview(true), 220);
  });
  ["adm-filter-role", "adm-filter-status", "adm-filter-bilan", "adm-per-page"].forEach((id) => {
    document.getElementById(id)?.addEventListener("change", () => loadAdminOverview(true));
  });

  document.getElementById("adm-user-form")?.addEventListener("submit", async (e) => {
    e.preventDefault();
    hideAdminFeedback();
    const editId = (document.getElementById("adm-edit-id")?.value || "").trim();
    const submitBtn = document.getElementById("adm-form-submit-btn");
    const payload = {
      full_name: (document.getElementById("adm-fullname")?.value || "").trim(),
      email: (document.getElementById("adm-email")?.value || "").trim(),
      role: document.getElementById("adm-role")?.value || "user",
      bac_series: (document.getElementById("adm-bac")?.value || "").trim(),
      is_active: Boolean(document.getElementById("adm-active")?.checked),
    };
    const pw = document.getElementById("adm-password")?.value || "";
    if (pw) payload.password = pw;

    const prevHtml = submitBtn?.innerHTML || "Enregistrer";
    if (submitBtn) {
      submitBtn.disabled = true;
      submitBtn.innerHTML = `<span class="sg-btn-spinner" aria-hidden="true"></span><span>Enregistrement…</span>`;
    }
    try {
      const url = editId ? `/api/users/${encodeURIComponent(editId)}` : "/api/users";
      const method = editId ? "PATCH" : "POST";
      const res = await fetch(url, {
        method,
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      const data = await res.json();
      if (!res.ok) {
        showAdminFeedback(data.error || "Opération refusée.");
        return;
      }
      document.getElementById("adm-user-form-card")?.classList.add("hidden");
      showAdminFeedback(editId ? "Utilisateur mis à jour avec succès." : "Nouvel utilisateur créé avec succès.", true);
      if (currentUser && data.user && data.user.id === currentUser.id) {
        currentUser = data.user;
        window.ScoGuideApp?.updateCurrentUser(data.user);
      }
      await loadAdminOverview();
    } catch {
      showAdminFeedback("Erreur réseau lors de l'enregistrement.");
    } finally {
      if (submitBtn) {
        submitBtn.disabled = false;
        submitBtn.innerHTML = prevHtml;
      }
    }
  });

  document.getElementById("adm-sync-concours-btn")?.addEventListener("click", async (e) => {
    const btn = e.currentTarget;
    const prevHtml = btn.innerHTML;
    btn.disabled = true;
    btn.innerHTML = `<span class="sg-btn-spinner" aria-hidden="true"></span><span>Synchronisation…</span>`;
    hideAdminFeedback();
    try {
      const res = await fetch("/api/orientation/concours/sync", { method: "POST" });
      const data = await res.json().catch(() => ({}));
      if (res.ok && data.ok) {
        showAdminFeedback(`Concours synchronisés : ${data.total_db} en base (${data.web_upserted || 0} issu(s) du web).`, true);
        showToast(`Concours synchronisés (${data.total_db} en base).`, "success");
        await loadAdminOverview();
      } else {
        showAdminFeedback(data.error || "Impossible de synchroniser les concours.");
      }
    } catch {
      showAdminFeedback("Erreur réseau pendant la synchronisation des concours.");
    } finally {
      btn.disabled = false;
      btn.innerHTML = prevHtml;
    }
  });

  // ---------------------------------------------------------------------------
  // Admin RAG Base Updater & Background Indexing (/administration/rag/)
  // ---------------------------------------------------------------------------
  let ragJobsPage = 1;
  let ragPollTimer = null;
  let ragTrackedJobId = null;

  function showRagFeedback(msg, isSuccess = false) {
    const el = document.getElementById("rag-feedback");
    if (!el) return;
    el.textContent = msg;
    el.classList.remove("hidden", "success");
    if (isSuccess) el.classList.add("success");
  }

  function hideRagFeedback() {
    const el = document.getElementById("rag-feedback");
    if (!el) return;
    el.textContent = "";
    el.classList.add("hidden");
  }

  function setRagCategory(cat) {
    const normalized = ["public", "private", "ipes"].includes(cat) ? cat : "public";
    const catInput = document.getElementById("rag-category");
    if (catInput) catInput.value = normalized;
    document.querySelectorAll("#rag-cat-pills [data-rag-cat]").forEach((btn) => {
      btn.classList.toggle("active", btn.getAttribute("data-rag-cat") === normalized);
    });
    document.getElementById("rag-field-categorie")?.classList.toggle("hidden", normalized !== "private");
    const nomEl = document.getElementById("rag-nom");
    const filLbl = document.getElementById("rag-filieres-label");
    if (nomEl) {
      nomEl.placeholder =
        normalized === "public"
          ? "Ex. : Université de Douala, Université de Yaoundé I…"
          : normalized === "private"
            ? "Ex. : UCAC, Université des Montagnes, The ICT University…"
            : "Ex. : Institut Universitaire de la Côte (IUC), IUG, Siantou…";
    }
    if (filLbl) {
      filLbl.textContent =
        normalized === "public"
          ? "Facultés / Grandes Écoles"
          : normalized === "private"
            ? "Filières & points clés"
            : "Filières / Spécialités IPES";
    }
  }

  function stopRagJobPolling() {
    if (ragPollTimer) {
      window.clearTimeout(ragPollTimer);
      ragPollTimer = null;
    }
  }

  function renderLiveRagJob(job) {
    const card = document.getElementById("rag-live-job-card");
    const spinner = document.getElementById("rag-live-spinner");
    const titleEl = document.getElementById("rag-live-title");
    const stepEl = document.getElementById("rag-live-step");
    const pctEl = document.getElementById("rag-live-pct");
    const barEl = document.getElementById("rag-live-bar");
    const logEl = document.getElementById("rag-live-log");
    const srcEl = document.getElementById("rag-live-sources");
    if (!card || !job) return;

    const isRunning = job.status === "queued" || job.status === "running";
    card.classList.remove("hidden");
    spinner?.classList.toggle("hidden", !isRunning);
    if (titleEl) {
      const catNames = { public: "Université d'État", private: "Université privée", ipes: "IPES", all: "Base complète" };
      titleEl.textContent = `${job.target_name} (${catNames[job.category] || job.category})`;
    }
    if (stepEl) {
      stepEl.textContent = job.error ? `Erreur : ${job.error}` : (job.step_label || job.status);
    }
    const pct = Math.max(0, Math.min(100, Number(job.progress || 0)));
    if (pctEl) pctEl.textContent = `${pct}%`;
    if (barEl) barEl.style.width = `${pct}%`;

    if (logEl) {
      const logs = job.steps_log || [];
      logEl.innerHTML = logs
        .map(
          (entry) =>
            `<div class="st-rag-log-line"><span class="st-mono">${esc(formatDateTimeFr(entry.at).split(" ")[1] || "")}</span><span>${esc(entry.message)}</span></div>`
        )
        .join("");
    }

    if (srcEl) {
      const sources = job.web_sources || [];
      if (!sources.length) {
        srcEl.classList.add("hidden");
        srcEl.innerHTML = "";
      } else {
        srcEl.classList.remove("hidden");
        srcEl.innerHTML = `
          <span class="st-rag-src-title">Sources web exploitées (${sources.length}) :</span>
          <div class="st-rag-src-chips">
            ${sources
              .map((s) => {
                const url = safeHttpUrl(s.url);
                if (!url) return "";
                return `<a class="source-chip" href="${esc(url)}" target="_blank" rel="noopener noreferrer">${esc(s.domain || truncateClean(s.title, 30))}</a>`;
              })
              .join("")}
          </div>
        `;
      }
    }
  }

  async function pollRagJob(jobId) {
    stopRagJobPolling();
    if (!jobId || !currentUser || currentUser.role !== "admin") return;
    ragTrackedJobId = jobId;
    try {
      const res = await fetch(`/api/admin/rag/jobs/${encodeURIComponent(jobId)}`);
      if (!res.ok) return;
      const data = await res.json();
      const job = data.job;
      if (!job) return;
      renderLiveRagJob(job);

      if (job.status === "queued" || job.status === "running") {
        ragPollTimer = window.setTimeout(() => pollRagJob(jobId), 1200);
      } else {
        ragTrackedJobId = null;
        // Invalide les caches locaux des pages Établissements pour refléter les ajouts immédiatement
        pubUnivLoaded = false;
        privUnivLoaded = false;
        ipesLoaded = false;
        if (job.status === "completed") {
          showRagFeedback(`Indexation terminée : ${job.target_name} est actif dans la base RAG.`, true);
          showToast("Base RAG mise à jour et réindexée en arrière-plan.", "success");
        } else {
          showRagFeedback(job.error || "La tâche d'indexation a échoué.");
        }
        await loadRagAdminStatus(false);
      }
    } catch {
      ragPollTimer = window.setTimeout(() => pollRagJob(jobId), 2000);
    }
  }

  async function loadRagAdminStatus(resetPage = false) {
    if (resetPage) ragJobsPage = 1;
    const tbody = document.getElementById("rag-jobs-tbody");
    if (!tbody || !currentUser || currentUser.role !== "admin") return;

    try {
      const res = await fetch(`/api/admin/rag/status?page=${ragJobsPage}&per_page=8`);
      const data = await res.json();
      if (!res.ok) {
        showRagFeedback(data.error || "Impossible de charger l'état de la base RAG.");
        return;
      }

      const s = data.stats || {};
      const setTxt = (id, val) => {
        const el = document.getElementById(id);
        if (el) el.textContent = String(val);
      };
      setTxt("rag-kpi-chunks", s.total_chunks ?? 0);
      setTxt(
        "rag-kpi-vectors",
        s.vector_count ? `${s.vector_count} vecteurs ChromaDB` : "BM25+ hybride en mémoire"
      );
      setTxt(
        "rag-kpi-univs",
        `${s.public_universities_count ?? 11} / ${s.private_universities_count ?? 14}`
      );
      setTxt("rag-kpi-univs-sub", "Publiques / Privées & Grands Instituts");
      setTxt("rag-kpi-ipes", s.ipes_count ?? 413);
      setTxt("rag-kpi-backend", s.chromadb_enabled ? "BM25+ & ChromaDB" : "BM25+ Temps réel");
      setTxt(
        "rag-kpi-web-status",
        `Web : ${s.web_search_enabled ? "Actif" : "Inactif"} · LLM : ${String(s.llm_provider || "offline").toUpperCase()}`
      );

      if (data.active_job) {
        renderLiveRagJob(data.active_job);
        if (ragTrackedJobId !== data.active_job.id) {
          pollRagJob(data.active_job.id);
        }
      }

      const jobs = data.jobs || [];
      const total = Number(data.total_jobs ?? jobs.length);
      const curPage = Number(data.page || 1);
      const totalPages = Number(data.total_pages || 1);
      const perPage = Number(data.per_page || 8);
      ragJobsPage = curPage;

      setTxt("rag-jobs-count", total);
      const rangeEl = document.getElementById("rag-jobs-range");
      if (rangeEl) {
        if (!total) {
          rangeEl.textContent = "Aucune tâche d'indexation pour le moment";
        } else {
          const fromIdx = (curPage - 1) * perPage + 1;
          const toIdx = Math.min(total, fromIdx + jobs.length - 1);
          rangeEl.textContent = `Affichage ${fromIdx}–${toIdx} sur ${total} tâche(s)`;
        }
      }

      renderPager(document.getElementById("rag-jobs-pager-bottom"), curPage, totalPages, (pg) => {
        ragJobsPage = pg;
        loadRagAdminStatus(false);
        document.getElementById("rag-jobs-card")?.scrollIntoView({ behavior: "smooth", block: "start" });
      });

      tbody.innerHTML = "";
      if (!jobs.length) {
        tbody.innerHTML = `
          <tr>
            <td colspan="6" style="text-align:center;padding:24px;color:var(--st-on-surface-variant);">
              Aucune mise à jour RAG lancée pour le moment. Utilisez le formulaire ci-dessus pour ajouter ou enrichir un établissement.
            </td>
          </tr>
        `;
        return;
      }

      const catLabels = {
        public: "Université d'État",
        private: "Université privée",
        ipes: "IPES MINESUP",
        all: "Toute la base",
      };
      const statusMap = {
        completed: { cls: "done", txt: "Terminé" },
        running: { cls: "active", txt: "En cours…" },
        queued: { cls: "pending", txt: "En file" },
        failed: { cls: "inactive", txt: "Échec" },
      };

      jobs.forEach((j) => {
        const st = statusMap[j.status] || statusMap.pending;
        const tr = document.createElement("tr");
        tr.innerHTML = `
          <td>
            <div class="st-adm-user-name">${esc(j.target_name)}</div>
            <div class="st-adm-meta-sub">${esc(j.step_label || "")}</div>
          </td>
          <td><span class="st-pill-neutral">${esc(catLabels[j.category] || j.category)}</span></td>
          <td>
            <span class="st-status-pill ${st.cls}">${esc(st.txt)} (${esc(j.progress || 0)}%)</span>
          </td>
          <td>
            <span class="st-mono">${esc((j.web_sources || []).length)} source(s)</span>
          </td>
          <td>
            <div class="st-adm-meta-line">${esc(formatDateTimeFr(j.created_at))}</div>
            <div class="st-adm-meta-sub">${esc(j.created_by || "admin")}</div>
          </td>
          <td>
            <div class="st-adm-row-actions">
              <button type="button" class="st-adm-act-btn rag-view-log-btn">Voir journal</button>
            </div>
          </td>
        `;
        tr.querySelector(".rag-view-log-btn")?.addEventListener("click", () => {
          renderLiveRagJob(j);
          document.getElementById("rag-live-job-card")?.scrollIntoView({ behavior: "smooth", block: "nearest" });
        });
        tbody.appendChild(tr);
      });
    } catch {
      showRagFeedback("Erreur réseau lors du chargement de la base RAG.");
    }
  }

  function syncAdminRagState() {
    const gate = document.getElementById("rag-admin-gate");
    const ready = document.getElementById("rag-admin-ready");
    if (!gate || !ready) return;
    const isAdmin = Boolean(currentUser && currentUser.role === "admin");
    gate.classList.toggle("hidden", isAdmin);
    ready.classList.toggle("hidden", !isAdmin);
    if (isAdmin) {
      loadRagAdminStatus(false);
    } else {
      stopRagJobPolling();
    }
  }

  document.getElementById("rag-cat-pills")?.addEventListener("click", (e) => {
    const btn = e.target.closest("[data-rag-cat]");
    if (!btn) return;
    setRagCategory(btn.getAttribute("data-rag-cat") || "public");
  });

  document.getElementById("rag-refresh-btn")?.addEventListener("click", () => loadRagAdminStatus(false));

  document.getElementById("rag-reindex-all-btn")?.addEventListener("click", async (e) => {
    const btn = e.currentTarget;
    const prevHtml = btn.innerHTML;
    btn.disabled = true;
    btn.innerHTML = `<span class="sg-btn-spinner" aria-hidden="true"></span><span>Lancement…</span>`;
    hideRagFeedback();
    try {
      const res = await fetch("/api/admin/rag/reindex", { method: "POST" });
      const data = await res.json();
      if (!res.ok) {
        showRagFeedback(data.error || "Impossible de lancer la réindexation.");
        return;
      }
      if (data.job) {
        renderLiveRagJob(data.job);
        pollRagJob(data.job.id);
      }
      showToast("Réindexation complète lancée en arrière-plan.", "info");
    } catch {
      showRagFeedback("Erreur réseau lors du lancement de la réindexation.");
    } finally {
      btn.disabled = false;
      btn.innerHTML = prevHtml;
    }
  });

  document.getElementById("rag-upsert-form")?.addEventListener("submit", async (e) => {
    e.preventDefault();
    hideRagFeedback();
    const submitBtn = document.getElementById("rag-submit-btn");
    const payload = {
      category: document.getElementById("rag-category")?.value || "public",
      nom: (document.getElementById("rag-nom")?.value || "").trim(),
      sigle: (document.getElementById("rag-sigle")?.value || "").trim(),
      ville: (document.getElementById("rag-ville")?.value || "").trim(),
      region: document.getElementById("rag-region")?.value || "",
      systeme: document.getElementById("rag-systeme")?.value || "",
      categorie: (document.getElementById("rag-categorie")?.value || "").trim(),
      diplomes: (document.getElementById("rag-diplomes")?.value || "").trim(),
      domaines: (document.getElementById("rag-domaines")?.value || "").trim(),
      filieres: (document.getElementById("rag-filieres")?.value || "").trim(),
      frais_indicatifs: (document.getElementById("rag-frais")?.value || "").trim(),
      site_web: (document.getElementById("rag-site")?.value || "").trim(),
      telephones: (document.getElementById("rag-phones")?.value || "").trim(),
      notes: (document.getElementById("rag-notes")?.value || "").trim(),
      enrich_web: Boolean(document.getElementById("rag-enrich-web")?.checked),
    };

    if (payload.nom.length < 2) {
      showRagFeedback("Veuillez saisir le nom de l'établissement (2 caractères minimum).");
      return;
    }

    const prevHtml = submitBtn?.innerHTML || "Enrichir & indexer";
    if (submitBtn) {
      submitBtn.disabled = true;
      submitBtn.innerHTML = `<span class="sg-btn-spinner" aria-hidden="true"></span><span>Envoi en arrière-plan…</span>`;
    }
    try {
      const res = await fetch("/api/admin/rag/upsert", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      const data = await res.json();
      if (!res.ok) {
        showRagFeedback(data.error || "Impossible de lancer la mise à jour RAG.");
        return;
      }
      e.target.reset();
      const enrichEl = document.getElementById("rag-enrich-web");
      if (enrichEl) enrichEl.checked = true;
      setRagCategory(payload.category);
      if (data.job) {
        renderLiveRagJob(data.job);
        pollRagJob(data.job.id);
        document.getElementById("rag-live-job-card")?.scrollIntoView({ behavior: "smooth", block: "nearest" });
      }
      showToast(`Tâche lancée en arrière-plan pour « ${payload.nom} ».`, "info");
    } catch {
      showRagFeedback("Erreur réseau lors de l'envoi de la mise à jour RAG.");
    } finally {
      if (submitBtn) {
        submitBtn.disabled = false;
        submitBtn.innerHTML = prevHtml;
      }
    }
  });

  sidebarBackLandingBtn?.addEventListener("click", showLanding);

  // Wizard controls
  wizardPrevBtn?.addEventListener("click", () => tryGoToWizardStep(wizardStep - 1));
  wizardNextBtn?.addEventListener("click", () => tryGoToWizardStep(wizardStep + 1));
  budgetInput?.addEventListener("input", () => {
    budgetDisplay.textContent = formatFcfa(budgetInput.value);
    if (wizardStep === 4) renderWizardSummary();
  });
  villeInput?.addEventListener("input", () => {
    if (wizardStep === 4) renderWizardSummary();
  });
  presetSelect?.addEventListener("change", () => {
    applyPreset(presetSelect.value);
    showParseFeedback(`Matières de « ${presetSelect.options[presetSelect.selectedIndex].text} » préparées pour l'étape 2.`);
  });
  seriesSelect?.addEventListener("change", () => {
    const val = seriesSelect.value;
    if (!val) return;
    if (val === "__custom__") {
      seriesInput.value = "";
      seriesInput.focus();
      return;
    }
    seriesInput.value = val;
    const low = val.toLowerCase();
    if (low.includes("gce")) {
      systemInput.value = "anglophone";
      if (low.includes("o-level")) levelInput.value = "college_bepc";
      else levelInput.value = "terminale_bac";
    } else if (low.includes("3ème") || low.includes("bepc")) {
      systemInput.value = "francophone";
      levelInput.value = "college_bepc";
    } else if (low.includes("cap") || low.includes("minefop")) {
      levelInput.value = "sans_bac_reorientation";
    } else {
      systemInput.value = "francophone";
    }
    syncChoiceCards();
    setSubjects(subjectsForSeriesName(val));
    hideParseFeedback();
  });
  document.querySelectorAll("[data-grade-mode]").forEach((btn) => {
    btn.addEventListener("click", () => {
      setGradeInputMode(btn.getAttribute("data-grade-mode") || "exact");
    });
  });
  addSubjectBtn?.addEventListener("click", () => addSubjectRow());
  importBulletinBtn?.addEventListener("click", (e) => {
    e.stopPropagation();
    bulletinInput.click();
  });
  bulletinDropzone?.addEventListener("click", () => bulletinInput.click());
  bulletinDropzone?.addEventListener("dragover", (e) => {
    e.preventDefault();
    bulletinDropzone.classList.add("drag-over");
  });
  bulletinDropzone?.addEventListener("dragleave", () => bulletinDropzone.classList.remove("drag-over"));
  bulletinDropzone?.addEventListener("drop", (e) => {
    e.preventDefault();
    bulletinDropzone.classList.remove("drag-over");
    const file = e.dataTransfer?.files?.[0];
    if (file) handleBulletinFile(file);
  });
  bulletinInput?.addEventListener("change", () => {
    const file = bulletinInput.files && bulletinInput.files[0];
    if (file) handleBulletinFile(file);
  });
  profileForm?.addEventListener("submit", submitOrientationWizard);

  instCategoryPills?.addEventListener("click", (e) => {
    const btn = e.target.closest("[data-inst-cat]");
    if (!btn) return;
    activeInstCategory = btn.getAttribute("data-inst-cat") || "all";
    dashInstPage = 1;
    instCategoryPills.querySelectorAll(".pill-btn").forEach((b) => b.classList.toggle("active", b === btn));
    renderRecommendedInstitutions();
  });

  // Filtres dédiés : Universités d'État
  ["pub-univ-region", "pub-univ-system"].forEach((id) => {
    document.getElementById(id)?.addEventListener("change", () => loadPubUnivData(true));
  });
  document.getElementById("pub-univ-search")?.addEventListener("input", () => {
    window.clearTimeout(pubUnivSearchTimer);
    pubUnivSearchTimer = window.setTimeout(() => loadPubUnivData(true), 220);
  });
  document.getElementById("pub-univ-reset")?.addEventListener("click", () => {
    ["pub-univ-search", "pub-univ-region", "pub-univ-system"].forEach((id) => {
      const el = document.getElementById(id);
      if (el) el.value = "";
    });
    loadPubUnivData(true);
  });

  // Filtres dédiés : Universités privées
  ["priv-univ-region", "priv-univ-type"].forEach((id) => {
    document.getElementById(id)?.addEventListener("change", () => loadPrivUnivData(true));
  });
  document.getElementById("priv-univ-search")?.addEventListener("input", () => {
    window.clearTimeout(privUnivSearchTimer);
    privUnivSearchTimer = window.setTimeout(() => loadPrivUnivData(true), 220);
  });
  document.getElementById("priv-univ-reset")?.addEventListener("click", () => {
    ["priv-univ-search", "priv-univ-region", "priv-univ-type"].forEach((id) => {
      const el = document.getElementById(id);
      if (el) el.value = "";
    });
    loadPrivUnivData(true);
  });

  // Filtres dédiés : IPES agréés MINESUP
  ["ipes-region", "ipes-domain", "ipes-diploma", "ipes-lang"].forEach((id) => {
    document.getElementById(id)?.addEventListener("change", () => loadIpesPageData(true));
  });
  document.getElementById("ipes-search")?.addEventListener("input", () => {
    window.clearTimeout(ipesSearchTimer);
    ipesSearchTimer = window.setTimeout(() => loadIpesPageData(true), 220);
  });
  document.getElementById("ipes-reset")?.addEventListener("click", () => {
    ["ipes-search", "ipes-region", "ipes-domain", "ipes-diploma", "ipes-lang"].forEach((id) => {
      const el = document.getElementById(id);
      if (el) el.value = "";
    });
    loadIpesPageData(true);
  });

  concoursPills?.addEventListener("click", (e) => {
    const btn = e.target.closest("[data-conc-lvl]");
    if (!btn) return;
    concoursPills.querySelectorAll(".pill-btn").forEach((b) => b.classList.toggle("active", b === btn));
    loadConcoursData(btn.getAttribute("data-conc-lvl") || "");
  });
  document.getElementById("concours-search-input")?.addEventListener("input", () => {
    concoursPage = 1;
    renderConcours();
  });

  // Filtres des pages publiques Annuaire & Concours (selects + pagination par 6)
  ["pub-exp-region", "pub-exp-univ-jump", "pub-exp-domain", "pub-exp-diploma", "pub-exp-lang"].forEach((id) => {
    document.getElementById(id)?.addEventListener("change", () => loadPublicExplorerData(true));
  });
  document.getElementById("pub-exp-search")?.addEventListener("input", () => {
    window.clearTimeout(pubExpSearchTimer);
    pubExpSearchTimer = window.setTimeout(() => loadPublicExplorerData(true), 220);
  });
  document.getElementById("pub-exp-cat-select")?.addEventListener("change", (e) => {
    pubExpCategory = e.target.value || "public";
    loadPublicExplorerData(true);
  });
  document.getElementById("pub-exp-scroll-catalog-btn")?.addEventListener("click", () => {
    document.getElementById("pub-exp-catalogue-section")?.scrollIntoView({ behavior: "smooth", block: "start" });
  });
  document.querySelectorAll("[data-exp-quick-q]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const q = btn.getAttribute("data-exp-quick-q") || "";
      const cat = btn.getAttribute("data-exp-quick-cat") || "ipes";
      pubExpCategory = cat;
      const catSel = document.getElementById("pub-exp-cat-select");
      if (catSel) catSel.value = cat;
      const searchEl = document.getElementById("pub-exp-search");
      if (searchEl) searchEl.value = q;
      loadPublicExplorerData(true);
      document.getElementById("pub-exp-catalogue-section")?.scrollIntoView({ behavior: "smooth", block: "start" });
    });
  });
  document.getElementById("pub-exp-reset-btn")?.addEventListener("click", () => {
    ["pub-exp-search", "pub-exp-region", "pub-exp-univ-jump", "pub-exp-domain", "pub-exp-diploma", "pub-exp-lang"].forEach((id) => {
      const el = document.getElementById(id);
      if (el) el.value = "";
    });
    loadPublicExplorerData(true);
  });

  document.getElementById("pub-conc-level-select")?.addEventListener("change", (e) => {
    loadPublicConcoursData(e.target.value || "");
  });
  document.getElementById("pub-conc-scroll-catalog-btn")?.addEventListener("click", () => {
    document.getElementById("pub-conc-catalogue-section")?.scrollIntoView({ behavior: "smooth", block: "start" });
  });
  document.querySelectorAll("[data-conc-quick-q]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const q = btn.getAttribute("data-conc-quick-q") || "";
      const lvl = btn.getAttribute("data-conc-quick-lvl") || "";
      const s = document.getElementById("pub-conc-search");
      if (s) s.value = q;
      const lvlSel = document.getElementById("pub-conc-level-select");
      if (lvlSel) lvlSel.value = lvl;
      loadPublicConcoursData(lvl);
      document.getElementById("pub-conc-catalogue-section")?.scrollIntoView({ behavior: "smooth", block: "start" });
    });
  });
  document.getElementById("pub-conc-search")?.addEventListener("input", () => {
    pubConcPage = 1;
    renderPublicConcours();
  });

  document.getElementById("pub-conc-sync-btn")?.addEventListener("click", async () => {
    const btn = document.getElementById("pub-conc-sync-btn");
    const banner = document.getElementById("pub-conc-sync-banner");
    if (!btn) return;
    const prevHtml = btn.innerHTML;
    btn.disabled = true;
    btn.innerHTML = `<span class="im-spinner" aria-hidden="true"></span><span>Synchronisation web…</span>`;
    banner?.classList.remove("hidden");
    beginPublicLoading();
    try {
      const res = await fetch("/api/orientation/concours/sync", { method: "POST" });
      const data = await res.json().catch(() => ({}));
      if (res.ok && data.ok) {
        showToast(
          `Concours actualisés : ${data.total_db} en base (${data.web_upserted || 0} nouveau(x) trouvé(s) sur le web).`,
          "success"
        );
        await loadPublicConcoursData(pubConcLevel);
      } else {
        showToast("Impossible d'actualiser les concours depuis le web pour le moment.", "error");
      }
    } catch {
      showToast("Erreur réseau pendant la synchronisation des concours.", "error");
    } finally {
      btn.disabled = false;
      btn.innerHTML = prevHtml;
      banner?.classList.add("hidden");
      endPublicLoading();
    }
  });

  // Synchronisation navigation Précédent / Suivant du navigateur (History API)
  window.addEventListener("popstate", () => {
    const route = resolveRouteFromPath(window.location.pathname);
    if (route === "landing") {
      showPublicPage("landing", { pushState: false });
    } else if (!currentUser && ["universites-etat", "universites-privees", "ipes", "concours"].includes(route)) {
      showApp(route, { pushState: false });
    } else {
      showApp(route, { pushState: false });
    }
  });

  // ---------------------------------------------------------------------------
  // Stitch Landing Interactive Mini-Orientator, Subsystem Toggle & AI Preview
  // ---------------------------------------------------------------------------
  const STITCH_GUEST_PROGRAMS = [
    {
      title: "Génie Informatique",
      school: "ENSP Yaoundé (Polytechnique)",
      series: ["C", "TI", "GCE-SCI"],
      domain: "tech",
      dot: "st-dot-tech",
      fee: "50 000 FCFA/an",
      matchHigh: "95%",
      matchMid: "82%",
      matchLow: "70%",
      prompt: "Quelles sont les conditions d'admission et épreuves pour faire Génie Informatique à l'ENSP Yaoundé ?",
    },
    {
      title: "Médecine Générale",
      school: "FMSB Yaoundé (UY1)",
      series: ["D", "C", "GCE-SCI"],
      domain: "health",
      dot: "st-dot-health",
      fee: "50 000 FCFA/an",
      matchHigh: "93%",
      matchMid: "79%",
      matchLow: "66%",
      prompt: "Comment réussir le concours national de Médecine (FMSB Yaoundé) et quelles sont les séries acceptées ?",
    },
    {
      title: "Sciences Économiques & Gestion",
      school: "ESSEC Douala",
      series: ["C", "D", "A4", "GCE-ART"],
      domain: "econ",
      dot: "st-dot-econ",
      fee: "50 000 FCFA/an",
      matchHigh: "91%",
      matchMid: "84%",
      matchLow: "75%",
      prompt: "Quelles sont les filières et conditions d'entrée à l'ESSEC de Douala ?",
    },
    {
      title: "Génie Logiciel & Réseaux (BTS/Ing.)",
      school: "IUC Douala (IPES Agréé)",
      series: ["C", "D", "TI", "GCE-SCI"],
      domain: "tech",
      dot: "st-dot-tech",
      fee: "~450 000 FCFA/an",
      matchHigh: "92%",
      matchMid: "87%",
      matchLow: "80%",
      prompt: "Présente-moi les filières Informatique, frais et diplômes (BTS/HND/Ingénieur) à l'IUC Douala.",
    },
    {
      title: "Droit Public & Carrières",
      school: "Université de Yaoundé II (Soa)",
      series: ["A4", "GCE-ART"],
      domain: "econ",
      dot: "st-dot-law",
      fee: "50 000 FCFA/an",
      matchHigh: "94%",
      matchMid: "88%",
      matchLow: "81%",
      prompt: "Quels sont les débouchés et conditions d'inscription en Droit à l'Université de Yaoundé II (Soa) ?",
    },
    {
      title: "Computer Engineering (BSc/BEng)",
      school: "University of Buea (COT / FET)",
      series: ["GCE-SCI", "C", "TI"],
      domain: "tech",
      dot: "st-dot-tech",
      fee: "50 000 FCFA/an",
      matchHigh: "92%",
      matchMid: "83%",
      matchLow: "74%",
      prompt: "What are the admission requirements and faculties for Computer Engineering at University of Buea?",
    },
  ];

  function renderGuestOrientator() {
    const serieEl = document.getElementById("guest-serie");
    const gradeEl = document.getElementById("guest-grade");
    const domainEl = document.getElementById("guest-domain");
    const resultsEl = document.getElementById("guest-results");
    if (!serieEl || !gradeEl || !domainEl || !resultsEl) return;

    const serie = serieEl.value;
    const grade = gradeEl.value;
    const domain = domainEl.value;

    let filtered = STITCH_GUEST_PROGRAMS.filter(
      (p) => p.series.includes(serie) && (domain === "all" || p.domain === domain)
    );
    if (filtered.length < 3) {
      const fallback = STITCH_GUEST_PROGRAMS.filter(
        (p) => (domain === "all" || p.domain === domain) && !filtered.includes(p)
      );
      filtered = filtered.concat(fallback).slice(0, 3);
    } else {
      filtered = filtered.slice(0, 3);
    }

    resultsEl.innerHTML = filtered
      .map((item) => {
        const score = grade === "14" ? item.matchHigh : grade === "12" ? item.matchMid : item.matchLow;
        return `
          <button type="button" class="st-mini-match" data-lp-ask="${esc(item.prompt)}">
            <div class="st-mini-match-top">
              <span class="st-dot st-dot-lg ${item.dot}" aria-hidden="true"></span>
              <span class="st-match-badge">${esc(score)}</span>
            </div>
            <div>
              <h3>${esc(item.title)}</h3>
              <p>${esc(item.school)}</p>
            </div>
            <span class="st-mini-match-fee">${esc(item.fee)}</span>
          </button>
        `;
      })
      .join("");
  }

  const STITCH_AI_PREVIEWS = {
    poly: {
      q: "Avec un Bac D, puis-je présenter le concours de l'ENSP Yaoundé ?",
      a: "Oui, le concours d'entrée en 1ère année à l'ENSP Yaoundé est ouvert aux titulaires des Baccalauréats C, D, E, F et TI (ainsi qu'aux détenteurs du GCE A-Level en Mathématiques et Physique). Les épreuves de mathématiques et physique étant sélectives, une moyenne scientifique solide (≥ 13/20) est recommandée.",
      src: "Source : Référentiel MINESUP • Concours ENSP Yaoundé",
    },
    buea: {
      q: "Quels sont les frais et conditions d'admission à l'Université de Buéa ?",
      a: "L'Université de Buéa est une université d'État publique : les droits universitaires sont de 50 000 FCFA par an pour les facultés classiques. Elle accueille les titulaires du GCE A-Level ainsi que les bacheliers francophones (avec équivalence et maîtrise fonctionnelle de l'anglais).",
      src: "Source : Référentiel MINESUP • Universités d'État",
    },
    ipes: {
      q: "Quels IPES agréés proposent Génie Logiciel ou Réseaux à Douala ?",
      a: "À Douala, plusieurs IPES agréés par le MINESUP proposent Génie Logiciel et Réseaux en BTS, HND, Licence Pro ou Cycle Ingénieur, notamment l'IUC (Logbessou), l'IUG, l'ESG/ISTA et l'ISTAMA. Les frais indicatifs varient généralement entre 350 000 et 650 000 FCFA/an selon le cycle.",
      src: "Source : Répertoire officiel MINESUP • 413 IPES",
    },
  };

  ["guest-serie", "guest-grade", "guest-domain"].forEach((id) => {
    document.getElementById(id)?.addEventListener("change", renderGuestOrientator);
  });

  const SUBSYS_SERIES_OPTIONS = {
    FR: [
      { value: "C", label: "Bac C (Maths / Physique)" },
      { value: "D", label: "Bac D (SVT / Chimie)" },
      { value: "A4", label: "Bac A4 (Lettres / Langues)" },
      { value: "TI", label: "Bac TI (Tech. Info)" },
    ],
    EN: [
      { value: "GCE-SCI", label: "GCE A-Level Sciences" },
      { value: "GCE-ART", label: "GCE A-Level Arts" },
    ],
  };

  function applyGuestSubsystemFilter(sys) {
    const mode = sys === "EN" ? "EN" : "FR";
    document.querySelectorAll("[data-st-subsys]").forEach((b) => {
      b.classList.toggle("active", b.getAttribute("data-st-subsys") === mode);
    });
    const serieEl = document.getElementById("guest-serie");
    if (serieEl) {
      const opts = SUBSYS_SERIES_OPTIONS[mode];
      serieEl.innerHTML = opts.map((o) => `<option value="${o.value}">${esc(o.label)}</option>`).join("");
      serieEl.value = opts[0].value;
      renderGuestOrientator();
    }
  }

  document.querySelectorAll("[data-st-subsys]").forEach((btn) => {
    btn.addEventListener("click", () => {
      applyGuestSubsystemFilter(btn.getAttribute("data-st-subsys") || "FR");
    });
  });

  document.querySelectorAll("[data-st-ai-preview]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const key = btn.getAttribute("data-st-ai-preview");
      const entry = STITCH_AI_PREVIEWS[key];
      if (!entry) return;
      document.querySelectorAll("[data-st-ai-preview]").forEach((b) => b.classList.toggle("active", b === btn));
      const qEl = document.getElementById("guest-q");
      const aEl = document.getElementById("guest-a");
      const sEl = document.getElementById("guest-source");
      if (qEl) qEl.textContent = entry.q;
      if (aEl) aEl.textContent = entry.a;
      if (sEl) sEl.textContent = entry.src;
    });
  });

  // ---------------------------------------------------------------------------
  // Global Scroll Progress (Navbar + Floating Button on ALL Pages & Dashboards)
  // ---------------------------------------------------------------------------
  let scrollUiTicking = false;
  const SCROLL_FAB_CIRCUMFERENCE = 2 * Math.PI * 21;

  function getActiveScrollTarget() {
    const isLandingVisible = landingScreen && !landingScreen.classList.contains("hidden");
    if (isLandingVisible) {
      return { type: "window", el: document.documentElement };
    }
    if (activeView === "chat") {
      const chatScroll = document.getElementById("chat-scroll");
      if (chatScroll) return { type: "element", el: chatScroll };
    }
    const activeWorkspace = document.querySelector(".workspace-view:not(.hidden)");
    if (activeWorkspace) {
      return { type: "element", el: activeWorkspace };
    }
    return { type: "window", el: document.documentElement };
  }

  function updateLandingScrollUi() {
    scrollUiTicking = false;
    const progressEl = document.getElementById("lp-scroll-progress");
    const fabEl = document.getElementById("lp-scroll-fab");
    const fabRingEl = document.getElementById("lp-scroll-fab-progress");
    const dockEl = document.getElementById("sg-floating-dock");
    const headerEl = document.querySelector(".im-header.st-masthead");
    const isLandingVisible = landingScreen && !landingScreen.classList.contains("hidden");

    if (dockEl) {
      dockEl.classList.toggle("chat-offset", !isLandingVisible && activeView === "chat");
    }

    const target = getActiveScrollTarget();
    let scrollTop = 0;
    let maxScroll = 0;
    if (target.type === "window") {
      const docEl = document.documentElement;
      scrollTop = window.scrollY || docEl.scrollTop || 0;
      maxScroll = Math.max(0, docEl.scrollHeight - window.innerHeight);
    } else if (target.el) {
      scrollTop = target.el.scrollTop || 0;
      maxScroll = Math.max(0, target.el.scrollHeight - target.el.clientHeight);
    }

    const ratio = maxScroll > 0 ? Math.min(1, Math.max(0, scrollTop / maxScroll)) : 0;

    if (progressEl) {
      progressEl.style.width = isLandingVisible ? `${(ratio * 100).toFixed(2)}%` : "0%";
    }
    if (fabRingEl) {
      const offset = SCROLL_FAB_CIRCUMFERENCE * (1 - ratio);
      fabRingEl.style.strokeDashoffset = offset.toFixed(2);
    }
    if (headerEl) {
      headerEl.classList.toggle("is-scrolled", isLandingVisible && scrollTop > 8);
    }

    if (fabEl) {
      const goUp = ratio >= 0.45;
      const dir = goUp ? "up" : "down";
      const lbl = goUp ? "Remonter en haut de la page" : "Descendre en bas de la page";
      fabEl.setAttribute("data-dir", dir);
      fabEl.setAttribute("aria-label", lbl);
      fabEl.setAttribute("title", lbl);
    }
  }

  function scheduleLandingScrollUi() {
    if (!scrollUiTicking) {
      scrollUiTicking = true;
      window.requestAnimationFrame(updateLandingScrollUi);
    }
  }

  window.addEventListener("scroll", scheduleLandingScrollUi, { passive: true });
  window.addEventListener("resize", scheduleLandingScrollUi, { passive: true });
  document.querySelectorAll(".workspace-view, #chat-scroll").forEach((el) => {
    el.addEventListener("scroll", scheduleLandingScrollUi, { passive: true });
  });

  document.getElementById("lp-scroll-fab")?.addEventListener("click", () => {
    const fabEl = document.getElementById("lp-scroll-fab");
    const dir = fabEl?.getAttribute("data-dir") || "down";
    const target = getActiveScrollTarget();
    if (target.type === "window") {
      window.scrollTo({
        top: dir === "up" ? 0 : document.documentElement.scrollHeight,
        behavior: "smooth",
      });
    } else if (target.el) {
      target.el.scrollTo({
        top: dir === "up" ? 0 : target.el.scrollHeight,
        behavior: "smooth",
      });
    }
  });

  applyGuestSubsystemFilter("FR");

  // Chargement initial selon la route Django servie (zéro flash)
  loadPresetsOnce();
  const initialRoute = document.body.getAttribute("data-initial-route") || resolveRouteFromPath(window.location.pathname);
  if (initialRoute === "explorer" || initialRoute === "concours") {
    showPublicPage(initialRoute, { pushState: false });
  } else if (initialRoute && initialRoute !== "landing") {
    showApp(initialRoute, { pushState: false });
  } else {
    showPublicPage("landing", { pushState: false });
  }
  updateLandingScrollUi();
})();
