# Data sources, assumptions and limitations

Every number the app shows to a family falls into one of three groups:

| Status | Meaning |
|---|---|
| **Sourced** | Taken from an official standard or a published source (linked below). |
| **Modelled** | Calculated by this app's models from the inputs shown; only as good as the model and its assumptions. |
| **Assumption** | A stated, illustrative estimate used to make trade-offs comparable. Not a measurement; it varies by household. |

Guidance is informational and **not medical advice**.

## Live data

| Item | Source |
|---|---|
| Current and forecast air quality (PM2.5, PM10, NO₂, O₃, SO₂, CO, US AQI), weather, city geocoding | [Open-Meteo](https://open-meteo.com/) Air Quality, Forecast and Geocoding APIs (free, no key). If a request fails or is rate-limited, the app switches to calibrated city presets and labels the data **"Modelled estimate"** in the UI. |

## Sourced figures

| Figure used in the app | Value | Source |
|---|---|---|
| WHO 24-hour guideline levels (8-hour for O₃) | PM2.5 15, PM10 45, NO₂ 25, SO₂ 40, O₃ 100 µg/m³ | WHO Global Air Quality Guidelines (2021); table reproduced by the UK Committee on the Medical Effects of Air Pollutants: [COMEAP statement](https://gov.uk/government/publications/comeap-statement-response-to-who-air-quality-guidelines-2021/comeap-statement-response-to-publication-of-the-world-health-organization-air-quality-guidelines-2021) |
| US AQI for PM2.5 ("Good" ends at 9.0 µg/m³, revised 2024) | EPA breakpoints | [US EPA PM NAAQS & AQI fact sheet (2024)](https://www.epa.gov/system/files/documents/2024-02/pm-naaqs-air-quality-index-fact-sheet.pdf) |
| "Cigarette equivalent" | 22 µg/m³ PM2.5 for 24 h ≈ 1 cigarette/day | [Berkeley Earth, *Air Pollution and Cigarette Equivalence*](https://berkeleyearth.org/air-pollution-and-cigarette-equivalence). The authors describe it as a rough rule of thumb for communicating risk, not a dose-response result. |
| N95 filtration | NIOSH-certified to filter ≥ 95% of airborne particles; fit is essential | [CDC/NIOSH: NIOSH-approved particulate filtering facepiece respirators](https://www.cdc.gov/niosh/npptl/topics/respirators/disp_part) |
| DIY MERV-13 box-fan filter clean-air delivery | Published results vary widely (≈ 80–330 CFM for basic designs) | [Wildfire DIY air-cleaner study, PMC9828579](https://pmc.ncbi.nlm.nih.gov/articles/PMC9828579); [UC Davis DIY air-cleaner case study](https://energy.ucdavis.edu/wp-content/uploads/Case-Study_DIY-Portable-Air-Cleaners-083121.pdf) |
| CO₂ absorbed by a mature tree | ≈ 22 kg/year (an average; species and age vary a lot) | [European Commission, *3 billion trees*](https://environment.ec.europa.eu/3-billion-trees) |

## Modelled values

| Output | How it is produced |
|---|---|
| 24-hour PM2.5 / AQI forecast, safe ventilation window, peak hour | Gradient-boosted forecaster (`backend/ai/ml_model.py`), blended with Open-Meteo's hourly forecast when available. The training data, evaluation method and accuracy against a persistence baseline are shown in the **AI Model Lab** tab and returned by `/api/ml/explain`. |
| Indoor PM2.5, inhaled dose, "% lung-dose reduction" in the simulator and recommendations | Single-zone indoor mass-balance model: `dC_in/dt = p·ACH·C_out + S/V − (ACH + k_dep + CADR/V)·C_in`, integrated hourly. Parameters are in the next table. |
| "Cigarette-equivalent" changes | Modelled inhaled dose converted with the Berkeley Earth rule of thumb above. |

## Assumptions (illustrative estimates)

| Assumption | Value used | Notes |
|---|---|---|
| Room volume | 135 m³ (apartment), 180 m³ (house) | Typical family living zone |
| Air changes per hour | 1.65 (windows open), 0.45 (sealed at peak), 0.32 → 1.4 (smart window: sealed except the clean window) | Real homes vary widely |
| Outdoor-to-indoor penetration | 0.88 (open), 0.72 (closed) | |
| Particle deposition rate | 0.25 /h | |
| Purifier clean-air delivery rate | 220 m³/h (DIY box), 360 m³/h (HEPA) | The DIY value sits inside the published range above, on the conservative side |
| Cooking PM2.5 emission during meals | gas 4800, biomass 9500, electric + hood 1400, induction 750 µg/h | Relative ranking matches the literature; absolute values are illustrative |
| Real-world mask protection in the simulator | N95 ≈ 92% (allows for imperfect fit), surgical ≈ 38% | Certification is ≥ 95% for N95; fit leakage lowers real protection |
| Commute CO₂ avoided | ≈ 24.5 kg CO₂e/week ≈ 120 km of average petrol-car driving replaced | Depends on car, distance and occupancy |
| Money saved | Fuel/parking estimates, e.g. ≈ $65/month for the car → metro switch | Rough, location-dependent; shown in USD for consistency |
| Day planner breathing rate | 0.5 m³/h at rest; multipliers rest ×1 (airing out, cooking), walking ×2 (school run, errands), exercise ×3 | Planner dose = Σ hourly forecast PM2.5 × hours × rate × multiplier, using outdoor PM2.5 for every activity (for indoor ones it stands for the outdoor air let in; cooking smoke is not counted). "x% less smoke" compares the chosen hour with the worst hour in the same window. Activities are placed greedily (most to gain first) and avoid each other's hours where possible. |
| Day planner advice thresholds | N95 / move exercise indoors above AQI 150, keep windows shut above AQI 100; one band stricter (100 / 50) for households with children, elderly members or asthma | |
| Other behavioural figures in recommendation text (cabin recirculation, side-street routes, exercise breathing rate, incense/candle spikes, cold-start emissions, gas-stove NO₂ reduction) | Ranges stated in the text | Directionally supported by public-health guidance; exact percentages vary by study and situation |

## Known limitations

- The forecaster is trained on a limited set of cities and months; it is a decision aid for *timing* (when to ventilate), not a regulatory forecast.
- The indoor model is single-zone and ignores ventilation through doors, HVAC systems and occupant activity.
- Community reports are unverified user submissions.
- On free hosting tiers, Open-Meteo can rate-limit shared IP addresses; the app then shows modelled estimates and says so.
