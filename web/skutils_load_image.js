import { app } from "../../scripts/app.js";
import { api } from "../../scripts/api.js";
import { ComfyWidgets } from "../../scripts/widgets.js";

/**
 * Skutils Load Image – preview, resolution readout and local file picker
 *
 * The node's `source` widget is read-only: it is set by the "Choose image…"
 * button (or restored from a saved workflow) and never typed by the user.
 *
 * "Choose image…" button:
 *  - Opens the browser file picker. The picked file is displayed instantly
 *    from a local object URL (with its resolution/megapixel readout).
 *  - The bytes are uploaded through ComfyUI's existing /upload/image route
 *    into temp/skutils_load_image/ (type=temp; the path itself is never sent
 *    from the browser). ComfyUI clears its temp folder on exit, so no copies
 *    accumulate in the persistent input folder.
 *  - `source` is set to the picked file's name (e.g. "photo.png"); the
 *    backend resolves a bare picked name inside temp/skutils_load_image/.
 *    Explicit temp:<subfolder>/<name> and legacy input:<subfolder>/<name>
 *    references are also supported and restored on workflow load via
 *    ComfyUI's existing /view route.
 * No custom HTTP route is added; the node only reads inside ComfyUI's own
 * temp/input directories. Typed paths and URLs are not supported.
 *
 * Backend UI output (when the node executes):
 *  - ui.images: a JPEG preview saved in ComfyUI's temp directory, rendered
 *    by ComfyUI below the node in both the canvas and Vue node renderers.
 *  - ui.skutils_load_image: [{ width, height, megapixels, text }], shown in
 *    a read-only, non-serialised "resolution" widget (e.g.
 *    "2048 × 1536 · 3.15 MP").
 */

const NODE_CLASS = "SkutilsLoadImage";
const INFO_KEY = "skutils_load_image";
const INFO_WIDGET = "resolution";
const CHOOSE_WIDGET = "choose_image";
const CHOOSE_LABEL = "Choose image…";
const INFO_LABEL = "resolution";
const FILE_INPUT_ID = "skutils-load-image-file-picker";
const UPLOAD_SUBFOLDER = "skutils_load_image";
const INPUT_PREFIX = "input:";
const TEMP_PREFIX = "temp:";
const ACCEPTED_EXTENSIONS = /\.(png|jpe?g|jpe|jfif|webp|bmp|gif|tiff?|ico)$/i;
const ACCEPT =
    "image/png,image/jpeg,image/webp,image/bmp,image/gif,image/tiff," +
    "image/x-icon,.png,.jpg,.jpeg,.jpe,.jfif,.webp,.bmp,.gif,.tif,.tiff,.ico";

/** Per-node record of a live preview object URL. */
const livePreviews = new WeakMap();

/** Cached node output store (resolved lazily through the Vue app's Pinia). */
let cachedNodeOutputStore = null;

/* ------------------------------------------------------------------------- *
 * Resolution readout
 * ------------------------------------------------------------------------- */

function infoText(info) {
    if (info == null) return "";
    if (typeof info === "string") return info;
    if (typeof info.text === "string" && info.text.length) return info.text;
    const width = Number(info.width);
    const height = Number(info.height);
    if (
        !Number.isFinite(width) ||
        !Number.isFinite(height) ||
        width <= 0 ||
        height <= 0
    ) {
        return "";
    }
    const megapixels = (width * height) / 1_000_000;
    return `${width} × ${height} · ${megapixels.toFixed(2)} MP`;
}

function findInfoWidget(node) {
    return node.widgets?.find((widget) => widget.__skutilsLoadImageInfo) ?? null;
}

function createInfoWidget(node) {
    const widget = ComfyWidgets["STRING"](
        node,
        INFO_WIDGET,
        ["STRING", { default: "" }],
        app
    ).widget;
    widget.__skutilsLoadImageInfo = true;
    widget.label = INFO_LABEL;
    // Display only: keep it out of widgets_values and the API prompt on every
    // frontend (different versions check different flags).
    widget.serialize = false;
    widget.options = { ...widget.options, serialize: false, read_only: true };
    if (widget.inputEl) {
        widget.inputEl.readOnly = true;
        widget.inputEl.style.opacity = 0.6;
    }
    // Canvas renderers open an edit prompt on click; swallow the pointer so
    // the read-only caption cannot be edited there.
    widget.onPointerDown = () => true;
    widget.mouse = () => true;
    return widget;
}

function updateInfo(node, payload) {
    const entry = Array.isArray(payload) ? payload[0] : payload;
    const text = infoText(entry);
    if (!text) return; // nothing to show -> keep what is shown

    let widget = findInfoWidget(node);
    const created = !widget;
    if (!widget) widget = createInfoWidget(node);
    widget.value = text;

    if (created) {
        requestAnimationFrame(() => {
            const size = node.computeSize?.();
            if (size && node.size) {
                if (size[0] < node.size[0]) size[0] = node.size[0];
                if (size[1] < node.size[1]) size[1] = node.size[1];
                node.onResize?.(size);
            }
            app.graph?.setDirtyCanvas(true, false);
        });
    }
    refreshCanvas(node);
}

/** Set the readout text directly; empty string clears an existing widget. */
function setInfoText(node, text) {
    if (text) {
        updateInfo(node, text);
        return;
    }
    const widget = findInfoWidget(node);
    if (widget) widget.value = "";
    refreshCanvas(node);
}

/* ------------------------------------------------------------------------- *
 * Node preview store access (both canvas and Vue renderers)
 * ------------------------------------------------------------------------- */

function findPinia() {
    try {
        const roots = [
            document.getElementById("vue-app"),
            document.getElementById("app"),
        ];
        for (const root of roots) {
            const pinia = root?.__vue_app__?.config?.globalProperties?.$pinia;
            if (pinia) return pinia;
        }

        const first = document.body?.firstElementChild;
        const firstPinia =
            first?.__vue_app__?.config?.globalProperties?.$pinia;
        if (firstPinia) return firstPinia;

        const queue = document.body ? [document.body] : [];
        for (let seen = 0; queue.length && seen < 4000; seen++) {
            const element = queue.shift();
            const pinia =
                element?.__vue_app__?.config?.globalProperties?.$pinia;
            if (pinia) return pinia;
            for (const child of element.children) queue.push(child);
        }
    } catch {
        // Fall through to the legacy renderer path (node.imgs).
    }
    return null;
}

function findNodeOutputStore() {
    if (cachedNodeOutputStore) return cachedNodeOutputStore;
    try {
        const pinia = findPinia();
        const store = pinia?._s?.get?.("nodeOutput");
        if (
            store &&
            typeof store.setNodePreviewsByNodeId === "function"
        ) {
            cachedNodeOutputStore = store;
            return store;
        }
    } catch {
        // Ignore and fall back below.
    }
    return null;
}

function refreshCanvas(node) {
    node.setDirtyCanvas?.(true, true);
    app.graph?.setDirtyCanvas(true, false);
}

/**
 * Show a preview generated in the browser (object URL) or served by /view
 * (remote URL). The node output store drives both the canvas preview
 * (canvas renderer) and LivePreview (Vue renderer); older frontends without
 * that store fall back to node.imgs.
 */
function showLivePreview(node, url, imageElement, isObjectUrl) {
    const state = livePreviews.get(node) ?? {
        objectUrl: null,
        storeManaged: false,
    };
    livePreviews.set(node, state);

    // Release a previous blob URL that the store is not managing.
    if (state.objectUrl && state.objectUrl !== url && !state.storeManaged) {
        URL.revokeObjectURL(state.objectUrl);
    }

    const store = findNodeOutputStore();
    if (store) {
        // Drop a previous executed output so only this preview is shown (the
        // Vue renderer renders outputs and live previews separately).
        store.removeNodeOutputsForNode?.(node);
        // The store retains/revokes blob URLs when previews are replaced or
        // cleared; remote URLs are ignored by its ref-counting.
        store.setNodePreviewsByNodeId(node.id, [url]);
        state.objectUrl = isObjectUrl ? url : null;
        state.storeManaged = true;
    } else {
        state.objectUrl = isObjectUrl ? url : null;
        state.storeManaged = false;
        if (imageElement) {
            node.imgs = [imageElement];
            node.imageIndex = 0;
        }
    }
    refreshCanvas(node);
}

function clearLivePreview(node) {
    const state = livePreviews.get(node);
    const store = findNodeOutputStore();
    if (store) {
        store.setNodePreviewsByNodeId(node.id, []);
    }
    if (state?.objectUrl && (!store || !state.storeManaged)) {
        URL.revokeObjectURL(state.objectUrl);
    }
    if (state) state.objectUrl = null;
    if (!store) node.imgs = undefined;
    refreshCanvas(node);
}

/** Drop the live preview from the store so executed outputs take over. */
function clearStorePreview(node) {
    const store = findNodeOutputStore();
    if (!store) return;
    store.setNodePreviewsByNodeId(node.id, []);
    const state = livePreviews.get(node);
    if (state) state.objectUrl = null;
    refreshCanvas(node);
}

/* ------------------------------------------------------------------------- *
 * temp:/input:/bare-file references -> /view previews
 * ------------------------------------------------------------------------- */

function isBarePickedName(text) {
    if (typeof text !== "string") return false;
    const name = text.trim();
    if (!name || name === "." || name === "..") return false;
    if (name.includes("/") || name.includes("\\") || name.includes(":")) {
        return false;
    }
    return ACCEPTED_EXTENSIONS.test(name);
}

/**
 * Parse what `source` holds into `{ type, filename, subfolder }`:
 *  - bare picked file name (e.g. "photo.png") -> temp/skutils_load_image/name
 *  - temp:<subfolder>/<name>                -> ComfyUI temp folder
 *  - input:<subfolder>/<name>               -> ComfyUI input folder (legacy)
 * Returns null for anything else (old typed paths, URLs, empty).
 */
function uploadReferenceParts(reference) {
    if (typeof reference !== "string") return null;
    const text = reference.trim();
    const lower = text.toLowerCase();
    let type;
    let relative;
    if (lower.startsWith(INPUT_PREFIX)) {
        type = "input";
        relative = text.slice(INPUT_PREFIX.length);
    } else if (lower.startsWith(TEMP_PREFIX)) {
        type = "temp";
        relative = text.slice(TEMP_PREFIX.length);
    } else if (isBarePickedName(text)) {
        type = "temp";
        relative = `${UPLOAD_SUBFOLDER}/${text}`;
    } else {
        return null;
    }
    if (
        !relative ||
        relative.includes(":") ||
        relative.startsWith("/") ||
        relative.startsWith("\\")
    ) {
        return null;
    }
    const segments = relative.split(/[\\/]/);
    if (
        segments.some(
            (segment) => !segment || segment === "." || segment === ".."
        )
    ) {
        return null;
    }
    const filename = segments.pop();
    return { type, filename, subfolder: segments.join("/") };
}

function uploadReferenceViewUrl(reference, convertToWebp = false) {
    const parts = uploadReferenceParts(reference);
    if (!parts) return null;
    const params = new URLSearchParams({
        filename: parts.filename,
        type: parts.type,
        rand: String(Math.random()),
    });
    if (parts.subfolder) params.set("subfolder", parts.subfolder);
    if (convertToWebp) params.set("preview", "webp");
    try {
        return api.apiURL(`/view?${params.toString()}`);
    } catch {
        return null;
    }
}

/**
 * Load an uploaded/temp image through /view; if the browser cannot render
 * the original format (e.g. TIFF), retry via /view's server-side WebP
 * conversion.
 */
function loadUploadReferencePreview(node, reference) {
    const direct = uploadReferenceViewUrl(reference, false);
    if (!direct) return;

    const attempt = (url, allowConverted) => {
        const image = new Image();
        image.onload = () => {
            if (!image.naturalWidth || !image.naturalHeight) return;
            updateInfo(node, {
                width: image.naturalWidth,
                height: image.naturalHeight,
            });
            showLivePreview(node, url, image, false);
        };
        image.onerror = () => {
            if (allowConverted) {
                const converted = uploadReferenceViewUrl(reference, true);
                if (converted) {
                    attempt(converted, false);
                    return;
                }
            }
            clearLivePreview(node);
            setInfoText(node, "Preview unavailable");
        };
        image.src = url;
    };
    attempt(direct, true);
}

function restoreUploadPreview(node) {
    const sourceWidget = node.widgets?.find(
        (widget) => widget.name === "source"
    );
    const reference = sourceWidget?.value;
    if (!uploadReferenceParts(reference)) return;
    loadUploadReferencePreview(node, reference);
}

/* ------------------------------------------------------------------------- *
 * "Choose image…" local file picker
 * ------------------------------------------------------------------------- */

function notify(node, summary, severity = "warn") {
    try {
        const toast = app.extensionManager?.toast;
        if (toast?.add) {
            toast.add({ severity, summary, life: 5000 });
            return;
        }
    } catch {
        // Fall through to the console.
    }
    console.warn(`[skkut-utils] ${summary}`);
}

function getFileInput() {
    let input = document.getElementById(FILE_INPUT_ID);
    if (!input) {
        input = document.createElement("input");
        input.type = "file";
        input.id = FILE_INPUT_ID;
        input.accept = ACCEPT;
        input.style.display = "none";
        document.body.appendChild(input);
    }
    return input;
}

function openFilePicker(node) {
    const input = getFileInput();
    input.value = "";
    input.onchange = () => {
        const file = input.files?.[0];
        if (file) void importLocalImage(node, file);
    };
    input.click();
}

async function uploadLocalImage(file) {
    const body = new FormData();
    body.append("image", file, file.name);
    body.append("subfolder", UPLOAD_SUBFOLDER);
    body.append("type", "temp");
    const response = await api.fetchApi("/upload/image", {
        method: "POST",
        body,
    });
    if (!response.ok) {
        throw new Error(`Upload failed (${response.status})`);
    }
    const data = await response.json();
    const type = data?.type ?? "temp";
    const name = typeof data?.name === "string" ? data.name : "";
    if (type !== "temp" || !name) {
        throw new Error("Unexpected upload response");
    }
    const subfolder =
        typeof data?.subfolder === "string" ? data.subfolder : "";
    // Normal case: show just the picked file name in `source`; the backend
    // resolves it inside temp/skutils_load_image/.
    if (subfolder === UPLOAD_SUBFOLDER && isBarePickedName(name)) {
        return name;
    }
    // Fallback for servers/names that don't fit the bare-name shorthand.
    return subfolder
        ? `${TEMP_PREFIX}${subfolder}/${name}`
        : `${TEMP_PREFIX}${name}`;
}

function setSourceValue(node, value) {
    const widget = node.widgets?.find((w) => w.name === "source");
    if (!widget) return;
    const previous = widget.value;
    if (previous === value) return;
    widget.value = value;
    node.onWidgetChanged?.(widget.name, value, previous, widget);
    node.graph?.incrementVersion?.();
    refreshCanvas(node);
}

async function importLocalImage(node, file) {
    if (!ACCEPTED_EXTENSIONS.test(file.name)) {
        notify(node, "Unsupported image file type.");
        return;
    }

    // Instant client-side preview + resolution before anything is uploaded.
    const objectUrl = URL.createObjectURL(file);
    const image = new Image();
    const previewed = await new Promise((resolve) => {
        image.onload = () =>
            resolve(image.naturalWidth > 0 && image.naturalHeight > 0);
        image.onerror = () => resolve(false);
        image.src = objectUrl;
    });
    if (previewed) {
        updateInfo(node, {
            width: image.naturalWidth,
            height: image.naturalHeight,
        });
        showLivePreview(node, objectUrl, image, true);
    } else {
        URL.revokeObjectURL(objectUrl);
    }

    let reference;
    try {
        reference = await uploadLocalImage(file);
    } catch (error) {
        console.error("[skkut-utils] local image upload failed", error);
        notify(node, "Could not upload the selected image to ComfyUI.");
        clearLivePreview(node);
        updateInfo(node, "Upload failed");
        return;
    }

    setSourceValue(node, reference);
    if (!previewed) {
        // Browser could not decode the format (e.g. TIFF); let the server's
        // /view WebP conversion provide the preview instead.
        loadUploadReferencePreview(node, reference);
    }
}

function addChooseButton(node) {
    if (node.widgets?.some((widget) => widget.__skutilsChooseImage)) return;
    const button = node.addWidget(
        "button",
        CHOOSE_WIDGET,
        CHOOSE_LABEL,
        () => openFilePicker(node),
        { serialize: false }
    );
    button.__skutilsChooseImage = true;
    button.label = CHOOSE_LABEL;
    button.serialize = false;
    button.options = { ...button.options, serialize: false };
    button.serializeValue = () => undefined;
}

/** Make `source` read-only: it is set by the picker / restored workflow only. */
function lockSourceWidget(node) {
    const widget = node.widgets?.find((w) => w.name === "source");
    if (!widget || widget.__skutilsSourceLocked) return;
    widget.__skutilsSourceLocked = true;
    widget.options = { ...widget.options, read_only: true };
    if (widget.inputEl) {
        widget.inputEl.readOnly = true;
        widget.inputEl.style.opacity = 0.75;
    }
    // Canvas renderers open an edit prompt on click; swallow the pointer so
    // the read-only field cannot be edited there either.
    widget.onPointerDown = () => true;
    widget.mouse = () => true;
}

/* ------------------------------------------------------------------------- *
 * Extension registration
 * ------------------------------------------------------------------------- */

app.registerExtension({
    name: "SkkutUtils.LoadImage",

    async beforeRegisterNodeDef(nodeType, nodeData) {
        if (nodeData.name !== NODE_CLASS) return;

        const onNodeCreated = nodeType.prototype.onNodeCreated;
        nodeType.prototype.onNodeCreated = function () {
            const result = onNodeCreated
                ? onNodeCreated.apply(this, arguments)
                : undefined;
            addChooseButton(this);
            lockSourceWidget(this);
            return result;
        };

        const onConfigure = nodeType.prototype.onConfigure;
        nodeType.prototype.onConfigure = function () {
            const result = onConfigure
                ? onConfigure.apply(this, arguments)
                : undefined;
            // Widget values can land a frame after configure on some
            // frontends, so restore the saved uploaded-file preview next frame.
            requestAnimationFrame(() => {
                if (this.widgets) {
                    lockSourceWidget(this);
                    restoreUploadPreview(this);
                }
            });
            return result;
        };

        const onExecuted = nodeType.prototype.onExecuted;
        nodeType.prototype.onExecuted = function (message) {
            const result = onExecuted
                ? onExecuted.apply(this, arguments)
                : undefined;
            const images = message?.images ?? message?.ui?.images;
            if (Array.isArray(images) && images.length) {
                // Executed outputs replace the live pick preview.
                clearStorePreview(this);
            }
            updateInfo(
                this,
                message?.[INFO_KEY] ?? message?.ui?.[INFO_KEY] ?? null
            );
            return result;
        };

        const onRemoved = nodeType.prototype.onRemoved;
        nodeType.prototype.onRemoved = function () {
            const state = livePreviews.get(this);
            if (state?.objectUrl && !state.storeManaged) {
                URL.revokeObjectURL(state.objectUrl);
                state.objectUrl = null;
            }
            try {
                const store = findNodeOutputStore();
                if (store?.getNodePreviews?.(this)?.length) {
                    store.setNodePreviewsByNodeId(this.id, []);
                }
            } catch {
                // Node may already be detached from the graph.
            }
            livePreviews.delete(this);
            return onRemoved ? onRemoved.apply(this, arguments) : undefined;
        };
    },
});
