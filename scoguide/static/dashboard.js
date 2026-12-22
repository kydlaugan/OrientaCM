/* ==========================================================================
   ScoGuide — Landing Page, 4-Step Onboarding Wizard, Authenticated Dashboard,
   Guest Info Chat, Explorer & Concours
   ========================================================================== */
(() => {
  const VIEWS = ["dashboard", "onboarding", "chat", "explorer", "concours"];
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
  let explorerLoaded = false;
  let explorerPublicCache = [];
  let explorerIpesCache = [];
  let concoursLoaded = false;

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

  // Explorer & Concours
  const explorerRegionSelect = document.getElementById("explorer-region-select");
  const explorerCatSelect = document.getElementById("explorer-cat-select");
  const explorerSearchInput = document.getElementById("explorer-search-input");
  const explorerPublicWrap = document.getElementById("explorer-public-wrap");
  const explorerIpesWrap = document.getElementById("explorer-ipes-wrap");
  const explorerPublicGrid = document.getElementById("explorer-public-grid");
  const explorerIpesGrid = document.getElementById("explorer-ipes-grid");
  const explorerPubCount = document.getElementById("explorer-pub-count");
  const explorerIpesCount = document.getElementById("explorer-ipes-count");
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
  // Shell Mode: Landing Page vs App Workspace
  // ---------------------------------------------------------------------------
  function showLanding() {
    landingScreen.classList.remove("hidden");
    appShell.classList.add("hidden");
    document.documentElement.classList.add("landing-active");
    document.body.classList.add("landing-active");
    window.scrollTo({ top: 0, behavior: "instant" });
  }

  function showApp(targetView) {
    landingScreen.classList.add("hidden");
    appShell.classList.remove("hidden");
    document.documentElement.classList.remove("landing-active");
    document.body.classList.remove("landing-active");
    switchView(targetView || (currentUser ? "dashboard" : "chat"));
  }

  function updateGuestIndicators() {
    const isGuest = !currentUser;
    navLockDash?.classList.toggle("hidden", !isGuest);
    navLockWizard?.classList.toggle("hidden", !isGuest);
    guestChatBanner?.classList.toggle("hidden", !isGuest);
    sidebarBackLandingBtn?.classList.toggle("hidden", !isGuest);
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

  function switchView(viewName) {
    if (!VIEWS.includes(viewName)) viewName = currentUser ? "dashboard" : "chat";
    activeView = viewName;

    VIEWS.forEach((v) => {
      const el = document.getElementById(`view-${v}`);
      if (el) el.classList.toggle("hidden", v !== viewName);
    });

    document.querySelectorAll("[data-view]").forEach((btn) => {
      btn.classList.toggle("active", btn.getAttribute("data-view") === viewName);
    });

    if (appShell.classList.contains("sidebar-open")) {
      appShell.classList.remove("sidebar-open");
    }

    if (viewName === "dashboard") {
      syncDashboardState();
    } else if (viewName === "onboarding") {
      syncWizardAuthState();
      setWizardStep(1);
    } else if (viewName === "explorer" && !explorerLoaded) {
      loadExplorerData();
    } else if (viewName === "concours" && !concoursLoaded) {
      loadConcoursData("");
    }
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

    if (wizardStep === 2) updateLiveWeightedAverage();
    if (wizardStep === 4) renderWizardSummary();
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
      <strong>Récapitulatif avant analyse XAI :</strong><br/>
      • <strong>Scolarité :</strong> ${esc(seriesInput.value || levelInput.options[levelInput.selectedIndex].text)} (${esc(systemInput.value)})<br/>
      • <strong>Notes :</strong> ${subs.length} matière(s) saisie(s)${avg !== null ? ` · Moyenne pondérée : <strong>${avg.toFixed(2)}/20</strong>` : ""}<br/>
      • <strong>Préférences :</strong> ${esc(domTxt)}<br/>
      • <strong>Budget &amp; localisation :</strong> max ${esc(formatFcfa(budget))}/an · ${esc(villeInput.value || "Tout le Cameroun")}
    `;
  }

  // ---------------------------------------------------------------------------
  // Flexible Subject Table
  // ---------------------------------------------------------------------------
  function addSubjectRow(sub = { matiere: "", note: 12, coef: 2, groupe: "1er Groupe (Sciences)" }) {
    const tr = document.createElement("tr");
    tr.innerHTML = `
      <td><input type="text" class="sub-matiere" placeholder="Ex. Mathématiques, TP, Anglais…" value="${esc(sub.matiere || "")}" required /></td>
      <td style="width:92px;"><input type="number" class="sub-note" min="0" max="20" step="0.01" value="${esc(sub.note ?? "")}" required /></td>
      <td style="width:76px;"><input type="number" class="sub-coef" min="0.5" max="12" step="0.5" value="${esc(sub.coef ?? 1)}" /></td>
      <td style="width:205px;"><input type="text" class="sub-groupe" placeholder="Ex. 1er Groupe / Ens. Pro" value="${esc(sub.groupe || "Général")}" /></td>
      <td style="width:36px;text-align:center;"><button type="button" class="sub-del-btn" title="Retirer">&times;</button></td>
    `;
    tr.querySelector(".sub-del-btn").addEventListener("click", () => {
      if (subjectsTbody.children.length > 1) {
        tr.remove();
        updateLiveWeightedAverage();
      }
    });
    tr.querySelectorAll(".sub-note, .sub-coef").forEach((inp) => {
      inp.addEventListener("input", updateLiveWeightedAverage);
    });
    subjectsTbody.appendChild(tr);
  }

  function setSubjects(list) {
    subjectsTbody.innerHTML = "";
    (list && list.length ? list : [{ matiere: "Mathématiques", note: 12, coef: 4, groupe: "1er Groupe" }]).forEach((s) =>
      addSubjectRow(s)
    );
    updateLiveWeightedAverage();
  }

  function collectSubjects() {
    const items = [];
    Array.from(subjectsTbody.querySelectorAll("tr")).forEach((tr) => {
      const matiere = (tr.querySelector(".sub-matiere")?.value || "").trim();
      const note = parseFloat(tr.querySelector(".sub-note")?.value || "");
      const coef = parseFloat(tr.querySelector(".sub-coef")?.value || "1") || 1;
      const groupe = (tr.querySelector(".sub-groupe")?.value || "Général").trim() || "Général";
      if (matiere && !Number.isNaN(note)) {
        items.push({ matiere, note, coef, groupe });
      }
    });
    return items;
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
    setSubjects(preset.subjects || []);
  }

  function populateProfileForm(profile) {
    if (!profile || typeof profile !== "object") return;
    if (profile.level) levelInput.value = profile.level;
    if (profile.system) systemInput.value = profile.system;
    if (profile.series !== undefined) seriesInput.value = profile.series;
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
    showParseFeedback(`Analyse du bulletin « ${file.name} » en cours…`);
    const formData = new FormData();
    formData.append("file", file);
    try {
      const res = await fetch("/api/orientation/parse-bulletin", {
        method: "POST",
        body: formData,
      });
      const data = await res.json();
      if (!res.ok || !data.ok) {
        showParseFeedback(data.error || "Impossible de lire ce bulletin.", true);
        return;
      }
      if (data.series || data.classe) seriesInput.value = data.series || data.classe;
      if (data.moyenne_anterieure) prevAvgInput.value = data.moyenne_anterieure;
      if (Array.isArray(data.subjects) && data.subjects.length) setSubjects(data.subjects);
      showParseFeedback(`${data.subjects.length} matière(s) extraites (${data.source}). Vérifie puis passe à l'étape suivante.`);
      showToast(`${data.subjects.length} matières importées depuis ton bulletin.`, "success");
    } catch {
      showParseFeedback("Erreur réseau lors de l'import du bulletin.", true);
    } finally {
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
        ["Intérêts NLP", dims.interets_nlp],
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
          <button type="button" class="btn-primary-sg cursus-chat-btn">Approfondir dans le Chat IA</button>
        </div>
      `;
      card.querySelector(".cursus-chat-btn").addEventListener("click", () => {
        if (window.ScoGuideApp) window.ScoGuideApp.openChatWithPrompt(c.chat_prompt);
      });
      cursusContainer.appendChild(card);
    });

    // Sub-tab 3 : Institutions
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

    if (!filtered.length) {
      institutionsContainer.innerHTML = `<p class="inst-desc">Aucun établissement dans cette catégorie. Ajuste ta mobilité ou ton budget dans ton bilan.</p>`;
      return;
    }

    filtered.forEach((inst) => {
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
          <button type="button" class="btn-primary-sg inst-chat-btn" style="padding:7px 13px;font-size:12.5px;">Demander à l'IA</button>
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
  }

  async function submitOrientationWizard(e) {
    e.preventDefault();
    if (!currentUser) {
      window.ScoGuideApp?.openAuthModal("register");
      return;
    }
    hideParseFeedback();
    runAnalysisBtn.disabled = true;
    const prevTxt = runAnalysisBtn.textContent;
    runAnalysisBtn.textContent = "Calcul XAI en cours…";
    const payload = collectProfilePayload();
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
      showToast("Bilan XAI généré et sauvegardé sur ton compte !", "success");
    } catch {
      showParseFeedback("Erreur réseau lors de la génération du bilan.", true);
    } finally {
      runAnalysisBtn.disabled = false;
      runAnalysisBtn.textContent = prevTxt;
    }
  }

  // ---------------------------------------------------------------------------
  // Explorer & Concours (Publicly accessible)
  // ---------------------------------------------------------------------------
  async function loadExplorerData() {
    const region = explorerRegionSelect.value || "";
    const cat = explorerCatSelect.value || "all";
    try {
      const params = new URLSearchParams();
      if (region) params.set("region", region);
      if (cat && cat !== "all") params.set("category", cat);
      const res = await fetch(`/api/orientation/universities?${params.toString()}`);
      if (!res.ok) return;
      const data = await res.json();
      explorerLoaded = true;
      explorerPublicCache = data.public_universities || [];
      explorerIpesCache = data.ipes_sample || [];
      renderExplorer();
    } catch {
      // Ignore
    }
  }

  function renderExplorer() {
    const q = (explorerSearchInput.value || "").trim().toLowerCase();
    const cat = explorerCatSelect.value || "all";

    const pubList = explorerPublicCache.filter((u) => {
      if (!q) return true;
      const blob = `${u.nom} ${u.sigle} ${u.ville} ${u.region} ${(u.facultes || []).join(" ")} ${(u.grandes_ecoles_instituts || []).join(" ")}`.toLowerCase();
      return blob.includes(q);
    });
    const ipesList = explorerIpesCache.filter((ip) => {
      if (!q) return true;
      const blob = `${ip.denomination} ${ip.sigle} ${ip.ville} ${ip.region} ${(ip.diplomes_offerts || []).join(" ")}`.toLowerCase();
      return blob.includes(q);
    });

    explorerPublicWrap.classList.toggle("hidden", cat === "ipes");
    explorerIpesWrap.classList.toggle("hidden", cat === "public");
    explorerPubCount.textContent = String(pubList.length);
    explorerIpesCount.textContent = String(ipesList.length);

    explorerPublicGrid.innerHTML = "";
    pubList.forEach((u) => {
      const card = document.createElement("article");
      card.className = "inst-card";
      card.innerHTML = `
        <div>
          <div class="inst-card-head">
            <h4>${esc(u.nom)} (${esc(u.sigle)})</h4>
            <span class="meta-tag public">${esc(u.systeme)}</span>
          </div>
          <p class="inst-desc" style="margin:6px 0;"><strong>${esc(u.ville)}</strong> · Région : ${esc(u.region)} · Droits : 50 000 FCFA/an</p>
          <p class="inst-desc"><strong>Grandes écoles :</strong> ${esc((u.grandes_ecoles_instituts || []).slice(0, 3).join(" ; "))}</p>
        </div>
        <div class="inst-actions">
          <button type="button" class="btn-primary-sg exp-chat-btn" style="padding:7px 13px;font-size:12.5px;">Modalités &amp; filières (IA)</button>
        </div>
      `;
      card.querySelector(".exp-chat-btn").addEventListener("click", () => {
        window.ScoGuideApp?.openChatWithPrompt(`Donne-moi les facultés, grandes écoles, critères d'admission et modalités de préinscription à ${u.nom}.`);
      });
      explorerPublicGrid.appendChild(card);
    });

    explorerIpesGrid.innerHTML = "";
    ipesList.forEach((ip) => {
      const card = document.createElement("article");
      card.className = "inst-card";
      card.innerHTML = `
        <div>
          <div class="inst-card-head">
            <h4>${esc(ip.denomination)}</h4>
            <span class="meta-tag ipes">IPES MINESUP</span>
          </div>
          <p class="inst-desc" style="margin:6px 0;"><strong>${esc(ip.ville)}</strong> (${esc(ip.region)}) · ${esc((ip.diplomes_offerts || []).slice(0, 4).join(", "))}</p>
        </div>
        <div class="inst-actions">
          <button type="button" class="btn-outline-sg exp-fiche-btn">Fiche officielle</button>
          <button type="button" class="btn-primary-sg exp-chat-btn" style="padding:7px 13px;font-size:12.5px;">Demander à l'IA</button>
        </div>
      `;
      card.querySelector(".exp-fiche-btn").addEventListener("click", () => {
        window.ScoGuideApp?.openIpesModal(ip.id);
      });
      card.querySelector(".exp-chat-btn").addEventListener("click", () => {
        window.ScoGuideApp?.openChatWithPrompt(`Donne-moi la fiche, les formations clés, frais indicatifs et contacts de ${ip.denomination} (${ip.ville}).`);
      });
      explorerIpesGrid.appendChild(card);
    });
  }

  async function loadConcoursData(niveau) {
    try {
      const url = niveau ? `/api/orientation/concours?niveau=${encodeURIComponent(niveau)}` : "/api/orientation/concours";
      const res = await fetch(url);
      if (!res.ok) return;
      const data = await res.json();
      concoursLoaded = true;
      concoursGrid.innerHTML = "";
      (data.concours || []).forEach((c) => {
        const card = document.createElement("article");
        card.className = "concours-card";
        card.innerHTML = `
          <div>
            <div class="inst-card-head">
              <h4>${esc(c.nom)}</h4>
              <span class="meta-tag public">${esc(c.niveau_label)}</span>
            </div>
            <p class="concours-meta" style="margin-top:8px;"><strong>Séries :</strong> ${esc(c.series)}</p>
            <p class="concours-meta"><strong>Période habituelle :</strong> ${esc(c.periode_habituelle)} · <strong>Frais :</strong> ${esc(c.frais_dossier)}</p>
            <p class="concours-meta"><strong>Domaines :</strong> ${esc(c.domaine)}</p>
            <p class="concours-meta"><strong>Pièces clés :</strong> ${esc(c.pieces_cles)}</p>
          </div>
          <div class="inst-actions">
            <button type="button" class="btn-primary-sg conc-chat-btn" style="padding:7px 13px;font-size:12.5px;">Préparer ce concours avec l'IA</button>
          </div>
        `;
        card.querySelector(".conc-chat-btn").addEventListener("click", () => {
          window.ScoGuideApp?.openChatWithPrompt(`Donne-moi les conditions d'admission, épreuves, calendrier actualisé et conseils de préparation pour le concours ${c.nom}.`);
        });
        concoursGrid.appendChild(card);
      });
    } catch {
      // Ignore
    }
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

      (data.regions || []).forEach((r) => {
        const opt = document.createElement("option");
        opt.value = r;
        opt.textContent = r;
        explorerRegionSelect.appendChild(opt);
      });

      renderDomainChips();
      applyPreset("terminale_d");
      presetSelect.value = "terminale_d";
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

    if (!currentUser) {
      lastProfile = null;
      lastAnalysis = null;
      if (eventType === "init" || eventType === "logout") {
        showLanding();
      } else {
        syncDashboardState();
        syncWizardAuthState();
      }
      return;
    }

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

    const hasSaved = await loadSavedProfileFromServer();
    if (hasSaved) {
      showApp("dashboard");
    } else if (eventType === "login") {
      // Compte existant sans bilan -> Onboarding étape 1/4
      showApp("onboarding");
      setWizardStep(1);
    } else {
      // Init connecté sans bilan -> Dashboard avec CTA clair vers Onboarding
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
      setWizardStep(Number(stepJumpBtn.getAttribute("data-step-jump")));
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
  ["lp-login-btn", "gate-login-btn", "wiz-gate-login-btn"].forEach((id) => {
    document.getElementById(id)?.addEventListener("click", () => window.ScoGuideApp?.openAuthModal("login"));
  });
  ["lp-register-btn", "lp-cta-register", "lp-mode-register-btn", "lp-final-register-btn", "gate-register-btn", "wiz-gate-register-btn", "banner-register-btn"].forEach((id) => {
    document.getElementById(id)?.addEventListener("click", () => window.ScoGuideApp?.openAuthModal("register"));
  });

  sidebarBackLandingBtn?.addEventListener("click", showLanding);

  // Wizard controls
  wizardPrevBtn?.addEventListener("click", () => setWizardStep(wizardStep - 1));
  wizardNextBtn?.addEventListener("click", () => setWizardStep(wizardStep + 1));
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
    instCategoryPills.querySelectorAll(".pill-btn").forEach((b) => b.classList.toggle("active", b === btn));
    renderRecommendedInstitutions();
  });

  explorerRegionSelect?.addEventListener("change", loadExplorerData);
  explorerCatSelect?.addEventListener("change", loadExplorerData);
  explorerSearchInput?.addEventListener("input", renderExplorer);

  concoursPills?.addEventListener("click", (e) => {
    const btn = e.target.closest("[data-conc-lvl]");
    if (!btn) return;
    concoursPills.querySelectorAll(".pill-btn").forEach((b) => b.classList.toggle("active", b === btn));
    loadConcoursData(btn.getAttribute("data-conc-lvl") || "");
  });

  // Chargement initial des présets (l'état Landing vs App est piloté par scoguide:auth-changed)
  loadPresetsOnce();
  showLanding();
})();
