# Data quality matrix: data field by import source

Which data field arrives from which source, and in what quality. Describes GLA as of v1.7.9.7.

**Sources:** `REFERENCE_GARMIN_EXPORT.md` (export families and FIT types), the variant B table in `src/docs/PERSONAL_API.md`, the quality rules in `garmin/quality/_assess.py`, `garmin/garmin_personal_adapter.py`, and the field registry of `maps/garmin_health_map.py` (65 generic fields, each assigned to a row below).

## Sources

| Column | Source |
|---|---|
| A: API | the `garminconnect` library (variant A) |
| B: Personal API | the official Garmin Personal API with the user's own key (variant B) |
| GDPR export | the Garmin account data export (ZIP); the part a value comes from is named in brackets: JSON files or FIT files |

## Scale

The scale is the quality scale GLA uses for a field.

| Symbol | Meaning |
|---|---|
| ● | high: a series over the day (intraday) |
| ◐ | medium: a day value (daily aggregate) |
| ○ | low: only fragments |
| – | not available; in column B it also means that GLA does not fetch or map the value (the API may offer it, unless the cell says it does not) |
| † | the data exists in the export at the quality that follows the marker, but GLA does not read it (for example `† ◐` is a day value that GLA does not read) |
| ? | not established |

**The scale describes resolution and availability, not measurement accuracy.** A day average can be correct although it holds less information than an intraday series.

## Matrix

| Data field | Registry fields | A: API | B: Personal API | GDPR export |
|---|---|---|---|---|
| Heart rate series | `heart_rate_series`, `heart_rate_max/min/avg` | ● | ● for recent days (up to an age of 123 days), older ◐ | ● (FIT, 60 s); ◐ (JSON, minimum and maximum only) |
| Resting heart rate | `resting_heart_rate` | ◐ | ◐ | ◐ (JSON, only `currentDayRestingHeartRate`; `restingHeartRate` is the 7-day average) |
| Stress | `stress_avg/max/series`, `stress_*_duration`, `stress_qualifier` | ● curve | ◐ average and maximum, no curve; rating as text; durations per phase not mapped | ◐ (JSON, average, maximum, durations per phase, no series); † ● (FIT, similar to A, not the same signal) |
| Body Battery | `body_battery_max/min/end/series/level/level_end_of_day` | ● | ◐ day values (highest, lowest, latest) and two level events, no curve | † ● (FIT, nearly identical to A); ○ (JSON, often only a version marker) |
| Sleep | `sleep_duration`, `sleep_*_pct` | ● stages | ◐ the day answer as delivered, no movement series; whether a stage series is in it is not established | ◐ (JSON, stage durations and window; placeholder and off-wrist nights occur); † ● (FIT, stages equal to A) |
| Sleep score | `sleep_score`, `sleep_score_feedback`, `sleep_score_qualifier` | ◐ | ? the answer is taken over as delivered; the fields were not checked | ◐ (JSON, only where the device produced scores) |
| Breathing disruption | `breathing_disruption` | ◐ | – not in the sleep answer | ◐ (JSON, in the sleep file) |
| HRV | `hrv_last_night`, `hrv_weekly_avg`, `hrv_status`, `hrv_feedback` | ◐ night average | ◐ unchanged day answer | ◐ (JSON, weekly average; health status stored, not read); † ● (FIT, values equal to A) |
| SpO2 | `spo2_avg`, `spo2_series` | ● hourly | ● for recent days (up to an age of 123 days) | ◐ (JSON, average and lowest) |
| Respiration | `respiration_avg`, `respiration_series` | ● | ○ only highest and lowest value from the sleep answer | ◐ (JSON, day values); † ● (FIT, only in part of the files) |
| Steps | `steps_total`, `steps_goal`, `steps_series` | ● 15-minute bins | ◐ total and goal | ◐ (JSON, total and goal) |
| Floors, distance | `floors_climbed`, `distance` | ◐ | – not taken over (values did not match A reliably) | ◐ (JSON, floors in metres) |
| Calories, intensity minutes | `calories_resting/active/total`, `intensity_min_moderate/vigorous` | ◐ | ◐ calories total and active, intensity minutes; resting calories not mapped | ◐ (JSON) |
| Heart rate alerts | `hr_alert_count` | ◐ | – not mapped | ◐ (JSON, counter in the daily file; single events are stored and read) |
| Body weight | `body_weight` | ◐ | – not requested | † ◐ (JSON, weight only in part of the change events) |
| Blood pressure | `bp_*` (six fields) | ◐ | – not requested | – not established |
| Hydration | `hydration_ml` | ◐ | – not requested | † ◐ (JSON, hydration log) |
| Fitness age | `fitness_age` | ◐ | – not requested | † ◐ (JSON) |
| VO2max | `vo2max` | ◐ decimal | ◐ the answer is taken over as delivered, not compared with A | † ◐ (JSON, whole numbers, several rows per day) |
| Endurance score, hill score | `endurance_score`, `hill_score` | ◐ | – not taken over | † ◐ (JSON) |
| Training readiness | `readiness_score/level/feedback` | ◐ | – | ◐ (JSON, score almost always filled); † ◐ (FIT, equal to A) |
| Training status, load | `training_status`, `training_load_7d` | ◐ numeric code | – | † ◐ (JSON, text, several entries per day) |
| Acute/chronic load status | `acwr_status` | ◐ | – | † ◐ (JSON, acute load file) |

Two further data types are not generic registry fields but are stored in the raw day:

| Data field | A: API | B: Personal API | GDPR export |
|---|---|---|---|
| Activities | ● | ● the answer is taken over as delivered, not compared with A | ● (JSON summaries, at least as rich as A; FIT original files) |
| Race predictions | ◐ current value only, wrong day without a date | – | ◐ (JSON, one row per day with a date, the best source) |

## Reading the matrix

- Series (●) come only from A and from the FIT part of the export. The JSON part gives day values (◐) almost everywhere.
- B is a source of day values. It has series only for heart rate and SpO2, and only for recent days.
- The export is a second source for the same day, not a superset. What it adds to A: dated race predictions, the stage durations of sleep, the stress durations per phase, and the activities.
- What only the export holds and GLA does not read (†): stress, Body Battery, sleep and HRV series in the FIT files, plus training status, VO2max, endurance and hill score, fitness age, hydration, weight and acute load status in the JSON files.

## Limits

- The export cells assign the documented export fields to the GLA scale. They describe an observed export; other exports and devices can differ.
- The B cells rest on a comparison with A over a small sample; other accounts can differ.
- The A cells are the GLA quality rule for the field (day value or series), not a measurement of a particular archive.
- `?` means the sources above do not establish the value. In column B, "taken over as delivered" means the adapter passes the answer on unchanged; it was not compared with A.
- In column B, "not requested" means that the Personal API client of GLA has no endpoint for the value, and "not mapped" that the answer has no mapping for it.
