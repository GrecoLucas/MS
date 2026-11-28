"""Interactive Mesa dashboard. Run with: solara run app.py."""

import math

import pandas as pd
import solara
from matplotlib.figure import Figure
from mesa.visualization import Slider, SolaraViz, make_plot_component
from mesa.visualization.utils import update_counter

from bike_sharing.model import PROFILES, BikeSharingModel


@solara.component
def Overview(model):
    update_counter.get()
    summary = model.summary()

    def pct(value):
        return '—' if value is None else f'{value:.1%}'

    solara.Markdown(
        f'### {model.minute // 60 % 24:02d}:{model.minute % 60:02d} '
        f'(minute {model.minute}) · City {model.city_id}\n'
        f'**Fleet:** {model.fleet_size} · **Requests:** {model.requests} · '
        f'**Demand met:** {pct(summary["service_rate"])} · '
        f'**Trips in progress:** {model.served - model.completed_trips}\n\n'
        f'**Rush hours:** {pct(summary["peak_service_rate"])} · '
        f'**Other hours:** {pct(summary["offpeak_service_rate"])} · '
        f'**Worst station:** {pct(summary["worst_station_service_rate"])} '
        f'({summary["worst_station"] or "—"}) · '
        f'**Failed returns:** {summary["failed_return_attempts"]}\n\n'
        'Each step represents one minute; the day starts at 00:00. Synthetic demand '
        f'(profile: {model.profile}, asymmetry: {model.asymmetry:.2f}): in the morning trips go '
        'from the periphery to the centre, in the evening the reverse. '
        'Scenario without rebalancing. Change the parameters and restart with Reset.'
    )


@solara.component
def StationMap(model):
    update_counter.get()
    figure = Figure(figsize=(8, 5), layout='constrained')
    ax = figure.subplots()
    stations = model.stations
    points = ax.scatter(
        [s.lon for s in stations], [s.lat for s in stations],
        c=[s.bikes / s.capacity for s in stations],
        s=[40 + s.capacity * 5 for s in stations],
        cmap='RdYlGn', vmin=0, vmax=1, edgecolors='#334155',
    )
    for number, station in enumerate(stations, start=1):
        ax.annotate(str(number), (station.lon, station.lat),
                    xytext=(5, 5), textcoords='offset points', fontsize=8)
    ax.set(title='Stations · size = capacity', xlabel='Longitude', ylabel='Latitude')
    ax.set_aspect(1 / max(0.01, math.cos(math.radians(stations[0].lat))))
    ax.ticklabel_format(useOffset=False, style='plain')
    figure.colorbar(points, ax=ax, label='Occupancy (0 = empty; 1 = full)')
    solara.FigureMatplotlib(figure)


@solara.component
def StationTable(model):
    update_counter.get()
    solara.Markdown('### Station status\nThe numbers correspond to the map view.')
    solara.DataFrame(pd.DataFrame([
        {'No.': number, 'Station': s.name, 'Centrality': round(s.centrality, 2), 'Bikes': s.bikes,
         'Capacity': s.capacity, 'Occupancy (%)': round(100 * s.bikes / s.capacity, 1),
         'Requests': s.requests, 'Failed pickups': s.failed_pickups,
         'Failed returns': s.failed_returns}
        for number, s in enumerate(model.stations, start=1)
    ]), items_per_page=15)


@solara.component
def DemandProfile(model):
    """Expected requests per hour for the whole city, split by zone."""
    update_counter.get()
    figure = Figure(figsize=(8, 3), layout='constrained')
    ax = figure.subplots()
    hours = range(24)
    central = [s.centrality >= 0.5 for s in model.stations]
    rates = [model.station_rate(h) for h in hours]
    ax.bar(hours, [60 * sum(r for r, c in zip(rate, central) if c) for rate in rates],
           color='#2563eb', label='From central stations')
    ax.bar(hours, [60 * sum(r for r, c in zip(rate, central) if not c) for rate in rates],
           bottom=[60 * sum(r for r, c in zip(rate, central) if c) for rate in rates],
           color='#f59e0b', label='From peripheral stations')
    ax.axvline(model.hour, color='#334155', linestyle='--', linewidth=1)
    ax.set(title='Expected requests per hour (dashed line = now)', xlabel='Hour', ylabel='Requests')
    ax.set_xticks(range(0, 24, 2))
    ax.legend(fontsize=8)
    solara.FigureMatplotlib(figure)


def demand_axes(ax):
    ax.set(title='Cumulative demand', xlabel='Minute', ylabel='Requests / pickups')


def fleet_axes(ax):
    ax.set(title='Fleet distribution', xlabel='Minute', ylabel='Bikes')


@solara.component
def Page():
    # A separate model for each browser session.
    model = solara.use_memo(lambda: BikeSharingModel(), [])
    SolaraViz(
        model,
        components=[
            (Overview, 0), (StationMap, 0), (DemandProfile, 0),
            make_plot_component({'requests': '#2563eb', 'served': '#16a34a',
                                 'failed_pickups': '#dc2626'}, post_process=demand_axes),
            make_plot_component({'bikes_at_stations': '#2563eb', 'bikes_in_use': '#f59e0b'},
                                post_process=fleet_axes),
            (StationTable, 0),
        ],
        model_params={
            'city_id': '442',
            'occupancy': Slider('Initial occupancy', 0.5, min=0.0, max=1.0, step=0.05),
            'demand_rate': Slider('Avg requests / station / minute', 0.02,
                                  min=0.0, max=0.5, step=0.01),
            'profile': {'type': 'Select', 'value': 'peaks', 'values': sorted(PROFILES),
                        'label': 'Demand profile'},
            'asymmetry': Slider('Rush-hour asymmetry', 0.7, min=0.0, max=1.0, step=0.05),
            'speed_kmh': Slider('Speed (km/h)', 15, min=1, max=30, step=1),
            'seed': Slider('Random seed', 42, min=0, max=1000, step=1),
        },
        name='Bike Sharing · Mesa Simulation',
        play_interval=200,
    )
