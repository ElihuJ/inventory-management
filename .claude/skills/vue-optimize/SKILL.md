---
name: vue-optimize
description: Analyzes Vue 3 component structure across client/src for performance issues and code-reuse opportunities, and proposes concrete optimizations. Use when asked to review, audit, or optimize Vue components for performance, re-render cost, or duplication.
---

# Vue Component Performance & Reuse Audit

This skill performs a structured sweep of the app's Vue 3 components looking for two things: **performance** problems (unnecessary re-computation, re-renders, reactivity overhead) and **code-reuse** opportunities (duplicated markup/logic that should be a shared component or composable). It reports findings — it does not edit files itself.

## Scope Resolution

- **No argument**: scan every file in `client/src/views/*.vue` and `client/src/components/*.vue`.
- **File or directory argument**: scan only that path.
- Always also read `client/src/composables/*.js` (`useFilters.js`, `useAuth.js`, `useI18n.js`) regardless of scope — several findings below only make sense once you know what shared logic already exists, so a suggested fix can point at extending something real instead of inventing a new composable that duplicates one.

## Procedure

1. Read every in-scope `.vue` file **in full** — don't rely on partial reads for large files. The biggest views (e.g. anything over ~400 lines) are exactly where the highest-value findings tend to be, since they mix the most concerns.
2. Run the Performance checklist and the Code-Reuse checklist (below) against each file individually.
3. Do a second pass across all in-scope files together, specifically to catch duplication that only becomes visible when comparing files side by side (near-identical template blocks, near-identical watch/reload boilerplate, re-implemented logic that a composable already covers).
4. Compile findings into the report format below and present it in chat.

## Performance Checklist

**`:key="index"` / `:key="i"` in `v-for`**
Breaks when items reorder, get inserted, or get removed — Vue reuses/patches the wrong DOM node instead of the right one. Key by a stable field instead (`sku`, `id`, `month`).

```vue
<!-- Bad -->
<tr v-for="(month, index) in monthlyData" :key="index">
<!-- Good -->
<tr v-for="month in monthlyData" :key="month.month">
```

**Function calls in templates for derived data**
`{{ getX() }}` or `{{ items.filter(...).length }}` re-runs on every re-render of the component, even when the underlying data hasn't changed. Should be `computed`, which caches until a dependency changes.

```js
// Bad: recomputed every render, and again for every call site that repeats it
getForecastsByTrend(trend) { return forecasts.value.filter(f => f.trend === trend) }
// Good: computed once, reused
const forecastsByTrend = computed(() => {
  const groups = {}
  for (const f of forecasts.value) (groups[f.trend] ??= []).push(f)
  return groups
})
```

Watch especially for the same filter/group-by being called repeatedly with different literal arguments (e.g. `getForecastsByTrend('increasing')`, `getForecastsByTrend('stable')`, `getForecastsByTrend('decreasing')`) — that's doing the full-array scan 3x instead of grouping once.

**`watch(..., { deep: true })` on large arrays/objects**
Deep watching forces Vue to walk the entire structure on every mutation to detect what changed. If only a specific field or a computed summary is actually needed, watch that instead.

**Oversized single-file components**
Roughly >400 lines mixing many concerns (data loading, multiple chart renderers, multiple table sections) means the whole component re-renders together even when only one section's data changed. Flag as a decomposition candidate into subcomponents under `client/src/components/`.

**Reactive wrapping of values that never change after load**
`ref`/`reactive` on data that's fetched once and never mutated afterward adds reactivity tracking overhead for no benefit. `shallowRef` (or a plain constant, if it truly never changes) avoids the deep-tracking cost.

**`v-if` vs `v-show` on frequently-toggled elements**
`v-if` destroys/recreates the element (and its children, listeners, child component state) every toggle; `v-show` just flips CSS display. If something toggles often (e.g. a filter panel, a tab-local detail pane) and is expensive to re-mount, `v-show` is cheaper.

## Code-Reuse Checklist

**Near-duplicate template blocks across ≥2 files**
Loading/error states, table scaffolding, card layouts, chart SVG markup that reappear nearly verbatim across views. Extract to a shared component in `client/src/components/`. Example already present in this codebase: the loading state `<div v-if="loading">{{ t('common.loading') }}</div>` pattern repeats across all views — a shared `<AsyncState>`-style wrapper (loading/error/content slots) would remove that repetition everywhere at once.

**Repeated JS patterns across views**
E.g. every view hand-writing `watch([selectedX, selectedY], () => { loadData() })` against the same `useFilters` state. Prefer folding this into the existing composable (`useFilters.js`) — e.g. have it accept a reload callback and own the watcher — rather than proposing a brand-new composable that duplicates what `useFilters` already tracks.

**Local re-implementations of logic a composable already covers**
E.g. a view writing its own translation/lookup helper instead of calling into `useI18n.js`. Always check the composables list from Scope Resolution before suggesting a new helper — if one already exists, the fix is "use `useX`", not "add a new function."

**Duplicated chart/visualization code**
Inline `<svg>` chart markup repeated across views with only data differences → extract a shared chart component parameterized by data/color, rather than each view re-implementing its own SVG layout math.

When in doubt between "extend an existing composable/component" and "create a new one," prefer extending — check `useFilters.js`, `useAuth.js`, `useI18n.js`, and everything in `client/src/components/` first.

## Report Format

Present findings in chat as Markdown, two sections:

```markdown
## Performance

### [High] client/src/views/Reports.vue:28 — index used as v-for key

<description, why it matters, suggested fix snippet>

## Code Reuse

### [Medium] Loading-state markup duplicated across 8 views

<description, why it matters, suggested fix snippet>
```

Each finding needs: a file:line reference, one-line description, why it matters (concrete cost — extra re-renders, repeated recomputation, or duplicated maintenance burden), a short suggested-fix snippet, and a severity (High/Medium/Low).

If the scan turns up more findings than are useful to dump at once, cap the report at the highest-severity items and say how many lower-priority findings were omitted — never truncate silently.

## After Reporting

Ask the user directly whether they want the top few highest-severity fixes applied now. Do not apply anything unasked.

If they say yes: delegate the actual `.vue` edits to the **vue-expert** subagent (per this repo's `CLAUDE.md` mandate that any `.vue` file creation/modification goes through vue-expert). Give vue-expert a precise, itemized list of the approved fixes — exact file, exact line/section, exact change — not an open-ended "optimize this file," so it makes exactly the changes that were reviewed and approved.

## Boundaries

- Only reads/analyzes `client/src/**`. Never inspects or proposes changes to `server/`.
- Never edits files itself — this skill is analysis-only; all fixes go through vue-expert, and only after explicit user go-ahead.
