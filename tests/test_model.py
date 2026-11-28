import unittest

from bike_sharing.model import EVENING, MORNING, BikeSharingModel, UserAgent


class ModelTests(unittest.TestCase):
    def test_day_conserves_fleet(self):
        model = BikeSharingModel(seed=42, demand_rate=0.2)
        for _ in range(1440):
            model.step()
        model.check_invariants()
        self.assertGreater(model.completed_trips, 0)
        self.assertGreater(model.failed_pickups, 0)

    def test_empty_fleet_rejects_requests(self):
        model = BikeSharingModel(occupancy=0, demand_rate=1)
        for _ in range(10):
            model.step()
        self.assertGreater(model.requests, 0)
        self.assertEqual(model.requests, model.failed_pickups)
        self.assertEqual(model.served, 0)

    def test_no_demand_preserves_distribution(self):
        model = BikeSharingModel(demand_rate=0)
        initial = [s.bikes for s in model.stations]
        for _ in range(10):
            model.step()
        self.assertEqual(initial, [s.bikes for s in model.stations])
        self.assertEqual(model.requests, 0)

    def test_full_destination_redirects_bike(self):
        model = BikeSharingModel(occupancy=1, demand_rate=0)
        origin, destination = model.stations[:2]
        origin.bikes -= 1
        model.requests = model.served = 1
        user = UserAgent(model, origin, destination)
        user.arrival_minute = 1
        model.step()
        self.assertEqual(model.failed_returns, 1)
        self.assertIs(user.destination, origin)
        model.check_invariants()
        for _ in range(user.arrival_minute - model.minute):
            model.step()
        self.assertEqual(model.completed_trips, 1)
        model.check_invariants()

    def test_seed_reproduces_metrics(self):
        first, second = BikeSharingModel(seed=7), BikeSharingModel(seed=7)
        for _ in range(60):
            first.step()
            second.step()
        self.assertTrue(first.datacollector.get_model_vars_dataframe().equals(
            second.datacollector.get_model_vars_dataframe()))


    def test_profile_keeps_daily_average(self):
        model = BikeSharingModel(demand_rate=0.02)
        daily = sum(sum(model.station_rate(h)) for h in range(24)) / 24
        self.assertAlmostEqual(daily, 0.02 * len(model.stations))

    def test_rush_hour_busier_than_night(self):
        model = BikeSharingModel()
        self.assertGreater(sum(model.station_rate(8)), 5 * sum(model.station_rate(3)))

    def test_morning_flows_towards_centre(self):
        model = BikeSharingModel(asymmetry=1)
        central = max(model.stations, key=lambda s: s.centrality)
        peripheral = min(model.stations, key=lambda s: s.centrality)
        i, j = model.stations.index(central), model.stations.index(peripheral)
        morning_origin, morning_dest = model.demand_weights(next(iter(MORNING)))
        evening_origin, evening_dest = model.demand_weights(next(iter(EVENING)))
        self.assertGreater(morning_origin[j], morning_origin[i])
        self.assertGreater(morning_dest[i], morning_dest[j])
        self.assertGreater(evening_origin[i], evening_origin[j])
        self.assertGreater(evening_dest[j], evening_dest[i])

    def test_uniform_without_asymmetry_is_flat(self):
        model = BikeSharingModel(profile='uniform', asymmetry=0, demand_rate=0.02)
        for hour in (3, 8, 18):
            for rate in model.station_rate(hour):
                self.assertAlmostEqual(rate, 0.02)

    def test_invalid_parameters_rejected(self):
        with self.assertRaises(ValueError):
            BikeSharingModel(profile='weekend')
        with self.assertRaises(ValueError):
            BikeSharingModel(asymmetry=1.5)

    def test_clock_hours(self):
        model = BikeSharingModel(demand_rate=0)
        for _ in range(60):
            model.step()
        self.assertEqual(model.hour, 0)
        model.step()
        self.assertEqual(model.hour, 1)


    def test_summary_consistent(self):
        model = BikeSharingModel(seed=3)
        for _ in range(1440):
            model.step()
        summary = model.summary()
        self.assertGreater(model.peak_requests, 0)
        self.assertLessEqual(model.peak_served, model.served)
        worst = min(s.pickups / s.requests for s in model.stations if s.requests)
        self.assertAlmostEqual(summary['worst_station_service_rate'], worst)
        self.assertLessEqual(worst, summary['service_rate'])
        self.assertEqual(summary['failed_return_attempts'], model.failed_returns)

    def test_summary_without_requests(self):
        summary = BikeSharingModel(demand_rate=0).summary()
        self.assertIsNone(summary['service_rate'])
        self.assertIsNone(summary['worst_station'])


if __name__ == '__main__':
    unittest.main()
