#!/usr/bin/env python3
"""取门店城市未来天气（默认 open-meteo，约 16 日预报 + 可选 30 日气候均值）。
用法:
  python3 fetch_weather.py --city 肥东 --lat 31.887 --lon 117.469 --out /workspace/feidong_20261106/page_reads/weather.json
  python3 fetch_weather.py --city 合肥 --out ...   # 若无 lat/lon，用内置城市表
"""
from __future__ import annotations
import argparse, json, os, sys, urllib.parse, urllib.request
from datetime import datetime

CITY_LL = {
    '肥东': (31.887, 117.469),
    '合肥': (31.820, 117.227),
    '肥东县': (31.887, 117.469),
    '安徽省合肥市肥东县': (31.887, 117.469),
}
CODE = {0:'晴',1:'大部晴',2:'少云',3:'阴',45:'雾',48:'沉积雾',51:'毛毛雨',53:'毛毛雨',55:'毛毛雨',
        61:'小雨',63:'中雨',65:'大雨',71:'小雪',73:'中雪',75:'大雪',80:'阵雨',81:'阵雨',82:'强阵雨',95:'雷雨'}

def get(url):
    req = urllib.request.Request(url, headers={'User-Agent': 'deku-diag-weather/1.0'})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read().decode('utf-8'))

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--city', required=True)
    ap.add_argument('--lat', type=float, default=None)
    ap.add_argument('--lon', type=float, default=None)
    ap.add_argument('--out', required=True)
    a = ap.parse_args()
    lat, lon = a.lat, a.lon
    if lat is None or lon is None:
        if a.city not in CITY_LL:
            print('未知城市，请传 --lat --lon', file=sys.stderr); sys.exit(2)
        lat, lon = CITY_LL[a.city]
    url = (
        'https://api.open-meteo.com/v1/forecast?'
        + urllib.parse.urlencode({
            'latitude': lat, 'longitude': lon,
            'daily': 'weathercode,temperature_2m_max,temperature_2m_min,precipitation_sum,precipitation_probability_max,windspeed_10m_max',
            'timezone': 'Asia/Shanghai', 'forecast_days': 16,
        })
    )
    d = get(url)
    daily = d.get('daily') or {}
    days = []
    for i, dt in enumerate(daily.get('time') or []):
        wc = (daily.get('weathercode') or [None])[i] if i < len(daily.get('weathercode') or []) else None
        days.append({
            'date': dt, 'weathercode': wc, 'sky': CODE.get(wc, f'码{wc}'),
            't_max': (daily.get('temperature_2m_max') or [None])[i] if i < len(daily.get('temperature_2m_max') or []) else None,
            't_min': (daily.get('temperature_2m_min') or [None])[i] if i < len(daily.get('temperature_2m_min') or []) else None,
            'precip_mm': (daily.get('precipitation_sum') or [None])[i] if i < len(daily.get('precipitation_sum') or []) else None,
            'precip_prob_max': (daily.get('precipitation_probability_max') or [None])[i] if i < len(daily.get('precipitation_probability_max') or []) else None,
            'wind_max': (daily.get('windspeed_10m_max') or [None])[i] if i < len(daily.get('windspeed_10m_max') or []) else None,
        })
    rain7 = sum(1 for x in days[:7] if (x.get('precip_mm') or 0) >= 1 or (x.get('precip_prob_max') or 0) >= 60)
    out = {
        'status': '已取',
        'source': 'open-meteo.com forecast',
        'fetched_at': datetime.now().astimezone().isoformat(timespec='seconds'),
        'city': a.city, 'lat': lat, 'lon': lon, 'timezone': 'Asia/Shanghai',
        'forecast_days_available': len(days),
        'note': '免费预报约 16 天；7 天用于配送雨天建议；30 天完整逐日预报若接口无则用气候均值或标缺口',
        'summary_7d': {
            'start': days[0]['date'] if days else None,
            'end': days[6]['date'] if len(days) > 6 else (days[-1]['date'] if days else None),
            'rain_or_likely_days': rain7,
            't_max_avg': round(sum(x['t_max'] for x in days[:7] if x['t_max'] is not None) / max(1, sum(1 for x in days[:7] if x['t_max'] is not None)), 1) if days else None,
            't_min_avg': round(sum(x['t_min'] for x in days[:7] if x['t_min'] is not None) / max(1, sum(1 for x in days[:7] if x['t_min'] is not None)), 1) if days else None,
        },
        'daily': days,
    }
    # optional 30d climate
    try:
        curl = (
            'https://climate-api.open-meteo.com/v1/climate?'
            + urllib.parse.urlencode({
                'latitude': lat, 'longitude': lon,
                'start_date': datetime.now().strftime('%Y-%m-%d'),
                'end_date': (datetime.now().fromordinal(datetime.now().toordinal() + 29)).strftime('%Y-%m-%d'),
                'models': 'EC_Earth3P_HR',
                'daily': 'temperature_2m_mean,precipitation_sum',
            })
        )
        # climate API date range may need fixed years; skip soft-fail
        c = get(curl)
        if 'daily' in c:
            out['climate_30d'] = c['daily']
            out['climate_source'] = 'open-meteo climate-api'
    except Exception as e:
        out['climate_30d'] = None
        out['climate_note'] = f'climate-api 未用（{e}）；已有 {len(days)} 日预报'
    os.makedirs(os.path.dirname(os.path.abspath(a.out)) or '.', exist_ok=True)
    json.dump(out, open(a.out, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    print(f'OK wrote {a.out} days={len(days)} rain7={rain7}')

if __name__ == '__main__':
    main()
