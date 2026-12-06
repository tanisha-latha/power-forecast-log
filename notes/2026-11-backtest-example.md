# November 2026: biggest misses

**Source:** walk-forward backtest (an example of the format, not the live record). 30 days scored; mean absolute error **$15/MWh** for the model, $19 for the last settled day and $25 for the 7-day average.
On-peak (HE08-HE23): mean absolute error **$19/MWh** for the model, $25 for the last settled day and $31 for the 7-day average.
Off-peak: mean absolute error **$7/MWh** for the model, $12 for the last settled day and $14 for the 7-day average.

## The five biggest misses

| Day | Forecast | Actual | Miss | Top hour | Hours at $300+ | Wind, forecast → observed (km/h) | Temp, forecast → observed (°C) | Load vs last settled day |
|---|---:|---:|---:|---|---:|---|---|---:|
| Mon Nov 30 | $57 | $147 | -$90 | HE18 at $653 | 2 | 7 → 9 | -3.5 → -3.9 | +2.4% |
| Sun Nov 1 | $49 | $109 | -$60 | HE19 at $553 | 2 | 11 → 13 | -1.1 → -1.5 | -3.9% |
| Fri Nov 20 | $60 | $28 | $33 | HE11 at $88 | 0 | 15 → 18 | -4.3 → -4.0 | +1.4% |
| Wed Nov 4 | $58 | $33 | $24 | HE09 at $91 | 0 | 16 → 14 | 2.6 → 2.4 | -1.1% |
| Sun Nov 22 | $56 | $32 | $24 | HE10 at $50 | 0 | 9 → 12 | -8.2 → -6.7 | -1.0% |

## What happened

### Mon Nov 30: forecast $57, actual $147

- Forecast under by $90/MWh.
- 2 hours at $300 or more, 37% of the day's price total. Top hour: HE18 at $653.
- Wind came in 2 km/h above the forecast the model used.
- Temperature was 0.4°C colder than forecast.
- Average load was 2.4% higher than on the last settled day.
- Outage and capability snapshots weren't being collected yet for this day.
- **My read:** _to write_
- **What I'd change:** _to write_

### Sun Nov 1: forecast $49, actual $109

- Forecast under by $60/MWh.
- 2 hours at $300 or more, 38% of the day's price total. Top hour: HE19 at $553.
- Wind came in 2 km/h above the forecast the model used.
- Temperature was 0.4°C colder than forecast.
- Average load was 3.9% lower than on the last settled day.
- Outage and capability snapshots weren't being collected yet for this day.
- **My read:** _to write_
- **What I'd change:** _to write_

### Fri Nov 20: forecast $60, actual $28

- Forecast over by $33/MWh.
- Wind came in 3 km/h above the forecast the model used.
- Temperature was 0.3°C warmer than forecast.
- Average load was 1.4% higher than on the last settled day.
- Outage and capability snapshots weren't being collected yet for this day.
- **My read:** _to write_
- **What I'd change:** _to write_

### Wed Nov 4: forecast $58, actual $33

- Forecast over by $24/MWh.
- Wind came in 2 km/h below the forecast the model used.
- Temperature was 0.2°C colder than forecast.
- Average load was 1.1% lower than on the last settled day.
- Outage and capability snapshots weren't being collected yet for this day.
- **My read:** _to write_
- **What I'd change:** _to write_

### Sun Nov 22: forecast $56, actual $32

- Forecast over by $24/MWh.
- Wind came in 4 km/h above the forecast the model used.
- Temperature was 1.6°C warmer than forecast.
- Average load was 1.0% lower than on the last settled day.
- Outage and capability snapshots weren't being collected yet for this day.
- **My read:** _to write_
- **What I'd change:** _to write_

---
<sub>Generated 2026-12-06 by the daily job. Observed weather is Open-Meteo's ERA5 archive; forecast weather is what the model used. Spike hours use a $300/MWh threshold.</sub>
