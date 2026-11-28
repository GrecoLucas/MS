"""Minute-based model. Demand parameters are assumptions, not fitted data."""

import csv
import math
from pathlib import Path
from types import SimpleNamespace

import mesa

# Relative demand per hour (0h..23h): morning and evening peaks, quiet nights.
# Normalised so that the daily mean is 1, keeping demand_rate as a daily average.
_RAW_PROFILE = [0.2, 0.1, 0.1, 0.1, 0.1, 0.3, 0.8, 1.8, 2.5, 1.5, 1.0, 1.1,
                1.3, 1.2, 1.1, 1.2, 1.6, 2.3, 2.4, 1.6, 1.0, 0.7, 0.5, 0.3]
PEAK_PROFILE = [v * 24 / sum(_RAW_PROFILE) for v in _RAW_PROFILE]
FLAT_PROFILE = [1.0] * 24
PROFILES = {'peaks': PEAK_PROFILE, 'uniform': FLAT_PROFILE}
MORNING, EVENING = range(6, 11), range(16, 21)


def distance_km(a, b):
    """Great-circle distance between two stations."""
    lat1, lat2 = math.radians(a.lat), math.radians(b.lat)
    dlat = lat2 - lat1
    dlon = math.radians(b.lon - a.lon)
    h = math.sin(dlat / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin(dlon / 2) ** 2
    return 6371 * 2 * math.asin(math.sqrt(min(1, h)))


class StationAgent(mesa.Agent):
    def __init__(self, model, row, occupancy):
        super().__init__(model)
        self.station_id = row['id']
        self.name = row['name']
        self.lat, self.lon = float(row['lat']), float(row['lon'])
        self.capacity = int(row['bike_racks'])
        self.bikes = int(self.capacity * occupancy)
        self.requests = self.pickups = self.failed_pickups = 0
        self.failed_returns = self.empty_minutes = self.full_minutes = 0
        self.centrality = 0.5  # 1 = city centre, 0 = periphery; set by the model


class UserAgent(mesa.Agent):
    """An active trip carrying exactly one bike until successful docking."""

    def __init__(self, model, origin, destination):
        super().__init__(model)
        self.destination = destination
        self.arrival_minute = model.minute + model.travel_minutes(origin, destination)

    def step(self):
        if self.model.minute < self.arrival_minute:
            return
        station = self.destination
        if station.bikes < station.capacity:
            station.bikes += 1
            self.model.completed_trips += 1
            self.remove()
            return
        station.failed_returns += 1
        self.model.failed_returns += 1
        # Full stations can change while travelling: retry docking on arrival.
        alternatives = [s for s in self.model.stations if s is not station and s.bikes < s.capacity]
        if alternatives:
            self.destination = min(alternatives, key=lambda s: distance_km(station, s))
            self.arrival_minute = self.model.minute + self.model.travel_minutes(station, self.destination)
        else:
            self.arrival_minute = self.model.minute + 1


class BikeSharingModel(mesa.Model):
    def __init__(self, city_id='442', data_path=None, occupancy=0.5,
                 demand_rate=0.02, speed_kmh=15, seed=42,
                 profile='peaks', asymmetry=0.7):
        if profile not in PROFILES:
            raise ValueError(f'profile must be one of {sorted(PROFILES)}')
        if not 0 <= asymmetry <= 1:
            raise ValueError('asymmetry must be between 0 and 1')
        if not 0 <= occupancy <= 1:
            raise ValueError('occupancy must be between 0 and 1')
        if not math.isfinite(demand_rate) or demand_rate < 0:
            raise ValueError('demand_rate must be finite and non-negative')
        if not math.isfinite(speed_kmh) or speed_kmh <= 0:
            raise ValueError('speed_kmh must be finite and positive')
        path = Path(data_path) if data_path else Path(__file__).resolve().parents[1] / 'data' / 'stations.csv'
        with path.open(encoding='utf-8', newline='') as source:
            rows = sorted((r for r in csv.DictReader(source) if r['city_id'] == str(city_id)), key=lambda r: r['id'])
        if len(rows) < 2:
            raise ValueError('Choose a city with at least two stations')
        if any(int(r['bike_racks'] or 0) <= 0 for r in rows):
            raise ValueError('Selected city has missing or zero capacities; review these stations first')
        super().__init__(seed=seed)
        self.city_id = str(city_id)
        self.minute = 0
        self.demand_rate, self.speed_kmh = demand_rate, speed_kmh
        self.profile, self.asymmetry = profile, asymmetry
        self.requests = self.served = self.failed_pickups = 0
        self.completed_trips = self.failed_returns = 0
        self.peak_requests = self.peak_served = 0
        self.stations = [StationAgent(self, row, occupancy) for row in rows]
        self.fleet_size = sum(s.bikes for s in self.stations)
        self._set_centrality()
        self.datacollector = mesa.DataCollector(model_reporters={
            'minute': 'minute', 'hour': lambda m: m.hour, 'requests': 'requests', 'served': 'served',
            'failed_pickups': 'failed_pickups', 'completed_trips': 'completed_trips',
            'failed_returns': 'failed_returns',
            'bikes_at_stations': lambda m: sum(s.bikes for s in m.stations),
            'bikes_in_use': lambda m: len(m.agents_by_type.get(UserAgent, [])),
            'empty_stations': lambda m: sum(s.bikes == 0 for s in m.stations),
            'full_stations': lambda m: sum(s.bikes == s.capacity for s in m.stations),
        })
        self.datacollector.collect(self)

    def _set_centrality(self):
        """Score stations by closeness to the mean station position (min-max scaled)."""
        centre = SimpleNamespace(lat=sum(s.lat for s in self.stations) / len(self.stations),
                                 lon=sum(s.lon for s in self.stations) / len(self.stations))
        dist = [distance_km(centre, s) for s in self.stations]
        low, high = min(dist), max(dist)
        for station, d in zip(self.stations, dist):
            station.centrality = 1 - (d - low) / (high - low) if high > low else 0.5

    @property
    def hour(self):
        """Hour of the day of the minute being simulated; minute 1 is 00:00-00:01."""
        return ((self.minute - 1) // 60) % 24 if self.minute else 0

    def _weights(self, bias):
        """Mix uniform weights with a bias; the mean weight stays 1."""
        mean = sum(bias) / len(bias)
        if mean == 0:
            return [1.0] * len(bias)
        return [(1 - self.asymmetry) + self.asymmetry * b / mean for b in bias]

    def demand_weights(self, hour):
        """Origin and destination weights per station for a given hour.

        Morning: trips leave the periphery towards the centre. Evening: the reverse.
        Other hours: no preference.
        """
        central = [s.centrality for s in self.stations]
        peripheral = [1 - c for c in central]
        if hour in MORNING:
            return self._weights(peripheral), self._weights(central)
        if hour in EVENING:
            return self._weights(central), self._weights(peripheral)
        ones = [1.0] * len(self.stations)
        return ones, ones

    def station_rate(self, hour):
        """Expected requests per minute at each station for a given hour."""
        origin, _ = self.demand_weights(hour)
        factor = self.demand_rate * PROFILES[self.profile][hour]
        return [factor * w for w in origin]

    def travel_minutes(self, origin, destination):
        return max(1, math.ceil(distance_km(origin, destination) / self.speed_kmh * 60))

    def step(self):
        self.minute += 1
        # Snapshot: successful returns remove users from Mesa's agent registry.
        users = self.agents_by_type.get(UserAgent)
        if users is not None:
            users.shuffle_do('step')
        hour = self.hour
        peak = hour in MORNING or hour in EVENING
        rates = dict(zip(self.stations, self.station_rate(hour)))
        destination_weight = dict(zip(self.stations, self.demand_weights(hour)[1]))
        stations = self.random.sample(self.stations, len(self.stations))
        for station in stations:
            arrivals = int(self.rng.poisson(rates[station]))
            for _ in range(arrivals):
                self.requests += 1
                station.requests += 1
                self.peak_requests += peak
                if station.bikes == 0:
                    self.failed_pickups += 1
                    station.failed_pickups += 1
                    continue
                others = [s for s in self.stations if s is not station]
                weights = [destination_weight[s] for s in others]
                destination = self.random.choices(others, weights if sum(weights) > 0 else None)[0]
                station.bikes -= 1
                station.pickups += 1
                self.served += 1
                self.peak_served += peak
                UserAgent(self, station, destination)
        for station in self.stations:
            station.empty_minutes += station.bikes == 0
            station.full_minutes += station.bikes == station.capacity
        self.check_invariants()
        self.datacollector.collect(self)

    def check_invariants(self):
        if any(not 0 <= s.bikes <= s.capacity for s in self.stations):
            raise RuntimeError('Station capacity violated')
        in_use = len(self.agents_by_type.get(UserAgent, []))
        if sum(s.bikes for s in self.stations) + in_use != self.fleet_size:
            raise RuntimeError('Bike conservation violated')
        if self.requests != self.served + self.failed_pickups or self.served != self.completed_trips + in_use:
            raise RuntimeError('Trip accounting violated')

    def summary(self):
        """Service indicators; rates are None when there were no requests."""
        def rate(served, requests):
            return served / requests if requests else None
        offpeak_requests = self.requests - self.peak_requests
        rated = [s for s in self.stations if s.requests]
        worst = min(rated, key=lambda s: s.pickups / s.requests) if rated else None
        return {
            'service_rate': rate(self.served, self.requests),
            'peak_service_rate': rate(self.peak_served, self.peak_requests),
            'offpeak_service_rate': rate(self.served - self.peak_served, offpeak_requests),
            'worst_station': worst.name if worst else None,
            'worst_station_service_rate': rate(worst.pickups, worst.requests) if worst else None,
            'failed_return_attempts': self.failed_returns,
            'stations_with_failed_returns': sum(s.failed_returns > 0 for s in self.stations),
            'empty_station_hours': sum(s.empty_minutes for s in self.stations) / 60,
            'full_station_hours': sum(s.full_minutes for s in self.stations) / 60,
            'trips_per_bike': self.served / self.fleet_size if self.fleet_size else None,
        }

    def export(self, output_dir):
        output_dir = Path(output_dir)
        output_dir.mkdir(parents=True, exist_ok=True)
        self.datacollector.get_model_vars_dataframe().to_csv(output_dir / 'metrics.csv', index=False)
        fields = ['station_id', 'name', 'lat', 'lon', 'centrality', 'capacity', 'bikes', 'requests',
                  'pickups', 'failed_pickups', 'failed_returns', 'empty_minutes', 'full_minutes']
        with (output_dir / 'stations.csv').open('w', encoding='utf-8', newline='') as target:
            writer = csv.DictWriter(target, fieldnames=fields)
            writer.writeheader()
            writer.writerows({key: getattr(s, key) for key in fields} for s in self.stations)
