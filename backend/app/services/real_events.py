"""Two test scenarios that replay real disasters in Visakhapatnam: Cyclone Hudhud and the Cyclone Gulab floods.

Every event is marked real or invented:
- real: the source says it. What the source leaves out, but the app needs, is named in `note`.
- invented: calls for help, rumours and hospital numbers. Single SOS calls were never published, so these are
  written for places that were really hit. `note` says which fact they build on.
REAL_EVENTS.md lists the facts and sources. Places were looked up in OpenStreetMap.
"""
from dataclasses import dataclass
from datetime import datetime

SOURCES = {  # name, address
    "imd_hudhud": ("India Meteorological Department, Hudhud report (2014)",
                   "https://rsmcnewdelhi.imd.gov.in/uploads/report/26/26_fac6af_hud.pdf"),
    "imd_gulab": ("India Meteorological Department, Gulab report (2021)",
                  "https://rsmcnewdelhi.imd.gov.in/uploads/report/26/26_dd64de_Cyclonic%20Storm%20GULAB%20over%20eastcentral%20and%20adjoining%20northeast%20Bay%20of%20Bengal.pdf"),
    "dc_hudhud": ("Deccan Chronicle, 12 October 2014",
                  "https://www.deccanchronicle.com/141012/nation-current-affairs/article/very-severe-cyclone-hudhud-gathers-force-hit-andhra-pradesh"),
    "dh_live": ("Deccan Herald live updates, 12 October 2014",
                "https://www.deccanherald.com/amp/story/india%2Flive-uprooted-trees-electric-poles-2218701"),
    "dh_hudhud": ("Deccan Herald, 13 October 2014",
                  "https://www.deccanherald.com/amp/story/india%2Fcommunication-transport-power-hit-vizag-2219642"),
    "hans": ("The Hans India, 13 October 2014",
             "https://www.thehansindia.com/posts/index/Andhra-Pradesh/2014-10-13/Vizag-battered/111433"),
    "ians": ("IANS in The Weekend Leader, 13 October 2014",
             "https://www.theweekendleader.com/Headlines/3131/relief-operations-begin-in-cyclonehit-andhra.html"),
    "aljazeera": ("Al Jazeera, 13 October 2014",
                  "https://www.aljazeera.com/news/2014/10/13/relief-efforts-under-way-after-cyclone-hudhud"),
    "wiki": ("Wikipedia, Cyclone Hudhud, which cites The Hindu and The Indian Express",
             "https://en.wikipedia.org/wiki/Cyclone_Hudhud"),
    "toi": ("The Times of India, September 2021", "https://www.inkl.com/news/vizag-flooded-rains-break-30-year-record"),
    "hindu": ("The Hindu, 27 September 2021",
              "https://www.inkl.com/news/cyclone-gulab-landfall-heavy-rains-flood-low-lying-areas-in-the-vizag-fishermen-cautioned"),
    "hindu_trail": ("The Hindu, September 2021",
                    "https://www.inkl.com/news/cyclone-gulab-leaves-a-trail-of-destruction-in-north-coastal-andhra"),
    "yovizag": ("Yo! Vizag, 27 September 2021",
                "https://www.yovizag.com/cyclone-gulab-wreaks-havoc-in-vizag-light-rainfall-likely-in-next-24-hours/"),
    "lokmat": ("Lokmat Times, 27 September 2021",
               "https://www.lokmattimes.com/national/cyclone-gulab-visakhapatnam-airport-faces-severe-waterlogging/amp"),
    "gdacs_hudhud": ("GDACS storm track, with wind and rain from the Open-Meteo archive",
                     "https://www.gdacs.org/report.aspx?eventid=1000103&episodeid=19&eventtype=TC"),
    "gdacs_gulab": ("GDACS storm track, with wind and rain from the Open-Meteo archive",
                    "https://www.gdacs.org/report.aspx?eventid=1000834&episodeid=24&eventtype=TC"),
}


@dataclass(frozen=True)
class Event:
    when: datetime  # India time
    action: str
    data: dict
    real: bool
    source: str | None  # a key of SOURCES. For an invented event, the fact it builds on.
    note: str

    def label(self) -> dict:
        name, url = SOURCES[self.source] if self.source else (None, None)
        return {"time": f"{self.when.day} {self.when:%b %Y, %H:%M}", "real": self.real, "note": self.note,
                "source": name, "url": url}


INVENTED = {"time": None, "real": False, "note": "", "source": None, "url": None}  # the three written stories


def real(when: str, action: str, source: str, data: dict, note: str = "") -> Event:
    return Event(datetime.fromisoformat(when), action, data, True, source, note)


def news(when: str, source: str, content: str, note: str = "") -> Event:
    """A real report in our own words. The date is in the text, because other users see it in their news list."""
    moment, name = datetime.fromisoformat(when), SOURCES[source][0]
    text = f"Replay of {moment.day} {moment:%B %Y}: {content}"
    return Event(moment, "news", dict(source=name, content=text), True, source, note)


def invented(when: str, action: str, data: dict, note: str = "", source: str | None = None) -> Event:
    return Event(datetime.fromisoformat(when), action, data, False, source, note)


def sos(when: str, lat: float, lon: float, kind: str, severity: str, people: int, text: str, note: str, source: str) -> Event:
    return invented(when, "sos", dict(lat=lat, lon=lon, emergency_type=kind, severity=severity, people=people, note=text),
                    note, source)


def checked(when: str, source: str, name: str, lat: float, lon: float, rain: float, gust: float) -> Event:
    """What the automatic detection would have read at this time. The app judges it with the same rules as live data."""
    storm = dict(name=name, lat=lat, lon=lon, url=SOURCES[source][1])
    return real(when, "observe", source, dict(storms=[storm], rain_24h_mm=rain, gust_kmh=gust),
                "Saved measurements from that day, so this is a test of the rules. The archive is calculated afterwards and can differ from live data.")


HOUR = "The source does not give the hour."

HUDHUD = [
    checked("2014-10-11 05:30", "gdacs_hudhud", "Cyclone Hudhud", 16.0, 85.8, 0, 44.3),
    checked("2014-10-11 11:30", "gdacs_hudhud", "Cyclone Hudhud", 16.0, 85.2, 0.4, 65.9),
    checked("2014-10-12 05:30", "gdacs_hudhud", "Cyclone Hudhud", 17.2, 84.2, 24.4, 118.4),
    real("2014-10-12 08:30", "start", "imd_hudhud",
         dict(type="CYCLONE", severity="HIGH", lat=17.70, lon=83.30, radius_km=1.5, water_level_m=0),
         "The centre is where the cyclone crossed the coast. The size of the circle is our estimate: wind damage was city-wide."),
    news("2014-10-12 08:30", "imd_hudhud", "12 cm of rain fell at Visakhapatnam airport in the last 24 hours."),
    sos("2014-10-12 09:20", 17.7040, 83.2965, "EVACUATION", "MEDIUM", 6, "Our roof sheets are coming loose, we are near the harbour",
        "Homes in the city lost their roofs.", "aljazeera"),
    news("2014-10-12 10:42", "imd_hudhud", "A gust of 260 km/h was measured at Visakhapatnam."),
    news("2014-10-12 11:05", "dh_live", "Cyclone Hudhud has reached the Visakhapatnam coast."),
    invented("2014-10-12 11:30", "road", dict(lat=17.7352, lon=83.3209, radius_km=0.2, reason="Fallen trees at Maddilapalem"),
             "More than 1,000 trees fell and highways were blocked. The exact spot is ours.", "dc_hudhud"),
    real("2014-10-12 12:30", "change", "imd_hudhud", dict(radius_km=2.6, water_level_m=1.4),
         "The cyclone crossed between 12:00 and 13:00. 1.4 m is the storm surge at the port tide gauge, used here as the water "
         "level. The size of the circle is our estimate."),
    news("2014-10-12 12:45", "imd_hudhud", "Hudhud is crossing the coast over Visakhapatnam with winds of 170 to 180 km/h. "
         "The sea rose 1.4 m above the normal tide.", "The time of the highest sea level is not given."),
    sos("2014-10-12 13:00", 17.7020, 83.2920, "TRAPPED", "CRITICAL", 3, "Sea water around the house, one person injured by a falling sheet",
        "The port tide gauge measured the surge near here.", "imd_hudhud"),
    sos("2014-10-12 13:20", 17.7280, 83.3415, "MEDICAL", "HIGH", 2, "Deep cuts from broken window glass",
        "Window panes shattered across the city.", "dc_hudhud"),
    invented("2014-10-12 13:45", "message", dict(channel="SMS", content="Wall collapsed in the Andhra University campus, 2 students injured and bleeding, please send an ambulance"),
             "Walls collapsed at six university structures.", "wiki"),
    news("2014-10-12 14:05", "dh_live", "The weather department says the worst is over, the centre of the storm is now on land."),
    invented("2014-10-12 14:30", "hospital", dict(name="Riverside Hospital", available_beds=3, icu_capacity=1, ambulances=1),
             "No hospital numbers were found for this day. The hospital is one of the app's sample places."),
    news("2014-10-12 15:00", "hans", "There is no power in the city and phones do not work. Fallen trees, poles and cables lie on all roads.", HOUR),
    invented("2014-10-12 15:20", "news", dict(source="Invented rumour", content="The sea is now 6 m deep in the whole city!"),
             "Added to test the news check."),
    sos("2014-10-12 16:10", 17.7375, 83.3290, "EVACUATION", "HIGH", 8, "The roof is gone and rain is coming in, two children with us",
        "Homes in the city lost their roofs.", "aljazeera"),
    news("2014-10-12 16:30", "dh_hudhud", "Cell towers and power lines are down. Some high-rise flats at Hanmanthuvaka have cracks.", HOUR),
    sos("2014-10-12 17:15", 17.7449, 83.2492, "TRAPPED", "HIGH", 4, "Our car is stuck between fallen trees on the highway",
        "Police and rescue teams freed people who were stuck in vehicles on highways.", "wiki"),
    real("2014-10-12 19:00", "change", "hans", dict(radius_km=1.8, water_level_m=0, measured=110),
         "Around 19:00 the weather department lowered Hudhud to a severe cyclone, with winds of 100 to 110 km/h. The smaller circle and "
         "the end of the high water are our estimates."),
    sos("2014-10-13 08:00", 17.7357, 83.2925, "SUPPLIES", "LOW", 12, "No drinking water since yesterday, need water and first aid",
        "Drinking water, milk and fuel ran short on this day.", "ians"),
    news("2014-10-13 09:00", "ians", "Trees, poles and debris still block roads in Visakhapatnam. The city has no power for a second day, "
         "and drinking water is short.", HOUR),
]

GULAB = [
    checked("2021-09-26 17:30", "gdacs_gulab", "Cyclone Gulab", 18.5, 84.5, 11.0, 32.0),
    news("2021-09-26 22:00", "imd_gulab", "Cyclone Gulab crossed the coast 20 km north of Kalingapatnam between 19:30 and 20:30, "
         "with winds of 75 to 85 km/h."),
    news("2021-09-26 22:10", "toi", "About 9 cm of rain has fallen at Simhachalam so far."),
    checked("2021-09-26 23:30", "gdacs_gulab", "Cyclone Gulab", 18.3, 83.5, 58.0, 71.3),
    news("2021-09-26 23:45", "hindu", "Almost all parts of Visakhapatnam have lost power.", "The source says late Sunday night."),
    sos("2021-09-27 01:30", 17.7210, 83.2855, "EVACUATION", "MEDIUM", 5, "Rain water is coming into the house",
        "Water entered houses in Gnanapuram.", "hindu"),
    checked("2021-09-27 02:00", "gdacs_gulab", "Cyclone Gulab", 18.3, 83.5, 125.7, 76.0),
    real("2021-09-27 02:10", "start", "hindu",
         dict(type="FLOOD", severity="MEDIUM", lat=17.7300, lon=83.2800, radius_km=1.5, water_level_m=0.6),
         "Kancharapalem and Gnanapuram were flooded during this night. The time, water depth and size of the circle are our estimates."),
    sos("2021-09-27 02:30", 17.7245, 83.2938, "MEDICAL", "CRITICAL", 1, "Elderly person cannot breathe, no power and water in the street",
        "Railway New Colony had more than 300 mm of rain in a day.", "yovizag"),
    real("2021-09-27 03:00", "road", "yovizag", dict(lat=17.7690, lon=83.2480, radius_km=0.3, reason="Landslides on the Simhachalam hill road"),
         "The hill roads to the temple were closed. The hour and the exact spot are our estimates."),
    real("2021-09-27 03:30", "another", "yovizag",
         dict(type="FLOOD", severity="MEDIUM", lat=17.6850, lon=83.2120, radius_km=1.0, water_level_m=0.5),
         "The roads of Gajuwaka were completely flooded after more than 250 mm of rain. The hour, water depth and size of the circle are our estimates."),
    sos("2021-09-27 03:45", 17.6870, 83.2100, "TRAPPED", "HIGH", 4, "Car stopped in deep water, we cannot open the doors",
        "The roads of Gajuwaka were completely flooded.", "yovizag"),
    sos("2021-09-27 04:20", 17.7305, 83.2780, "EVACUATION", "HIGH", 9, "Water is up to the waist, old people with us",
        "Kancharapalem was flooded, and water was waist-deep in some colonies.", "toi"),
    real("2021-09-27 05:00", "change", "toi", dict(radius_km=1.9, water_level_m=1.0),
         "Water was waist-deep in some colonies, used here as 1 m. The size of the circle is our estimate."),
    news("2021-09-27 05:00", "hindu", "Adavivaram has had 319 mm of rain, the most in the city. Police are turning traffic away from flooded areas."),
    real("2021-09-27 05:30", "road", "hindu_trail", dict(lat=17.7190, lon=83.2920, radius_km=0.2, reason="Chavulamadam bridge cut off by water"),
         "The hour and the exact spot are our estimates."),
    invented("2021-09-27 06:00", "message", dict(channel="CALL", content="We are 7 people stuck on the roof in Thatichetlapalem, water all around, please help"),
             "Thatichetlapalem was flooded.", "hindu"),
    invented("2021-09-27 06:30", "news", dict(source="Invented rumour", content="The reservoir dam has broken, water is 5 m deep across the city!"),
             "Added to test the news check."),
    invented("2021-09-27 07:00", "hospital", dict(name="Riverside Hospital", available_beds=2, icu_capacity=1, ambulances=1),
             "No hospital numbers were found for this day. The hospital is one of the app's sample places."),
    news("2021-09-27 08:30", "imd_gulab", "28 cm of rain was measured at Visakhapatnam in the last 24 hours."),
    sos("2021-09-27 09:00", 17.7357, 83.2925, "SUPPLIES", "LOW", 10, "Food is wet, need drinking water and first aid",
        "Thatichetlapalem was flooded.", "hindu"),
    news("2021-09-27 09:30", "toi", "88 colonies are under water. This was the most rain in one day for 30 years.", HOUR),
    news("2021-09-27 11:00", "lokmat", "Visakhapatnam airport is waterlogged after the rain and the release of water from the Meghadri Gedda "
         "reservoir. Boarding was delayed for a while.", HOUR),
]
