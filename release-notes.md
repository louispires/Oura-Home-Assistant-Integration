# Oura Ring v2 Integration v2.13.1

## 🐛 FIXES IN v2.13.1

### Sleep durations of 0

- **Fixed**: a sleep duration of 0 made its sensor unavailable. After a night without deep sleep, Deep Sleep Duration was unavailable while Deep Sleep Percentage showed 0 %. It now reports 0, and so do the other sleep durations, Awake Time, Sleep Latency and Time in Bed ([#96](https://github.com/louispires/Oura-Home-Assistant-Integration/pull/96)).

### Charging history around a failed battery fetch

- **Fixed**: battery history is fetched in 30-day windows. When Oura failed to return one of them, the charging minutes and calendar events of all windows before it were dropped too. Now only the failed window is missing, and hours inside it keep the minutes already stored ([#97](https://github.com/louispires/Oura-Home-Assistant-Integration/pull/97)).
- **Fixed**: importing again no longer lowers the stored charging minutes next to a failed window ([#101](https://github.com/louispires/Oura-Home-Assistant-Integration/pull/101), [#102](https://github.com/louispires/Oura-Home-Assistant-Integration/pull/102)).

### Accounts without an email

- **Fixed**: accounts whose email Oura does not share were all titled "Oura Ring", so the hourly statistics of two such accounts had the same names. New entries now include the end of the Oura user id, for example `Oura Ring (3d4e5f)` ([#98](https://github.com/louispires/Oura-Home-Assistant-Integration/pull/98)).

### Logging

- **Fixed**: v2.13.0 logged every 404 from Oura at debug level, so a removed or renamed endpoint would have gone unnoticed. Unexpected 404s are errors in the log again. The two expected ones, a deleted rest mode and a ring without battery data, stay at debug ([#100](https://github.com/louispires/Oura-Home-Assistant-Integration/pull/100)).

## 📚 DOCUMENTATION

- **Added**: with the statistics reconcile window set to 0 days, a rest mode that ends more than two days after its start day only reaches the history calendar after running `oura.reconcile_statistics` ([#99](https://github.com/louispires/Oura-Home-Assistant-Integration/pull/99)).

## ⚠️ UPGRADE NOTES

- No configuration changes. Entity ids and statistic ids stay the same.
- Existing entries keep their title. If you have two accounts titled "Oura Ring", rename one in Home Assistant; its statistics are renamed on the next update.
- If charging history is missing from your first v2.13.0 import, run `oura.reconcile_statistics` with `days` set to how far back you want it.

## 🧪 TESTING & VALIDATION

- ✅ 324 automated tests passing (up from 312), including six new ones against a real Home Assistant recorder for charging history around a failed battery window.
- ✅ hassfest and HACS validation pass.

Thanks to [@juanibiapina](https://github.com/juanibiapina) for all seven pull requests.

**Full changes**: [#96](https://github.com/louispires/Oura-Home-Assistant-Integration/pull/96), [#97](https://github.com/louispires/Oura-Home-Assistant-Integration/pull/97), [#98](https://github.com/louispires/Oura-Home-Assistant-Integration/pull/98), [#99](https://github.com/louispires/Oura-Home-Assistant-Integration/pull/99), [#100](https://github.com/louispires/Oura-Home-Assistant-Integration/pull/100), [#101](https://github.com/louispires/Oura-Home-Assistant-Integration/pull/101), [#102](https://github.com/louispires/Oura-Home-Assistant-Integration/pull/102)

# Oura Ring v2 Integration v2.13.0

## ✨ NEW IN v2.13.0 — intraday history ([#93](https://github.com/louispires/Oura-Home-Assistant-Integration/issues/93))

### Hourly statistics

- **Added**: Oura's intraday data as hourly long-term statistics: heart rate, sleep HRV, MET and ring battery (mean, min, max), and minutes of deep, light and REM sleep, awake time, charging and non-wear per hour. They are external statistics named `Oura … (<account>)` (ids `oura:<Oura user id>_<series>`), without entities. Pick them in the History panel (Home Assistant 2026.12 or newer) or in a `statistics-graph` card. See [Intraday History](https://github.com/louispires/Oura-Home-Assistant-Integration/blob/main/docs/SENSORS.md#intraday-history).
- Every update writes the hours its fetch covers, so hours Oura syncs late are corrected by the next update, the daily reconcile or `oura.reconcile_statistics`. The first setup imports the configured historical months.

### History calendar

- **Added**: `calendar.oura_ring_history`, a history view with the exact start and end of sleep periods, charging sessions, ring-off periods, workouts, mindfulness sessions, rest mode and tags. It is **disabled by default**; enable it on the Oura Ring device page. Events are kept in Home Assistant for a year, so opening the calendar makes no Oura request. See [History calendar](https://github.com/louispires/Oura-Home-Assistant-Integration/blob/main/docs/SENSORS.md#history-calendar).

### Ring battery

- **Changed**: the ring battery endpoint is fetched for the whole update window instead of only its newest sample. Ring Battery Level, Ring Last Sync and Ring Charging still report the newest sample.

## ⚠️ UPGRADE NOTES

- Existing installs get the new history from the next update on. To fill earlier days, run `oura.reconcile_statistics` with `days` set to how far back you want it.
- Existing sensors, their statistics and the Lifetime counters are unchanged. The minimum Home Assistant version stays 2026.3.0.

## 🧪 TESTING & VALIDATION

- ✅ 312 automated tests passing (up from 247), including eight against a real Home Assistant recorder: hourly means, one unbroken sum chain when an hour is corrected, no resend of unchanged hours, a re-added account continuing its series, separate series per account, and charging events merged across re-imports.
- ✅ Run with a real ring on Home Assistant 2026.12.2: heart rate, MET and battery hours matched the raw API payloads for a full day, all six minute series continued over 2,176 hourly rows without a break, and over a week the calendar had every sleep period and workout with Oura's start and end.
- ✅ hassfest and HACS validation pass.

Thanks to [@juanibiapina](https://github.com/juanibiapina) for the proposal in #93, both pull requests, and the live-ring testing.

**Full changes**: [#94](https://github.com/louispires/Oura-Home-Assistant-Integration/pull/94), [#95](https://github.com/louispires/Oura-Home-Assistant-Integration/pull/95)

# Oura Ring v2 Integration v2.12.1

## 🔧 MAINTENANCE IN v2.12.1 — brand images and integration categories

### New icon and logo, with dark-theme versions

- **Changed**: the integration now ships the full set of brand images Home Assistant reads from its `brand/` folder: icon and logo at normal and 2× resolution, plus `dark_` versions for dark themes. The icon is now the Oura mark on a transparent background (it was a white mark on a black square), the same artwork as in the Home Assistant brands repository. The previous 180×180 icon failed hassfest's new size check (256×256 required).
- **Removed**: the unused `icon.png` next to `manifest.json`. Home Assistant and HACS only read `brand/`.

### Integration category

- **Added**: the manifest declares the **Health & wellbeing** category and **Cloud** connectivity, which HACS and Home Assistant use to group and filter integrations.

## ⚠️ UPGRADE NOTES

- No configuration changes. If the old icon still shows after updating, reload the browser page.

## 🧪 TESTING & VALIDATION

- ✅ 247 automated tests passing, now against the `homeassistant/home-assistant:2026.11` image (up from 2026.9).
- ✅ hassfest and HACS validation pass with no warnings. CI now uses `actions/checkout` and `actions/setup-python` v7 and lints on Python 3.14.

**Full changes**: [#92](https://github.com/louispires/Oura-Home-Assistant-Integration/pull/92)

# Oura Ring v2 Integration v2.12.0

## 🐛 FIXES IN v2.12.0 — one writer per sum statistic ([#86](https://github.com/louispires/Oura-Home-Assistant-Integration/issues/86))

### Sum statistics had two writers

- **Fixed**: the statistic of each daily sum sensor (steps, calories, sleep durations, MET minutes, activity/stress minutes, …) was written by Home Assistant's recorder (hourly, from the sensor's state) and by the integration's daily import (one row per day at 12:00 UTC), each with its own running sum. Hourly `change` graphs jumped up and back down around the import row, days went negative, and the daily reconcile could restart a sum from a recorder row and drop the history from the chain. The integration no longer imports sums into the daily sensors' statistics; the recorder is their only writer.

### Daily totals counted the new day as a decrease

- **Fixed**: daily `total` sensors (active/total calories, MET minutes, activity/resting/sedentary/non-wear time, inactivity alerts, sleep durations, time in bed, stress/recovery high duration, workouts/mindfulness sessions/meditation duration/tag count today) had no `last_reset`, so the drop back to a small value on a new day counted as a decrease. Each now reports the start of its Oura day as `last_reset`, which Home Assistant treats as a new cycle.
- **Fixed**: `Equivalent Walking Distance` was a `measurement` sensor while its history was imported as a sum, so Home Assistant rewrote the statistic to mean-only and the sum restarted at every reconcile. It is now a `total` sensor. If **Developer tools → Statistics** lists an issue for it after upgrading, use **Fix issue**.

### Other fixes

- **Fixed**: the historical import and the `oura.reconcile_statistics` action stopped after the first 1,000 records of each endpoint, so long ranges left a gap in long-term statistics. All date-range endpoints now follow Oura's `next_token` pages ([#88](https://github.com/louispires/Oura-Home-Assistant-Integration/issues/88)).
- **Fixed**: scores older than the regular 1-day polling window no longer reappear for one poll a day. The once-a-day statistics reconcile fetches several days, and its data was also used for entity state, so a ring that had stopped syncing showed its last score for five minutes after midnight and went unavailable on the next poll. The reconcile fetch now feeds statistics and the Lifetime counters only; entity state always comes from the regular window ([#87](https://github.com/louispires/Oura-Home-Assistant-Integration/pull/87)).
- **Changed**: API requests now send a `User-Agent` that names this integration, as Oura API 1.43 requires. Requests without one may be rejected with a 403, which the integration would treat as "no data" for optional endpoints. No other 1.42/1.43 change affects the integration (1.42 only removed the webhook `meal` data type, which isn't used).

## ✨ NEW IN v2.12.0

### Lifetime counters

- **Added**: 19 `Lifetime …` sensors, one per daily sum (e.g. `sensor.oura_ring_lifetime_steps`): never-resetting totals since the start of the imported history. They hold the history of the daily sums: a `statistics-graph` card with `stat_types: change` shows per-day, per-week, or per-month totals ([example](https://github.com/louispires/Oura-Home-Assistant-Integration/blob/main/docs/DASHBOARDS.md#daily-history-from-lifetime-counters)).
- Each counter's statistic has a single writer: the history is imported once, after that only the recorder writes rows. Data Oura syncs late (ring not synced, Home Assistant offline) is moved onto the day it belongs to, so a day's `change` matches Oura's value for that day.
- Existing installs load the counters' history once in the background after upgrading (the configured number of historical months); the counters are unavailable until then.

### Fixed since v2.12.0-rc1

- **Fixed**: a night that started before midnight was missing from the first day of each fetch, because Oura filters sleep sessions by bedtime. That day's sleep dropped and the Lifetime sleep counters booked a negative change at noon. The sleep fetch now reaches one day further back.
- **Fixed**: an evening session that Oura dates to the next day no longer counts towards today's Lifetime totals before that day starts.
- **Fixed**: rest sessions no longer stand in for a night in the per-night sleep statistics.
- **Fixed**: reloading the integration while the recorder was busy could add the imported history to a Lifetime counter twice.
- **Fixed**: removing and re-adding the integration left the old Lifetime statistics under the new history; they are now cleared before the history import.
- **Fixed**: counter state is saved on every change, so a power loss just after midnight no longer counts the last update twice.

### Ring Last Sync sensor

- **Added**: `Ring Last Sync` diagnostic sensor (`sensor.oura_ring_ring_last_sync`), the time of the newest ring battery sample in Oura's cloud. It tells "the ring has not synced for days" apart from an integration problem when sensors go unavailable, and can drive an automation that reminds you to open the Oura app ([#87](https://github.com/louispires/Oura-Home-Assistant-Integration/pull/87)).

## ⚠️ UPGRADE NOTES

- Rows written before the upgrade are not rewritten, so the daily sum sensors' old statistics keep their jumps. Use the Lifetime counters for history, or delete a daily sensor's statistics under **Developer tools → Statistics**.
- On the first update after upgrading, each daily `total` sensor starts its first cycle and counts today's value so far once more in its own statistics.
- The `oura.reconcile_statistics` action still backfills means (scores, heart rate, …), the statistics-only daily sums (workouts, sessions, tags, rest mode), and late data into the Lifetime counters (last 60 days).

## 🧪 TESTING & VALIDATION

- ✅ 247 automated tests passing (up from 192), including three against a real Home Assistant recorder: the counter's history import, joining the recorder's chain, and moving late data onto its own day give daily changes equal to Oura's values with sum equal to state from the move on; a daily `total` sensor's new day adds to the sum instead of subtracting; and an earlier entry's Lifetime rows are replaced by the new history.
- ✅ v2.12.0-rc2 ran for three days on a live install: every Lifetime counter's sum equals its state, every late-data move lands on its own day and balances out, and recorder validation reports no issues.

Thanks to [@pavelnikanovich](https://github.com/pavelnikanovich) for the detailed analysis, the lifetime counter design, and the v2.12.0-rc1 test report in #86.

Thanks to [@jrx-code](https://github.com/jrx-code) for the stale-state fix and the Ring Last Sync sensor in #87.

**Full changes**: [#91](https://github.com/louispires/Oura-Home-Assistant-Integration/pull/91), [#87](https://github.com/louispires/Oura-Home-Assistant-Integration/pull/87), [#89](https://github.com/louispires/Oura-Home-Assistant-Integration/pull/89), [#90](https://github.com/louispires/Oura-Home-Assistant-Integration/pull/90)

# Oura Ring v2 Integration v2.11.0

## ✨ NEW IN v2.11.0 — Oura OpenAPI 1.41 alignment

### Last Workout Source sensor

- **Added**: `Last Workout Source` diagnostic sensor (`sensor.oura_ring_last_workout_source`) showing how the latest workout was recorded: `manual`, `autodetected`, `confirmed`, `workout_heart_rate`, and the two sources new in Oura API 1.41, `live_third_party_heart_rate` and `live_oura_heart_rate`.
- The sensor is plain text rather than an enum, so a source value Oura adds later shows up as-is instead of making the entity fail. Like the other `Last Workout *` sensors, it keeps its value when no new workout is in the polling window.
- The only other 1.41 change, the deprecated sleep `ring_id` field, isn't used by the integration.

## 📚 DOCUMENTATION

- **README rewritten** as a short overview: install, setup, a sensor summary table, an options table, and long-term statistics in brief.
- **New [Sensor Reference](docs/SENSORS.md)**: every sensor with its entity ID, unit, and notes.
- **New [Dashboard and Automation Examples](docs/DASHBOARDS.md)**: all ApexCharts, entity, and gauge cards plus the automations previously in the README. Fixed the "open curtains" automation, whose `target:` was mis-indented.
- **[Troubleshooting](docs/TROUBLESHOOTING.md) consolidated**: re-authentication, unavailable sensors, and rate limits now live there with a table of contents.
- **Corrected across all docs**: sensor totals (98 sensors + 2 binary sensors), six wrong entity IDs in the quick reference, HACS install (the integration is in the HACS default repository), test documentation, and removal guidance: deleting the integration does **not** delete its long-term statistics; remove them under **Developer tools → Statistics**.

## ⚠️ REQUIREMENTS

- `hacs.json` now declares **Home Assistant 2026.3.0** as the minimum. The integration has needed it since v2.8.4 (it imports `OAuth2TokenRequestReauthError`, added in Home Assistant 2026.3.0); HACS previously advertised 2024.1.0, so older Home Assistant installs could download a version that failed to load.

## 🧪 TESTING & VALIDATION

- ✅ 192 automated tests passing (up from 191): workout source processing and carry-forward, and acceptance of source values outside the documented enum.
- ✅ Docs checked by script: every entity ID in the docs matches the code, every relative link and anchor resolves, and the sensor reference covers all 98 sensors.

# Oura Ring v2 Integration v2.10.3

## 🐛 FIXES IN v2.10.3

### Integration setup times out on Home Assistant restart ([#83](https://github.com/louispires/Oura-Home-Assistant-Integration/issues/83), [#84](https://github.com/louispires/Oura-Home-Assistant-Integration/pull/84))

- **Fixed**: since v2.10.2 the integration failed to load on a full Home Assistant restart. Startup waited about five minutes, then the setup was cancelled with `Global task timeout: Bootstrap stage 2 timeout`. Reloading the integration afterwards worked.

  Root cause: the v2.10.2 fix for [#80](https://github.com/louispires/Oura-Home-Assistant-Integration/issues/80) waits for the recorder to write earlier queued imports before reading baseline sums. The recorder does not process its queue until Home Assistant has finished starting, while Home Assistant waits for the integration's setup (which reconciles statistics on the first refresh) to finish. Neither side could move.

- **Changed**: the recorder wait now only runs once Home Assistant is running. During startup the first statistics import of an entry goes ahead without it; nothing from that entry is queued yet. A second import of the same entry during startup is refused (it would read baseline sums the first has not written, i.e. #80 again) and retried on the next poll, by which point the wait works normally. Multiple Oura accounts do not block each other.

## 🧪 TESTING & VALIDATION

- ✅ 191 automated tests passing (up from 178): no recorder wait in any non-running core state, refusal of a second import during startup, startup → running hand-off, per-entry isolation.
- ✅ Verified against a real Home Assistant core and SQLite recorder in the `homeassistant/home-assistant:2026.9` image, and on a live HA 2026.9.4 instance (restart ~105 s with the entry loaded, reloads and manual reconciles while running, sums unchanged).

Thanks to [@devachnid](https://github.com/devachnid) and [@h0verin](https://github.com/h0verin) for reporting, and to [@pavelnikanovich](https://github.com/pavelnikanovich) for the fix.

# Oura Ring v2 Integration v2.10.2

## 🐛 FIXES IN v2.10.2

### Sum statistics break at the start of the reconcile window ([#80](https://github.com/louispires/Oura-Home-Assistant-Integration/issues/80))

- **Fixed**: the daily reconcile seeded each sum statistic (steps, calories, sleep durations, …) from the wrong prior value, producing one huge bar a few days back in `statistics-graph` cards using `change`. The baseline lookup queried **monthly** statistics, and Home Assistant extends a monthly query to the end of the month, so the "previous" sum came from a row inside the window being re-imported. The lookup now uses hourly statistics and reads the last row strictly before the window.
- **Fixed**: on a fresh install the first poll ran a reconcile straight after the historical import, before the recorder had written it, so the window started from zero. The first poll after a historical import no longer reconciles (the import already covers that window), and every statistics import now waits for previously queued recorder writes before reading baseline sums.

### Fresh install: imported history stored under the wrong statistic IDs ([#81](https://github.com/louispires/Oura-Home-Assistant-Integration/issues/81))

- **Fixed**: the historical import ran before the sensor platforms were set up, so no entities were registered yet and statistics fell back to `sensor.oura_ring_<key>`. For 27 sensors whose entity ID comes from a different name (e.g. `deep_sleep_score` → `sensor.oura_ring_deep_sleep_contribution`), the imported history went to a statistic ID no entity uses. The import now runs after the platforms are set up, so every sensor's history lands on its real entity.
- **Added**: a warning in the log if an entity-backed sensor is ever imported before its entity is registered, instead of silently orphaning its history.

### Repairing existing data

See [Troubleshooting → Long-Term Statistics Look Wrong](docs/TROUBLESHOOTING.md#long-term-statistics-look-wrong-v2101-and-earlier):

- **#80**: call `oura.reconcile_statistics` once with `days` covering your imported history (e.g. `90`).
- **#81** (fresh installs on v2.10.1 or earlier): turn **Historical data already imported** off in the integration options to re-import, then delete the orphaned `sensor.oura_ring_<key>` statistics in Developer tools → Statistics.

## 🧪 TESTING & VALIDATION

- ✅ 178 automated tests passing (up from 169): setup ordering (import after platform setup, flag saved before the options listener), reconcile skip/reset around the first refresh, hourly baseline query, recorder flush before baseline reads, and the unregistered-entity warning.
- ✅ Test image bumped to `homeassistant/home-assistant:2026.9` (2026.9.4); full Docker test suite passes.

Thanks to [@pavelnikanovich](https://github.com/pavelnikanovich) for both detailed reports and root-cause analysis.

# Oura Ring v2 Integration v2.10.1

## 🐛 FIXES IN v2.10.1 ([#78](https://github.com/louispires/Oura-Home-Assistant-Integration/issues/78))

- **Fixed**: the daily statistics reconciliation imported heart rate rows for an hour that had not happened yet, which broke hourly long-term statistics for **every entity in Home Assistant** — not just Oura sensors. Users in timezones behind UTC saw a one-hour gap in every `statistics-graph` card each morning, alongside a daily `Blocked attempt to insert duplicated statistic rows` error from the recorder.

  Root cause: heart rate readings were grouped by their **UTC** date and stamped at noon UTC. The reconcile runs on the first poll after **local** midnight, by which point the UTC date had already rolled over, so a partial day was imported at a timestamp still hours in the future. When the recorder later compiled that hour, its `INSERT` hit the `UNIQUE (metadata_id, start_ts)` constraint. Because the recorder writes every entity's hourly statistics in a single transaction, the rollback dropped that hour for all of them.

- **Added**: a `STATISTICS_MIN_AGE` guard (2 hours) in `_create_statistic`. Data points whose hour ended less than two hours ago are skipped and logged at debug level. This applies to **every** imported statistic, not just heart rate, so no data source can pre-empt a row the recorder has not compiled yet. The extra hour of margin covers a recorder that is running behind.
- **Changed**: heart rate readings are now grouped by the **Home Assistant local date**, matching the `day` field semantics already used by every other Oura data source.
- **Self-healing**: a skipped day is imported by the next day's reconciliation once its hour is safely in the past, and that import overwrites any bad row left behind by an earlier version. No data is lost and no manual database cleanup is required.

## 🧪 TESTING & VALIDATION

- ✅ 169 automated tests passing (up from 166): three new statistics tests covering the unfinished-hour guard, the just-ended-hour edge case, and local-date grouping of heart rate under `America/Los_Angeles`.
- ✅ Full Docker test suite: all tests pass

Thanks to [@h0verin](https://github.com/h0verin) for the detailed diagnosis and the fix.

# Oura Ring v2 Integration v2.10.0

> **Includes everything from v2.9.0**, which only ever shipped as release candidates. Upgrading from v2.8.7 gets you the Latest Bedtime sensors ([#74](https://github.com/louispires/Oura-Home-Assistant-Integration/issues/74)) and statistics reconciliation ([#73](https://github.com/louispires/Oura-Home-Assistant-Integration/issues/73)) as well — see the v2.9.0 section below.

## 🐛 FIXES IN v2.10.0 (#75)

- **Fixed**: OAuth setup failed with `401, message='Unauthorized', url='https://moi.ouraring.com/oauth/v2/ext/oauth-token'` for new (and some legacy) developer-portal apps. Root cause: the integration tried the legacy `api.ouraring.com/oauth/token` endpoint first; when it rejected the authorization code, Oura revoked the single-use code (per RFC 6749 §4.1.2), so the fallback retry against `moi.ouraring.com` then failed too even though it would have accepted the original code.
- **Changed**: `moi.ouraring.com/oauth/v2/ext/oauth-token` is now the primary token endpoint (it is the endpoint Oura's own infrastructure actually uses today, despite `cloud.ouraring.com`'s docs still listing the legacy one); `api.ouraring.com/oauth/token` remains as an automatic fallback for the shrinking set of apps still rejected by `moi`.
- **Added**: a new `oauth_token_rejected` setup-abort message that names the likely causes (wrong developer portal, redirect URI must be exactly `https://my.home-assistant.io/redirect/oauth`, regenerated client secret) instead of a bare generic OAuth error.
- **Added**: redacted error logging (host, grant type, HTTP status — never tokens or secrets) on token request failures, to make future reports diagnosable from the log alone.

## ✨ NEW IN v2.10.0 — Oura OpenAPI 1.39 alignment

### Resilience: rate limiting and subscription handling

- **429 Too Many Requests**: the client now honours the `Retry-After` header and retries once (capped at 30s) before giving up, instead of treating every rate-limit hit as a hard failure. Historical imports spanning many months are the primary beneficiary.
- **403 Forbidden**: treated the same as 401 on optional/Gen3/subscription-gated endpoints (resilience, SpO2, VO2 Max, cardiovascular age, workouts, sessions, tags, rest mode, ring configuration/battery) — an expired Oura subscription now degrades to empty data instead of a logged error.

### ~27 new sensors from readiness/sleep/activity contributor breakdowns

- **Sleep**: Average Breathing Rate, Restless Periods, Sleep Score Delta, Readiness Score Delta, plus sleep-contribution scores (Deep Sleep, REM Sleep, Total Sleep, Sleep Latency contributions).
- **Readiness**: Temperature Trend Deviation, plus all remaining contributor scores (Activity Balance, Body Temperature, Previous Day Activity, Previous Night, Recovery Index, Sleep Balance).
- **Activity**: all six contributor scores (Meet Daily Targets, Move Every Hour, Recovery Time, Stay Active, Training Frequency, Training Volume) plus Inactivity Alerts, Ring Non-Wear Time, Resting Time, Sedentary Time, Equivalent Walking Distance, and Target Distance.
- All new numeric sensors are backfilled into long-term statistics the same as existing ones.

### Efficiency

- The heart rate endpoint now requests only the `timestamp` and `bpm` fields it actually uses, shrinking the payload on every 5-minute poll.

### Housekeeping

- Personal access tokens (deprecated by Oura in December 2025) are no longer referenced in setup docs or the live test scripts — OAuth2 only.

## 🧪 TESTING & VALIDATION

- ✅ 161 automated tests passing (up from 133): OAuth endpoint-order regression tests, 429/403 handling, heart-rate field trimming, new-sensor statistics coverage, and a strings.json/translations parity guard (which also caught and fixed a pre-existing missing `sleep_analysis_reason` entry in `translations/en.json`).
- ✅ Full Docker test suite: all tests pass

# Oura Ring v2 Integration v2.9.0

## 🐛 FIXES IN v2.9.0-rc3 (reconciliation feedback from #73)

- **Fixed**: `Total Sleep Duration` historical statistics only reflected the primary `long_sleep` record for a day, dropping any naps recorded the same day (e.g. a 30-minute nap plus a 5h02m overnight sleep reported 5h02m instead of the actual 5h32m). `Total Sleep Duration` is now summed across every valid sleep record (`long_sleep`, `sleep`, `late_nap`) for the Oura day, so late-arriving naps correctly add to the day's total on the next reconciliation.
- All other sleep_detail statistics (`Sleep Efficiency`, `Deep/REM/Light Sleep Duration`, `Awake Time`, `Time in Bed`, sleep HRV/heart rate, and the deep/REM sleep percentages) are unaffected and continue to reflect the primary `long_sleep` record, consistent with the primary Bedtime Start/End semantics from #49.
- 139 automated tests passing (added 5 new statistics tests covering the day-level sleep duration sum).

## ✨ NEW IN v2.9.0

### Latest Bedtime Start/End sensors for automation based on most recent sleep session (#74)

**Two new timestamp sensors** track the chronologically most recent sleep session (incl. naps), independent of the primary long_sleep logic:

- **Latest Bedtime Start** — `bedtime_start` of the most recent valid Oura sleep record (type: `long_sleep`, `sleep`, or `late_nap`)
- **Latest Bedtime End** — `bedtime_end` of that same record; remains unavailable (unset) until Oura provides it, keeping both sensors tied to the same sleep session

**Use case**: Automations can now trigger ~8 hours after the actual start of your latest sleep session (even if it's a nap), without reintroducing nap-overwriting behavior from [#49](https://github.com/louispires/Oura-Home-Assistant-Integration/issues/49).

**Existing behavior**: The primary `Bedtime Start` / `Bedtime End` sensors continue to prefer the `long_sleep` type, unchanged.

### Backfill late-arriving Oura data into long-term statistics (#73)

**Automatic daily reconciliation** ensures that data arriving late to Oura Cloud is written to long-term statistics with the correct historical date, not left as gaps:

- **Reconcile window**: Once per calendar day, the integration re-imports the last 7 days (default; 0–30 days configurable) of Oura data into statistics. This is an idempotent upsert by `(statistic_id, start)`, so overlapping runs are safe.
- **Sum continuity**: Cumulative statistics (`has_sum`) automatically seed from the prior stored sum, so reconciling a recent window continues the running total instead of restarting at zero.
- **Graceful degradation**: A full historical re-import (via the `historical_data_imported` toggle) is still the fallback for recovering data missed during outages longer than the reconcile window.
- **Manual service**: Call `oura.reconcile_statistics` (with optional `days` parameter) to force an on-demand reconciliation over any window (1–1440 days).

**Configuration**: New option `statistics_reconcile_days` in **Settings** → **Devices & Services** → **Oura Ring** → **CONFIGURE**. Default 7 days; set to 0 to disable.

## 🧪 TESTING & VALIDATION

- ✅ 132 automated tests passing (added 4 new coordinator tests for latest-bedtime selection, 3 new statistics tests for baseline sum continuity and reconciliation)
- ✅ Full Docker test suite: all tests pass
- ✅ Latest bedtime selection logic: verified for naps later than long_sleep, in-progress records (end unavailable), and deleted/rest exclusion
- ✅ Statistics reconciliation: verified baseline-seeded sums, no-history fallback to 0, and once-per-day gating

## 🐛 FIXES IN v2.9.0-rc2 (reconciliation feedback from #73)

- **Fixed**: `Bedtime Start` / `Bedtime End` long-term statistics rows were created with `state`/`mean`/`sum`/`min`/`max` all `NULL`. These are timestamp values and cannot be represented as long-term statistics; they're now excluded from the statistics import (live sensors are unaffected).
- **Fixed**: Days with multiple sleep sessions (e.g. a nap and an overnight sleep) collided on the same daily statistics timestamp, corrupting cumulative sums (including the reported negative `Total Sleep Duration` sums). Daily sleep statistics now collapse to one record per day, preferring `long_sleep` (consistent with the primary Bedtime Start/End semantics from #49), falling back to the longest session.
- 135 automated tests passing (added 3 new statistics tests covering the above).

---

# Oura Ring v2 Integration v2.8.7

## 🐛 BUG FIXES IN v2.8.7

### Initial OAuth setup now works for new-portal apps (401 on authorization_code exchange)

- **Fixed**: Apps registered on [developer.ouraring.com](https://developer.ouraring.com) could not complete initial setup at all — the config flow aborted with `oauth_unauthorized` ([#71](https://github.com/louispires/Oura-Home-Assistant-Integration/issues/71)).
- **Root cause**: The v2.8.6 fallback only retried the new-portal endpoint on the errors seen during **token refresh**. The **initial** authorization_code exchange against the legacy `https://api.ouraring.com/oauth/token` endpoint is rejected with a `401`, and depending on the Home Assistant version this can surface as a plain `aiohttp.ClientResponseError` rather than the `OAuth2TokenRequestReauthError` the old handler expected — so the fallback never triggered and setup failed outright.
- **Fix**: `OuraOAuth2Implementation._token_request` now catches `aiohttp.ClientResponseError` directly (which `OAuth2TokenRequestReauthError` is a subclass of) and retries against the new-portal endpoint for both `400` and `401` responses, covering the refresh path and the initial code exchange alike. Any other status (e.g. `429`/`5xx`) is left untouched and propagates as before.

### MET-minutes historical statistics unit mismatch fixed

- **Fixed**: `met_min_high`, `met_min_medium`, and `met_min_low` declared `unit: "min"` in statistics metadata while their live sensors are unitless (MET·min is a load quantity, not a duration), causing a recurring `units_changed` repair, recorder warnings on every 5-minute compile, and suppressed long-term statistics for these three sensors ([#70](https://github.com/louispires/Oura-Home-Assistant-Integration/pull/70), thanks @mnestrud).
- **Fix**: `STATISTICS_METADATA` now declares `unit: None` for all three MET-minute sensors, matching `const.py`. Recorder metadata converges with the live sensors and long-term statistics resume.

## 🧪 TESTING & VALIDATION

- ✅ Full Docker suite passing
- ✅ New/updated tests in `test_application_credentials.py`:
  - `test_legacy_401_retries_fallback_and_succeeds` — initial code exchange 401 → retry against fallback → success, `token_url` updated.
  - `test_non_fallback_status_propagates_without_retry` — a non-400/401 status (e.g. 500) is not retried.

---

# Oura Ring v2 Integration v2.8.6

## 🐛 BUG FIX IN v2.8.6

### Token refresh now works for apps registered on the new Oura developer portal

- **Fixed**: Apps registered on the new [developer.ouraring.com](https://developer.ouraring.com) portal fail every token refresh against the legacy `https://api.ouraring.com/oauth/token` endpoint with `400 invalid_request`, causing all 18 endpoints to fail simultaneously on every update cycle ([#68](https://github.com/louispires/Oura-Home-Assistant-Integration/issues/68), root cause of [#61](https://github.com/louispires/Oura-Home-Assistant-Integration/issues/61) / [#54](https://github.com/louispires/Oura-Home-Assistant-Integration/issues/54)).
- **Fix**: A custom `OuraOAuth2Implementation` now tries the legacy endpoint first; on a `400` rejection it transparently retries against `https://moi.ouraring.com/oauth/v2/ext/oauth-token` (the new-portal endpoint) and updates `token_url` permanently for that session so all subsequent refreshes go directly there. Apps registered on the legacy portal are unaffected — they succeed on the first attempt and the fallback never fires.

**Why a fallback rather than a hard switch**: the new endpoint is undocumented and has not been confirmed to accept legacy-portal credentials. The fallback strategy keeps both old and new portal users working without requiring a re-registration or any user action.

## 🧪 TESTING & VALIDATION

- ✅ Full Docker suite passing: **123 tests passed**
- ✅ New tests added for all fallback paths:
  - `test_legacy_success_no_fallback` — legacy endpoint succeeds, `token_url` unchanged.
  - `test_legacy_400_retries_fallback_and_succeeds` — legacy 400 → retry against new endpoint → success, `token_url` updated.
  - `test_fallback_400_propagates_reauth_error` — both endpoints 400 → `OAuth2TokenRequestReauthError` propagates to coordinator → reauthentication prompt appears in HA UI.
  - `test_second_call_goes_directly_to_fallback` — after the switch, subsequent calls use the fallback directly with no extra retry.

---

# Oura Ring v2 Integration v2.8.5

## 🐛 BUG FIXES IN v2.8.5

### Heart rate endpoint now properly triggers reauthentication on rejected refresh token

- **Fixed**: A rejected OAuth refresh token (`OAuth2TokenRequestReauthError`) in the heart-rate endpoint could be absorbed as an ordinary endpoint outage instead of propagating to Home Assistant reauth handling ([#66](https://github.com/louispires/Oura-Home-Assistant-Integration/issues/66), [#67](https://github.com/louispires/Oura-Home-Assistant-Integration/pull/67)).
- **Fix**: Reauth exceptions are now explicitly re-raised from both heart-rate fetch paths (batched and non-batched), allowing the coordinator to raise `ConfigEntryAuthFailed` and surface Home Assistant's reauthentication flow.

### Heart-rate outages are now included in endpoint failure connectivity counts

- **Fixed**: When the heart-rate endpoint failed with non-auth errors, it returned fallback data and was omitted from `failed_endpoints` warning counts, causing underreported values like `17/18` during broad outages.
- **Fix**: Heart-rate fetch fallback behavior is preserved for data-shape stability, but absorbed heart-rate outages are now flagged internally and counted in aggregate connectivity warnings.

## 🧪 TESTING & VALIDATION

- ✅ Full Docker suite passing: **119 tests passed**
- ✅ Added focused coverage for:
  - reauth propagation from batched heart-rate fetch
  - reauth propagation from short-range heart-rate fetch
  - preserved fallback behavior for non-auth heart-rate failures
  - aggregate outage counting that now includes absorbed heart-rate failures

---

# Oura Ring v2 Integration v2.8.4

## 🐛 BUG FIX IN v2.8.4

### Integration no longer prompts to reauthenticate when OAuth token refresh is rejected

- **Fixed**: When Oura's token endpoint rejects a refresh token (HTTP 400), the integration was silently re-serving stale cached data forever instead of surfacing HA's "Reauthenticate" prompt ([#61](https://github.com/louispires/Oura-Home-Assistant-Integration/issues/61), [#64](https://github.com/louispires/Oura-Home-Assistant-Integration/pull/64)).

**Root cause (two-layer bug)**:

1. `asyncio.gather(..., return_exceptions=True)` in `api.py` swallowed `OAuth2TokenRequestReauthError` the same as any ordinary per-endpoint failure — logging it at DEBUG and substituting empty data — so it never reached `coordinator.py` at all.
2. Even if it had reached the coordinator, the blanket `except Exception` handler there would have taken the `if self.data: return self.data` branch (silently treating the update as successful) rather than raising `ConfigEntryAuthFailed`.

**Fix**: `api.py` now scans gathered results for `OAuth2TokenRequestReauthError` and re-raises it before the per-endpoint swallow loop. `coordinator.py` catches it specifically and raises `ConfigEntryAuthFailed`, which triggers HA's reauth UI. All other exception handling (network errors, 401s on optional/scope-limited endpoints) is unchanged.

**Confirmed**: The fix was validated by an affected user — the "Reauthenticate" prompt appeared on the next update cycle and completing the flow restored the integration ([#61](https://github.com/louispires/Oura-Home-Assistant-Integration/issues/61)).

## ✨ NEW IN v2.8.4

### `workouts_today` sensor now exposes today's full workout list as an attribute

- **New attribute** `workouts` on `sensor.oura_ring_workouts_today`: the complete list of today's workouts as returned by the Oura API, including `activity`, `day`, `start_datetime`, `end_datetime`, `intensity`, `source`, and (when present) `label`, `calories`, and `distance` ([#63](https://github.com/louispires/Oura-Home-Assistant-Integration/pull/63)).
- The sensor **state** (count) is unchanged.
- Resets to an empty list when no workouts are recorded for today, consistent with the count resetting to 0.
- Follows the existing `_last_workout_raw` / `workout` attribute pattern used by `last_workout_*` sensors, and the `_tags_today_list` / `tags` pattern on `tags_today`.
- **Use case**: automations and dashboards that need to distinguish between multiple workouts in a day (e.g. a strength session followed by a ride) can now read the full list rather than just the count or the most recent entry.

## 📄 DOCUMENTATION IN v2.8.4

### Redirect URI setup instructions corrected ([#62](https://github.com/louispires/Oura-Home-Assistant-Integration/issues/62))

- `docs/INSTALLATION.md` Step 2 previously told users to register their own HA URL (`https://your-ha.../auth/external/callback`) as the Oura Redirect URI. This integration always sends `https://my.home-assistant.io/redirect/oauth` unconditionally — the previous instructions were both wrong and, for plain `http://` local IPs, not even accepted by Oura's developer portal.
- `docs/FIXING_REDIRECT_URI.md` previously described the relay as conditional on how you access HA, and offered a confusing two-URI "Option A/B". Rewritten to state the behaviour correctly and removed the stale "Alternative: Access HA Directly" section.
- The "OAuth Error: Invalid Redirect URI" troubleshooting entry in `INSTALLATION.md` updated to give a direct, correct answer.

## 🧪 TESTING & VALIDATION

- ✅ 113 automated tests passing (up from 108 in v2.8.3)
- ✅ New tests: `test_process_workout_multiple_today`, `test_process_workout_none_today`, `test_workouts_today_sensor_exposes_workout_list`, `test_workouts_attribute_not_on_other_sensors`, `test_workouts_today_sensor_without_list`

---

# 🐛 Oura Ring v2 Integration v2.8.3 - Show Most Recently Set Up Ring

## 🐛 BUG FIX IN v2.8.3

### Device info shows old ring model/firmware after upgrading to a new ring

- **Fixed**: When a user has multiple ring configurations in their Oura account history (e.g. upgraded from a Gen 3 to an Oura Ring 5), the integration was showing the model and firmware version of an older ring instead of the currently active one ([#60](https://github.com/louispires/Oura-Home-Assistant-Integration/pull/60)).

**Root cause**: Oura's `/ring_configuration` API returns all rings ever set up on the account, not just the current one. The coordinator was taking the first entry in the response list (`ring_config_data[0]`), which is the oldest ring — not necessarily the one in active use.

**Fix**: The coordinator now picks the ring with the **most recent `set_up_at` UTC timestamp**, which is always the currently active ring. Rings without a `set_up_at` value (older API records) fall back safely to the lowest possible timestamp so they are never selected over a ring with a known setup date.

**Robustness improvement**: `_parse_iso_datetime` now always returns a UTC-aware `datetime`, safely normalising naive timestamps that could cause a `TypeError` when mixed with UTC-aware fallback values in the `max()` comparison.

## 🧪 TESTING & VALIDATION

- ✅ 108 automated tests passing
- ✅ New tests: `test_most_recent_config_used_for_multiple_rings` (order-independent, parametrized), `test_first_config_used_when_setup_timestamps_missing` (no-timestamp fallback), `test_naive_timestamp_beats_missing_timestamp` (naive datetime edge case)
- ✅ Fixed async test infrastructure: replaced `pytest-asyncio` with `anyio` for Python 3.14 / pytest 9 compatibility

---

# 🎉 Oura Ring v2 Integration v2.8.2 - Oura API v1.35 + Bedtime Fix

## ✨ NEW IN v2.8.2

### Oura API v1.35 Support

**New sensor: Sleep Analysis Reason** (`sleep_analysis_reason`)

- Exposes how Oura detected your sleep session: `foreground_sleep_analysis` (app sync), `background_sleep_analysis` (Ring 5 passive detection), `bedtime_edit` (manually adjusted), or `background_created_foreground_updated`.
- **Entity category**: Diagnostic.
- **Ring 5 note**: Background sleep analysis (new in API 1.35) allows the Ring 5 to detect and record sleep without requiring an Oura app sync first.

**Ring hardware type display names**

- `or5` hardware type now correctly displays as **"Oura Ring 5"** (previously rendered as "Oura Ring Or5" due to a `.capitalize()` bug).
- `gen4` now displays as **"Oura Ring 4"** (was "Oura Ring Gen4").
- Gen 1–3 now display with proper spacing (e.g., "Oura Ring Gen 3").
- All known hardware types are handled via a lookup dict (`RING_MODEL_NAMES` in `const.py`); unknown future types fall back gracefully.

**New ring color: `deep_rose`**

- Added to the Oura Ring color enum in API 1.35. No code changes required — ring colors are passed through dynamically and are not validated by the integration.

## 🐛 BUG FIX IN v2.8.2

### Bedtime End shows afternoon/evening value just after midnight

- **Fixed**: `sensor.oura_ring_bedtime_end` momentarily showing an incorrect afternoon or evening time (e.g., 17:14, 21:04, 18:04) just after midnight (~00:00:30) before correcting itself hours later to the proper morning wake-up time.

**Root cause**: Oura's `/sleep` API can return multiple completed sleep records for the same `day` — for example, the main overnight sleep (ending ≈08:30) alongside an afternoon nap or brief rest session (ending ≈17:00 or later). The coordinator sorts records by `day` to pick the most recent, but when two records share the same `day` value Python's stable sort preserves the original API response order. If the API returned the shorter nap record last, `[-1]` selected it — causing the wrong `bedtime_end` to display.

**Fix**: Added `total_sleep_duration` as a secondary sort key. Within the same calendar day, the record with the **longest duration** (the overnight sleep) is now always sorted last and selected. A new test (`test_bedtime_prefers_longest_sleep_for_same_day`) verifies this behaviour.

## 📊 ENTITY COUNT UPDATE

- **Previous version**: 68 sensors + 2 binary sensors
- **This version**: 69 sensors + 2 binary sensors (+1 Sleep Analysis Reason diagnostic sensor)

## 🧪 TESTING & VALIDATION

- ✅ 106 automated tests passing (106, up from 105)
- ✅ New test: `test_bedtime_prefers_longest_sleep_for_same_day`

---

# 🛠️ Oura Ring v2 Integration v2.8.1 - Current Heart Rate Freshness Fix

## 🐛 BUG FIX IN v2.8.1

### Current Heart Rate stuck on old data

- **Fixed**: `sensor.oura_ring_current_heart_rate` showing a reading from the previous day instead of the most recent synced value (resolves [#57](https://github.com/louispires/Oura-Home-Assistant-Integration/issues/57)).
- **Fixed**: `sensor.oura_ring_heart_rate_timestamp` not advancing throughout the day.
- `sensor.oura_ring_average_heart_rate`, `min_heart_rate`, and `max_heart_rate` were unaffected by this bug.

**Root cause**: The Oura heart rate API is paginated (oldest-first). The integration never followed the `next_token` links, so it only consumed the first page of results — which contained readings from the beginning of the time window (prior day), not the most recent ones. Data visible in the Oura app was present in the API but unreachable beyond page 1.

**Fix**: Added `_async_get_all_pages()` helper in `api.py` that follows `next_token` pagination until all pages are consumed. `_async_get_heartrate()` now uses this helper for both regular and batched (>30-day) fetches.

**Verification**: A new `tests/live_heartrate_test.py` script lets you confirm freshness against your real Oura account using a Personal Access Token — run it any time to check data lag and page count.

---

# 🛠️ Oura Ring v2 Integration v2.7.1 - Bedtime Sensor Stability Fix

## 🐛 BUG FIXES IN v2.7.1

### Bedtime Start / End Sensor Stability

- **Fixed**: `sensor.oura_bedtime_start` and `sensor.oura_bedtime_end` going **Unknown** after midnight until morning ring sync (affects all ring generations).
- **Fixed**: Bedtime Start showing random/incorrect values during active sleep tracking on some Gen 3 devices ([#49](https://github.com/louispires/oura-v2-custom-component/issues/49)).

**Root cause**: Oura's `/sleep` API returns in-progress sleep records during active sleep tracking with `bedtime_end = null`. The integration was selecting the last record in the response array, which after midnight is the in-progress record for the current night rather than the completed sleep record.

**Fix**:

- Coordinator now filters for **completed** sleep records (both `bedtime_start` and `bedtime_end` present) before selecting the latest.
- Prefers `long_sleep` type (main overnight sleep >3h) over naps when multiple completed records exist for the same day.
- When no completed record is available (ring not yet synced after midnight), **preserves the last known bedtime values** rather than going Unknown.

---

# 🎉 Oura Ring v2 Integration v2.7.0 - Ring Battery Level & Device Info Enrichment

This release adds battery monitoring for your Oura Ring via the new Oura API v1.29 endpoints.

## ✨ FEATURES IN v2.7.0

### New Ring Battery Level Sensor

- **New sensor**: `ring_battery_level` — shows current ring battery percentage (0–100%).
- **Device class**: `battery` — HA automatically renders the appropriate icon and colour.
- **Entity category**: Diagnostic (grouped under device diagnostics, not cluttering the main dashboard).
- **Data source**: New Oura API 1.29 `/v2/usercollection/ring_battery_level` endpoint, fetched with `?latest=true` for efficiency.

### New Ring Charging Binary Sensor

- **New binary sensor**: `ring_charging` — `on` when the ring is in the charger and charging.
- **Device class**: `battery_charging` — automatable (e.g. notifications when charging starts/stops).
- **Data source**: Same battery level endpoint — uses the `charging` field from the latest reading.

### Device Info Enrichment from Ring Configuration

- **Model** in HA device registry now shows ring generation (e.g. `Oura Ring Gen4`, `Oura Ring Gen3`).
- **Firmware version** is now displayed as software version in the HA device card.
- **Data source**: Existing `/v2/usercollection/ring_configuration` endpoint — no new OAuth scope required.
- Falls back gracefully to `Oura Ring` when configuration data is unavailable.

## 📊 ENTITY COUNT UPDATE

- **Previous version**: 61 sensors + 1 binary sensor
- **This version**: 62 sensors + 2 binary sensors

## 🔧 TECHNICAL IMPROVEMENTS

- Extended API fan-out with two new endpoint methods: `_async_get_ring_battery_level` and `_async_get_ring_configuration`.
- Both new endpoints handle 401/404 gracefully and return empty data (consistent with other optional endpoints).
- `device_info` in `sensor.py` and `binary_sensor.py` now dynamically reflects ring hardware from coordinator data.
- Shared `_oura_device_info()` helper in `binary_sensor.py` eliminates duplication between binary sensor entities.

## 🧪 TESTING & VALIDATION

- ✅ Full Docker test suite passing in Home Assistant test environment.
- ✅ 83 automated tests passing.
- ✅ 28 new tests added covering:
  - Ring battery coordinator processing (all edge cases)
  - Ring configuration extraction
  - API error handling (401/404 → empty data)
  - Binary sensor availability and `is_on` logic
  - Device info enrichment (model + firmware version)

---

# 🎉 Oura Ring v2 Integration v2.6.0 - Workout, Session, Tags & Rest Mode

This release introduces the first major post-v2.5.2 feature expansion with new workout/session tracking, tags and rest mode entities, and a sleep efficiency data correctness fix.

## ✨ FEATURES IN v2.6.0

### Sleep Efficiency Correctness Fix

- **Correct source field**: `sleep_efficiency` now comes from detailed sleep data (`sleep_detail.efficiency`) instead of readiness/sleep contributor score fields.
- **Live + historical consistency**: both coordinator processing and long-term statistics import now use the same value source.
- **User impact**: Sleep Efficiency better matches Oura app percentage values.

### New Workout Sensors

- **New sensors (6)**:
  - `workouts_today`
  - `last_workout_type`
  - `last_workout_distance`
  - `last_workout_calories`
  - `last_workout_intensity`
  - `last_workout_duration`
- **Data source**: Oura `workout` endpoint.
- **Historical statistics**: added daily aggregate imports for workout count, distance, calories, and duration.

### New Session Sensors

- **New sensors (2)**:
  - `mindfulness_sessions_today`
  - `meditation_duration_today`
- **Data source**: Oura `session` endpoint.
- **Historical statistics**: added daily aggregate imports for mindfulness session count and meditation duration.

### New Tag Sensors

- **New sensors (2)**:
  - `tags_today`
  - `tag_count_today`
- **Data sources**: Oura `tag` and `enhanced_tag` endpoints.
- **Attributes**: bounded enriched tag metadata is exposed on `tags_today` for easier dashboard and automation use.
- **Historical statistics**: added daily tag count from enhanced tag data.

### New Rest Mode Entities

- **New sensors (2)**:
  - `rest_mode_start`
  - `rest_mode_end`
- **New binary sensor (1)**:
  - `rest_mode`
- **Data source**: Oura `rest_mode_period` endpoint.
- **Behavior**: binary sensor reflects active rest mode state and exposes active period metadata attributes.
- **Historical statistics**: added daily rest mode period count and duration imports.

## 📊 ENTITY COUNT UPDATE

- **Previous version**: 49 sensors
- **This version**: 61 sensors + 1 binary sensor

## 🔧 TECHNICAL IMPROVEMENTS

- Extended API fan-out to include workout, session, tag, enhanced_tag, and rest_mode endpoints.
- Added first binary sensor platform registration and setup for the integration.
- Extended statistics metadata and processors for new daily aggregates.
- Added translation keys for newly introduced entities, including non-English translation files.
- Updated README and project summary docs to reflect the expanded entity set and corrected sleep efficiency behavior.

## 🧪 TESTING & VALIDATION

- ✅ Full Docker test suite passing in Home Assistant test environment.
- ✅ 61 automated tests passing.
- ✅ Added and updated tests for:
  - sleep efficiency source alignment
  - workout/session processing
  - tags and enhanced tag processing
  - rest mode state and binary sensor behavior
  - expanded API endpoint coverage and fixtures

---

# 🎉 Oura Ring v2 Integration v2.5.2 - Timezone & Historical Statistics Fixes

This release combines PR #45 and PR #47 into a single patch release focused on correct current-day data and reliable historical statistics backfill - Thank you @issmirnov

## 🐛 FIXES IN v2.5.2

### Sensors now show today's data in the configured Home Assistant timezone

- **Timezone-aware date window**: Daily fetches now use `hass.config.time_zone` instead of server-local UTC time
- **Exclusive end_date fix**: API requests now include `today + 1 day` so Oura's exclusive `end_date` behavior does not drop the current day
- **User impact**: Daily sensors no longer lag by one day on Home Assistant OS and other UTC-hosted installs

### Historical statistics charts render correctly

- **Metadata alignment**: Duration and cumulative sensors now publish `sum` statistics instead of `mean` when their entity `state_class` is `total` or `total_increasing`
- **Cumulative totals**: Imported `StatisticData.sum` values are now emitted as running totals instead of isolated daily values
- **User impact**: Home Assistant history and statistics charts can render these backfilled sensors correctly

### Historical backfill uses corrected Oura API paths

- **Resilience backfill**: Fixed `sleep_recovery_score`, `daytime_recovery_score`, and `stress_resilience_score` paths
- **Stress backfill**: Fixed stress and recovery duration keys and converted them from seconds to minutes during import
- **SpO2 backfill**: Fixed `spo2_average` to use the nested `spo2_percentage.average` field
- **Readiness backfill**: Added `sleep_regularity` historical import support
- **Cardiovascular Age**: Corrected the backfill field to use `vascular_age`
- **Sleep Time backfill**: Removed broken `sleep_time` backfill from the generic importer because it requires a dedicated transform that live data already handles correctly

## 🧪 TESTING & VALIDATION

- ✅ 53 automated tests passing in the Home Assistant Docker test environment
- ✅ Added timezone-aware date window coverage
- ✅ Added statistics metadata alignment coverage
- ✅ Added cumulative sum coverage for imported statistics

---

# 🎉 Oura Ring v2 Integration v2.5.1 - Data Verification & Sleep Regularity

This release adds data verification attributes and a new Sleep Regularity sensor from the latest Oura API update.

## ✨ FEATURES IN v2.5.1

### New Sleep Regularity Sensor

- **New Sensor**: `sleep_regularity` - Contribution score for sleep schedule consistency (1-100)
- **Data Source**: Extracted from Readiness contributors in the Oura API
- **Use Case**: Track how consistent your sleep schedule is and its impact on your readiness score
- **Category**: Readiness sensors (now 5 total)

### Data Date Attribute

- **New Attribute**: All sensors now include a `data_date` attribute showing which day's data is being displayed
- **Use Case**: Verify that sensor values match the expected date from the Oura app
- **Debugging**: Helps identify any data synchronization issues

## 📊 SENSOR COUNT UPDATE

- **Previous version**: 48 sensors
- **This version**: 49 sensors (+1 new sensor)
- **Total Readiness Sensors**: 5 (added Sleep Regularity Score)

## 🔧 INTERNAL IMPROVEMENTS

- Code cleanup and removal of debug logging
- Improved data processing reliability

## 🧪 TESTING & VALIDATION

- ✅ All automated tests passing
- ✅ Hassfest validation passed
- ✅ HACS compliance verified

---

# 🎉 Oura Ring v2 Integration v2.5.0 - Multiple Account Support

This release enables support for multiple Oura Ring accounts in a single Home Assistant instance!

## ✨ NEW FEATURES IN v2.5.0

### Multiple Account Support

- **Add Multiple Accounts**: You can now configure multiple Oura Ring accounts (e.g., for family members)
- **Unique Account Identification**: Each account is uniquely identified by your Oura user ID
- **Account-Specific Titles**: Config entries show your email address for easy identification
- **No Duplicate Accounts**: The integration prevents adding the same Oura account twice

### Re-authentication Support

- **Token Expiry Handling**: When your OAuth token expires, you'll be prompted to re-authenticate
- **Same Account Enforcement**: Re-authentication ensures you log in with the same Oura account
- **Graceful Recovery**: Automatic recovery from authentication failures

## 🔧 TECHNICAL IMPROVEMENTS

- **User Info API Call**: Integration now fetches user profile during setup to get unique user ID
- **Per-User Unique IDs**: Config entries use Oura user ID instead of domain-wide ID
- **Reauth Flow**: Added proper re-authentication flow following Home Assistant standards
- **Error Handling**: Better error messages for connection issues and invalid responses

## 🧪 TESTING & VALIDATION

- ✅ All 50 automated tests passing (+5 new config flow tests)
- ✅ Hassfest validation passed
- ✅ HACS compliance verified

## 📋 HOW TO ADD MULTIPLE ACCOUNTS

1. **Add Application Credentials for each account** (if not already done):
   - Go to **Settings** → **Devices & Services** → **Application Credentials**
   - Add the OAuth Client ID and Secret for each Oura account's application
2. Go to **Settings** → **Devices & Services**
3. Click **+ Add Integration**
4. Search for **Oura Ring**
5. Select the OAuth credentials for the account you want to add
6. Complete the OAuth flow with that account's Oura login
7. Each account will appear as a separate integration with its email as the title

---

## 🎉 Oura Ring v2 Integration v2.4.0 - Enhanced Sleep & Heart Rate Metrics

This release brings deeper insights into your sleep quality with new bedtime and heart rate sensors!

## ✨ NEW FEATURES IN v2.4.0

### New Sleep Sensors

- **Bedtime Start**: Tracks exactly when you went to sleep
- **Bedtime End**: Tracks exactly when you woke up
- **Use Cases**:
  - Automate lights or blinds based on your actual wake-up time
  - Track sleep schedule consistency over time

### New Heart Rate Sensors

- **Lowest Sleep Heart Rate**: The lowest heart rate recorded during your sleep
- **Average Sleep Heart Rate**: The average heart rate during your sleep
- **Use Cases**:
  - Monitor cardiovascular recovery during sleep
  - Correlate resting heart rate with sleep quality

### Configuration Updates

- **Prevent Historical Re-import**: New option to disable historical data import on reconfiguration
- **Use Case**: Prevents overwriting existing historical data when changing other settings or restarting Home Assistant

## 🐛 BUG FIXES

### Historical Data Sensor Types

- **Fixed**: Incorrect sensor types for some historical data metrics
- **Solution**: Ensure correct sensor types (e.g. duration, score) are applied during historical import
- **Impact**: Historical data now displays with correct units and formatting in graphs

## 📊 SENSOR COUNT UPDATE

- **Previous version**: 44 sensors
- **This version**: 48 sensors (+4 new sensors)
- **Total Sleep Sensors**: 16
- **Total Heart Rate Sensors**: 6

## 🧪 TESTING & VALIDATION

- ✅ All 45 automated tests passing
- ✅ Merged functionality from multiple development branches
- ✅ Validated with Oura API v2

---

## 🎉 Oura Ring v2 Integration v2.3.1 - Historical Data Fix

This release fixes a critical issue where historical data was not linking correctly to sensor entities.

## 🐛 BUG FIXES

### Historical Data Linking

- **Fixed**: Historical data imported during setup was not visible in sensor history graphs.
- **Solution**: Updated statistics import to correctly link data to sensor entities (`sensor.oura_ring_*`) instead of internal IDs.
- **Impact**: Historical data charts should now populate correctly for new installations.

---

## 🎉 Oura Ring v2 Integration v2.3.0 - Heart Health Scope

This release adds support for the new `heart_health` scope and requires user action to enable.

## ⚠️ ACTION REQUIRED

**To enable the new features in this release, you must:**

1. **Update Developer Portal**: Go to [Oura Developer Portal](https://developer.ouraring.com/applications), `View Details` of your application, `Edit` the application, and select `Heart Health` under Scopes.
2. Check `I agree to the Oura API Agreement`
3. Select `Save Changes`
4. **Re-authenticate**: In Home Assistant, go to Settings > Devices & Services > Oura Ring, and delete and re-add the integration to grant the new permission.
5. Ensure that you see `Heart Health Data (VO2 Max, CVA)` and it is selected

## ✨ NEW FEATURES IN v2.3.0

- **Heart Health Scope**: Added support for the `heart_health` OAuth2 scope to access cardiovascular health data.

## 🔧 TECHNICAL IMPROVEMENTS

- Updated OAuth2 scopes list to include `heart_health`.

## 🧪 TESTING & VALIDATION

- ✅ All automated tests passing
- ✅ Hassfest validation passed
- ✅ HACS compliance verified

---

## 🎉 Oura Ring v2 Integration v2.2.0 - Extended Historical Data

This feature release significantly extends historical data capabilities and improves API efficiency!

## ✨ NEW FEATURES IN v2.2.0

### Extended Historical Data Support

- **Increased Maximum**: Historical data now supports up to **48 months (4 years)** of data
- **Month-Based Configuration**: Switched from days to months for easier configuration
- **Default Changed**: Default historical data load changed from 14 days to **3 months (90 days)**
- **Better User Experience**: Configure in intuitive monthly increments (1-48 months)
- **Use Cases**:
  - Import years of historical health data when first setting up
  - Analyze long-term trends and patterns
  - Maintain comprehensive health history in Home Assistant

### API Efficiency Improvements

- **Optimized Batching**: Heartrate data batching increased from 7 days to 30 days per request
- **Fewer API Calls**: Reduced API calls when fetching large historical datasets
- **Example Impact**: Fetching 90 days of data now requires only 3 heartrate requests instead of 13

## 🔧 TECHNICAL IMPROVEMENTS

- Heartrate endpoint now respects Oura's 30-day maximum range per request
- Historical data loading converts months to days automatically (30 days per month)
- **Statistics Compatibility**: Added `unit_class` parameter to statistics metadata for Home Assistant 2026.11+ forward compatibility
- **Mean Type Support**: Added proper `mean_type` configuration for statistics (arithmetic, circular, none)
- **Device Class Mapping**: Automatic mapping of sensor units to appropriate device classes (duration, temperature, energy)
- Updated configuration flow to use month-based validation
- All strings and translations updated to reflect month-based configuration
- **Added `mean_type` parameter**: Now properly specifies `StatisticMeanType` for all statistics (required for Home Assistant 2026.11+)
  - `ARITHMETIC`: For all numeric sensors (scores, durations, heart rates, etc.)
  - `CIRCULAR`: For time-of-day sensors (optimal bedtime start/end)
  - `NONE`: For text/categorical sensors (stress summary, resilience level)

## 🧪 TESTING & VALIDATION

- ✅ All 43 automated tests passing
- ✅ Hassfest validation: 0 invalid integrations  
- ✅ HACS compliance verified
- ✅ Docker-based testing with Home Assistant 2025.11
- ✅ Historical data loading validated with extended timeframes

## 📊 CONFIGURATION UPDATES

- **Previous**: 1-90 days (default 14 days)
- **Current**: 1-48 months (default 3 months, ~90 days)
- **Maximum**: Up to 4 years of historical data

---

## 🎉 Oura Ring v2 Integration v2.1.0 - Feature Release

This feature release adds a new diagnostic sensor and improves documentation for easier installation!

## ✨ NEW FEATURES

### Low Battery Alert Sensor

- **New Sensor**: `low_battery_alert` diagnostic sensor
- **Data Source**: Extracted from Oura sleep data endpoint
- **Type**: Boolean sensor indicating if battery was low during sleep
- **Category**: Diagnostic (hidden from main UI by default)
- **Icon**: `mdi:battery-alert`
- **Default Value**: False when not present in API response
- **Use Cases**:
  - Track ring battery alerts during sleep sessions
  - Create automations for low battery notifications
  - Better understand data quality issues related to battery level

### Documentation Improvements

- **HACS Default Repository**: Updated installation instructions to reflect that Oura Ring is now in HACS default repository
- **Simplified Installation**: Removed custom repository instructions - now just search for "Oura Ring" in HACS
- **Add Integration Button**: Added my.home-assistant.io badge for one-click integration setup
- **Better User Experience**: Streamlined installation process for new users

## 🧪 TESTING & VALIDATION

- ✅ All 43 automated tests passing (4 new tests added)
- ✅ Hassfest validation: 0 invalid integrations  
- ✅ HACS compliance verified
- ✅ Docker-based testing with Home Assistant 2025.11
- ✅ New sensor extraction logic tested with True/False/missing values
- ✅ Boolean sensor entity tests added

## 📊 SENSOR COUNT UPDATE

- **Previous version**: 43 sensors
- **This version**: 44 sensors (+1 new diagnostic sensor)
- **Total Sleep Sensors**: 14 (added Low Battery Alert)

---

## 🐛 Oura Ring v2 Integration v2.0.1 - Network Resilience

This bugfix release improves integration resilience to transient network issues.

## 🐛 BUG FIXES

### Network Resilience Improvements

- **Fixed**: All sensors becoming unavailable during transient network issues (DNS failures, timeouts)
- **Solution**: Coordinator now retains last known sensor values when API is temporarily unreachable
- **Impact**: Sensors maintain their values during network outages instead of showing "Unavailable"

### Reduced Log Spam

- **Fixed**: 44+ ERROR messages flooding logs during network issues
- **Solution**: Network errors now logged as WARNING with single aggregated message when 50%+ endpoints fail
- **Impact**: Cleaner logs with clear indication of network issues and retry timing

### Smart Error Handling

- Individual endpoint failures logged at DEBUG level when not systemic
- Clear warning messages showing when next retry will occur
- Automatic recovery when network connectivity is restored
- Only shows error on first setup if API cannot be reached

### Updated Developer Portal URLs

- **Fixed**: Outdated Oura application management URLs
- **Updated**: Application management now points to `https://developer.ouraring.com/applications`
- **Note**: API documentation remains at `https://cloud.ouraring.com/v2/docs`

## 🧪 TESTING & VALIDATION

- ✅ All 39 automated tests passing
- ✅ Hassfest validation: 0 invalid integrations
- ✅ HACS compliance verified
- ✅ Docker-based testing with Home Assistant 2025.11

---

## 🎉 Oura Ring v2 Integration v2.0.0 - Production Ready

This is a **major milestone release** marking the integration as **production-ready** with critical bug fixes, enhanced reliability, and comprehensive testing!

## 🐛 CRITICAL BUG FIXES IN v2.0.0

### OAuth Token Access Fix

- **Fixed**: OAuth token was being accessed incorrectly, causing `None` token errors
- **Root Cause**: `async_ensure_token_valid()` validates/refreshes but doesn't return the token
- **Solution**: Now properly accesses token via `session.token` property after validation
- **Impact**: Eliminates authentication failures and API call errors

### Entity Category Validation Fix

- **Fixed**: Entity category validation errors preventing sensor creation
- **Root Cause**: Using string `"diagnostic"` instead of `EntityCategory.DIAGNOSTIC` enum
- **Solution**: Imported `EntityCategory` from `homeassistant.helpers.entity` and converted all strings to enums
- **Impact**: All diagnostic sensors now properly categorized and functional

### Coordinator Entry Attribute Fix

- **Fixed**: `AttributeError: 'OuraDataUpdateCoordinator' object has no attribute 'entry'`
- **Root Cause**: Coordinator wasn't storing the ConfigEntry reference needed for unique IDs
- **Solution**: Added `entry: ConfigEntry` parameter to coordinator and stored as instance attribute
- **Impact**: Fixes sensor initialization and multi-account support

## ✨ ENHANCEMENTS IN v2.0.0

### Enum Device Class Support

- **Resilience Level** sensor now has proper enum device class
- **Valid Options**: limited, adequate, solid, strong, exceptional
- **User Experience**: Users can see all possible resilience levels in the UI

### Enhanced Debugging

- Added debug logging for OAuth session state to aid troubleshooting
- Authentication success messages in config flow
- Better error context for API failures

### Documentation Improvements

- **README Updates**: Added ⚠️ warnings for 10 sensors commonly unavailable for new users
- **Sensor Availability**: Clear documentation explaining why certain sensors may be unavailable initially
- **New User Guidance**: Detailed explanation of baseline data collection requirements
- **Corrected Defaults**: Fixed historical data default from 30 to 14 days to match actual code

## 🧪 TESTING & VALIDATION

### Comprehensive Test Suite

- **39 automated tests** all passing
- Docker-based testing with Home Assistant 2025.11
- Tests cover coordinator, sensors, statistics, entity categories, and integration setup
- Validates all bug fixes and enhancements

### Real-World Deployment

- Tested with actual Home Assistant 2025.11 installation
- Verified OAuth flow works correctly
- Confirmed all 43 sensors populate properly
- Validated historical data loading and statistics integration

## 📊 COMPLETE FEATURE SET

All features from v1.2.0 remain available:

- **43 sensors** covering sleep, readiness, activity, heart rate, HRV, stress, resilience, SpO2, fitness, and sleep optimization
- **Historical data loading** with 14-day default (configurable 1-90 days)
- **Long-term statistics** integration for all sensors
- **Home Assistant 2025.11 compliance** with modern entity naming and device grouping
- **OAuth2 authentication** with proper scope handling
- **HACS compatible** for easy installation

## ⚠️ BREAKING CHANGES & UPGRADE NOTES

### 🔴 BREAKING CHANGE: Entity ID Naming Convention

Due to Home Assistant 2025.11 modernization, **all entity IDs have changed**:

**Old format (v1.x.x):**

```
sensor.oura_sleep_score
sensor.oura_readiness_score
sensor.oura_resilience_level
```

**New format (v2.0.0):**

```
sensor.oura_ring_sleep_score
sensor.oura_ring_readiness_score
sensor.oura_ring_resilience_level
```

### 📋 Migration Path to Preserve Historical Data

**Option 1: Rename Device to Keep Old Entity IDs (Recommended)**

This method preserves ALL historical data by keeping your old entity IDs:

1. **Upgrade** to v2.0.0 via HACS
2. **Restart** Home Assistant
3. Go to **Settings** → **Devices & Services** → **Oura Ring**
4. Click on the **Oura Ring** device
5. Click the **⚙️ (gear icon)** at the top right
6. **Rename** the device from "Oura Ring" to **"Oura"**
7. Click the **☰ (burger menu)** at the top right
8. Select **"Rename entities"**
9. This will rename all entities back to the old format (`sensor.oura_*`)
10. ✅ **All your historical data is preserved!**

**Optional:** If you want custom entity names:

- Rename the device again to anything you like (e.g., "Louis' Oura")
- Use "Rename entities" again to update to your preferred naming scheme

**Option 2: Manual Entity Rename (For Custom Names)**

If you want to keep the new `sensor.oura_ring_*` format but preserve history:

1. **Before upgrading**, note down your entity IDs
2. **Upgrade** to v2.0.0 via HACS and restart
3. For each entity, go to **Settings** → **Entities** → search for the entity
4. Click the entity, then click the **⚙️ (gear icon)**
5. Change the **Entity ID** to match your old one
6. Historical data will be preserved for renamed entities

**Option 3: Update All References (No Data Preservation)**

If historical data preservation isn't critical:

1. **Upgrade** to v2.0.0 via HACS
2. **Find & Replace**: Use `sensor.oura_` → `sensor.oura_ring_` in:
   - Automations
   - Scripts
   - Dashboards/Lovelace cards
   - Templates
3. New data will start recording under new entity IDs

### ✅ What Still Works

- **No re-authorization required** - existing OAuth tokens will continue working
- **Historical data preserved** - long-term statistics remain intact
- **Automatic bug fixes** - all bug fixes apply immediately upon upgrade

### 🆕 For New Installations

- Follow standard installation process via HACS
- Entity IDs will use the new `sensor.oura_ring_*` format from the start
- Some sensors may be unavailable initially (see documentation)
- Historical data will load automatically on first setup

## 📈 STABILITY IMPROVEMENTS

- **Production Ready**: All critical bugs resolved
- **Enhanced Reliability**: Proper error handling and validation
- **Better User Experience**: Clear documentation and helpful error messages
- **Tested at Scale**: Validated with comprehensive automated test suite

## 🙏 ACKNOWLEDGMENTS

Special thanks to users who reported issues and provided logs that helped identify and fix these critical bugs!

---

## 🎉 Welcome to Oura Ring v2 Integration v1.2.0

This release adds **comprehensive stress, resilience, SpO2, fitness, and sleep optimization sensors** for deeper health insights, plus **Home Assistant 2025.11 modernization** for improved device grouping and entity naming!

## ✨ NEW FEATURES IN v1.2.0

### 🧬 Code Quality & Maintainability Improvements

#### Phase 5: Entity Categories & Metadata

- **Entity Categories:** Added diagnostic category for 8 technical/secondary sensors
  - Deep/REM sleep percentages, min/max heart rate, breathing disturbance index
  - Target calories, optimal bedtime timestamps
  - Primary health metrics remain in main view, diagnostics hidden by default
- **Improved State Classes:** Changed duration/cumulative sensors from `measurement` to `total`
  - Sleep durations, activity times, stress durations now properly accumulate
  - Steps changed to `total_increasing` for better energy dashboard integration
- **Better HA Integration:** Sensors now properly categorized for energy/statistics dashboards
- **Testing:** Added 6 comprehensive tests validating entity categories and state classes

#### Phase 4: Logging & Token Handling

- **Cleaner Logs:** Removed excessive debug logging for production-ready output
- **Simplified Token Handling:** Streamlined OAuth2 token management in API client
- **Essential Logging Only:** Kept only critical info/error messages for operations
- **Graceful 401 Handling:** Silent handling of unavailable features (SpO2, VO2 Max, etc.)
- **Reduced Noise:** Removed redundant success/progress messages during normal operation

#### Phase 3: Coordinator Refactoring

- **Code Simplification:** Refactored `coordinator.py` from 252 to 241 lines (4.4% reduction)
- **Method Extraction:** Split 162-line `_process_data` method into 12 focused methods for better maintainability
- **Separation of Concerns:** Each data type now has its own processing method:
  - Sleep scores, sleep details, readiness, activity, heart rate
  - Stress, resilience, SpO2, VO2 Max, cardiovascular age, sleep time
- **Testing:** Added 13 comprehensive unit tests for all data processing methods
- **Orchestration:** Main `_process_data` method now delegates to specialized processors

#### Phase 2: Statistics Module Refactoring

- **Code Reduction:** Reduced `statistics.py` from 896 to 435 lines (51.5% reduction)
- **Configuration-Driven Design:** Replaced 11 duplicated functions with single generic processor
- **Helper Functions:** Added 4 reusable utility functions for data transformations
- **Testing:** Added 6 unit tests covering all transformation logic

#### Phase 1: Device Registry & Modern Entity Naming

- **Single Device Entry**: All 43 sensors now properly grouped under one "Oura Ring" device
- **Modern Entity Naming**: Follows HA 2025.11 standards with `has_entity_name=True`
- **Full Translation Support**: Entity names properly translated (currently English)
- **Entry-Scoped Unique IDs**: Prevents conflicts with multiple Oura accounts
- **Testing:** Added 7 unit tests and Docker-based test infrastructure

### 🏠 Home Assistant 2025.11 Modernization

- **Single Device Entry**: All 43 sensors now properly grouped under one "Oura Ring" device
- **Modern Entity Naming**: Follows HA 2025.11 naming standards with `has_entity_name=True`
- **Full Translation Support**: Entity names properly translated (currently English)
- **Entry-Scoped Unique IDs**: Prevents conflicts when using multiple Oura accounts
- **Docker Test Infrastructure**: Automated testing with Home Assistant Docker image

### 🧠 Stress & Recovery Tracking

- **Stress High Duration**: Minutes of elevated stress during the day
- **Recovery High Duration**: Minutes of elevated recovery (low stress)
- **Stress Day Summary**: Daily stress assessment (good/bad/unknown)

### 💪 Resilience & Adaptation

- **Resilience Level**: Your ability to adapt (limited/adequate/solid/strong/exceptional)
- **Sleep Recovery Score**: How well you recovered overnight
- **Daytime Recovery Score**: Your recovery throughout the day
- **Stress Resilience Score**: Your capacity to handle stress

### 🫁 Blood Oxygen Sensing (SpO2) - Gen3 & Oura Ring 4 Only

- **SpO2 Average**: Your average blood oxygen saturation percentage
- **Breathing Disturbance Index**: Indicators of sleep breathing quality

### 💓 Advanced Fitness Metrics

- **VO2 Max**: Your aerobic capacity in ml/kg/min
- **Cardiovascular Age**: Your biological cardiovascular age in years

### 😴 Sleep Optimization

- **Optimal Bedtime Start**: Recommended bedtime window start
- **Optimal Bedtime End**: Recommended bedtime window end

## 📊 SENSOR EXPANSION

- **Previous version**: 30 sensors
- **This version**: 43 sensors (+13 new sensors)
- All new sensors support long-term statistics for historical tracking
- SpO2 and Cardiovascular Age features exclusive to Gen3 and Oura Ring 4

## ⚡ IMPROVEMENTS

- Extended API coverage for all Oura Ring v2 endpoints
- Better health insights with stress and resilience data
- Sleep optimization recommendations built-in
- Fitness tracking capabilities expanded
- All new sensors integrate seamlessly with existing home automation
- **Modern Device Architecture**: All sensors properly group under a single device entry in Home Assistant
- **Improved Entity Names**: Cleaner entity names following HA 2025.11 conventions (e.g., "Sleep Score" instead of "Oura Sleep Score")
- **Translation Framework**: Entity names now support localization through strings.json
- **Better Multi-Account Support**: Entry-scoped unique IDs prevent conflicts with multiple Oura accounts
- **Corrected OAuth Scopes**: Fixed scope names to match Oura's actual API requirements
  - Changed `spo2Daily` → `spo2` (correct scope name)
  - Added `stress` scope (required for stress data endpoints)
  - Added `ring_configuration` scope (for ring configuration data)
  - Added `tag` scope (for user tags)
- **Graceful Error Handling**: 401 errors for unsupported features are handled silently
  - No ERROR log spam for features your ring doesn't support
  - Sensors for unsupported features show as "unavailable"
  - Core functionality (sleep, readiness, activity) unaffected
- **Better Debugging**: Added helpful debug messages explaining when features aren't available
- **Comprehensive Documentation**: Updated all scope references and added troubleshooting guides

## ⚠️ IMPORTANT: Re-authorization Required

To access all new features, users must re-authorize the integration:

1. Remove the Oura Ring integration from Home Assistant
2. Re-add it and complete the OAuth flow with the updated scopes
3. All new sensors and features will then be available

## 📚 COMPLETE SENSOR COUNT BY CATEGORY

- Sleep: 13 sensors
- Readiness: 4 sensors
- Activity: 8 sensors
- Heart Rate: 3 sensors
- **NEW - Stress:** 3 sensors
- **NEW - Resilience:** 4 sensors
- **NEW - SpO2:** 2 sensors (Gen3/Gen4 only)
- **NEW - Fitness:** 2 sensors
- **NEW - Sleep Optimization:** 2 sensors
- **Total:** 43 sensors

---

## ✨ NEW FEATURES IN v1.1.0

This release adds **historical data loading with Long-Term Statistics** to populate your dashboards from day one!

## ✨ NEW FEATURES IN v1.1.0

### 📜 Historical Data Loading with Long-Term Statistics

- **Automatic historical data fetch** on first setup (default: 30 days)
- **Long-Term Statistics import**: All historical data properly stored with timestamps
- **Instant dashboard population**: Works immediately with ApexCharts, History Graph, and Statistics Graph
- **Configurable timeframe**: Choose 7-90 days of historical data
- **One-time fetch**: Historical data only loaded during initial setup
- **Efficient updates**: After initial load, only fetches new data

### 🎛️ Enhanced Configuration

- New option to configure historical data days (7-90 days)
- Historical data setting available in integration options
- Smart detection of first-time setup vs. ongoing updates

### � Long-Term Statistics Support

All 30 sensors now support long-term statistics:

- **Sleep metrics**: All 13 sleep sensors with historical data
- **Readiness metrics**: All 4 readiness sensors with historical data
- **Activity metrics**: All 8 activity sensors with historical data
- **Heart rate**: Daily average heart rate statistics
- **HRV**: Sleep HRV with historical trends

### 🎯 Benefits

- ✅ **Immediate insights**: See 30 days of trends from installation
- ✅ **Proper timestamps**: Each data point has the correct historical date
- ✅ **Database efficiency**: Uses HA's optimized statistics storage
- ✅ **Dashboard ready**: Works with all history visualization cards
- ✅ **API efficient**: Bulk load once, then incremental daily updates

## �🔧 IMPROVEMENTS

- Better logging for historical data loading and statistics import
- More efficient API usage pattern (initial bulk load + incremental updates)
- Follows Oura API best practices for data access
- Statistics database integration for long-term data storage

## 📚 TECHNICAL DETAILS

- New `statistics.py` module for handling long-term statistics
- Automatic import of historical data points with proper timestamps
- Support for both mean and sum statistics where appropriate
- Comprehensive metadata for all sensor types

---

## Previous Release: v1.0.0

This was the **first official release** of the modern Oura Ring custom integration for Home Assistant, built from the ground up using the Oura API v2 with OAuth2 authentication.

## ✨ KEY FEATURES IN v1.0.0

### Comprehensive Health Tracking - 30 Sensors

- **Sleep Monitoring** (13 sensors): Sleep score, durations for all sleep stages, awake time, time in bed, efficiency, restfulness, latency, timing, and stage percentages
- **Readiness Tracking** (4 sensors): Readiness score, temperature deviation, resting heart rate score, HRV balance score
- **Activity Metrics** (8 sensors): Activity score, steps, calories, and activity time by intensity
- **Heart Rate Data** (4 sensors): Current, average, minimum, and maximum heart rate
- **HRV Monitoring** (1 sensor): Average sleep HRV for recovery tracking

### Modern Architecture

- **OAuth2 Authentication**: Secure authentication using Home Assistant's application credentials system
- **Efficient Data Fetching**: Parallel fetching of 5 Oura API v2 endpoints
- **DataUpdateCoordinator**: Optimal data management following Home Assistant best practices
- **Configurable Updates**: Refresh interval configurable from 1-60 minutes (default: 5 minutes)
- **Type-Safe**: Full type hint coverage for reliability
- **Async Throughout**: All operations are asynchronous for performance

### HACS Compatible

- Easy installation through HACS custom repositories
- Automatic updates when new versions are released
- Custom branding with Oura Ring icon

### Accurate Data Interpretation

- Sleep durations from actual measurements (not contribution scores)
- Activity times from actual MET minutes
- Clear distinction between scores and measured values
- Proper handling of null values for optional metrics

## 📊 COMPLETE SENSOR LIST

### Sleep Sensors (13)

1. Sleep Score
2. Total Sleep Duration (hours)
3. Deep Sleep Duration (hours)
4. REM Sleep Duration (hours)
5. Light Sleep Duration (hours)
6. Awake Time (hours)
7. Sleep Efficiency (%)
8. Restfulness (%)
9. Sleep Latency (minutes)
10. Sleep Timing (score)
11. Deep Sleep Percentage (%)
12. REM Sleep Percentage (%)
13. Time in Bed (hours)

### Readiness Sensors (4)

1. Readiness Score
2. Temperature Deviation (°C)
3. Resting Heart Rate Score (contribution score 1-100)
4. HRV Balance Score (contribution score 1-100)

### Activity Sensors (8)

1. Activity Score
2. Steps
3. Active Calories (kcal)
4. Total Calories (kcal)
5. Target Calories (kcal)
6. High Activity Time (minutes)
7. Medium Activity Time (minutes)
8. Low Activity Time (minutes)

### Heart Rate Sensors (4)

1. Current Heart Rate (bpm)
2. Average Heart Rate (bpm)
3. Minimum Heart Rate (bpm)
4. Maximum Heart Rate (bpm)

### HRV Sensors (1)

1. Average Sleep HRV (ms)

## 🚀 GETTING STARTED

### Installation via HACS (Recommended)

1. Open HACS in Home Assistant
2. Go to Integrations
3. Click the three dots → Custom repositories
4. Add: `https://github.com/louispires/oura-v2-custom-component`
5. Category: Integration
6. Install "Oura Ring"
7. Restart Home Assistant

### Configuration

1. **Create Oura Application**
   - Go to [Oura Cloud](https://developer.ouraring.com/applications)
   - Create a new application
   - Save your Client ID and Client Secret

2. **Add Application Credentials**
   - Settings → Devices & Services → Application Credentials
   - Add your Oura Client ID and Secret

3. **Add Integration**
   - Settings → Devices & Services → Add Integration
   - Search for "Oura Ring"
   - Follow the OAuth2 authentication flow

## 📚 DOCUMENTATION

Complete documentation is available in the repository:

- [Installation Guide](https://github.com/louispires/oura-v2-custom-component/blob/main/docs/INSTALLATION.md)
- [Quick Reference](https://github.com/louispires/oura-v2-custom-component/blob/main/docs/QUICKREF.md)
- [Troubleshooting](https://github.com/louispires/oura-v2-custom-component/blob/main/docs/TROUBLESHOOTING.md)
- [Dashboard Examples](https://github.com/louispires/oura-v2-custom-component/blob/main/README.md#dashboard-examples)

## 🎯 WHAT MAKES THIS INTEGRATION SPECIAL

- **Built for Oura API v2**: Uses the latest API with all modern features
- **OAuth2 Security**: Leverages Home Assistant's secure credential system
- **Accurate Data**: Correctly interprets all API fields and data types
- **Well Documented**: Comprehensive guides and dashboard examples
- **Actively Maintained**: Built with modern HA standards (2025)

## 🎯 WHAT MAKES THIS INTEGRATION SPECIAL

- **Built for Oura API v2**: Uses the latest API with all modern features
- **OAuth2 Security**: Leverages Home Assistant's secure credential system
- **Accurate Data**: Correctly interprets all API fields and data types
- **Well Documented**: Comprehensive guides and dashboard examples
- **Actively Maintained**: Built with modern HA standards (2025)

## 💬 SUPPORT

- **Issues**: [GitHub Issues](https://github.com/louispires/oura-v2-custom-component/issues)
- **Discussions**: Use GitHub Discussions for questions and ideas
- **Documentation**: Full guides available in the repository

## 🙏 CREDITS

- Original Oura Component: [nitobuendia/oura-custom-component](https://github.com/nitobuendia/oura-custom-component)
- Oura Ring API: [Oura Cloud API Documentation](https://cloud.ouraring.com/v2/docs)
- Development assisted by: Claude Sonnet 4 (Anthropic AI)

---
