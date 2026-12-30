
document.addEventListener("DOMContentLoaded", () => {
    const tbody = document.getElementById("stock-rows");
    const rowTemplate = document.getElementById("row-template");
    const newButton = document.getElementById("new-row");
    const applyAllButton = document.getElementById("apply-all");
    const discardAllButton = document.getElementById("discard-all");

    const modal = document.getElementById("reason-modal");
    const reasonInput = document.getElementById("reason-input");
    const reasonError = document.getElementById("reason-error");
    const confirmButton = document.getElementById("confirm-reason");
    const cancelButton = document.getElementById("cancel-reason");

    const postForm = document.getElementById("stock-post-form");
    const actionInput = document.getElementById("post-action");
    const payloadInput = document.getElementById("post-payload");
    const reasonPostInput = document.getElementById("post-reason");

    let pendingAction = null;

    function getRows() {
        return [...tbody.querySelectorAll("tr[data-existing]")];
    }

    function readRow(row) {
        return {
            id: row.dataset.id || null,
            product: row.querySelector(".product").value,
            location: row.querySelector(".location").value,
            quantity: row.querySelector(".quantity").value,
            unit: row.querySelector(".unit").value
        };
    }

    function takeSnapshot(row) {
        row.dataset.original = JSON.stringify(readRow(row));
        row.dataset.dirty = "false";
        row.classList.remove("is-dirty");
        row.querySelector(".status").textContent =
            row.dataset.existing === "true" ? "Saved" : "New";

        row.querySelector(".apply-row").disabled = true;
        updateToolbar();
    }

    function isDirty(row) {
        return row.dataset.dirty === "true";
    }

    function updateToolbar() {
        const dirtyRows = getRows().filter(isDirty);
        applyAllButton.disabled = dirtyRows.length === 0;
        discardAllButton.disabled = dirtyRows.length === 0;
    }

    function markDirty(row) {
        const original = row.dataset.original
            ? JSON.parse(row.dataset.original)
            : null;

        const current = readRow(row);
        const changed = !original ||
            ["product", "location", "quantity", "unit"].some(
                key => String(current[key] ?? "") !==
                       String(original[key] ?? "")
            );

        row.dataset.dirty = changed ? "true" : "false";
        row.classList.toggle("is-dirty", changed);

        row.querySelector(".status").textContent = changed
            ? "Unsaved changes"
            : (row.dataset.existing === "true" ? "Saved" : "New");

        row.querySelector(".apply-row").disabled = !changed;
        updateToolbar();
    }

    function bindRow(row) {
        row.querySelectorAll(".cell").forEach(input => {
            input.addEventListener("input", () => markDirty(row));
            input.addEventListener("change", () => markDirty(row));
        });

        row.querySelector(".apply-row").addEventListener("click", () => {
            if (!isDirty(row)) return;
            openReasonModal({
                action: "apply",
                payload: readRow(row)
            });
        });

        row.querySelector(".discard-row").addEventListener("click", () => {
            if (row.dataset.existing !== "true") {
                row.remove();
                updateEmptyState();
                updateToolbar();
                return;
            }

            const original = JSON.parse(row.dataset.original);

            ["product", "location", "quantity", "unit"].forEach(key => {
                row.querySelector("." + key).value = original[key] ?? "";
            });

            takeSnapshot(row);
        });

        row.querySelector(".delete-row").addEventListener("click", () => {
            if (row.dataset.existing !== "true") {
                row.remove();
                updateEmptyState();
                updateToolbar();
                return;
            }

            openReasonModal({
                action: "delete",
                payload: { id: row.dataset.id }
            });
        });
    }

    function updateEmptyState() {
        const emptyRow = document.getElementById("empty-row");
        if (emptyRow && getRows().length > 0) {
            emptyRow.remove();
        }
    }

    function addNewRow() {
        updateEmptyState();

        const row = rowTemplate.content.firstElementChild.cloneNode(true);
        row.dataset.existing = "false";
        row.dataset.dirty = "true";
        row.classList.add("is-new", "is-dirty");

        row.querySelector(".status").textContent = "New row";
        row.querySelector(".apply-row").disabled = false;
        row.querySelector(".delete-row").disabled = true;

        tbody.appendChild(row);
        bindRow(row);
        updateToolbar();

        row.querySelector(".product").focus();
    }

    function openReasonModal(request) {
        pendingAction = request;
        reasonInput.value = "";
        reasonError.hidden = true;
        modal.classList.add("open");
        modal.setAttribute("aria-hidden", "false");
        reasonInput.focus();
    }

    function closeReasonModal() {
        modal.classList.remove("open");
        modal.setAttribute("aria-hidden", "true");
        pendingAction = null;
    }

    function submitRequest(action, payload, reason) {
        actionInput.value = action;
        payloadInput.value = JSON.stringify(payload);
        reasonPostInput.value = reason;
        postForm.requestSubmit();
    }

    newButton.addEventListener("click", addNewRow);

    applyAllButton.addEventListener("click", () => {
        const dirtyRows = getRows()
            .filter(isDirty)
            .map(readRow);

        if (dirtyRows.length) {
            openReasonModal({
                action: "apply_all",
                payload: dirtyRows
            });
        }
    });

    discardAllButton.addEventListener("click", () => {
        // Reload from database to discard all browser-only changes.
        window.location.reload();
    });

    cancelButton.addEventListener("click", closeReasonModal);

    modal.addEventListener("click", event => {
        if (event.target === modal) closeReasonModal();
    });

    confirmButton.addEventListener("click", () => {
        const reason = reasonInput.value.trim();

        if (!reason) {
            reasonError.hidden = false;
            reasonInput.focus();
            return;
        }

        if (!pendingAction) return;

        const request = pendingAction;
        closeReasonModal();
        submitRequest(request.action, request.payload, reason);
    });

    getRows().forEach(row => {
        bindRow(row);
        takeSnapshot(row);
    });

    updateToolbar();
});
