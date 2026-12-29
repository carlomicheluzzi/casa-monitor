"""Fixed Bolzano forecast, bounded HTTPS polling and honest offline cache.

Open-Meteo data CC BY 4.0: https://open-meteo.com/en/licence
No browser geolocation, account, API key or actuator access.
"""
import asyncio
from datetime import date, datetime, timedelta
import json
import time
from urllib.parse import urlencode
from zoneinfo import ZoneInfo

from .model import number, read_json, write_json
from .moon import phase

ROME = ZoneInfo('Europe/Rome')
URL = 'https://api.open-meteo.com/v1/forecast?'+urlencode({
    'latitude':46.4983,'longitude':11.3548,'timezone':'Europe/Rome','forecast_days':4,
    'current':'temperature_2m,relative_humidity_2m,weather_code,is_day,wind_speed_10m',
    'daily':'weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max',
    'temperature_unit':'celsius','wind_speed_unit':'kmh'})
CONDITIONS = {
    0:('Sereno','sun'),1:('Prevalentemente sereno','partly'),2:('Parzialmente nuvoloso','partly'),
    3:('Coperto','cloud'),45:('Nebbia','fog'),48:('Nebbia con brina','fog'),
    51:('Pioviggine debole','rain'),53:('Pioviggine','rain'),55:('Pioviggine intensa','rain'),
    56:('Pioviggine gelata','sleet'),57:('Pioviggine gelata intensa','sleet'),
    61:('Pioggia debole','rain'),63:('Pioggia','rain'),65:('Pioggia intensa','rain'),
    66:('Pioggia gelata','sleet'),67:('Pioggia gelata intensa','sleet'),
    71:('Neve debole','snow'),73:('Neve','snow'),75:('Neve intensa','snow'),77:('Nevischio','snow'),
    80:('Rovesci deboli','rain'),81:('Rovesci','rain'),82:('Rovesci intensi','rain'),
    85:('Rovesci di neve','snow'),86:('Forti rovesci di neve','snow'),
    95:('Temporale','storm'),96:('Temporale con grandine','storm'),99:('Forte temporale con grandine','storm')}


def value(v, low, high):
    if v is None:
        return None
    if not number(v) or not low <= v <= high:
        raise ValueError('Valore meteo non valido')
    return v


def condition(code):
    if type(code) is not int or code not in CONDITIONS:
        raise ValueError('Codice meteo non riconosciuto')
    label, icon = CONDITIONS[code]
    return {'code':code,'description':label,'icon':icon}


def normalize(raw):
    if not isinstance(raw,dict) or raw.get('timezone')!='Europe/Rome':
        raise ValueError('Fuso meteo inatteso')
    units, daily_units = raw['current_units'],raw['daily_units']
    if (units.get('temperature_2m')!='°C' or units.get('wind_speed_10m')!='km/h' or
            units.get('relative_humidity_2m')!='%' or daily_units.get('temperature_2m_max')!='°C' or
            daily_units.get('temperature_2m_min')!='°C' or daily_units.get('precipitation_probability_max')!='%'):
        raise ValueError('Unità meteo non supportate')
    current, daily = raw['current'],raw['daily']
    at = datetime.fromisoformat(current['time'])
    if at.tzinfo is not None or current.get('is_day') not in (0,1):
        raise ValueError('Orario meteo non valido')
    now = dict(at=at.replace(tzinfo=ROME).timestamp(),temperature_c=value(current['temperature_2m'],-90,65),
               humidity_percent=value(current['relative_humidity_2m'],0,100),
               wind_kmh=value(current['wind_speed_10m'],0,350),is_day=bool(current['is_day']),
               **condition(current['weather_code']))
    times = daily['time']
    keys = ('weather_code','temperature_2m_min','temperature_2m_max','precipitation_probability_max')
    if not isinstance(times,list) or not 1<=len(times)<=4 or any(not isinstance(daily[k],list) or len(daily[k])!=len(times) for k in keys):
        raise ValueError('Previsioni incomplete')
    days = []
    for i, day in enumerate(times):
        if date.fromisoformat(day).isoformat()!=day or days and day<=days[-1]['date']:
            raise ValueError('Data previsione non valida')
        low, high = value(daily['temperature_2m_min'][i],-90,65),value(daily['temperature_2m_max'][i],-90,65)
        if low is not None and high is not None and low>high:
            raise ValueError('Temperature min/max non valide')
        days.append(dict(date=day,min_c=low,max_c=high,rain_percent=value(daily['precipitation_probability_max'][i],0,100),
                         **condition(daily['weather_code'][i])))
    return {'current':now,'days':days}


class Weather:
    def __init__(self, data):
        self.path = data/'weather-cache.json'
        self.data, self.fetched_at, self.failed = None, None, False
        self.task = None
        self.retry = asyncio.Event()
        cached = read_json(self.path,{})
        try:
            if isinstance(cached,dict) and cached.get('schema')==1 and number(cached['fetched_at']):
                self.data = normalize(cached['raw'])
                self.fetched_at = cached['fetched_at']
        except (ValueError,TypeError,KeyError,AttributeError,OverflowError):
            pass

    async def refresh(self, session):
        try:
            async with session.get(URL,allow_redirects=False) as response:
                if response.status!=200:
                    raise ValueError('Risposta meteo non valida')
                chunks, size = [],0
                while chunk := await response.content.read(16384):
                    size += len(chunk)
                    if size>128000:
                        raise ValueError('Risposta meteo troppo grande')
                    chunks.append(chunk)
                raw = b''.join(chunks)
            source = json.loads(raw)
            parsed = normalize(source)
            fetched = time.time()
            write_json(self.path,{'schema':1,'fetched_at':fetched,'raw':source})
            self.data,self.fetched_at,self.failed = parsed,fetched,False
            return True
        except asyncio.CancelledError:
            raise
        except Exception:
            self.failed = True
            return False

    def snapshot(self, at=None):
        at = time.time() if at is None else at
        today = datetime.fromtimestamp(at,ROME).date()
        age = at-self.fetched_at if self.fetched_at is not None else None
        usable = self.data is not None and age is not None and 0<=age<=86400
        days = self.data['days'] if usable else []
        current = self.data['current'] if usable and abs(at-self.data['current']['at'])<=7200 else None
        status = 'fresh' if usable and age<=5400 and not self.failed and current else 'cached' if usable else 'unavailable' if self.failed or self.data else 'waiting'
        return {'city':'Bolzano','timezone':'Europe/Rome','moon':phase(at),
                'weather':dict(status=status,fetched_at=self.fetched_at,age_s=round(age) if age is not None else None,
                    current=current,today=next((d for d in days if d['date']==today.isoformat()),None),
                    forecast=[d for d in days if today.isoformat()<d['date']<=(today+timedelta(days=3)).isoformat()],
                    source='Open-Meteo',source_url='https://open-meteo.com/',licence_url='https://creativecommons.org/licenses/by/4.0/')}

    async def start(self):
        import aiohttp
        async def loop():
            async with aiohttp.ClientSession(trust_env=False,timeout=aiohttp.ClientTimeout(total=10)) as session:
                while True:
                    ok = await self.refresh(session)
                    try:
                        await asyncio.wait_for(self.retry.wait(), 1800 if ok else 300)
                        self.retry.clear()
                    except asyncio.TimeoutError:
                        pass
        self.task = asyncio.create_task(loop())

    async def close(self):
        if self.task:
            self.task.cancel()
            await asyncio.gather(self.task,return_exceptions=True)
