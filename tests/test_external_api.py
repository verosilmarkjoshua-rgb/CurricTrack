import unittest
from unittest.mock import patch, Mock
import requests
from services.holidays import get_ph_holidays, HolidayServiceError

class TestHolidayService(unittest.TestCase):
 def setUp(self): get_ph_holidays.cache_clear()
 @patch('services.holidays.requests.get')
 def test_returns_normalized_holidays(self,mock_get):
  response=Mock(); response.json.return_value=[{'date':'2026-01-01','localName':'New Year'}]; mock_get.return_value=response
  self.assertEqual(get_ph_holidays(2026),[{'date':'2026-01-01','name':'New Year'}]); mock_get.assert_called_once()
 @patch('services.holidays.requests.get')
 def test_api_failure_raises_friendly_error(self,mock_get):
  mock_get.side_effect=requests.Timeout()
  with self.assertRaises(HolidayServiceError): get_ph_holidays(2027)

if __name__=='__main__': unittest.main()
