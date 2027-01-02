# What the detection rules find in 2010 to 2025

Made by `scripts/check_detection.py` on 02 January 2027. Every hour of past weather for the centre of Visakhapatnam was given to the same rules that the app uses live.

## Floods recorded: 9

| Recorded at (India time) | Storm in GDACS | Most rain in 24 h | Strongest gust | Severity |
|---|---|---|---|---|
| 06 Jul 2010, 04:00 | - | 145 mm | 36 km/h | High |
| 12 Oct 2014, 09:00 | Hudhud | 172 mm | 150 km/h | High |
| 16 Sep 2015, 01:00 | - | 129 mm | 40 km/h | High |
| 01 Nov 2015, 14:00 | - | 319 mm | 49 km/h | Critical |
| 21 Sep 2018, 03:00 | Four | 117 mm | 45 km/h | High |
| 17 Dec 2018, 20:00 | Phethai | 132 mm | 58 km/h | High |
| 27 Nov 2020, 05:00 | - | 117 mm | 50 km/h | High |
| 27 Sep 2021, 02:00 | Gulab | 170 mm | 76 km/h | High |
| 09 Sep 2024, 02:00 | - | 143 mm | 46 km/h | High |

Heavy rain (64.5 mm or more in 24 hours) came 36 times. The other times would only have been watched.

## Cyclones recorded: 8

| Recorded at (India time) | Storm in GDACS | Most rain in 24 h | Strongest gust | Severity |
|---|---|---|---|---|
| 11 Oct 2014, 11:00 | Hudhud | 172 mm | 150 km/h | Critical |
| 21 Sep 2018, 08:00 | Four | 105 mm | 82 km/h | Medium |
| 10 Oct 2018, 11:00 | Titli | 4 mm | 68 km/h | Medium |
| 15 Dec 2018, 15:00 | Phethai | 114 mm | 103 km/h | High |
| 02 May 2019, 05:00 | Fani | 41 mm | 82 km/h | Medium |
| 26 Sep 2021, 20:00 | Gulab | 163 mm | 76 km/h | Medium |
| 04 Dec 2021, 05:00 | Jawad | 39 mm | 63 km/h | Medium |
| 28 Oct 2025, 09:00 | Montha | 41 mm | 83 km/h | Medium |

Gusts of 62 km/h or more came 53 times, mostly on summer afternoons. That is why wind alone counts only from 89 km/h.

## Earthquakes recorded: 0

USGS lists 7 earthquakes within 500 km. The strongest expected shaking in the city was 1.3 on the Mercalli scale (M 5, 49 km NE of Mulugu, India, 04 December 2024). The app records from 5.

## Limits of this check

- The archive is calculated by a weather model after the event. Live data can differ, so this shows how the rules behave and not how exact the live data is.
- It uses one point in the city. A short cloudburst over one area can be missed.
- Old storm tracks have no time for each point, so the nearest point of the track was used for the whole storm.
- Official warnings of the past are not available, so floods that need a warning as a second sign are not counted.
- Not every date was compared with flood reports. For Hudhud, Gulab and September 2024, newspapers reported damage or flooding in the city.
- Large fires were not checked, because GDACS has no complete history for India.
