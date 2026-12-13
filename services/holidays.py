from functools import lru_cache
import requests

class HolidayServiceError(Exception):
    """Raised when the public holiday calendar cannot be retrieved."""

@lru_cache(maxsize=4)
def get_ph_holidays(year: int) -> list[dict]:
    """Fetch PH public holidays. Cached per year; network failures are friendly."""
    url = f"https://date.nager.at/api/v3/PublicHolidays/{int(year)}/PH"
    try:
        response = requests.get(url, timeout=5, headers={"User-Agent": "CurriculumChecklistAdvisor/1.0"})
        response.raise_for_status()
        return [{"date": h.get("date"), "name": h.get("localName") or h.get("name")} for h in response.json()]
    except (requests.RequestException, ValueError, TypeError) as exc:
        raise HolidayServiceError("The Philippine term-calendar service is temporarily unavailable. Please try again later.") from exc
