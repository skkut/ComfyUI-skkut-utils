import { app } from "../../scripts/app.js";

/**
 * Skutils Scale Image – migrate the old `resolution_steps` widget value
 *
 * Earlier versions exposed the core node's `resolution_steps` INT widget
 * (free-form rounding multiple, 1–256). It was replaced by the fixed
 * `multiple` dropdown (8/16/32/64/128, default 8).
 *
 * Workflows saved with an older frontend map the old third widget value
 * onto `multiple` (positional restore), or leave `multiple` at its default
 * when the workflow stored named values keyed `resolution_steps`. On
 * configure this extension normalises `multiple`:
 *  - keep the old value when it is one of 8/16/32/64/128 (preserves the
 *    workflow's rounding intent, e.g. old resolution_steps=32 -> multiple=32),
 *  - otherwise fall back to the default 8.
 */

const NODE_CLASS = "SkutilsScaleImageToTotalPixels";
const MULTIPLE_WIDGET = "multiple";
const LEGACY_WIDGET = "resolution_steps";
const DEFAULT_MULTIPLE = 8;

function normalizeMultiple(node, info) {
    const widget = node.widgets?.find((w) => w.name === MULTIPLE_WIDGET);
    if (!widget) return;
    const values = widget.options?.values;
    if (!Array.isArray(values) || values.length === 0) return;

    const match = (candidate) => {
        const number = Number(candidate);
        return values.find((value) => Number(value) === number);
    };

    const named = info && typeof info === "object"
        ? info.widgets_values_named
        : undefined;
    let next;
    if (
        named &&
        typeof named === "object" &&
        Object.hasOwn(named, LEGACY_WIDGET) &&
        !Object.hasOwn(named, MULTIPLE_WIDGET)
    ) {
        // Workflow saved before the rename: map the old step if it is a
        // valid dropdown option.
        next = match(named[LEGACY_WIDGET]);
    } else {
        next = match(widget.value);
    }
    if (next === undefined) {
        next = match(DEFAULT_MULTIPLE) ?? values[0];
    }
    if (widget.value !== next) {
        widget.value = next;
        node.setDirtyCanvas?.(true, true);
        app.graph?.setDirtyCanvas(true, false);
    }
}

app.registerExtension({
    name: "SkkutUtils.ScaleImage",

    async beforeRegisterNodeDef(nodeType, nodeData) {
        if (nodeData.name !== NODE_CLASS) return;

        const onConfigure = nodeType.prototype.onConfigure;
        nodeType.prototype.onConfigure = function (info) {
            const result = onConfigure
                ? onConfigure.apply(this, arguments)
                : undefined;
            normalizeMultiple(this, info);
            // Re-check next frame in case a frontend applies restored widget
            // values after onConfigure.
            requestAnimationFrame(() => normalizeMultiple(this, info));
            return result;
        };
    },
});
