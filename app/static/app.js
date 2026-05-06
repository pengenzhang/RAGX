// ===== State =====
const conversation = [];      // { role, text, meta[], citations[] }
let selectedDocIds = new Set();

// ===== DOM refs =====
const uploadForm = document.getElementById("upload-form");
const askForm = document.getElementById("ask-form");
const uploadMessage = document.getElementById("upload-message");
const documentsEl = document.getElementById("documents");
const refreshButton = document.getElementById("refresh-docs");
const questionInput = document.getElementById("question");
const askBtn = document.getElementById("ask-btn");
const conversationEl = document.getElementById("conversation");
const modeRadios = document.querySelectorAll('input[name="mode"]');

// ===== Mode helpers =====
function getCurrentMode() {
  for (const radio of modeRadios) {
    if (radio.checked) return radio.value;
  }
  return "all";
}

function getSelectedDocIds() {
  const mode = getCurrentMode();
  if (mode === "all") return [];
  return Array.from(selectedDocIds);
}

// ===== Documents =====
async function fetchDocuments() {
  const response = await fetch("/api/v1/documents");
  const data = await response.json();
  renderDocuments(data.items || []);
}

function renderDocuments(items) {
  const mode = getCurrentMode();

  if (!items.length) {
    documentsEl.innerHTML = "<p class='hint'>还没有上传文档。</p>";
    return;
  }

  // Clear removed docs from selection
  const ids = new Set(items.map((d) => d.doc_id));
  for (const id of selectedDocIds) {
    if (!ids.has(id)) selectedDocIds.delete(id);
  }

  documentsEl.innerHTML = items
    .map((item) => {
      const checked = selectedDocIds.has(item.doc_id) ? "checked" : "";
      const showCheckbox = mode !== "all";
      return `
        <div class="document-card" data-doc-id="${item.doc_id}">
          ${showCheckbox ? `<input type="checkbox" class="doc-checkbox" ${checked} />` : ""}
          <div class="doc-info">
            <div class="doc-name">${item.file_name}</div>
            <div class="doc-meta">${item.status} | ${item.page_count}页 | ${item.chunk_count} chunks | ${item.source_type}</div>
          </div>
        </div>
      `;
    })
    .join("");

  // Wire events
  for (const card of documentsEl.querySelectorAll(".document-card")) {
    const docId = card.dataset.docId;

    if (mode === "single") {
      // Click card = select this one only
      card.addEventListener("click", (e) => {
        if (e.target.type === "checkbox") return;
        selectedDocIds.clear();
        selectedDocIds.add(docId);
        renderDocuments(items);
        questionInput.focus();
      });
    } else if (mode === "multi") {
      const cb = card.querySelector(".doc-checkbox");
      cb.addEventListener("change", () => {
        if (cb.checked) {
          selectedDocIds.add(docId);
        } else {
          selectedDocIds.delete(docId);
        }
      });
      card.addEventListener("click", (e) => {
        if (e.target === cb) return;
        cb.checked = !cb.checked;
        cb.dispatchEvent(new Event("change"));
      });
    }
  }
}

// ===== Conversation =====
function addMessage(role, text, meta = [], citations = []) {
  conversation.push({ role, text, meta, citations });
  renderConversation();
}

function renderConversation() {
  conversationEl.innerHTML = conversation
    .map((msg) => {
      const isUser = msg.role === "user";
      const metaHtml = msg.meta.length
        ? `<div class="meta">${msg.meta.filter((m) => m.label).map((m) => `<span class="tag ${m.cls || ""}">${m.label}</span>`).join("")} ${msg.meta.filter((m) => m.text).map((m) => m.text).join(" | ")}</div>`
        : "";
      const citationsHtml = msg.citations.length
        ? `<div class="citations">${msg.citations.map((c) => `
            <div class="citation-item">
              <div class="cite-header">${c.page ? `第 ${c.page} 页` : ""} ${c.section_title ? `· ${c.section_title}` : ""} ${c.fileName ? `· ${c.fileName}` : ""}</div>
              <div class="cite-text">${c.text}</div>
              <div class="cite-score">score=${c.score}</div>
            </div>
          `).join("")}</div>`
        : "";

      return `<div class="message ${isUser ? "user" : "assistant"}">
        <div class="bubble">${msg.text}</div>
        ${metaHtml}
        ${citationsHtml}
      </div>`;
    })
    .join("");

  // Auto scroll to bottom
  conversationEl.scrollTop = conversationEl.scrollHeight;
}

// ===== API calls =====
async function askQuestion() {
  const question = questionInput.value.trim();
  if (!question) return;

  const mode = getCurrentMode();
  const docIds = getSelectedDocIds();

  // Validate single mode
  if (mode === "single" && docIds.length === 0) {
    addMessage("assistant", "请在左侧文档列表中选择一个文档（单文档模式）。", [{ label: "提示", cls: "refused" }]);
    return;
  }
  if (mode === "multi" && docIds.length === 0) {
    addMessage("assistant", "请在左侧文档列表中勾选至少一个文档（多文档模式）。", [{ label: "提示", cls: "refused" }]);
    return;
  }

  // Add user message
  addMessage("user", question);
  questionInput.value = "";
  askBtn.disabled = true;
  askBtn.textContent = "思考中...";

  try {
    const response = await fetch("/api/v1/qa/ask", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ mode, doc_ids: docIds, question }),
    });

    const data = await response.json();

    if (!response.ok) {
      addMessage("assistant", data.detail || "问答失败", [{ label: "错误", cls: "refused" }]);
      return;
    }

    const meta = [];
    if (data.refused) {
      meta.push({ label: "拒答", cls: "refused" });
    } else {
      meta.push({ label: data.answer_mode === "fallback" ? "本地回退" : "已回答", cls: data.answer_mode });
    }
    const metaTexts = [`confidence=${data.confidence}`];
    if (data.refusal_reason) metaTexts.push(`reason=${data.refusal_reason}`);
    if (data.answer_note) metaTexts.push(data.answer_note);
    meta.push({ text: metaTexts.join(" | ") });

    const citations = (data.refused ? [] : data.citations || []).map((c) => ({
      page: c.page,
      text: c.text,
      fileName: c.file_name,
      sectionTitle: c.section_title,
      score: c.score,
    }));

    addMessage("assistant", data.answer, meta, citations);
  } catch (err) {
    addMessage("assistant", "网络错误，请检查服务是否正常运行。", [{ label: "错误", cls: "refused" }]);
  } finally {
    askBtn.disabled = false;
    askBtn.textContent = "发送";
  }
}

// ===== Event Listeners =====

// Upload
uploadForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  const fileInput = document.getElementById("pdf-file");
  const file = fileInput.files[0];
  if (!file) return;

  const formData = new FormData();
  formData.append("file", file);
  uploadMessage.textContent = "正在上传并建立索引，请稍候...";

  const response = await fetch("/api/v1/documents/upload", { method: "POST", body: formData });
  const data = await response.json();

  if (!response.ok) {
    uploadMessage.textContent = data.detail || "上传失败";
    return;
  }

  uploadMessage.textContent = `上传成功：${data.file_name}`;
  fileInput.value = "";
  await fetchDocuments();
});

// Ask
askForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  await askQuestion();
});

// Ctrl+Enter / Cmd+Enter to send
questionInput.addEventListener("keydown", (e) => {
  if ((e.ctrlKey || e.metaKey) && e.key === "Enter") {
    e.preventDefault();
    askForm.dispatchEvent(new Event("submit"));
  }
});

// Mode change → re-render docs to show/hide checkboxes
for (const radio of modeRadios) {
  radio.addEventListener("change", () => {
    if (!radio.checked) return;
    // Clear selections when switching modes
    selectedDocIds.clear();
    fetchDocuments();
  });
}

// Refresh
refreshButton.addEventListener("click", fetchDocuments);

// Init
fetchDocuments();
