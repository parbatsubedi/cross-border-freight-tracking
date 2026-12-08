from datetime import datetime, timedelta, timezone

from app.models import AlertEventType
from app.services.algorithms.cold_chain import ColdChainMonitor, temperature_state

T0 = datetime(2026, 12, 8, 6, 0, tzinfo=timezone.utc)


def test_temperature_state_hysteresis():
    assert temperature_state(5.0, 2, 8, False) is None
    assert temperature_state(8.2, 2, 8, False) == "above"
    assert temperature_state(7.8, 2, 8, True) == "above"  # still within hysteresis band
    assert temperature_state(7.4, 2, 8, True) is None
    assert temperature_state(1.0, 2, 8, False) == "below"


async def test_single_alert_per_excursion(session, redis, corridor_shipment):
    corridor_shipment.cold_chain_enabled = True
    corridor_shipment.temp_min_c, corridor_shipment.temp_max_c, corridor_shipment.humidity_max_pct = 2.0, 8.0, 75.0
    mon = ColdChainMonitor(session, redis)
    readings = [5.0, 8.4, 9.1, 7.9, 6.5, 8.6]  # excursion, recovery, second excursion
    events = []
    for k, temp in enumerate(readings):
        events += await mon.evaluate(corridor_shipment, temp, 60.0, T0 + timedelta(minutes=k), 28.1, 85.3)
    assert [e.event_type for e in events] == [AlertEventType.TEMPERATURE_EXCURSION] * 2
    assert events[0].details["direction"] == "above"

    hum = await mon.evaluate(corridor_shipment, 5.0, 82.0, T0 + timedelta(minutes=10), 28.1, 85.3)
    assert [e.event_type for e in hum] == [AlertEventType.HUMIDITY_EXCURSION]
    assert not await mon.evaluate(corridor_shipment, 5.0, 74.5, T0 + timedelta(minutes=11), 28.1, 85.3)  # hysteresis
    assert not await mon.evaluate(corridor_shipment, 5.0, 90.0, T0 + timedelta(minutes=5), 28.1, 85.3)  # out of order
