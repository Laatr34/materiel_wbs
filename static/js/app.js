/**
 * RoboStock — Logique frontend (Vanilla JS)
 * Gère : chargement/recherche de l'inventaire, CRUD via fetch(),
 * upload d'image avec aperçu et drag & drop, exports PDF/Excel.
 */

(() => {
  "use strict";

  // ------------------------------------------------------------------
  // Références DOM
  // ------------------------------------------------------------------
  const grid = document.getElementById("grid");
  const emptyState = document.getElementById("emptyState");
  const countLabel = document.getElementById("countLabel");
  const searchInput = document.getElementById("searchInput");
  const typeFilter = document.getElementById("typeFilter");

  const modalOverlay = document.getElementById("modalOverlay");
  const modalTitle = document.getElementById("modalTitle");
  const materielForm = document.getElementById("materielForm");
  const formErrors = document.getElementById("formErrors");

  const materielIdInput = document.getElementById("materielId");
  const referenceInput = document.getElementById("reference");
  const nomInput = document.getElementById("nom");
  const typeInput = document.getElementById("type");
  const descriptionInput = document.getElementById("description");
  const quantiteInput = document.getElementById("quantite");
  const typeSuggestions = document.getElementById("typeSuggestions");

  const dropzone = document.getElementById("dropzone");
  const dropzonePlaceholder = document.getElementById("dropzonePlaceholder");
  const imageInput = document.getElementById("imageInput");
  const imagePreview = document.getElementById("imagePreview");
  const imageUrlInput = document.getElementById("imageUrlInput");
  const removeImageBtn = document.getElementById("removeImageBtn");

  const detailOverlay = document.getElementById("detailOverlay");
  const detailContent = document.getElementById("detailContent");

  const confirmOverlay = document.getElementById("confirmOverlay");
  const toastContainer = document.getElementById("toastContainer");

  let currentItems = [];
  let pendingDeleteId = null;
  let imageWasRemoved = false;

  // ------------------------------------------------------------------
  // Utilitaires
  // ------------------------------------------------------------------
  const ALLOWED_IMAGE_EXTENSIONS = ["png", "jpg", "jpeg", "gif", "webp", "bmp"];

  function escapeHtml(str) {
    if (str === null || str === undefined) return "";
    return String(str)
      .replace(/&/g, "&amp;").replace(/</g, "&lt;")
      .replace(/>/g, "&gt;").replace(/"/g, "&quot;");
  }

  function showToast(message, type = "success") {
    const toast = document.createElement("div");
    toast.className = `toast toast--${type}`;
    toast.textContent = message;
    toastContainer.appendChild(toast);
    setTimeout(() => {
      toast.style.opacity = "0";
      toast.style.transition = "opacity 0.25s ease";
      setTimeout(() => toast.remove(), 260);
    }, 3200);
  }

  async function apiFetch(url, options = {}) {
    const res = await fetch(url, options);
    let payload;
    try {
      payload = await res.json();
    } catch (e) {
      throw new Error("Réponse invalide du serveur.");
    }
    if (!res.ok || payload.success === false) {
      const err = new Error(payload.error || (payload.errors && payload.errors.join(" ")) || "Une erreur est survenue.");
      err.details = payload;
      throw err;
    }
    return payload;
  }

  // ------------------------------------------------------------------
  // Chargement / affichage de la liste
  // ------------------------------------------------------------------

  async function loadInventory() {
    const q = searchInput.value.trim();
    const type = typeFilter.value;
    const params = new URLSearchParams();
    if (q) params.set("q", q);
    if (type) params.set("type", type);

    try {
      const payload = await apiFetch(`/api/materiel?${params.toString()}`);
      currentItems = payload.data;
      renderGrid(currentItems);
      renderTypeFilter(payload.types);
      countLabel.textContent = `${payload.count} élément${payload.count > 1 ? "s" : ""} dans l'inventaire`;
    } catch (err) {
      showToast(err.message, "error");
      countLabel.textContent = "Impossible de charger l'inventaire.";
    }
  }

  function renderTypeFilter(types) {
    const currentValue = typeFilter.value;
    typeFilter.innerHTML = '<option value="">Tous les types</option>';
    types.forEach((t) => {
      const opt = document.createElement("option");
      opt.value = t;
      opt.textContent = t;
      typeFilter.appendChild(opt);
    });
    if (types.includes(currentValue)) typeFilter.value = currentValue;

    typeSuggestions.innerHTML = "";
    types.forEach((t) => {
      const opt = document.createElement("option");
      opt.value = t;
      typeSuggestions.appendChild(opt);
    });
  }

  function renderGrid(items) {
    grid.innerHTML = "";
    if (!items.length) {
      emptyState.hidden = false;
      return;
    }
    emptyState.hidden = true;

    const frag = document.createDocumentFragment();
    items.forEach((item) => frag.appendChild(buildCard(item)));
    grid.appendChild(frag);
  }

  function buildCard(item) {
    const card = document.createElement("article");
    card.className = "card";
    card.dataset.id = item.id;

    const thumbHtml = item.thumbnail_url
      ? `<img src="${escapeHtml(item.thumbnail_url)}" alt="${escapeHtml(item.nom)}" loading="lazy">`
      : `<div class="card__thumb-placeholder">
           <svg width="40" height="40" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.4">
             <rect x="3" y="3" width="18" height="18" rx="2"/><circle cx="8.5" cy="8.5" r="1.5"/><path d="M21 15l-5-5L5 21"/>
           </svg>
         </div>`;

    card.innerHTML = `
      <div class="card__thumb">
        ${thumbHtml}
        <span class="card__type-badge">${escapeHtml(item.type)}</span>
      </div>
      <div class="card__body">
        <div class="card__nom">${escapeHtml(item.nom)}</div>
        <span class="card__ref">${escapeHtml(item.reference)}</span>
        <div class="card__desc">${escapeHtml(item.description || "Aucune description.")}</div>
      </div>
      <div class="card__actions">
        <button type="button" class="card__view" title="Voir les détails">
          <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M1 12s4-8 11-8 11 8 11 8-4 8-11 8-11-8-11-8z"/><circle cx="12" cy="12" r="3"/></svg>
        </button>
        <button type="button" class="card__edit" title="Modifier">
          <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M12 20h9"/><path d="M16.5 3.5a2.12 2.12 0 0 1 3 3L7 19l-4 1 1-4L16.5 3.5z"/></svg>
        </button>
        <button type="button" class="card__delete" title="Supprimer">
          <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><polyline points="3 6 5 6 21 6"/><path d="M19 6l-1 14a2 2 0 0 1-2 2H8a2 2 0 0 1-2-2L5 6"/><path d="M10 11v6"/><path d="M14 11v6"/></svg>
        </button>
      </div>
    `;

    card.querySelector(".card__thumb").addEventListener("click", () => openDetail(item.id));
    card.querySelector(".card__nom").addEventListener("click", () => openDetail(item.id));
    card.querySelector(".card__view").addEventListener("click", () => openDetail(item.id));
    card.querySelector(".card__edit").addEventListener("click", (e) => { e.stopPropagation(); openEditForm(item.id); });
    card.querySelector(".card__delete").addEventListener("click", (e) => { e.stopPropagation(); requestDelete(item.id); });

    return card;
  }

  // ------------------------------------------------------------------
  // Modale formulaire (ajout / édition)
  // ------------------------------------------------------------------

  function resetForm() {
    materielForm.reset();
    materielIdInput.value = "";
    referenceInput.value = "";
    referenceInput.placeholder = "Ex. ROB-001";
    if (quantiteInput) quantiteInput.value = "0";
    imagePreview.hidden = true;
    imagePreview.src = "";
    dropzonePlaceholder.hidden = false;
    removeImageBtn.hidden = true;
    formErrors.hidden = true;
    formErrors.innerHTML = "";
    imageWasRemoved = false;
    imageInput.value = "";
    imageUrlInput.value = "";
  }

  async function openAddForm() {
    resetForm();
    modalTitle.textContent = "Ajouter un matériel";
    document.getElementById("submitBtn").textContent = "Enregistrer";
    try {
      const payload = await apiFetch("/api/materiel/next-reference");
      referenceInput.value = payload.reference;
    } catch (e) {
      referenceInput.value = "";
    }
    openModal(modalOverlay);
    setTimeout(() => nomInput.focus(), 60);
  }

  function openEditForm(id) {
    const item = currentItems.find((i) => i.id === id);
    if (!item) return;
    resetForm();
    modalTitle.textContent = "Modifier le matériel";
    document.getElementById("submitBtn").textContent = "Enregistrer les modifications";

    materielIdInput.value = item.id;
    referenceInput.value = item.reference;
    nomInput.value = item.nom;
    typeInput.value = item.type;
    descriptionInput.value = item.description || "";
    if (quantiteInput) quantiteInput.value = (item.quantite !== undefined && item.quantite !== null) ? item.quantite : "0";

    if (item.image_url) {
      if (/^https?:\/\//i.test(item.image_url)) {
        imageUrlInput.value = item.image_url;
        previewExternalUrl(item.image_url);
      } else {
        imagePreview.src = item.image_url;
        imagePreview.hidden = false;
        dropzonePlaceholder.hidden = true;
        removeImageBtn.hidden = false;
      }
    }

    openModal(modalOverlay);
  }

  function openModal(overlay) {
    overlay.hidden = false;
    document.body.style.overflow = "hidden";
  }
  function closeModal(overlay) {
    overlay.hidden = true;
    document.body.style.overflow = "";
  }

  document.getElementById("addBtn").addEventListener("click", openAddForm);
  document.getElementById("emptyAddBtn").addEventListener("click", openAddForm);
  document.getElementById("modalClose").addEventListener("click", () => closeModal(modalOverlay));
  document.getElementById("cancelBtn").addEventListener("click", () => closeModal(modalOverlay));
  modalOverlay.addEventListener("click", (e) => { if (e.target === modalOverlay) closeModal(modalOverlay); });

  // --- Gestion de l'image (clic + drag & drop) ---

  dropzone.addEventListener("click", () => imageInput.click());
  dropzone.addEventListener("keydown", (e) => {
    if (e.key === "Enter" || e.key === " ") { e.preventDefault(); imageInput.click(); }
  });

  imageInput.addEventListener("change", () => {
    if (imageInput.files && imageInput.files[0]) previewImage(imageInput.files[0]);
  });

  imageUrlInput.addEventListener("input", () => {
    const url = imageUrlInput.value.trim();
    if (url) {
      imageInput.value = "";
      // check extension quickly before attempting to load
      try {
        const parsed = new URL(url);
        const path = parsed.pathname || "";
        const ext = (path.split(".").pop() || "").toLowerCase();
        if (ext && !ALLOWED_IMAGE_EXTENSIONS.includes(ext)) {
          showToast("Extension d'image non supportée côté client.", "error");
          clearPreview();
          return;
        }
      } catch (e) {
        // invalid URL format; let previewExternalUrl handle onerror
      }
      imageInput.value = "";
      previewExternalUrl(url);
    } else if (!imageInput.files.length) {
      clearPreview();
    }
  });

  ["dragover", "dragenter"].forEach((evt) =>
    dropzone.addEventListener(evt, (e) => { e.preventDefault(); dropzone.classList.add("is-dragover"); })
  );
  ["dragleave", "dragend"].forEach((evt) =>
    dropzone.addEventListener(evt, () => dropzone.classList.remove("is-dragover"))
  );
  dropzone.addEventListener("drop", (e) => {
    e.preventDefault();
    dropzone.classList.remove("is-dragover");
    const file = e.dataTransfer.files[0];
    if (file) {
      imageInput.files = e.dataTransfer.files;
      previewImage(file);
    }
  });

  function clearPreview() {
    imagePreview.hidden = true;
    imagePreview.src = "";
    dropzonePlaceholder.hidden = false;
    removeImageBtn.hidden = true;
  }

  function previewExternalUrl(url) {
    if (!url) {
      clearPreview();
      return;
    }

    imagePreview.onload = () => {
      imagePreview.hidden = false;
      dropzonePlaceholder.hidden = true;
      removeImageBtn.hidden = false;
      imageWasRemoved = false;
    };
    imagePreview.onerror = () => {
      clearPreview();
      showToast("Impossible d'afficher cette URL d'image.", "error");
    };
    imagePreview.src = url;
  }

  function previewImage(file) {
    if (!file.type.startsWith("image/")) {
      showToast("Le fichier sélectionné n'est pas une image valide.", "error");
      return;
    }
    imageUrlInput.value = "";
    const reader = new FileReader();
    reader.onload = (e) => {
      imagePreview.src = e.target.result;
      imagePreview.hidden = false;
      dropzonePlaceholder.hidden = true;
      removeImageBtn.hidden = false;
      imageWasRemoved = false;
    };
    reader.readAsDataURL(file);
  }

  removeImageBtn.addEventListener("click", () => {
    imageInput.value = "";
    imageUrlInput.value = "";
    clearPreview();
    imageWasRemoved = true;
  });

  // --- Soumission du formulaire ---

  materielForm.addEventListener("submit", async (e) => {
    e.preventDefault();
    formErrors.hidden = true;
    formErrors.innerHTML = "";

    const id = materielIdInput.value;
    const formData = new FormData();
    formData.append("reference", referenceInput.value.trim());
    formData.append("nom", nomInput.value.trim());
    formData.append("type", typeInput.value.trim());
    formData.append("description", descriptionInput.value.trim());
    if (quantiteInput) formData.append("quantite", String(Number(quantiteInput.value || 0)));
    if (imageInput.files && imageInput.files[0]) {
      formData.append("image", imageInput.files[0]);
    } else if (imageUrlInput.value.trim()) {
      formData.append("image_url", imageUrlInput.value.trim());
    }
    if (imageWasRemoved) {
      formData.append("remove_image", "1");
    }

    const submitBtn = document.getElementById("submitBtn");
    submitBtn.disabled = true;
    const originalLabel = submitBtn.textContent;
    submitBtn.textContent = "Enregistrement…";

    try {
      const url = id ? `/api/materiel/${id}` : "/api/materiel";
      const method = id ? "PUT" : "POST";
      // client-side validation: if image_url present, ensure extension allowed
      const urlVal = (formData.get("image_url") || "").trim();
      if (urlVal) {
        try {
          const parsed = new URL(urlVal);
          const path = parsed.pathname || "";
          const ext = (path.split(".").pop() || "").toLowerCase();
          if (ext && !ALLOWED_IMAGE_EXTENSIONS.includes(ext)) {
            throw new Error("Extension d'image non supportée.");
          }
        } catch (e) {
          throw new Error("URL d'image invalide ou extension non supportée côté client.");
        }
      }

      await apiFetch(url, { method, body: formData });
      showToast(id ? "Matériel mis à jour avec succès." : "Matériel ajouté à l'inventaire.");
      closeModal(modalOverlay);
      loadInventory();
    } catch (err) {
      const errors = (err.details && err.details.errors) || [err.message];
      formErrors.innerHTML = `<ul>${errors.map((m) => `<li>${escapeHtml(m)}</li>`).join("")}</ul>`;
      formErrors.hidden = false;
    } finally {
      submitBtn.disabled = false;
      submitBtn.textContent = originalLabel;
    }
  });

  // ------------------------------------------------------------------
  // Modale détails
  // ------------------------------------------------------------------

  function openDetail(id) {
    const item = currentItems.find((i) => i.id === id);
    if (!item) return;

    const imageBlock = item.image_url
      ? `<img class="detail__image" src="${escapeHtml(item.image_url)}" alt="${escapeHtml(item.nom)}">`
      : `<div class="detail__image-placeholder">
           <svg width="48" height="48" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.4"><rect x="3" y="3" width="18" height="18" rx="2"/><circle cx="8.5" cy="8.5" r="1.5"/><path d="M21 15l-5-5L5 21"/></svg>
         </div>`;

    detailContent.innerHTML = `
      ${imageBlock}
      <div class="detail__body">
        <span class="detail__type">${escapeHtml(item.type)}</span>
        <h2 class="detail__nom">${escapeHtml(item.nom)}</h2>
        <div class="detail__ref">${escapeHtml(item.reference)}</div>
        <div class="detail__label">Description</div>
        <div class="detail__desc">${escapeHtml(item.description || "Aucune description renseignée.")}</div>
        <div class="detail__label">Quantité</div>
        <div class="detail__desc">${escapeHtml(String(item.quantite !== undefined ? item.quantite : 0))}</div>
        <div class="detail__meta">Créé le ${escapeHtml(formatDate(item.date_creation))} · Modifié le ${escapeHtml(formatDate(item.date_modification))}</div>
        <div class="detail__actions">
          <button class="btn btn--primary" id="detailEditBtn">Modifier</button>
          <a class="btn btn--ghost" href="/api/materiel/${item.id}/pdf" target="_blank" rel="noopener">Fiche PDF</a>
          <button class="btn btn--danger" id="detailDeleteBtn">Supprimer</button>
        </div>
      </div>
    `;

    detailContent.querySelector("#detailEditBtn").addEventListener("click", () => {
      closeModal(detailOverlay);
      openEditForm(item.id);
    });
    detailContent.querySelector("#detailDeleteBtn").addEventListener("click", () => {
      closeModal(detailOverlay);
      requestDelete(item.id);
    });

    openModal(detailOverlay);
  }

  function formatDate(str) {
    if (!str) return "—";
    try {
      const d = new Date(str.replace(" ", "T") + "Z");
      return d.toLocaleDateString("fr-FR", { day: "2-digit", month: "2-digit", year: "numeric" });
    } catch (e) { return str; }
  }

  document.getElementById("detailClose").addEventListener("click", () => closeModal(detailOverlay));
  detailOverlay.addEventListener("click", (e) => { if (e.target === detailOverlay) closeModal(detailOverlay); });

  // ------------------------------------------------------------------
  // Suppression
  // ------------------------------------------------------------------

  function requestDelete(id) {
    pendingDeleteId = id;
    openModal(confirmOverlay);
  }

  document.getElementById("confirmCancel").addEventListener("click", () => {
    pendingDeleteId = null;
    closeModal(confirmOverlay);
  });

  document.getElementById("confirmDelete").addEventListener("click", async () => {
    if (!pendingDeleteId) return;
    try {
      await apiFetch(`/api/materiel/${pendingDeleteId}`, { method: "DELETE" });
      showToast("Matériel supprimé, image archivée.");
      closeModal(confirmOverlay);
      loadInventory();
    } catch (err) {
      showToast(err.message, "error");
    } finally {
      pendingDeleteId = null;
    }
  });

  // ------------------------------------------------------------------
  // Recherche / filtre / exports
  // ------------------------------------------------------------------

  let searchDebounce;
  searchInput.addEventListener("input", () => {
    clearTimeout(searchDebounce);
    searchDebounce = setTimeout(loadInventory, 280);
  });
  typeFilter.addEventListener("change", loadInventory);

  document.getElementById("exportPdfBtn").addEventListener("click", () => {
    window.open("/api/export/pdf", "_blank");
  });
  document.getElementById("exportExcelBtn").addEventListener("click", () => {
    window.open("/api/export/excel", "_blank");
  });

  // Fermeture des modales avec Echap
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape") {
      if (!modalOverlay.hidden) closeModal(modalOverlay);
      if (!detailOverlay.hidden) closeModal(detailOverlay);
      if (!confirmOverlay.hidden) closeModal(confirmOverlay);
    }
  });

  // ------------------------------------------------------------------
  // Initialisation
  // ------------------------------------------------------------------
  loadInventory();
})();
