"""თბილისის უბნები და მანძილი (ნამდვილი გეოკოდინგი არ გვაქვს: უბნის ცენტრი + ქუჩა ტექსტად)."""
from math import asin, cos, radians, sin, sqrt

# უბანი → (lat, lon), დაახლოებით ცენტრი
DISTRICTS: dict[str, tuple[float, float]] = {
    "ვაკე": (41.7090, 44.7570),
    "საბურთალო": (41.7270, 44.7480),
    "ვერა": (41.7080, 44.7790),
    "მთაწმინდა": (41.6950, 44.7930),
    "ძველი თბილისი": (41.6910, 44.8080),
    "ჩუღურეთი": (41.7130, 44.8000),
    "დიდუბე": (41.7400, 44.7780),
    "ნაძალადევი": (41.7550, 44.7880),
    "ისანი": (41.6930, 44.8360),
    "სამგორი": (41.7020, 44.8650),
    "გლდანი": (41.7900, 44.8100),
    "დიღომი": (41.7600, 44.7300),
}

ROAD_FACTOR = 1.3  # ქუჩებით მანძილი პირდაპირზე გრძელია


def check(district: str) -> str:
    if district not in DISTRICTS:
        raise ValueError(f"უცნობი უბანი: {district}")
    return district


def distance_km(a: str, b: str) -> float:
    """უბნებს შორის მანძილი ქუჩებით (km). ერთ უბანში: 1.5 km."""
    if a == b:
        return 1.5
    (la1, lo1), (la2, lo2) = DISTRICTS[check(a)], DISTRICTS[check(b)]
    h = sin(radians(la2 - la1) / 2) ** 2 + cos(radians(la1)) * cos(radians(la2)) * sin(radians(lo2 - lo1) / 2) ** 2
    return round(2 * 6371 * asin(sqrt(h)) * ROAD_FACTOR, 1)


def minutes_for(km: float) -> int:
    """ქალაქში საშუალოდ ~22 km/სთ."""
    return max(5, round(km / 22 * 60))
