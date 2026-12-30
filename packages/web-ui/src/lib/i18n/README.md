# i18n foundation (E3a)

Typed TR/EN foundation for `packages/web-ui`; E3b migrates route copy onto it
incrementally. No DOM at import time; Node tests import the module directly.

## Extraction seams for E3b

- Messages: `dictionaryFor($locale)` (typed map) or `t('key', $locale)`.
  Adding a key means adding it to both `TR_DICTIONARY` and `EN_DICTIONARY`;
  the EN map uses `satisfies Dictionary`, so a missing/extra key fails
  `npm run check`.
- Token labels: `seasonLabel`, `guildLabel`, `habitatZoneLabel`,
  `depthBandLabel`, `habitatLayerLabel`, `provenanceLayerLabel`,
  `provenanceKindLabel`, `waterOpticsLabel`, `waterPresetLabel`,
  `archetypeLabel`, `entityKindLabel` — all take `(token, $locale)` and throw
  on unknown runtime tokens instead of leaking raw snake_case.
- Workshop entities: `entityName(id, locale)`,
  `entityShortDescription(id, locale)`, `entityTranslation(id, locale)`; IDs
  are typed from the 64 entries in `static/entity-workshop/entity-atlas-v4.json`
  (JSON and WebP stay read-only).
- Numbers: `formatInteger`, `formatDecimal`, `formatPercent`, `formatUnit`
  (pure; pass `$locale`). Non-finite values throw `RangeError`.
- Locale state: `locale` (`svelte/store`, default `tr`), `localeTag`,
  `initLocale()` (call once on mount), `setLocale('tr' | 'en')` (persists to
  `localStorage['hydroindex.locale']` and syncs `<html lang>`).

## Tests

```sh
cd packages/web-ui
npm run test:i18n
```
