(() => {
  // Protection CSRF transparente pour toutes les requêtes mutatives same-origin (/api/...)
  function getCookie(name) {
    const parts = (`; ${document.cookie || ""}`).split(`; ${name}=`);
    if (parts.length === 2) return decodeURIComponent(parts.pop().split(";").shift() || "");
    return "";
  }

  // Gestionnaire global de la barre de progression en arrière-plan (#im-top-loader)
  let _bgFetchCount = 0;
  let _bgShowTimer = null;
  function _startGlobalLoader() {
    _bgFetchCount += 1;
    if (_bgFetchCount === 1) {
      window.clearTimeout(_bgShowTimer);
      _bgShowTimer = window.setTimeout(() => {
        if (_bgFetchCount > 0) {
          document.getElementById("im-top-loader")?.classList.remove("hidden");
        }
      }, 100);
    }
  }
  function _stopGlobalLoader() {
    _bgFetchCount = Math.max(0, _bgFetchCount - 1);
    if (_bgFetchCount === 0) {
      window.clearTimeout(_bgShowTimer);
      document.getElementById("im-top-loader")?.classList.add("hidden");
    }
  }
  window.ScoGuideLoader = { start: _startGlobalLoader, stop: _stopGlobalLoader };

  function setButtonLoading(btn, isLoading, loadingLabel) {
    if (!btn) return;
    if (isLoading) {
      if (btn.dataset.origHtml === undefined) {
        btn.dataset.origHtml = btn.innerHTML;
      }
      btn.disabled = true;
      btn.innerHTML = `<span class="sg-btn-spinner" aria-hidden="true"></span><span>${escapeHtml(loadingLabel)}</span>`;
    } else {
      btn.disabled = false;
      if (btn.dataset.origHtml !== undefined) {
        btn.innerHTML = btn.dataset.origHtml;
        delete btn.dataset.origHtml;
      }
    }
  }

  const _nativeFetch = window.fetch.bind(window);
  window.fetch = function scoguideSecureFetch(input, init) {
    const url = typeof input === "string" ? input : (input && input.url) || "";
    const opts = init ? { ...init } : {};
    const method = (opts.method || (input && input.method) || "GET").toUpperCase();
    const isSameOriginApi = url.startsWith("/api/") || url.startsWith(`${window.location.origin}/api/`);
    const isLiveReloadPoll = url.includes("/api/dev/version");
    if (isSameOriginApi && !["GET", "HEAD", "OPTIONS", "TRACE"].includes(method)) {
      const token = getCookie("csrftoken");
      if (token) {
        const headers = new Headers(opts.headers || (input instanceof Request ? input.headers : undefined));
        if (!headers.has("X-CSRFToken")) headers.set("X-CSRFToken", token);
        opts.headers = headers;
      }
      if (!opts.credentials) opts.credentials = "same-origin";
    }
    if (isSameOriginApi && !isLiveReloadPoll) {
      _startGlobalLoader();
      return _nativeFetch(input, opts).finally(_stopGlobalLoader);
    }
    return _nativeFetch(input, opts);
  };

  let sessionId = localStorage.getItem("orientacm_session") || "";
  let currentUser = null;
  let activeConversationId = null;
  let conversationsCache = [];
  let villesParRegion = {};
  let isSending = false;
  let activeStreamController = null;
  let lastUserMessage = "";
  let slashMenuOpen = false;
  let slashActiveIndex = 0;
  let filteredSlashCommands = [];
  let pendingAttachment = null; // { name, size, content }
  let composerFeedbackTimer = null;
  let authMode = "login"; // 'login' | 'register'
  let historySearchTimer = null;
  let usersSearchTimer = null;

  // Layout & Navigation
  const appShell = document.getElementById("app-shell");
  const sidebarBackdrop = document.getElementById("sidebar-backdrop");
  const sidebarOpenBtn = document.getElementById("sidebar-open-btn");
  const sidebarCloseBtn = document.getElementById("sidebar-close-btn");
  const filterTriggerBtn = document.getElementById("filter-trigger-btn");
  const filterCountEl = document.getElementById("filter-count");
  const sidebarFilterCountEl = document.getElementById("sidebar-filter-count");
  const filtersDetailsEl = document.getElementById("filters-details");

  // Chat Workspace
  const chatScrollEl = document.getElementById("chat-scroll");
  const welcomeStateEl = document.getElementById("welcome-state");
  const welcomeTitleEl = document.getElementById("welcome-title");
  const messagesEl = document.getElementById("messages");
  const scrollBottomBtn = document.getElementById("scroll-bottom-btn");
  const formEl = document.getElementById("chat-form");
  const inputEl = document.getElementById("user-input");
  const sendBtn = document.getElementById("send-btn");
  const slashMenuEl = document.getElementById("slash-menu");
  const composerFileInput = document.getElementById("composer-file-input");
  const composerAttachmentEl = document.getElementById("composer-attachment");
  const composerFeedbackEl = document.getElementById("composer-feedback");
  const attachFileBtn = document.getElementById("attach-file-btn");
  const templatesToggleBtn = document.getElementById("templates-toggle-btn");
  const charCounterEl = document.getElementById("char-counter");
  const clearInputBtn = document.getElementById("clear-input-btn");

  // Filters
  const filterRegion = document.getElementById("filter-region");
  const filterVille = document.getElementById("filter-ville");
  const filterDiplome = document.getElementById("filter-diplome");
  const filterLangue = document.getElementById("filter-langue");
  const clearFiltersBtn = document.getElementById("clear-filters");
  const activeFiltersEl = document.getElementById("active-filters");

  // New chat
  const resetChatBtn = document.getElementById("reset-chat");
  const topbarResetBtn = document.getElementById("topbar-reset-btn");

  // History & Account UI
  const historyGuestCard = document.getElementById("history-guest-card");
  const historyAuthWrap = document.getElementById("history-auth-wrap");
  const historySearchInput = document.getElementById("history-search");
  const conversationListEl = document.getElementById("conversation-list");
  const guestLoginBtn = document.getElementById("guest-login-btn");
  const guestRegisterBtn = document.getElementById("guest-register-btn");
  const sidebarLoginBtn = document.getElementById("sidebar-login-btn");
  const topbarLoginBtn = document.getElementById("topbar-login-btn");
  const topbarUsersBtn = document.getElementById("topbar-users-btn");
  const topbarAdminLink = document.getElementById("topbar-admin-link");
  const navAdminBtn = document.getElementById("nav-admin-btn");
  const navAdminRagBtn = document.getElementById("nav-admin-rag-btn");
  const accountLoggedInEl = document.getElementById("account-logged-in");
  const accountAvatarEl = document.getElementById("account-avatar");
  const accountNameEl = document.getElementById("account-name");
  const accountEmailEl = document.getElementById("account-email");
  const accountRoleBadgeEl = document.getElementById("account-role-badge");
  const openUsersBtn = document.getElementById("open-users-btn");
  const openProfileBtn = document.getElementById("open-profile-btn");
  const logoutBtn = document.getElementById("logout-btn");

  // IPES Modal
  const modalEl = document.getElementById("ipes-modal");
  const modalTitle = document.getElementById("modal-title");
  const modalBody = document.getElementById("modal-body");
  const modalCloseBtn = document.getElementById("modal-close");

  // Auth Modal
  const authModalEl = document.getElementById("auth-modal");
  const authModalTitle = document.getElementById("auth-modal-title");
  const authModalClose = document.getElementById("auth-modal-close");
  const tabLoginBtn = document.getElementById("tab-login");
  const tabRegisterBtn = document.getElementById("tab-register");
  const authErrorEl = document.getElementById("auth-error");
  const authFormEl = document.getElementById("auth-form");
  const fieldFullnameEl = document.getElementById("field-fullname");
  const fieldBacEl = document.getElementById("field-bac");
  const authFullnameInput = document.getElementById("auth-fullname");
  const authEmailInput = document.getElementById("auth-email");
  const authPasswordInput = document.getElementById("auth-password");
  const authBacInput = document.getElementById("auth-bac");
  const authSubmitBtn = document.getElementById("auth-submit-btn");

  // Profile Modal
  const profileModalEl = document.getElementById("profile-modal");
  const profileModalClose = document.getElementById("profile-modal-close");
  const profileFeedbackEl = document.getElementById("profile-feedback");
  const profileFormEl = document.getElementById("profile-form");
  const profileFullnameInput = document.getElementById("profile-fullname");
  const profileEmailInput = document.getElementById("profile-email");
  const profileBacInput = document.getElementById("profile-bac");
  const profileCurrentPwInput = document.getElementById("profile-current-password");
  const profileNewPwInput = document.getElementById("profile-new-password");
  const profileSubmitBtn = document.getElementById("profile-submit-btn");

  // Admin Users Modal
  const usersModalEl = document.getElementById("users-modal");
  const usersModalClose = document.getElementById("users-modal-close");
  const usersSearchInput = document.getElementById("users-search");
  const usersRoleFilter = document.getElementById("users-role-filter");
  const toggleUserFormBtn = document.getElementById("toggle-user-form-btn");
  const usersFeedbackEl = document.getElementById("users-feedback");
  const adminUserForm = document.getElementById("admin-user-form");
  const adminFormTitle = document.getElementById("admin-form-title");
  const cancelUserFormBtn = document.getElementById("cancel-user-form-btn");
  const adminUserIdInput = document.getElementById("admin-user-id");
  const adminFullnameInput = document.getElementById("admin-fullname");
  const adminEmailInput = document.getElementById("admin-email");
  const adminPasswordLabel = document.getElementById("admin-password-label");
  const adminPasswordInput = document.getElementById("admin-password");
  const adminRoleSelect = document.getElementById("admin-role");
  const adminBacInput = document.getElementById("admin-bac");
  const adminActiveCheckbox = document.getElementById("admin-active");
  const adminUserSubmitBtn = document.getElementById("admin-user-submit-btn");
  const usersListEl = document.getElementById("users-list");

  const MOBILE_BREAKPOINT = 960;

  const THINKING_STEPS = [
    "Réflexion en cours…",
    "Recherche dans le Répertoire MINESUP 2022…",
    "Vérification des filières et établissements…",
    "Rédaction de la réponse…",
  ];

  const SLASH_COMMANDS = [
    {
      cmd: "/orientation",
      desc: "Construire mon meilleur parcours (Bac/GCE, budget, ville)",
      template: "J'ai un [Bac C / D / A / GCE A-Level], je veux étudier [domaine] à [ville] avec un budget [modeste / moyen]. Quel est le meilleur parcours pour moi ?",
    },
    {
      cmd: "/prix",
      desc: "Frais de scolarité indicatifs (FCFA) par école ou cycle",
      template: "Quels sont les frais de scolarité indicatifs en FCFA pour [BTS / Licence / Ingénieur] à [nom de l'école ou ville] ?",
    },
    {
      cmd: "/fiche",
      desc: "Fiche complète d'un IPES (contacts, filières, site web)",
      template: "Donne-moi la fiche complète, les contacts et les filières autorisées de [nom ou sigle de l'IPES]",
    },
    {
      cmd: "/salaires",
      desc: "Marché de l'emploi et salaires mensuels (FCFA) au Cameroun",
      template: "Quels sont les débouchés et salaires mensuels en FCFA au Cameroun en [Informatique / Santé / Génie Civil / Finance / Logistique] ?",
    },
    {
      cmd: "/classement",
      desc: "Classement des meilleures IPES et groupes MINESUP",
      template: "Quel est le classement des meilleures IPES au Cameroun par le MINESUP (Groupes BTS / HND) ?",
    },
    {
      cmd: "/cpge",
      desc: "Conditions d'admission et parcours CPGE / Ingénieur",
      template: "Quelles sont les conditions d'admission, les parcours et les meilleures écoles CPGE au Cameroun ?",
    },
  ];

  const ICON_COPY = `
    <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
      <rect x="9" y="9" width="13" height="13" rx="2" ry="2"></rect>
      <path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"></path>
    </svg>
  `;

  const ICON_CHECK = `
    <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.1" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
      <polyline points="20 6 9 17 4 12"></polyline>
    </svg>
  `;

  const ICON_DOC = `
    <svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
      <path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"></path>
      <polyline points="14 2 14 8 20 8"></polyline>
    </svg>
  `;

  const ICON_EDIT = `
    <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
      <path d="M11 4H4a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h14a2 2 0 0 0 2-2v-7"></path>
      <path d="M18.5 2.5a2.121 2.121 0 0 1 3 3L12 15l-4 1 1-4 9.5-9.5z"></path>
    </svg>
  `;

  const ICON_TRASH = `
    <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
      <polyline points="3 6 5 6 21 6"></polyline>
      <path d="M19 6l-1 14a2 2 0 0 1-2 2H8a2 2 0 0 1-2-2L5 6"></path>
      <path d="M10 11v6"></path>
      <path d="M14 11v6"></path>
    </svg>
  `;

  // ---------------------------------------------------------------------------
  // Utilities
  // ---------------------------------------------------------------------------

  function isMobileViewport() {
    return window.innerWidth <= MOBILE_BREAKPOINT;
  }

  function escapeHtml(str) {
    return String(str || "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function safeHttpUrl(raw) {
    const str = String(raw || "").trim();
    if (!str) return "";
    try {
      const candidate = /^https?:\/\//i.test(str) ? str : (/^[a-z][a-z0-9+.-]*:/i.test(str) ? str : `https://${str}`);
      const parsed = new URL(candidate);
      if (parsed.protocol === "http:" || parsed.protocol === "https:") {
        return parsed.href;
      }
    } catch {
      return "";
    }
    return "";
  }

  function getInitials(name) {
    const parts = String(name || "U").trim().split(/\s+/).filter(Boolean);
    if (parts.length === 0) return "U";
    if (parts.length === 1) return parts[0].slice(0, 2).toUpperCase();
    return (parts[0][0] + parts[parts.length - 1][0]).toUpperCase();
  }

  function formatShortDate(isoStr) {
    if (!isoStr) return "";
    const dt = new Date(isoStr);
    if (Number.isNaN(dt.getTime())) return "";
    const now = new Date();
    const diffDays = Math.floor((now.setHours(0, 0, 0, 0) - new Date(dt).setHours(0, 0, 0, 0)) / 86400000);
    if (diffDays === 0) {
      return dt.toLocaleTimeString("fr-FR", { hour: "2-digit", minute: "2-digit" });
    }
    if (diffDays === 1) return "Hier";
    return dt.toLocaleDateString("fr-FR", { day: "2-digit", month: "2-digit", year: "2-digit" });
  }

  function showAlert(el, message, type = "error") {
    el.textContent = message;
    el.classList.remove("hidden", "success");
    if (type === "success") el.classList.add("success");
  }

  function hideAlert(el) {
    el.textContent = "";
    el.classList.add("hidden");
    el.classList.remove("success");
  }

  function formatInlineMarkdown(text) {
    let html = escapeHtml(text);
    const inlineCodes = [];
    html = html.replace(/`([^`]+)`/g, (_, code) => {
      const idx = inlineCodes.length;
      inlineCodes.push(`<code>${code}</code>`);
      return `\u0000CODE${idx}\u0000`;
    });

    html = html.replace(/\*\*(.+?)\*\*/g, "<strong>$1</strong>");
    html = html.replace(/(?<!\*)\*(?!\s)(.+?)(?<!\s)\*(?!\*)/g, "<em>$1</em>");

    html = html.replace(/\u0000CODE(\d+)\u0000/g, (_, idx) => inlineCodes[Number(idx)]);
    return html;
  }

  function renderMarkdown(md) {
    const raw = String(md || "").replace(/\r\n/g, "\n");
    const codeBlocks = [];
    const withPlaceholders = raw.replace(/```([a-zA-Z0-9_-]*)\n?([\s\S]*?)```/g, (_, _lang, code) => {
      const idx = codeBlocks.length;
      codeBlocks.push(`<pre><code>${escapeHtml(code.replace(/\n$/, ""))}</code></pre>`);
      return `\n\u0000BLOCK${idx}\u0000\n`;
    });

    const lines = withPlaceholders.split("\n");
    const out = [];
    let i = 0;

    while (i < lines.length) {
      const line = lines[i];
      const trimmed = line.trim();

      if (!trimmed) {
        i++;
        continue;
      }

      const blockMatch = trimmed.match(/^\u0000BLOCK(\d+)\u0000$/);
      if (blockMatch) {
        out.push(codeBlocks[Number(blockMatch[1])]);
        i++;
        continue;
      }

      if (/^([-*_])\1{2,}$/.test(trimmed)) {
        out.push("<hr />");
        i++;
        continue;
      }

      const headingMatch = trimmed.match(/^(#{1,4})\s+(.+)$/);
      if (headingMatch) {
        const level = Math.min(Math.max(headingMatch[1].length + 1, 2), 4);
        out.push(`<h${level}>${formatInlineMarkdown(headingMatch[2])}</h${level}>`);
        i++;
        continue;
      }

      if (/^>\s?/.test(trimmed)) {
        const quoteLines = [];
        while (i < lines.length && /^>\s?/.test(lines[i].trim())) {
          quoteLines.push(lines[i].trim().replace(/^>\s?/, ""));
          i++;
        }
        out.push(`<blockquote>${quoteLines.map(formatInlineMarkdown).join("<br/>")}</blockquote>`);
        continue;
      }

      if (
        trimmed.includes("|") &&
        i + 1 < lines.length &&
        /^\s*\|?\s*:?-{2,}:?\s*(\|\s*:?-{2,}:?\s*)+\|?\s*$/.test(lines[i + 1])
      ) {
        const parseRow = (rowLine) =>
          rowLine
            .trim()
            .replace(/^\|/, "")
            .replace(/\|$/, "")
            .split("|")
            .map((cell) => cell.trim());

        const headers = parseRow(lines[i]);
        i += 2;
        const bodyRows = [];
        while (i < lines.length && lines[i].trim().includes("|") && lines[i].trim() !== "") {
          bodyRows.push(parseRow(lines[i]));
          i++;
        }

        const thead = `<thead><tr>${headers.map((h) => `<th>${formatInlineMarkdown(h)}</th>`).join("")}</tr></thead>`;
        const tbody = bodyRows.length
          ? `<tbody>${bodyRows
              .map(
                (r) =>
                  `<tr>${headers
                    .map((_, colIdx) => `<td>${formatInlineMarkdown(r[colIdx] || "")}</td>`)
                    .join("")}</tr>`
              )
              .join("")}</tbody>`
          : "";
        out.push(`<div class="table-wrap"><table>${thead}${tbody}</table></div>`);
        continue;
      }

      if (/^\s*[-*•]\s+/.test(line)) {
        const items = [];
        while (i < lines.length && /^\s*[-*•]\s+/.test(lines[i])) {
          items.push(lines[i].replace(/^\s*[-*•]\s+/, ""));
          i++;
        }
        out.push(`<ul>${items.map((item) => `<li>${formatInlineMarkdown(item)}</li>`).join("")}</ul>`);
        continue;
      }

      if (/^\s*\d+[.)]\s+/.test(line)) {
        const items = [];
        while (i < lines.length && /^\s*\d+[.)]\s+/.test(lines[i])) {
          items.push(lines[i].replace(/^\s*\d+[.)]\s+/, ""));
          i++;
        }
        out.push(`<ol>${items.map((item) => `<li>${formatInlineMarkdown(item)}</li>`).join("")}</ol>`);
        continue;
      }

      const paraLines = [];
      while (
        i < lines.length &&
        lines[i].trim() !== "" &&
        !/^\u0000BLOCK\d+\u0000$/.test(lines[i].trim()) &&
        !/^#{1,4}\s+/.test(lines[i].trim()) &&
        !/^>\s?/.test(lines[i].trim()) &&
        !/^\s*[-*•]\s+/.test(lines[i]) &&
        !/^\s*\d+[.)]\s+/.test(lines[i]) &&
        !/^([-*_])\1{2,}$/.test(lines[i].trim())
      ) {
        paraLines.push(lines[i]);
        i++;
      }
      out.push(`<p>${paraLines.map(formatInlineMarkdown).join("<br/>")}</p>`);
    }

    return out.join("");
  }

  // ---------------------------------------------------------------------------
  // Sidebar & Responsive Drawer
  // ---------------------------------------------------------------------------

  function openMobileSidebar() {
    appShell.classList.add("sidebar-open");
  }

  function closeMobileSidebar() {
    appShell.classList.remove("sidebar-open");
  }

  function toggleSidebar() {
    if (isMobileViewport()) {
      appShell.classList.toggle("sidebar-open");
    } else {
      appShell.classList.toggle("sidebar-collapsed");
    }
  }

  function openFiltersPanel() {
    filtersDetailsEl.open = true;
    if (isMobileViewport()) {
      openMobileSidebar();
    } else {
      appShell.classList.remove("sidebar-collapsed");
    }
    setTimeout(() => {
      filtersDetailsEl.scrollIntoView({ behavior: "smooth", block: "nearest" });
      filterRegion.focus();
    }, 180);
  }

  // ---------------------------------------------------------------------------
  // Scrolling & Welcome State
  // ---------------------------------------------------------------------------

  function isNearBottom() {
    const threshold = 110;
    return chatScrollEl.scrollHeight - chatScrollEl.scrollTop - chatScrollEl.clientHeight < threshold;
  }

  function scrollToBottom(force = false) {
    if (force || isNearBottom()) {
      requestAnimationFrame(() => {
        chatScrollEl.scrollTo({
          top: chatScrollEl.scrollHeight,
          behavior: "smooth",
        });
      });
    }
  }

  function updateScrollButton() {
    const hasOverflow = chatScrollEl.scrollHeight > chatScrollEl.clientHeight + 80;
    const shouldShow = hasOverflow && !isNearBottom();
    scrollBottomBtn.classList.toggle("hidden", !shouldShow);
  }

  function hideWelcomeState() {
    if (!welcomeStateEl.classList.contains("hidden")) {
      welcomeStateEl.classList.add("hidden");
    }
  }

  function showWelcomeState() {
    welcomeStateEl.classList.remove("hidden");
  }

  // ---------------------------------------------------------------------------
  // Textarea Auto-Resize & Send Button State
  // ---------------------------------------------------------------------------

  function autoResizeTextarea() {
    inputEl.style.height = "auto";
    const nextHeight = Math.min(inputEl.scrollHeight, 180);
    inputEl.style.height = `${nextHeight}px`;
  }

  function updateSendButtonState() {
    const rawVal = inputEl.value;
    const len = rawVal.length;
    const hasText = rawVal.trim().length > 0;
    const canSend = hasText || Boolean(pendingAttachment);
    sendBtn.disabled = !isSending && !canSend;
    sendBtn.classList.toggle("is-loading", isSending);
    sendBtn.title = isSending ? "Arrêter la génération" : "Envoyer";
    sendBtn.setAttribute("aria-label", isSending ? "Arrêter la génération" : "Envoyer le message");

    clearInputBtn.classList.toggle("hidden", !hasText || isSending);
    charCounterEl.textContent = `${len} / 2000`;
    charCounterEl.classList.toggle("hidden", len === 0);
    charCounterEl.classList.toggle("near-limit", len >= 1800);
  }

  // ---------------------------------------------------------------------------
  // Commandes Slash (/) & Modèles rapides de saisie
  // ---------------------------------------------------------------------------

  function closeSlashMenu() {
    slashMenuOpen = false;
    slashMenuEl.classList.add("hidden");
    templatesToggleBtn.classList.remove("active");
    templatesToggleBtn.setAttribute("aria-expanded", "false");
  }

  function applySlashCommand(item) {
    closeSlashMenu();
    inputEl.value = item.template;
    autoResizeTextarea();
    updateSendButtonState();
    inputEl.focus();

    // Sélectionne automatiquement le premier champ [à compléter] pour une saisie immédiate
    const startBracket = item.template.indexOf("[");
    const endBracket = item.template.indexOf("]", startBracket + 1);
    if (startBracket !== -1 && endBracket !== -1) {
      inputEl.setSelectionRange(startBracket, endBracket + 1);
    } else {
      inputEl.setSelectionRange(item.template.length, item.template.length);
    }
  }

  function renderSlashMenu(filterQuery = "") {
    const q = filterQuery.toLowerCase();
    filteredSlashCommands = SLASH_COMMANDS.filter(
      (item) => !q || item.cmd.toLowerCase().includes(q) || item.desc.toLowerCase().includes(q)
    );

    if (filteredSlashCommands.length === 0) {
      closeSlashMenu();
      return;
    }

    slashActiveIndex = Math.max(0, Math.min(slashActiveIndex, filteredSlashCommands.length - 1));
    slashMenuEl.innerHTML = "";
    filteredSlashCommands.forEach((item, idx) => {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = `slash-item${idx === slashActiveIndex ? " active" : ""}`;
      btn.setAttribute("role", "option");
      btn.setAttribute("aria-selected", String(idx === slashActiveIndex));
      btn.innerHTML = `
        <span class="slash-item-left">
          <span class="slash-cmd">${escapeHtml(item.cmd)}</span>
          <span class="slash-desc">${escapeHtml(item.desc)}</span>
        </span>
      `;
      btn.addEventListener("mousedown", (e) => {
        e.preventDefault();
        applySlashCommand(item);
      });
      slashMenuEl.appendChild(btn);
    });

    slashMenuOpen = true;
    slashMenuEl.classList.remove("hidden");
    templatesToggleBtn.classList.add("active");
    templatesToggleBtn.setAttribute("aria-expanded", "true");
  }

  function syncSlashMenuFromInput() {
    const val = inputEl.value;
    if (val.startsWith("/") && !val.includes(" ") && !val.includes("\n")) {
      slashActiveIndex = 0;
      renderSlashMenu(val);
    } else if (slashMenuOpen) {
      closeSlashMenu();
    }
  }

  // ---------------------------------------------------------------------------
  // Pièce jointe du chat
  // ---------------------------------------------------------------------------

  const ALLOWED_ATTACHMENT_EXTS = new Set([".txt", ".md", ".csv", ".json"]);
  const MAX_ATTACHMENT_BYTES = 100 * 1024;
  const MAX_ATTACHMENT_CHARS = 4000;

  function formatFileSize(bytes) {
    if (bytes < 1024) return `${bytes} o`;
    return `${(bytes / 1024).toFixed(1)} Ko`;
  }

  function showComposerFeedback(msg) {
    window.clearTimeout(composerFeedbackTimer);
    composerFeedbackEl.textContent = msg;
    composerFeedbackEl.classList.remove("hidden");
    composerFeedbackTimer = window.setTimeout(() => {
      composerFeedbackEl.textContent = "";
      composerFeedbackEl.classList.add("hidden");
    }, 4500);
  }

  function clearComposerFeedback() {
    window.clearTimeout(composerFeedbackTimer);
    composerFeedbackEl.textContent = "";
    composerFeedbackEl.classList.add("hidden");
  }

  function renderPendingAttachment() {
    composerAttachmentEl.innerHTML = "";
    if (!pendingAttachment) {
      composerAttachmentEl.classList.add("hidden");
      attachFileBtn.classList.remove("active");
      updateSendButtonState();
      return;
    }

    const chip = document.createElement("div");
    chip.className = "attachment-chip";
    chip.innerHTML = `
      ${ICON_DOC}
      <span class="attachment-chip-name" title="${escapeHtml(pendingAttachment.name)}">${escapeHtml(pendingAttachment.name)}</span>
      <span class="attachment-chip-size">${escapeHtml(formatFileSize(pendingAttachment.size))}</span>
    `;

    const removeBtn = document.createElement("button");
    removeBtn.type = "button";
    removeBtn.className = "attachment-remove-btn";
    removeBtn.setAttribute("aria-label", "Retirer la pièce jointe");
    removeBtn.title = "Retirer le fichier";
    removeBtn.innerHTML = "&times;";
    removeBtn.addEventListener("click", () => {
      pendingAttachment = null;
      composerFileInput.value = "";
      renderPendingAttachment();
    });

    chip.appendChild(removeBtn);
    composerAttachmentEl.appendChild(chip);
    composerAttachmentEl.classList.remove("hidden");
    attachFileBtn.classList.add("active");
    updateSendButtonState();
  }

  function handleSelectedFile(file) {
    if (!file) return;
    clearComposerFeedback();

    const lowerName = (file.name || "").toLowerCase();
    const dotIdx = lowerName.lastIndexOf(".");
    const ext = dotIdx !== -1 ? lowerName.slice(dotIdx) : "";
    if (!ALLOWED_ATTACHMENT_EXTS.has(ext)) {
      showComposerFeedback("Format non supporté. Utilisez un fichier .txt, .md, .csv ou .json.");
      composerFileInput.value = "";
      return;
    }

    if (file.size > MAX_ATTACHMENT_BYTES) {
      showComposerFeedback("Fichier trop volumineux (100 Ko maximum).");
      composerFileInput.value = "";
      return;
    }

    const reader = new FileReader();
    reader.onload = () => {
      const content = String(reader.result || "").trim();
      if (!content) {
        showComposerFeedback("Le fichier sélectionné est vide.");
        composerFileInput.value = "";
        return;
      }
      pendingAttachment = {
        name: file.name,
        size: file.size,
        content: content.slice(0, MAX_ATTACHMENT_CHARS),
      };
      renderPendingAttachment();
      inputEl.focus();
    };
    reader.onerror = () => {
      showComposerFeedback("Impossible de lire le fichier sélectionné.");
      composerFileInput.value = "";
    };
    reader.readAsText(file, "UTF-8");
  }

  // ---------------------------------------------------------------------------
  // Filters UI Sync
  // ---------------------------------------------------------------------------

  function getActiveFilters() {
    return [
      { key: "region", label: "Région", value: filterRegion.value, el: filterRegion },
      { key: "ville", label: "Ville", value: filterVille.value, el: filterVille },
      { key: "diplome", label: "Diplôme", value: filterDiplome.value, el: filterDiplome },
      { key: "langue", label: "Langue", value: filterLangue.value, el: filterLangue },
    ].filter((f) => Boolean(f.value));
  }

  function renderActiveFilters() {
    const active = getActiveFilters();
    const count = active.length;

    if (filterCountEl) {
      filterCountEl.textContent = String(count);
      filterCountEl.classList.toggle("hidden", count === 0);
    }
    sidebarFilterCountEl.textContent = String(count);
    sidebarFilterCountEl.classList.toggle("hidden", count === 0);
    filterTriggerBtn?.classList.toggle("has-filters", count > 0);
    clearFiltersBtn.classList.toggle("hidden", count === 0);

    activeFiltersEl.innerHTML = "";
    if (count === 0) {
      activeFiltersEl.classList.add("hidden");
      return;
    }

    activeFiltersEl.classList.remove("hidden");
    active.forEach((f) => {
      const chip = document.createElement("span");
      chip.className = "active-filter-chip";
      chip.innerHTML = `<span>${escapeHtml(f.label)} : ${escapeHtml(f.value)}</span>`;

      const removeBtn = document.createElement("button");
      removeBtn.type = "button";
      removeBtn.setAttribute("aria-label", `Retirer le filtre ${f.label}`);
      removeBtn.innerHTML = "&times;";
      removeBtn.addEventListener("click", () => {
        f.el.value = "";
        if (f.key === "region") {
          populateCities("");
        }
        renderActiveFilters();
      });

      chip.appendChild(removeBtn);
      activeFiltersEl.appendChild(chip);
    });
  }

  function clearAllFilters() {
    filterRegion.value = "";
    populateCities("");
    filterDiplome.value = "";
    filterLangue.value = "";
    renderActiveFilters();
  }

  // ---------------------------------------------------------------------------
  // Message Rendering & Thinking Loader
  // ---------------------------------------------------------------------------

  function appendUserMessage(content, { scroll = true, attachmentName = "" } = {}) {
    hideWelcomeState();

    const wrap = document.createElement("article");
    wrap.className = "message user";

    const body = document.createElement("div");
    body.className = "message-body";

    if (attachmentName) {
      const attTag = document.createElement("div");
      attTag.className = "message-attachment-tag";
      attTag.innerHTML = `${ICON_DOC}<span>${escapeHtml(attachmentName)}</span>`;
      body.appendChild(attTag);
    }

    const textNode = document.createElement("div");
    textNode.textContent = content;
    body.appendChild(textNode);

    wrap.appendChild(body);
    messagesEl.appendChild(wrap);
    if (scroll) scrollToBottom(true);
    return wrap;
  }

  const ICON_AVATAR_HTML = '<img src="/static/scoguide-icon.png" alt="ScoGuide" class="avatar-icon-img" />';

  function createThinkingLoader() {
    hideWelcomeState();

    const wrap = document.createElement("article");
    wrap.className = "message assistant is-thinking";
    wrap.setAttribute("role", "status");
    wrap.setAttribute("aria-live", "polite");

    const avatar = document.createElement("div");
    avatar.className = "assistant-avatar";
    avatar.setAttribute("aria-hidden", "true");
    avatar.innerHTML = ICON_AVATAR_HTML;

    const content = document.createElement("div");
    content.className = "assistant-content";

    const loader = document.createElement("div");
    loader.className = "thinking-loader";
    loader.innerHTML = `
      <span class="thinking-dots" aria-hidden="true">
        <span></span>
        <span></span>
        <span></span>
      </span>
      <span class="thinking-text">${escapeHtml(THINKING_STEPS[0])}</span>
    `;

    content.appendChild(loader);
    wrap.appendChild(avatar);
    wrap.appendChild(content);
    messagesEl.appendChild(wrap);
    scrollToBottom(true);

    let stepIdx = 0;
    const textEl = loader.querySelector(".thinking-text");
    const intervalId = window.setInterval(() => {
      stepIdx = Math.min(stepIdx + 1, THINKING_STEPS.length - 1);
      if (textEl) {
        textEl.textContent = THINKING_STEPS[stepIdx];
      }
      if (stepIdx >= THINKING_STEPS.length - 1) {
        window.clearInterval(intervalId);
      }
    }, 2200);

    return {
      element: wrap,
      remove() {
        window.clearInterval(intervalId);
        wrap.remove();
      },
    };
  }

  function appendAssistantMessage(content, sources = [], { isError = false, scroll = true } = {}) {
    const shouldScroll = scroll && isNearBottom();
    hideWelcomeState();

    const wrap = document.createElement("article");
    wrap.className = "message assistant";

    const avatar = document.createElement("div");
    avatar.className = "assistant-avatar";
    avatar.setAttribute("aria-hidden", "true");
    avatar.innerHTML = ICON_AVATAR_HTML;

    const contentWrap = document.createElement("div");
    contentWrap.className = "assistant-content";

    if (isError) {
      const errBox = document.createElement("div");
      errBox.className = "message-error";
      errBox.textContent = content;
      contentWrap.appendChild(errBox);
    } else {
      const mdBody = document.createElement("div");
      mdBody.className = "markdown-body";
      mdBody.innerHTML = renderMarkdown(content);
      contentWrap.appendChild(mdBody);

      if (sources.length > 0) {
        const sBox = document.createElement("div");
        sBox.className = "sources-box";
        sources.forEach((src) => {
          const isIpes = src.type === "ipes" && src.id;
          const isWeb = src.type === "web" && (src.url || src.subtitle);
          const rawTitle = String(src.title || "Source");
          const label = rawTitle.length > 44 ? `${rawTitle.slice(0, 44)}…` : rawTitle;
          let chip;
          if (isIpes) {
            chip = document.createElement("button");
            chip.type = "button";
            chip.className = "source-chip";
            chip.innerHTML = `${ICON_DOC}<span>${escapeHtml(`Fiche · ${label}`)}</span>`;
            chip.addEventListener("click", () => openIpesModal(src.id));
          } else if (isWeb && safeHttpUrl(src.url || src.subtitle)) {
            const href = safeHttpUrl(src.url || src.subtitle);
            chip = document.createElement("a");
            chip.className = "source-chip";
            chip.href = href;
            chip.target = "_blank";
            chip.rel = "noopener noreferrer";
            chip.style.textDecoration = "none";
            chip.innerHTML = `${ICON_DOC}<span>${escapeHtml(`Web · ${label}`)}</span>`;
          } else {
            chip = document.createElement("span");
            chip.className = "source-chip static-source";
            chip.innerHTML = `${ICON_DOC}<span>${escapeHtml(label)}</span>`;
          }
          chip.title = src.subtitle || rawTitle;
          sBox.appendChild(chip);
        });
        contentWrap.appendChild(sBox);
      }

      const actions = document.createElement("div");
      actions.className = "message-actions";

      const copyBtn = document.createElement("button");
      copyBtn.type = "button";
      copyBtn.className = "msg-action-btn";
      copyBtn.innerHTML = `${ICON_COPY}<span>Copier</span>`;
      copyBtn.addEventListener("click", async () => {
        try {
          await navigator.clipboard.writeText(content);
          copyBtn.classList.add("copied");
          copyBtn.innerHTML = `${ICON_CHECK}<span>Copié</span>`;
          setTimeout(() => {
            copyBtn.classList.remove("copied");
            copyBtn.innerHTML = `${ICON_COPY}<span>Copier</span>`;
          }, 1800);
        } catch {
          // Clipboard indisponible
        }
      });

      actions.appendChild(copyBtn);
      contentWrap.appendChild(actions);
    }

    wrap.appendChild(avatar);
    wrap.appendChild(contentWrap);
    messagesEl.appendChild(wrap);
    if (shouldScroll) scrollToBottom(true);
    updateScrollButton();
    return wrap;
  }

  // ---------------------------------------------------------------------------
  // Authentication & User Account UI
  // ---------------------------------------------------------------------------

  function updateAccountUI() {
    if (currentUser) {
      const isAdmin = currentUser.role === "admin";
      appShell.classList.toggle("admin-mode", isAdmin);
      historyGuestCard.classList.add("hidden");
      historyAuthWrap.classList.remove("hidden");

      sidebarLoginBtn.classList.add("hidden");
      topbarLoginBtn.classList.add("hidden");
      accountLoggedInEl.classList.remove("hidden");

      accountAvatarEl.textContent = getInitials(currentUser.full_name);
      accountNameEl.textContent = currentUser.full_name;
      accountEmailEl.textContent = currentUser.email;
      accountRoleBadgeEl.classList.toggle("hidden", !isAdmin);
      openUsersBtn.classList.toggle("hidden", !isAdmin);
      topbarUsersBtn.classList.toggle("hidden", !isAdmin);
      topbarAdminLink?.classList.toggle("hidden", !isAdmin);
      navAdminBtn?.classList.toggle("hidden", !isAdmin);
      navAdminRagBtn?.classList.toggle("hidden", !isAdmin);

      const firstName = currentUser.full_name.trim().split(/\s+/)[0];
      welcomeTitleEl.textContent = `Bonjour ${firstName}, comment puis-je vous orienter ?`;
    } else {
      historyGuestCard.classList.remove("hidden");
      appShell.classList.remove("admin-mode");
      historyAuthWrap.classList.add("hidden");
      conversationListEl.innerHTML = "";
      conversationsCache = [];
      activeConversationId = null;

      sidebarLoginBtn.classList.remove("hidden");
      topbarLoginBtn.classList.remove("hidden");
      accountLoggedInEl.classList.add("hidden");
      openUsersBtn.classList.add("hidden");
      topbarUsersBtn.classList.add("hidden");
      topbarAdminLink?.classList.add("hidden");
      navAdminBtn?.classList.add("hidden");
      navAdminRagBtn?.classList.add("hidden");

      welcomeTitleEl.textContent = "De quoi as-tu besoin pour avancer ?";
    }
  }

  async function loadCurrentUser() {
    try {
      const res = await fetch("/api/auth/me");
      if (!res.ok) {
        currentUser = null;
        updateAccountUI();
        return;
      }
      const data = await res.json();
      currentUser = data.user || null;
      updateAccountUI();
      if (currentUser) {
        await loadConversations();
      }
      window.dispatchEvent(new CustomEvent("scoguide:auth-changed", { detail: { user: currentUser, event: "init" } }));
    } catch {
      currentUser = null;
      updateAccountUI();
      window.dispatchEvent(new CustomEvent("scoguide:auth-changed", { detail: { user: null, event: "init" } }));
    }
  }

  function setAuthMode(mode) {
    authMode = mode;
    const isRegister = mode === "register";
    authModalTitle.textContent = isRegister ? "Créer un compte" : "Connexion";
    tabLoginBtn.classList.toggle("active", !isRegister);
    tabLoginBtn.setAttribute("aria-selected", String(!isRegister));
    tabRegisterBtn.classList.toggle("active", isRegister);
    tabRegisterBtn.setAttribute("aria-selected", String(isRegister));

    fieldFullnameEl.classList.toggle("hidden", !isRegister);
    fieldBacEl.classList.toggle("hidden", !isRegister);
    authFullnameInput.required = isRegister;
    authPasswordInput.autocomplete = isRegister ? "new-password" : "current-password";
    authSubmitBtn.textContent = isRegister ? "Créer mon compte" : "Se connecter";
    hideAlert(authErrorEl);
  }

  function openAuthModal(mode = "login") {
    authFormEl.reset();
    setAuthMode(mode);
    authModalEl.classList.remove("hidden");
    setTimeout(() => {
      (mode === "register" ? authFullnameInput : authEmailInput).focus();
    }, 60);
  }

  function closeAuthModal() {
    authModalEl.classList.add("hidden");
  }

  function isValidEmail(raw) {
    const clean = String(raw || "").trim().toLowerCase();
    if (!clean || clean.length > 160 || clean.includes("..")) return false;
    const parts = clean.split("@");
    if (parts.length !== 2) return false;
    const [local, domain] = parts;
    if (!local || local.length > 64 || !domain) return false;
    const localOk =
      local.length === 1
        ? /^[a-z0-9]$/i.test(local)
        : /^[a-z0-9][a-z0-9._%+-]{0,62}[a-z0-9]$/i.test(local);
    const domainOk =
      /^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?)*\.[a-z]{2,}$/i.test(
        domain
      );
    return localOk && domainOk;
  }

  async function handleAuthSubmit(e) {
    e.preventDefault();
    hideAlert(authErrorEl);

    const isRegister = authMode === "register";
    const emailVal = authEmailInput.value.trim();
    const passwordVal = authPasswordInput.value;

    if (!isValidEmail(emailVal)) {
      showAlert(authErrorEl, "Veuillez saisir une adresse e-mail valide (ex. nom@domaine.com).");
      authEmailInput.focus();
      return;
    }

    if (isRegister && passwordVal.length < 6) {
      showAlert(authErrorEl, "Le mot de passe doit contenir au moins 6 caractères.");
      authPasswordInput.focus();
      return;
    }

    setButtonLoading(authSubmitBtn, true, isRegister ? "Création du compte…" : "Connexion en cours…");

    const endpoint = isRegister ? "/api/auth/register" : "/api/auth/login";
    const payload = isRegister
      ? {
          full_name: authFullnameInput.value.trim(),
          email: emailVal,
          password: passwordVal,
          bac_series: authBacInput.value.trim(),
        }
      : {
          email: emailVal,
          password: passwordVal,
        };

    try {
      const res = await fetch(endpoint, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      const data = await res.json();
      if (!res.ok) {
        showAlert(authErrorEl, data.error || "Authentification impossible.");
        return;
      }

      currentUser = data.user;
      activeConversationId = null;
      messagesEl.innerHTML = "";
      showWelcomeState();
      updateAccountUI();
      closeAuthModal();
      await loadConversations();
      window.dispatchEvent(
        new CustomEvent("scoguide:auth-changed", {
          detail: { user: currentUser, event: isRegister ? "register" : "login" },
        })
      );
    } catch (err) {
      showAlert(authErrorEl, `Erreur réseau : ${err.message}`);
    } finally {
      setButtonLoading(authSubmitBtn, false);
      authSubmitBtn.textContent = isRegister ? "Créer mon compte" : "Se connecter";
    }
  }

  async function handleLogout() {
    try {
      await fetch("/api/auth/logout", { method: "POST" });
    } catch {
      // Ignore
    }
    currentUser = null;
    activeConversationId = null;
    sessionId = "";
    localStorage.removeItem("orientacm_session");
    messagesEl.innerHTML = "";
    showWelcomeState();
    updateAccountUI();
    if (isMobileViewport()) closeMobileSidebar();
    window.dispatchEvent(new CustomEvent("scoguide:auth-changed", { detail: { user: null, event: "logout" } }));
  }

  // ---------------------------------------------------------------------------
  // Conversation History (Sidebar)
  // ---------------------------------------------------------------------------

  function renderConversationsList(list) {
    conversationListEl.innerHTML = "";
    if (!list || list.length === 0) {
      const empty = document.createElement("p");
      empty.className = "history-empty";
      empty.textContent = historySearchInput.value.trim()
        ? "Aucune discussion trouvée."
        : "Aucune discussion enregistrée.";
      conversationListEl.appendChild(empty);
      return;
    }

    list.forEach((conv) => {
      const row = document.createElement("div");
      row.className = `conv-item${conv.id === activeConversationId ? " active" : ""}`;

      const openBtn = document.createElement("button");
      openBtn.type = "button";
      openBtn.className = "conv-open-btn";
      openBtn.innerHTML = `
        <span class="conv-title">${escapeHtml(conv.title || "Nouvelle discussion")}</span>
        <span class="conv-date">${escapeHtml(formatShortDate(conv.updated_at))}</span>
      `;
      openBtn.title = conv.title || "Nouvelle discussion";
      openBtn.addEventListener("click", () => openConversation(conv.id));

      const actions = document.createElement("div");
      actions.className = "conv-actions";

      const renameBtn = document.createElement("button");
      renameBtn.type = "button";
      renameBtn.className = "conv-icon-btn";
      renameBtn.title = "Renommer";
      renameBtn.setAttribute("aria-label", "Renommer la discussion");
      renameBtn.innerHTML = ICON_EDIT;
      renameBtn.addEventListener("click", (e) => {
        e.stopPropagation();
        renameConversationUI(conv);
      });

      const delBtn = document.createElement("button");
      delBtn.type = "button";
      delBtn.className = "conv-icon-btn delete";
      delBtn.title = "Supprimer";
      delBtn.setAttribute("aria-label", "Supprimer la discussion");
      delBtn.innerHTML = ICON_TRASH;
      delBtn.addEventListener("click", (e) => {
        e.stopPropagation();
        deleteConversationUI(conv);
      });

      actions.appendChild(renameBtn);
      actions.appendChild(delBtn);
      row.appendChild(openBtn);
      row.appendChild(actions);
      conversationListEl.appendChild(row);
    });
  }

  async function loadConversations(query = historySearchInput.value.trim()) {
    if (!currentUser) return;
    if (!conversationsCache.length) {
      conversationListEl.innerHTML = `
        <div class="sg-sidebar-loader" role="status">
          <span class="sg-btn-spinner" aria-hidden="true"></span>
          <span>Chargement des discussions…</span>
        </div>
      `;
    }
    try {
      const qs = query ? `?q=${encodeURIComponent(query)}` : "";
      const res = await fetch(`/api/conversations${qs}`);
      if (!res.ok) return;
      const data = await res.json();
      conversationsCache = data.conversations || [];
      renderConversationsList(conversationsCache);
    } catch {
      // Ignore transient network errors
    }
  }

  async function openConversation(convId) {
    if (isSending) return;
    hideWelcomeState();
    messagesEl.innerHTML = `
      <div class="sg-inline-loader" role="status" aria-live="polite">
        <span class="sg-btn-spinner" aria-hidden="true"></span>
        <span>Chargement de la discussion…</span>
      </div>
    `;
    try {
      const res = await fetch(`/api/conversations/${encodeURIComponent(convId)}`);
      if (!res.ok) {
        messagesEl.innerHTML = "";
        showWelcomeState();
        return;
      }
      const data = await res.json();
      const conv = data.conversation;
      if (!conv) {
        messagesEl.innerHTML = "";
        showWelcomeState();
        return;
      }

      activeConversationId = conv.id;
      messagesEl.innerHTML = "";
      const msgs = conv.messages || [];

      if (msgs.length === 0) {
        showWelcomeState();
      } else {
        hideWelcomeState();
        msgs.forEach((m) => {
          if (m.role === "user") {
            appendUserMessage(m.content, { scroll: false });
          } else {
            appendAssistantMessage(m.content, m.sources || [], { scroll: false });
          }
        });
        chatScrollEl.scrollTop = chatScrollEl.scrollHeight;
        updateScrollButton();
      }

      renderConversationsList(conversationsCache);
      if (isMobileViewport()) closeMobileSidebar();
    } catch {
      messagesEl.innerHTML = "";
      showWelcomeState();
    }
  }

  async function renameConversationUI(conv) {
    const nextTitle = window.prompt("Nouveau titre de la discussion :", conv.title || "");
    if (!nextTitle || !nextTitle.trim() || nextTitle.trim() === conv.title) return;
    try {
      const res = await fetch(`/api/conversations/${encodeURIComponent(conv.id)}`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ title: nextTitle.trim() }),
      });
      if (res.ok) {
        await loadConversations();
      }
    } catch {
      // Ignore
    }
  }

  async function deleteConversationUI(conv) {
    const confirmed = window.confirm(`Supprimer la discussion « ${conv.title || "Sans titre"} » ?`);
    if (!confirmed) return;
    try {
      const res = await fetch(`/api/conversations/${encodeURIComponent(conv.id)}`, {
        method: "DELETE",
      });
      if (res.ok) {
        if (activeConversationId === conv.id) {
          activeConversationId = null;
          messagesEl.innerHTML = "";
          showWelcomeState();
        }
        await loadConversations();
      }
    } catch {
      // Ignore
    }
  }

  // ---------------------------------------------------------------------------
  // Profile Modal
  // ---------------------------------------------------------------------------

  function openProfileModal() {
    if (!currentUser) return;
    hideAlert(profileFeedbackEl);
    profileFullnameInput.value = currentUser.full_name || "";
    profileEmailInput.value = currentUser.email || "";
    profileBacInput.value = currentUser.bac_series || "";
    profileCurrentPwInput.value = "";
    profileNewPwInput.value = "";
    profileModalEl.classList.remove("hidden");
    if (isMobileViewport()) closeMobileSidebar();
  }

  function closeProfileModal() {
    profileModalEl.classList.add("hidden");
  }

  async function handleProfileSubmit(e) {
    e.preventDefault();
    hideAlert(profileFeedbackEl);
    setButtonLoading(profileSubmitBtn, true, "Enregistrement…");

    const payload = {
      full_name: profileFullnameInput.value.trim(),
      bac_series: profileBacInput.value.trim(),
    };
    if (profileNewPwInput.value) {
      payload.current_password = profileCurrentPwInput.value;
      payload.new_password = profileNewPwInput.value;
    }

    try {
      const res = await fetch("/api/auth/me", {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      const data = await res.json();
      if (!res.ok) {
        showAlert(profileFeedbackEl, data.error || "Impossible de mettre à jour le profil.");
        return;
      }
      currentUser = data.user;
      updateAccountUI();
      profileCurrentPwInput.value = "";
      profileNewPwInput.value = "";
      showAlert(profileFeedbackEl, "Profil mis à jour avec succès.", "success");
    } catch (err) {
      showAlert(profileFeedbackEl, `Erreur réseau : ${err.message}`);
    } finally {
      setButtonLoading(profileSubmitBtn, false);
    }
  }

  // ---------------------------------------------------------------------------
  // Admin User Management Modal
  // ---------------------------------------------------------------------------

  function hideAdminUserForm() {
    adminUserForm.classList.add("hidden");
    adminUserForm.reset();
    adminUserIdInput.value = "";
  }

  function showAdminUserForm(user = null) {
    hideAlert(usersFeedbackEl);
    adminUserForm.classList.remove("hidden");
    if (user) {
      adminFormTitle.textContent = `Modifier ${user.full_name}`;
      adminUserIdInput.value = user.id;
      adminFullnameInput.value = user.full_name || "";
      adminEmailInput.value = user.email || "";
      adminPasswordInput.value = "";
      adminPasswordInput.required = false;
      adminPasswordLabel.textContent = "Nouveau mot de passe (laisser vide pour conserver)";
      adminRoleSelect.value = user.role || "user";
      adminBacInput.value = user.bac_series || "";
      adminActiveCheckbox.checked = Boolean(user.is_active);
    } else {
      adminFormTitle.textContent = "Nouvel utilisateur";
      adminUserIdInput.value = "";
      adminUserForm.reset();
      adminPasswordInput.required = true;
      adminPasswordLabel.textContent = "Mot de passe";
      adminRoleSelect.value = "user";
      adminActiveCheckbox.checked = true;
    }
    adminFullnameInput.focus();
  }

  function openUsersModal() {
    if (!currentUser || currentUser.role !== "admin") return;
    hideAlert(usersFeedbackEl);
    hideAdminUserForm();
    usersModalEl.classList.remove("hidden");
    if (isMobileViewport()) closeMobileSidebar();
    loadAdminUsers();
  }

  function closeUsersModal() {
    usersModalEl.classList.add("hidden");
  }

  function renderAdminUsersList(users) {
    usersListEl.innerHTML = "";
    if (!users || users.length === 0) {
      usersListEl.innerHTML = '<p class="history-empty">Aucun utilisateur trouvé.</p>';
      return;
    }

    users.forEach((u) => {
      const card = document.createElement("div");
      card.className = "user-row-card";

      const isSelf = currentUser && u.id === currentUser.id;
      const roleClass = u.role === "admin" ? "role-badge" : "role-badge neutral";
      const roleLabel = u.role === "admin" ? "Admin" : "Utilisateur";
      const statusBadge = u.is_active
        ? ""
        : '<span class="role-badge inactive">Désactivé</span>';

      const subParts = [
        u.email,
        u.bac_series ? `Série : ${u.bac_series}` : "",
        `${u.conversation_count || 0} discussion${(u.conversation_count || 0) > 1 ? "s" : ""}`,
      ].filter(Boolean);

      card.innerHTML = `
        <div class="user-row-main">
          <div class="user-avatar-sm" aria-hidden="true">${escapeHtml(getInitials(u.full_name))}</div>
          <div class="user-row-info">
            <div class="user-row-top">
              <span class="user-row-name">${escapeHtml(u.full_name)}</span>
              <span class="${roleClass}">${roleLabel}</span>
              ${statusBadge}
            </div>
            <span class="user-row-sub">${escapeHtml(subParts.join(" · "))}</span>
          </div>
        </div>
      `;

      const actions = document.createElement("div");
      actions.className = "user-row-actions";

      const editBtn = document.createElement("button");
      editBtn.type = "button";
      editBtn.className = "row-btn";
      editBtn.textContent = "Modifier";
      editBtn.addEventListener("click", () => showAdminUserForm(u));
      actions.appendChild(editBtn);

      if (!isSelf) {
        const toggleBtn = document.createElement("button");
        toggleBtn.type = "button";
        toggleBtn.className = "row-btn";
        toggleBtn.textContent = u.is_active ? "Désactiver" : "Activer";
        toggleBtn.addEventListener("click", () => toggleUserActive(u));
        actions.appendChild(toggleBtn);

        const deleteBtn = document.createElement("button");
        deleteBtn.type = "button";
        deleteBtn.className = "row-btn danger";
        deleteBtn.textContent = "Supprimer";
        deleteBtn.addEventListener("click", () => deleteAdminUser(u));
        actions.appendChild(deleteBtn);
      }

      card.appendChild(actions);
      usersListEl.appendChild(card);
    });
  }

  async function loadAdminUsers() {
    usersListEl.innerHTML = `
      <div class="modal-loading">
        <span class="modal-spinner" aria-hidden="true"></span>
        <span>Chargement des utilisateurs…</span>
      </div>
    `;
    const params = new URLSearchParams();
    if (usersSearchInput.value.trim()) params.set("q", usersSearchInput.value.trim());
    if (usersRoleFilter.value) params.set("role", usersRoleFilter.value);
    const qs = params.toString() ? `?${params.toString()}` : "";

    try {
      const res = await fetch(`/api/users${qs}`);
      const data = await res.json();
      if (!res.ok) {
        showAlert(usersFeedbackEl, data.error || "Impossible de charger les utilisateurs.");
        usersListEl.innerHTML = "";
        return;
      }
      renderAdminUsersList(data.users || []);
    } catch (err) {
      showAlert(usersFeedbackEl, `Erreur réseau : ${err.message}`);
      usersListEl.innerHTML = "";
    }
  }

  async function handleAdminUserSubmit(e) {
    e.preventDefault();
    hideAlert(usersFeedbackEl);
    setButtonLoading(adminUserSubmitBtn, true, "Enregistrement…");

    const editingId = adminUserIdInput.value.trim();
    const payload = {
      full_name: adminFullnameInput.value.trim(),
      email: adminEmailInput.value.trim(),
      role: adminRoleSelect.value,
      bac_series: adminBacInput.value.trim(),
      is_active: adminActiveCheckbox.checked,
    };
    if (adminPasswordInput.value) {
      payload.password = adminPasswordInput.value;
    }

    try {
      const url = editingId ? `/api/users/${encodeURIComponent(editingId)}` : "/api/users";
      const method = editingId ? "PATCH" : "POST";
      const res = await fetch(url, {
        method,
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      const data = await res.json();
      if (!res.ok) {
        showAlert(usersFeedbackEl, data.error || "Opération refusée.");
        return;
      }
      hideAdminUserForm();
      showAlert(
        usersFeedbackEl,
        editingId ? "Utilisateur mis à jour." : "Utilisateur créé avec succès.",
        "success"
      );
      if (currentUser && data.user && data.user.id === currentUser.id) {
        currentUser = data.user;
        updateAccountUI();
      }
      await loadAdminUsers();
    } catch (err) {
      showAlert(usersFeedbackEl, `Erreur réseau : ${err.message}`);
    } finally {
      setButtonLoading(adminUserSubmitBtn, false);
    }
  }

  async function toggleUserActive(user) {
    hideAlert(usersFeedbackEl);
    try {
      const res = await fetch(`/api/users/${encodeURIComponent(user.id)}`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ is_active: !user.is_active }),
      });
      const data = await res.json();
      if (!res.ok) {
        showAlert(usersFeedbackEl, data.error || "Action impossible.");
        return;
      }
      await loadAdminUsers();
    } catch (err) {
      showAlert(usersFeedbackEl, `Erreur réseau : ${err.message}`);
    }
  }

  async function deleteAdminUser(user) {
    const confirmed = window.confirm(
      `Supprimer définitivement le compte de ${user.full_name} (${user.email}) ainsi que son historique ?`
    );
    if (!confirmed) return;
    hideAlert(usersFeedbackEl);
    try {
      const res = await fetch(`/api/users/${encodeURIComponent(user.id)}`, {
        method: "DELETE",
      });
      const data = await res.json();
      if (!res.ok) {
        showAlert(usersFeedbackEl, data.error || "Suppression impossible.");
        return;
      }
      showAlert(usersFeedbackEl, "Utilisateur supprimé.", "success");
      await loadAdminUsers();
    } catch (err) {
      showAlert(usersFeedbackEl, `Erreur réseau : ${err.message}`);
    }
  }

  // ---------------------------------------------------------------------------
  // IPES Detail Modal
  // ---------------------------------------------------------------------------

  function closeModal() {
    modalEl.classList.add("hidden");
  }

  async function openIpesModal(ipesId) {
    modalTitle.textContent = "Fiche IPES";
    modalBody.innerHTML = `
      <div class="modal-loading">
        <span class="modal-spinner" aria-hidden="true"></span>
        <span>Récupération des données officielles MINESUP…</span>
      </div>
    `;
    modalEl.classList.remove("hidden");

    try {
      const res = await fetch(`/api/ipes/${encodeURIComponent(ipesId)}`);
      const ip = await res.json();
      if (!res.ok) throw new Error(ip.erreur || "Établissement introuvable");

      modalTitle.textContent = ip.denomination || "Fiche IPES";
      const tels = (ip.contacts?.telephones || []).join(", ") || "Non renseigné";
      const emailsList = ip.contacts?.emails || [];
      const sitesList = ip.contacts?.sites_web || [];
      const emailsHtml = emailsList.length
        ? emailsList
            .map((em) => `<a class="modal-link" href="mailto:${escapeHtml(em)}">${escapeHtml(em)}</a>`)
            .join(", ")
        : "—";
      const sitesHtml = sitesList.length
        ? sitesList
            .map((rawUrl) => {
              const href = safeHttpUrl(rawUrl);
              if (!href) return "";
              const label = rawUrl.replace(/^https?:\/\//i, "").replace(/\/$/, "");
              return `<a class="modal-link" href="${escapeHtml(href)}" target="_blank" rel="noopener noreferrer">${escapeHtml(label)}</a>`;
            })
            .filter(Boolean)
            .join(", ") || "—"
        : "—";
      const refs = ip.references_administratives || {};

      const extraInsights = [
        ip.classement_et_distinctions
          ? `<div><strong>Classement / Positionnement :</strong> ${escapeHtml(ip.classement_et_distinctions)}</div>`
          : "",
        ip.frais_scolarite_indicatifs
          ? `<div><strong>Frais de scolarité indicatifs (FCFA) :</strong> ${escapeHtml(ip.frais_scolarite_indicatifs)}</div>`
          : "",
      ]
        .filter(Boolean)
        .join("");

      let html = `
        <div class="st-fiche-kpis">
          <div>
            <span class="st-fiche-kpi-lbl">Ville</span>
            <span class="st-fiche-kpi-val">${escapeHtml(ip.ville || "—")}</span>
          </div>
          <div>
            <span class="st-fiche-kpi-lbl">Région</span>
            <span class="st-fiche-kpi-val">${escapeHtml(ip.region || "—")}</span>
          </div>
          <div>
            <span class="st-fiche-kpi-lbl">Langues</span>
            <span class="st-fiche-kpi-val">${escapeHtml((ip.langues || []).join(", ") || "—")}</span>
          </div>
          <div>
            <span class="st-fiche-kpi-lbl">Identifiant MINESUP</span>
            <span class="st-fiche-kpi-val mono">${escapeHtml(ip.id)}</span>
          </div>
        </div>
        <div class="st-fiche-panel">
          <div class="st-card-head-line" style="margin-bottom:12px;">
            <span style="font-size:12px;font-weight:500;color:var(--st-on-surface-variant);">Repères &amp; Coordonnées</span>
            <span class="st-mono" style="font-size:12px;color:var(--st-primary);">IPES Agréé MINESUP</span>
          </div>
          <div class="st-fiche-grid-2">
            <div class="st-fiche-tile">
              <span>Localisation</span>
              <strong>${escapeHtml(ip.quartier_adresse || ip.ville || "—")}</strong>
            </div>
            <div class="st-fiche-tile">
              <span>Promoteur</span>
              <strong>${escapeHtml(ip.promoteur || "Non renseigné")}</strong>
            </div>
            <div class="st-fiche-tile">
              <span>Téléphone(s) / BP</span>
              <strong class="st-mono">${escapeHtml(tels)}${ip.contacts?.boite_postale ? ` • BP ${escapeHtml(ip.contacts.boite_postale)}` : ""}</strong>
            </div>
            <div class="st-fiche-tile">
              <span>E-mail(s) &amp; Site web</span>
              <strong>${emailsHtml}${sitesHtml !== "—" ? ` • ${sitesHtml}` : ""}</strong>
            </div>
          </div>
        </div>
        ${extraInsights ? `<div class="meta-refs">${extraInsights}</div>` : ""}
        <div class="meta-refs">
          <div><strong>Accord de création :</strong> ${escapeHtml(refs.accord_creation || "—")}</div>
          <div><strong>Autorisation d'ouverture :</strong> ${escapeHtml(refs.autorisation_ouverture || "—")}</div>
        </div>
        <h4 class="section-subtitle">Formations autorisées (${(ip.formations || []).length})</h4>
      `;

      (ip.formations || []).forEach((f) => {
        const header = [
          f.faculte_ou_ecole,
          (f.diplomes || []).join(" / "),
          f.tutelle_academique ? `Tutelle : ${f.tutelle_academique}` : "",
        ]
          .filter(Boolean)
          .join(" — ");

        html += `<div class="form-card"><span class="form-card-title">${escapeHtml(header)}</span><ul>`;
        (f.filieres || []).forEach((fl) => {
          const specs = (fl.specialites || [])
            .map((s) => (s.options?.length ? `${s.nom} (${s.options.join(", ")})` : s.nom))
            .join(" ; ");
          html += `<li><strong>${escapeHtml(fl.filiere)}</strong>${specs ? ` : ${escapeHtml(specs)}` : ""}</li>`;
        });
        html += `</ul></div>`;
      });

      modalBody.innerHTML = html;
    } catch (err) {
      modalBody.innerHTML = `<div class="message-error">Erreur : ${escapeHtml(err.message)}</div>`;
    }
  }

  // ---------------------------------------------------------------------------
  // Metadata & API Chat
  // ---------------------------------------------------------------------------

  function populateCities(region) {
    const previousCity = filterVille.value;
    filterVille.innerHTML = '<option value="">Toutes les villes</option>';
    const list =
      region && villesParRegion[region]
        ? villesParRegion[region]
        : [...new Set(Object.values(villesParRegion).flat())].sort();

    list.forEach((v) => {
      const opt = document.createElement("option");
      opt.value = v;
      opt.textContent = v;
      filterVille.appendChild(opt);
    });

    if (list.includes(previousCity)) {
      filterVille.value = previousCity;
    } else {
      filterVille.value = "";
    }
  }

  async function loadMetadata() {
    try {
      const res = await fetch("/api/metadata");
      const data = await res.json();
      villesParRegion = data.villes_par_region || {};

      (data.regions || []).forEach((r) => {
        const opt = document.createElement("option");
        opt.value = r;
        opt.textContent = r;
        filterRegion.appendChild(opt);
      });
      populateCities("");

      (data.diplomes || []).forEach((d) => {
        const opt = document.createElement("option");
        opt.value = d;
        opt.textContent = d;
        filterDiplome.appendChild(opt);
      });
    } catch {
      // Métadonnées indisponibles
    }
  }

  function createStreamingAssistantMessage() {
    hideWelcomeState();

    const wrap = document.createElement("article");
    wrap.className = "message assistant";

    const avatar = document.createElement("div");
    avatar.className = "assistant-avatar";
    avatar.setAttribute("aria-hidden", "true");
    avatar.innerHTML = ICON_AVATAR_HTML;

    const contentWrap = document.createElement("div");
    contentWrap.className = "assistant-content";

    const loader = document.createElement("div");
    loader.className = "thinking-loader";
    loader.setAttribute("role", "status");
    loader.setAttribute("aria-live", "polite");
    loader.innerHTML = `
      <span class="thinking-dots" aria-hidden="true">
        <span></span>
        <span></span>
        <span></span>
      </span>
      <span class="thinking-text">${escapeHtml(THINKING_STEPS[0])}</span>
    `;

    const mdBody = document.createElement("div");
    mdBody.className = "markdown-body is-streaming hidden";

    contentWrap.appendChild(loader);
    contentWrap.appendChild(mdBody);
    wrap.appendChild(avatar);
    wrap.appendChild(contentWrap);
    messagesEl.appendChild(wrap);
    scrollToBottom(true);

    const statusTextEl = loader.querySelector(".thinking-text");
    let accumulated = "";
    let renderScheduled = false;
    let hasReceivedText = false;

    function flushRender() {
      renderScheduled = false;
      const shouldScroll = isNearBottom();
      mdBody.innerHTML = renderMarkdown(accumulated);
      if (shouldScroll) scrollToBottom(true);
      updateScrollButton();
    }

    return {
      setStatus(msg) {
        if (!hasReceivedText && statusTextEl && msg) {
          statusTextEl.textContent = msg;
        }
      },
      resetText() {
        accumulated = "";
        mdBody.innerHTML = "";
      },
      appendDelta(delta) {
        if (!delta) return;
        if (!hasReceivedText) {
          hasReceivedText = true;
          loader.remove();
          mdBody.classList.remove("hidden");
        }
        accumulated += delta;
        if (!renderScheduled) {
          renderScheduled = true;
          requestAnimationFrame(flushRender);
        }
      },
      finalize(finalText, sources = []) {
        loader.remove();
        mdBody.classList.remove("hidden", "is-streaming");
        const content = (finalText || accumulated || "").trim();
        const shouldScroll = isNearBottom();
        mdBody.innerHTML = renderMarkdown(content);

        if (sources.length > 0) {
          const sBox = document.createElement("div");
          sBox.className = "sources-box";
          sources.forEach((src) => {
            const isIpes = src.type === "ipes" && src.id;
            const isWeb = src.type === "web" && (src.url || src.subtitle);
            const rawTitle = String(src.title || "Source");
            const label = rawTitle.length > 44 ? `${rawTitle.slice(0, 44)}…` : rawTitle;
            let chip;
            if (isIpes) {
              chip = document.createElement("button");
              chip.type = "button";
              chip.className = "source-chip";
              chip.innerHTML = `${ICON_DOC}<span>${escapeHtml(`Fiche · ${label}`)}</span>`;
              chip.addEventListener("click", () => openIpesModal(src.id));
            } else if (isWeb && safeHttpUrl(src.url || src.subtitle)) {
              const href = safeHttpUrl(src.url || src.subtitle);
              chip = document.createElement("a");
              chip.className = "source-chip";
              chip.href = href;
              chip.target = "_blank";
              chip.rel = "noopener noreferrer";
              chip.style.textDecoration = "none";
              chip.innerHTML = `${ICON_DOC}<span>${escapeHtml(`Web · ${label}`)}</span>`;
            } else {
              chip = document.createElement("span");
              chip.className = "source-chip static-source";
              chip.innerHTML = `${ICON_DOC}<span>${escapeHtml(label)}</span>`;
            }
            chip.title = src.subtitle || rawTitle;
            sBox.appendChild(chip);
          });
          contentWrap.appendChild(sBox);
        }

        if (content) {
          const actions = document.createElement("div");
          actions.className = "message-actions";

          const copyBtn = document.createElement("button");
          copyBtn.type = "button";
          copyBtn.className = "msg-action-btn";
          copyBtn.innerHTML = `${ICON_COPY}<span>Copier</span>`;
          copyBtn.addEventListener("click", async () => {
            try {
              await navigator.clipboard.writeText(content);
              copyBtn.classList.add("copied");
              copyBtn.innerHTML = `${ICON_CHECK}<span>Copié</span>`;
              setTimeout(() => {
                copyBtn.classList.remove("copied");
                copyBtn.innerHTML = `${ICON_COPY}<span>Copier</span>`;
              }, 1800);
            } catch {
              // Clipboard indisponible
            }
          });

          actions.appendChild(copyBtn);

          contentWrap.appendChild(actions);
        }

        if (shouldScroll) scrollToBottom(true);
        updateScrollButton();
      },
      fail(errorMessage) {
        loader.remove();
        mdBody.remove();
        const errBox = document.createElement("div");
        errBox.className = "message-error";
        errBox.textContent = errorMessage;
        contentWrap.appendChild(errBox);
        scrollToBottom(true);
      },
      getText() {
        return accumulated;
      },
      remove() {
        wrap.remove();
      },
    };
  }

  async function sendMessage(rawText) {
    const attachmentToSend = pendingAttachment ? { ...pendingAttachment } : null;
    const text = String(rawText || "").trim();
    if ((!text && !attachmentToSend) || isSending) return;

    const effectiveText =
      text || `Analyse cette pièce jointe (${attachmentToSend.name}) pour m'aider dans mon orientation.`;

    closeSlashMenu();
    clearComposerFeedback();
    lastUserMessage = effectiveText;

    if (isMobileViewport()) {
      closeMobileSidebar();
    }

    isSending = true;
    activeStreamController = new AbortController();
    inputEl.value = "";
    pendingAttachment = null;
    composerFileInput.value = "";
    renderPendingAttachment();
    autoResizeTextarea();
    updateSendButtonState();

    appendUserMessage(effectiveText, {
      attachmentName: attachmentToSend ? attachmentToSend.name : "",
    });
    const streamMsg = createStreamingAssistantMessage();

    const bodyPayload = {
      message: effectiveText,
      filters: {
        region: filterRegion.value,
        ville: filterVille.value,
        diplome: filterDiplome.value,
        langue: filterLangue.value,
      },
      options: {
        web_search: true,
        deep_analysis: true,
      },
    };
    if (attachmentToSend) {
      bodyPayload.attachment = {
        name: attachmentToSend.name,
        content: attachmentToSend.content,
      };
    }
    if (currentUser) {
      if (activeConversationId) bodyPayload.conversation_id = activeConversationId;
    } else if (sessionId) {
      bodyPayload.session_id = sessionId;
    }

    let finished = false;

    try {
      const res = await fetch("/api/chat/stream", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(bodyPayload),
        signal: activeStreamController.signal,
      });

      if (!res.ok) {
        let errMsg = "La requête n'a pas pu aboutir.";
        try {
          const errData = await res.json();
          if (errData.error) errMsg = errData.error;
        } catch {
          // ignore
        }
        streamMsg.fail(errMsg);
        finished = true;
        return;
      }

      if (!res.body || !res.body.getReader) {
        streamMsg.fail("Votre navigateur ne supporte pas le streaming.");
        finished = true;
        return;
      }

      const reader = res.body.getReader();
      const decoder = new TextDecoder("utf-8");
      let buffer = "";

      const handleSseBlock = (block) => {
        const lines = block.split("\n");
        let eventType = "message";
        const dataLines = [];
        for (const line of lines) {
          if (line.startsWith("event:")) {
            eventType = line.slice(6).trim();
          } else if (line.startsWith("data:")) {
            dataLines.push(line.slice(5).trim());
          }
        }
        if (dataLines.length === 0) return;
        let payload;
        try {
          payload = JSON.parse(dataLines.join("\n"));
        } catch {
          return;
        }

        if (eventType === "status" && payload.message) {
          streamMsg.setStatus(payload.message);
        } else if (eventType === "reset") {
          streamMsg.resetText();
        } else if (eventType === "chunk" && payload.delta) {
          streamMsg.appendDelta(payload.delta);
        } else if (eventType === "done") {
          finished = true;
          if (currentUser && payload.conversation_id) {
            activeConversationId = payload.conversation_id;
            loadConversations();
          } else if (payload.session_id) {
            sessionId = payload.session_id;
            localStorage.setItem("orientacm_session", sessionId);
          }
          streamMsg.finalize(payload.reply, payload.sources || []);
        } else if (eventType === "error") {
          finished = true;
          streamMsg.fail(payload.error || "Erreur lors de la génération.");
        }
      };

      while (true) {
        const { value, done } = await reader.read();
        if (done) break;
        buffer += decoder.decode(value, { stream: true }).replace(/\r\n/g, "\n");
        let sepIdx = buffer.indexOf("\n\n");
        while (sepIdx !== -1) {
          const block = buffer.slice(0, sepIdx).trim();
          buffer = buffer.slice(sepIdx + 2);
          if (block) handleSseBlock(block);
          sepIdx = buffer.indexOf("\n\n");
        }
      }

      if (!finished) {
        const partial = streamMsg.getText();
        if (partial) {
          streamMsg.finalize(partial, []);
        } else {
          streamMsg.fail("La connexion s'est interrompue avant la réponse.");
        }
      }
    } catch (err) {
      if (err && err.name === "AbortError") {
        const partial = streamMsg.getText();
        if (partial) {
          streamMsg.finalize(partial, []);
        } else {
          streamMsg.remove();
        }
      } else {
        streamMsg.fail(`Erreur réseau : ${err.message}`);
      }
    } finally {
      activeStreamController = null;
      isSending = false;
      updateSendButtonState();
      if (!isMobileViewport()) {
        inputEl.focus();
      }
    }
  }

  async function startNewConversation() {
    if (isSending) return;

    if (isMobileViewport()) {
      closeMobileSidebar();
    }

    if (currentUser) {
      activeConversationId = null;
      renderConversationsList(conversationsCache);
    } else if (sessionId) {
      try {
        await fetch("/api/chat/reset", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ session_id: sessionId }),
        });
      } catch {
        // Ignore
      }
      sessionId = "";
      localStorage.removeItem("orientacm_session");
    }

    messagesEl.innerHTML = "";
    showWelcomeState();
    scrollBottomBtn.classList.add("hidden");
    inputEl.focus();
  }

  // ---------------------------------------------------------------------------
  // Event Bindings
  // ---------------------------------------------------------------------------

  sidebarOpenBtn.addEventListener("click", toggleSidebar);
  sidebarCloseBtn.addEventListener("click", toggleSidebar);
  sidebarBackdrop.addEventListener("click", closeMobileSidebar);
  filterTriggerBtn?.addEventListener("click", openFiltersPanel);

  window.addEventListener("resize", () => {
    if (isMobileViewport()) {
      appShell.classList.remove("sidebar-collapsed");
    } else {
      closeMobileSidebar();
    }
    updateScrollButton();
  });

  // Filters
  filterRegion.addEventListener("change", () => {
    populateCities(filterRegion.value);
    renderActiveFilters();
  });
  filterVille.addEventListener("change", renderActiveFilters);
  filterDiplome.addEventListener("change", renderActiveFilters);
  filterLangue.addEventListener("change", renderActiveFilters);
  clearFiltersBtn.addEventListener("click", clearAllFilters);

  // Prompts & Reset
  document.querySelectorAll(".prompt-item").forEach((btn) => {
    btn.addEventListener("click", () => {
      if (btn.dataset.q) {
        sendMessage(btn.dataset.q);
      }
    });
  });
  resetChatBtn.addEventListener("click", startNewConversation);
  topbarResetBtn.addEventListener("click", startNewConversation);

  // Chat Scroll & Input
  chatScrollEl.addEventListener("scroll", updateScrollButton, { passive: true });
  scrollBottomBtn.addEventListener("click", () => scrollToBottom(true));

  inputEl.addEventListener("input", () => {
    autoResizeTextarea();
    updateSendButtonState();
    syncSlashMenuFromInput();
  });

  inputEl.addEventListener("keydown", (e) => {
    if (slashMenuOpen && filteredSlashCommands.length > 0) {
      if (e.key === "ArrowDown") {
        e.preventDefault();
        slashActiveIndex = (slashActiveIndex + 1) % filteredSlashCommands.length;
        renderSlashMenu(inputEl.value.startsWith("/") ? inputEl.value : "");
        return;
      }
      if (e.key === "ArrowUp") {
        e.preventDefault();
        slashActiveIndex = (slashActiveIndex - 1 + filteredSlashCommands.length) % filteredSlashCommands.length;
        renderSlashMenu(inputEl.value.startsWith("/") ? inputEl.value : "");
        return;
      }
      if (e.key === "Enter" || e.key === "Tab") {
        e.preventDefault();
        applySlashCommand(filteredSlashCommands[slashActiveIndex]);
        return;
      }
      if (e.key === "Escape") {
        e.preventDefault();
        closeSlashMenu();
        return;
      }
    }

    if (e.key === "ArrowUp" && !inputEl.value.trim() && lastUserMessage && !isSending) {
      e.preventDefault();
      inputEl.value = lastUserMessage;
      autoResizeTextarea();
      updateSendButtonState();
      inputEl.setSelectionRange(inputEl.value.length, inputEl.value.length);
      return;
    }

    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      if (!isSending && (inputEl.value.trim() || pendingAttachment)) {
        sendMessage(inputEl.value);
      }
    }
  });

  attachFileBtn.addEventListener("click", () => {
    if (isSending) return;
    composerFileInput.click();
  });

  composerFileInput.addEventListener("change", () => {
    const file = composerFileInput.files && composerFileInput.files[0];
    if (file) handleSelectedFile(file);
  });

  formEl.addEventListener("dragover", (e) => {
    e.preventDefault();
    formEl.classList.add("is-dragover");
  });

  formEl.addEventListener("dragleave", (e) => {
    if (!formEl.contains(e.relatedTarget)) {
      formEl.classList.remove("is-dragover");
    }
  });

  formEl.addEventListener("drop", (e) => {
    e.preventDefault();
    formEl.classList.remove("is-dragover");
    if (isSending) return;
    const file = e.dataTransfer && e.dataTransfer.files && e.dataTransfer.files[0];
    if (file) handleSelectedFile(file);
  });

  templatesToggleBtn.addEventListener("click", () => {
    if (slashMenuOpen) {
      closeSlashMenu();
    } else {
      slashActiveIndex = 0;
      renderSlashMenu("");
      inputEl.focus();
    }
  });

  clearInputBtn.addEventListener("click", () => {
    inputEl.value = "";
    closeSlashMenu();
    autoResizeTextarea();
    updateSendButtonState();
    inputEl.focus();
  });

  document.addEventListener("click", (e) => {
    if (slashMenuOpen && !slashMenuEl.contains(e.target) && !templatesToggleBtn.contains(e.target)) {
      closeSlashMenu();
    }
  });

  formEl.addEventListener("submit", (e) => {
    e.preventDefault();
    if (isSending && activeStreamController) {
      activeStreamController.abort();
      return;
    }
    sendMessage(inputEl.value);
  });

  // Auth & Profile
  guestLoginBtn.addEventListener("click", () => openAuthModal("login"));
  guestRegisterBtn.addEventListener("click", () => openAuthModal("register"));
  sidebarLoginBtn.addEventListener("click", () => openAuthModal("login"));
  topbarLoginBtn.addEventListener("click", () => openAuthModal("login"));
  tabLoginBtn.addEventListener("click", () => setAuthMode("login"));
  tabRegisterBtn.addEventListener("click", () => setAuthMode("register"));
  authFormEl.addEventListener("submit", handleAuthSubmit);
  authModalClose.addEventListener("click", closeAuthModal);
  authModalEl.addEventListener("click", (e) => {
    if (e.target === authModalEl) closeAuthModal();
  });

  openProfileBtn.addEventListener("click", () => {
    if (typeof window.ScoGuideSwitchView === "function") {
      window.ScoGuideSwitchView("profile");
    } else {
      openProfileModal();
    }
  });
  profileModalClose.addEventListener("click", closeProfileModal);
  profileModalEl.addEventListener("click", (e) => {
    if (e.target === profileModalEl) closeProfileModal();
  });
  profileFormEl.addEventListener("submit", handleProfileSubmit);
  logoutBtn.addEventListener("click", handleLogout);

  // History Search
  historySearchInput.addEventListener("input", () => {
    window.clearTimeout(historySearchTimer);
    historySearchTimer = window.setTimeout(() => {
      loadConversations(historySearchInput.value.trim());
    }, 220);
  });

  // Admin Dashboard (page dédiée /administration/)
  function openAdminDashboard() {
    if (typeof window.ScoGuideSwitchView === "function") {
      window.ScoGuideSwitchView("admin");
    } else {
      openUsersModal();
    }
  }
  openUsersBtn.addEventListener("click", openAdminDashboard);
  topbarUsersBtn.addEventListener("click", openAdminDashboard);
  usersModalClose.addEventListener("click", closeUsersModal);
  usersModalEl.addEventListener("click", (e) => {
    if (e.target === usersModalEl) closeUsersModal();
  });
  toggleUserFormBtn.addEventListener("click", () => {
    if (adminUserForm.classList.contains("hidden")) {
      showAdminUserForm(null);
    } else {
      hideAdminUserForm();
    }
  });
  cancelUserFormBtn.addEventListener("click", hideAdminUserForm);
  adminUserForm.addEventListener("submit", handleAdminUserSubmit);
  usersSearchInput.addEventListener("input", () => {
    window.clearTimeout(usersSearchTimer);
    usersSearchTimer = window.setTimeout(loadAdminUsers, 220);
  });
  usersRoleFilter.addEventListener("change", loadAdminUsers);

  // IPES Modal
  modalCloseBtn.addEventListener("click", closeModal);
  modalEl.addEventListener("click", (e) => {
    if (e.target === modalEl) closeModal();
  });

  // Escape closes modals / slash menu / mobile drawer ; Ctrl+K focuses composer
  document.addEventListener("keydown", (e) => {
    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") {
      e.preventDefault();
      inputEl.focus();
      return;
    }
    if (e.key !== "Escape") return;
    if (slashMenuOpen) {
      closeSlashMenu();
    } else if (!modalEl.classList.contains("hidden")) {
      closeModal();
    } else if (!authModalEl.classList.contains("hidden")) {
      closeAuthModal();
    } else if (!profileModalEl.classList.contains("hidden")) {
      closeProfileModal();
    } else if (!usersModalEl.classList.contains("hidden")) {
      closeUsersModal();
    } else if (appShell.classList.contains("sidebar-open")) {
      closeMobileSidebar();
    }
  });

  // Initialisation
  loadMetadata();
  loadCurrentUser();
  renderActiveFilters();
  updateSendButtonState();

  // Pont propre pour le Dashboard ScoGuide & les modules annexes
  window.ScoGuideApp = {
    openAuthModal(mode = "login") {
      openAuthModal(mode);
    },
    openChatWithPrompt(promptText) {
      if (typeof window.ScoGuideSwitchView === "function") {
        window.ScoGuideSwitchView("chat");
      }
      if (promptText && !isSending) {
        sendMessage(promptText);
      } else if (promptText) {
        inputEl.value = promptText;
        autoResizeTextarea();
        updateSendButtonState();
        inputEl.focus();
      }
    },
    openIpesModal(ipesId) {
      if (ipesId) openIpesModal(ipesId);
    },
    getCurrentUser() {
      return currentUser;
    },
    updateCurrentUser(user) {
      if (!user) return;
      currentUser = user;
      updateAccountUI();
    },
    async logout() {
      await handleLogout();
    },
  };
})();
