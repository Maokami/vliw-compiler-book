(() => {
  const tools = document.querySelector("#reader-tools");
  const controls = tools?.querySelector(".reader-compose");
  const article = tools?.closest("article");
  const heading = article?.querySelector("h1[data-passage]");
  if (!tools || !controls || !heading || !tools.dataset.intakeEndpoint || !tools.dataset.intakeSitekey) return;
  const toolsEl = tools;
  const headingEl = heading;
  const chapter = toolsEl.dataset.chapter || "";
  const repo = toolsEl.dataset.repo || "";
  const intakeEndpoint = toolsEl.dataset.intakeEndpoint;
  const intakeSitekey = toolsEl.dataset.intakeSitekey;
  const revision = document.querySelector('meta[name="book-source-commit"]')?.content || "";
  const chapterURL = new URL(location.pathname, location.origin);
  const receiptTtlMs = 30 * 24 * 60 * 60 * 1e3;
  const dialog = document.createElement("dialog");
  dialog.className = "reader-intake";
  dialog.setAttribute("aria-labelledby", "intake-title");
  dialog.innerHTML = `<form>
    <h2 id="intake-title"></h2>
    <label><span data-copy="language"></span>
      <select name="language"><option value="ko" lang="ko">한국어</option><option value="en" lang="en">English</option></select>
    </label>
    <p><a class="intake-location" target="_blank" rel="noopener"></a></p>
    <blockquote hidden></blockquote>
    <label><span data-copy="subject"></span><input name="subject" required maxlength="120"></label>
    <label><span class="intake-prompt"></span><textarea name="message" required rows="5" maxlength="4000"></textarea></label>
    <label class="intake-consent"><input type="checkbox" name="consent"><span data-copy="consent"></span></label>
    <div class="intake-challenge"></div>
    <div class="composer-progress" hidden aria-hidden="true"></div>
    <p class="intake-status" role="status"></p>
    <p class="composer-busy-close" role="alert" hidden></p>
    <div class="composer-close-guard" role="group" hidden>
      <strong class="composer-guard-title"></strong>
      <div class="composer-guard-actions">
        <button type="button" class="continue-draft" data-copy="keepWriting"></button>
        <button type="button" class="save-close-draft" data-copy="saveClose"></button>
        <button type="button" class="discard-draft" data-copy="discardClose"></button>
      </div>
    </div>
    <footer><button type="button" class="intake-close" data-copy="close"></button><button type="submit"></button></footer>
  </form>`;
  document.body.append(dialog);
  controls.hidden = false;
  toolsEl.dataset.intakeReady = "true";
  const resumeBox = document.createElement("div");
  resumeBox.className = "reader-draft-resume";
  controls.after(resumeBox);
  const strings = {
    question: ["질문하기", "Ask a question"],
    correction: ["수정 제안", "Suggest a correction"],
    language: ["작성 언어", "Form language"],
    subject: ["제목 (120자 이내)", "Title (up to 120 characters)"],
    questionPrompt: ["무엇이 궁금한가요?", "What would you like to ask?"],
    correctionPrompt: ["무엇을 어떻게 고치면 좋을까요?", "What would you change, and why?"],
    location: ["인용한 원문 열기", "Open the cited passage"],
    consent: [
      "작성한 내용, 인용문, 원문 링크가 교재 봇 이름으로 공개 GitHub 이슈에 게시됩니다. 개인정보는 넣지 마세요.",
      "Publish your feedback, quote, and passage link as a public GitHub issue under the textbook bot’s name. Leave out personal information."
    ],
    close: ["닫기", "Close"],
    send: ["의견 보내기", "Submit feedback"],
    recheck: ["이 접수 다시 확인", "Check this submission again"],
    checking: ["접수 확인 중…", "Checking submission…"],
    pending: ["접수 결과를 확인하지 못했습니다. 이 접수를 다시 확인해 주세요.", "The result is unknown. Check this submission again to avoid a duplicate."],
    offline: ["오프라인입니다. 이번 요청은 전송되지 않았습니다.", "You are offline. This request was not sent."],
    storage: ["재확인에 필요한 초안을 이 탭에 저장할 수 없어 이번 요청은 전송되지 않았습니다.", "This tab could not save the draft for a safe retry. This request was not sent."],
    challenge: ["제출 확인을 사용할 수 없습니다. 작성 창을 닫았다가 다시 열어 주세요.", "Verification is unavailable. Close and reopen the form to try again."],
    declined: ["전송되지 않았습니다. 초안을 보존했습니다. 제출 확인 후 다시 시도해 주세요.", "Nothing was sent. Your draft is saved. Verify and try again."],
    limit: ["접수 한도에 도달했습니다. 나중에 다시 시도해 주세요.", "The submission limit was reached. Try again later."],
    stale: ["전송되지 않았습니다. 장을 새로고침해 원문 위치를 갱신해 주세요.", "Nothing was sent. Reload the chapter to update the passage location."],
    reviewed: ["이전 초안은 전송되지 않았습니다. 현재 원문을 확인한 뒤 제출해 주세요.", "The earlier draft was not sent. Review the current passage before submitting."],
    received: ["의견을 접수했습니다. 공개 이슈 ", "Feedback received. Public issue "],
    busyClose: ["접수 확인 중에는 창을 닫을 수 없습니다. 잠시만 기다려 주세요.", "Please wait while the submission is being verified."],
    guardUnsent: ["아직 전송하지 않은 작성 내용이 있습니다.", "You have unsent feedback in progress."],
    guardPending: ["이전 전송의 접수 여부가 아직 확인되지 않았습니다. 지우면 중복 게시 위험을 막는 재확인 정보가 사라집니다.", "The previous submission result is unconfirmed. Discarding removes the duplicate-safe retry token."],
    keepWriting: ["계속 작성하기", "Keep writing"],
    saveClose: ["임시 저장하고 닫기", "Save draft & close"],
    discardClose: ["내용 지우고 닫기", "Discard & close"],
    draftSaveFailed: [
      "브라우저 저장소에 초안을 영구 저장하지 못해 창을 닫지 않았습니다. 작성한 내용을 복사해 두세요.",
      "Could not save the draft to browser storage, so the form remained open. Copy your text before closing."
    ]
  };
  const form = dialog.querySelector("form");
  const subject = form.elements.namedItem("subject");
  const message = form.elements.namedItem("message");
  const consent = form.elements.namedItem("consent");
  const language = form.elements.namedItem("language");
  const submit = form.querySelector('[type="submit"]');
  const closeBtn = form.querySelector(".intake-close");
  const status = form.querySelector(".intake-status");
  const progressBar = form.querySelector(".composer-progress");
  const busyCloseMsg = form.querySelector(".composer-busy-close");
  const closeGuard = form.querySelector(".composer-close-guard");
  const guardTitle = form.querySelector(".composer-guard-title");
  const keepWritingBtn = form.querySelector(".continue-draft");
  const saveCloseBtn = form.querySelector(".save-close-draft");
  const discardBtn = form.querySelector(".discard-draft");
  const quoteBox = form.querySelector("blockquote");
  const passageLink = form.querySelector(".intake-location");
  const challenge = form.querySelector(".intake-challenge");
  let mode = "question";
  let anchor = "";
  let quote = "";
  let selected = { anchor: "", quote: "" };
  let focusOrigin = null;
  let attempt;
  let notice = "";
  let receipt;
  let busy = false;
  let stale = false;
  let guardOpen = false;
  let busyCloseWarned = false;
  let token = "";
  let widget;
  let challengeLoader;
  let challengeGeneration = 0;
  const key = (m = mode) => "vliw-feedback:" + chapter + ":" + m;
  const savedDraftKey = (m = mode) => "vliw-composer-draft:" + chapter + ":" + m;
  const t = (name) => strings[name][language.value === "en" ? 1 : 0];
  function save() {
    try {
      const payload = JSON.stringify({
        subject: subject.value,
        message: message.value,
        language: language.value,
        revision,
        anchor,
        quote,
        attempt,
        stale
      });
      sessionStorage.setItem(key(), payload);
      try {
        if (localStorage.getItem(savedDraftKey()) !== null) {
          localStorage.setItem(savedDraftKey(), payload);
        }
      } catch {
      }
      return true;
    } catch {
      return false;
    }
  }
  function saveExplicitDraft() {
    try {
      localStorage.setItem(savedDraftKey(), JSON.stringify({
        subject: subject.value,
        message: message.value,
        language: language.value,
        revision,
        anchor,
        quote,
        attempt,
        stale
      }));
      return true;
    } catch {
      return false;
    }
  }
  function clearExplicitDraft(m = mode) {
    try {
      localStorage.removeItem(savedDraftKey(m));
    } catch {
    }
  }
  function readDraftFor(m) {
    try {
      const sRaw = sessionStorage.getItem(key(m));
      if (sRaw) return JSON.parse(sRaw);
    } catch {
    }
    try {
      const lRaw = localStorage.getItem(savedDraftKey(m));
      if (lRaw) return JSON.parse(lRaw);
    } catch {
    }
    return void 0;
  }
  function renderDraftResumes() {
    resumeBox.replaceChildren();
    for (const m of ["question", "correction"]) {
      let explicit = null;
      try {
        const raw = localStorage.getItem(savedDraftKey(m));
        if (raw) explicit = JSON.parse(raw);
      } catch {
      }
      if (!explicit || !explicit.subject?.trim() && !explicit.message?.trim() && !explicit.attempt) continue;
      const btn = document.createElement("button");
      btn.type = "button";
      const labelPrefix = m === "question" ? "임시 저장한 질문 이어 쓰기" : "임시 저장한 수정 제안 이어 쓰기";
      const titlePreview = (explicit.attempt?.title || explicit.subject || explicit.attempt?.text || explicit.message || "").trim().slice(0, 42);
      btn.textContent = titlePreview ? `${labelPrefix}: ${titlePreview}` : labelPrefix;
      btn.addEventListener("click", () => open({ mode: m }));
      resumeBox.append(btn);
    }
  }
  renderDraftResumes();
  function storeLocalReceipt(reply, sent) {
    const now = Date.now();
    const prefix = "vliw-receipt:";
    try {
      for (let i = localStorage.length - 1; i >= 0; i--) {
        const k = localStorage.key(i);
        if (!k || !k.startsWith(prefix)) continue;
        try {
          const parsed = JSON.parse(localStorage.getItem(k) || "null");
          if (!parsed || typeof parsed.createdAt !== "number" || now - parsed.createdAt > receiptTtlMs) {
            localStorage.removeItem(k);
          }
        } catch {
          localStorage.removeItem(k);
        }
      }
      const record = {
        number: reply.number,
        url: reply.url,
        mode: sent.mode,
        chapter: sent.chapter,
        anchor: sent.anchor,
        title: sent.title,
        quote: sent.quote,
        createdAt: now
      };
      localStorage.setItem(`${prefix}${chapter}:${reply.number}`, JSON.stringify(record));
      toolsEl.dispatchEvent(new CustomEvent("feedback-receipt-stored", { detail: record }));
    } catch {
    }
  }
  function hasUnsentWork() {
    if (receipt) return false;
    return Boolean(attempt || subject.value.trim() || message.value.trim());
  }
  function draw() {
    dialog.lang = language.value;
    for (const node of form.querySelectorAll("[data-copy]")) {
      const copyKey = node.dataset.copy;
      if (copyKey && copyKey in strings) node.textContent = t(copyKey);
    }
    dialog.querySelector("h2").textContent = t(mode);
    form.querySelector(".intake-prompt").textContent = t(mode + "Prompt");
    const passage = new URL(chapterURL);
    passage.hash = attempt?.anchor || anchor;
    passageLink.href = passage.href;
    passageLink.textContent = t("location");
    quoteBox.textContent = attempt?.quote ?? quote;
    quoteBox.hidden = !quoteBox.textContent;
    subject.disabled = message.disabled = Boolean(attempt || busy || receipt);
    language.disabled = Boolean(busy);
    consent.disabled = Boolean(busy || receipt);
    submit.disabled = Boolean(busy || receipt || stale || !token || !consent.checked || !subject.value.trim() || !message.value.trim());
    submit.classList.toggle("is-pending", busy);
    submit.textContent = t(attempt ? "recheck" : "send");
    progressBar.hidden = !busy;
    busyCloseMsg.hidden = !(busy && busyCloseWarned);
    busyCloseMsg.textContent = busy && busyCloseWarned ? t("busyClose") : "";
    closeGuard.hidden = !guardOpen || busy || Boolean(receipt);
    guardTitle.textContent = t(attempt ? "guardPending" : "guardUnsent");
    if (receipt) {
      const link = document.createElement("a");
      link.href = receipt.url;
      link.textContent = "#" + receipt.number;
      status.replaceChildren(t("received"), link);
    } else {
      status.textContent = notice ? t(notice) : "";
    }
  }
  function loadChallenge() {
    if (window.turnstile) return Promise.resolve();
    return challengeLoader ??= new Promise((resolve, reject) => {
      const script = document.createElement("script");
      script.src = "https://challenges.cloudflare.com/turnstile/v0/api.js?render=explicit";
      script.onload = () => resolve();
      script.onerror = () => {
        script.remove();
        reject(new Error());
      };
      document.head.append(script);
    });
  }
  async function prepareChallenge() {
    const generation = ++challengeGeneration;
    token = "";
    draw();
    try {
      if (widget !== void 0 && window.turnstile) {
        window.turnstile.remove(widget);
        widget = void 0;
      }
      await loadChallenge();
      if (!dialog.open || generation !== challengeGeneration || !window.turnstile) return;
      widget = window.turnstile.render(challenge, {
        sitekey: intakeSitekey,
        action: "vliw-feedback",
        language: language.value,
        size: "compact",
        callback: (value) => {
          token = value;
          draw();
        },
        "expired-callback": () => {
          token = "";
          draw();
        },
        "error-callback": () => {
          token = "";
          notice ||= "challenge";
          draw();
        }
      });
    } catch {
      challengeLoader = void 0;
      if (dialog.open && generation === challengeGeneration) {
        notice ||= "challenge";
        draw();
      }
    }
  }
  function open(detail) {
    if (dialog.open) return;
    mode = detail.mode;
    selected = { anchor: detail.anchor || headingEl.id, quote: detail.quote || "" };
    focusOrigin = document.activeElement instanceof HTMLElement ? document.activeElement : null;
    const draft = readDraftFor(mode);
    attempt = draft?.attempt;
    stale = Boolean(draft?.stale && draft.revision === revision);
    if (attempt) {
      anchor = attempt.anchor;
      quote = attempt.quote;
    } else if (!detail.anchor && draft?.revision === revision && draft.anchor) {
      anchor = draft.anchor;
      quote = draft.quote || "";
    } else {
      anchor = selected.anchor;
      quote = selected.quote;
    }
    subject.value = attempt?.title ?? (draft?.subject || "");
    message.value = attempt?.text ?? (draft?.message || "");
    language.value = (attempt?.language ?? draft?.language) === "en" ? "en" : "ko";
    consent.checked = Boolean(attempt);
    receipt = void 0;
    guardOpen = false;
    busyCloseWarned = false;
    notice = attempt ? "pending" : stale ? "stale" : draft && draft.revision !== revision ? "reviewed" : "";
    dialog.showModal();
    void prepareChallenge();
    (subject.disabled ? language : subject).focus();
  }
  function requestClose() {
    if (busy) {
      busyCloseWarned = true;
      draw();
      return;
    }
    if (hasUnsentWork()) {
      guardOpen = true;
      draw();
      keepWritingBtn.focus({ preventScroll: true });
      return;
    }
    guardOpen = false;
    dialog.close();
  }
  keepWritingBtn.addEventListener("click", () => {
    guardOpen = false;
    draw();
    (subject.disabled ? submit : subject.value.trim() ? message : subject).focus({ preventScroll: true });
  });
  saveCloseBtn.addEventListener("click", () => {
    save();
    if (!saveExplicitDraft()) {
      guardOpen = false;
      notice = "draftSaveFailed";
      draw();
      return;
    }
    renderDraftResumes();
    guardOpen = false;
    dialog.close();
  });
  discardBtn.addEventListener("click", () => {
    attempt = void 0;
    subject.value = "";
    message.value = "";
    consent.checked = false;
    try {
      sessionStorage.removeItem(key());
    } catch {
    }
    clearExplicitDraft();
    renderDraftResumes();
    guardOpen = false;
    dialog.close();
  });
  async function send(event) {
    event.preventDefault();
    if (submit.disabled || busy) return;
    guardOpen = false;
    busyCloseWarned = false;
    const retry = Boolean(attempt);
    if (!navigator.onLine) {
      notice = retry ? "pending" : "offline";
      draw();
      return;
    }
    const currentAttempt = attempt ?? {
      id: crypto.randomUUID(),
      mode,
      language: language.value === "en" ? "en" : "ko",
      chapter,
      anchor,
      revision,
      quote,
      title: subject.value.trim(),
      text: message.value.trim(),
      consent: true
    };
    attempt = currentAttempt;
    if (!save()) {
      if (!retry) attempt = void 0;
      notice = retry ? "pending" : "storage";
      draw();
      return;
    }
    const challengeToken = token;
    token = "";
    busy = true;
    notice = "checking";
    draw();
    try {
      const response = await fetch(intakeEndpoint, {
        method: "POST",
        credentials: "omit",
        redirect: "error",
        headers: { "Content-Type": "application/json" },
        signal: AbortSignal.timeout(22e3),
        body: JSON.stringify({ ...currentAttempt, token: challengeToken, retry })
      });
      const reply = await response.json();
      if (response.ok && reply.status === "received" && typeof reply.number === "number" && Number.isSafeInteger(reply.number) && reply.number > 0 && reply.url === repo + "/issues/" + reply.number) {
        receipt = { status: "received", number: reply.number, url: reply.url };
        storeLocalReceipt(receipt, currentAttempt);
        attempt = void 0;
        try {
          sessionStorage.removeItem(key());
        } catch {
        }
        clearExplicitDraft();
        renderDraftResumes();
        if (mode === "question") toolsEl.dispatchEvent(new Event("feedback-question-received"));
      } else if (response.status === 422 && reply.status === "not_sent" && reply.reason === "location") {
        stale = currentAttempt.revision === revision;
        attempt = void 0;
        if (!stale) ({ anchor, quote } = selected);
        notice = stale ? "stale" : "reviewed";
        consent.checked = false;
        save();
      } else if (!retry && !response.ok && ["not_sent", "blocked"].includes(reply.status || "")) {
        attempt = void 0;
        notice = response.status === 429 ? "limit" : "declined";
        save();
      } else {
        notice = "pending";
      }
    } catch {
      notice = "pending";
    } finally {
      busy = false;
      busyCloseWarned = false;
      draw();
      if (widget !== void 0 && !receipt && !stale && window.turnstile) window.turnstile.reset(widget);
    }
  }
  form.addEventListener("submit", (e) => {
    void send(e);
  });
  form.addEventListener("input", () => {
    if (guardOpen) guardOpen = false;
    if (!receipt) save();
    draw();
  });
  language.addEventListener("change", () => {
    if (!receipt && !stale) void prepareChallenge();
  });
  closeBtn.onclick = requestClose;
  dialog.addEventListener("cancel", (event) => {
    event.preventDefault();
    requestClose();
  });
  dialog.addEventListener("close", () => {
    guardOpen = false;
    busyCloseWarned = false;
    if (!dialog.open) focusOrigin?.focus({ preventScroll: true });
  });
  controls.addEventListener("click", (event) => {
    const btn = event.target?.closest("[data-compose]");
    const m = btn?.dataset.compose;
    if (m === "question" || m === "correction") open({ mode: m });
  });
  toolsEl.addEventListener("compose", (event) => {
    const detail = event.detail;
    if (detail) open(detail);
  });
})();
