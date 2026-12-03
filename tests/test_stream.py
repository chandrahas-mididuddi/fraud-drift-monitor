"""Stream tests: deterministic generator and broker semantics."""

from fraud_monitor.stream import InMemoryBroker, generate_transactions


def test_generator_is_deterministic_for_a_seed():
    first = generate_transactions(50, seed=123)
    second = generate_transactions(50, seed=123)
    assert [t.txn_id for t in first] == [t.txn_id for t in second]
    assert [t.amount_usd for t in first] == [t.amount_usd for t in second]


def test_generator_includes_fraud_bursts():
    txns = generate_transactions(200, seed=42, fraud_rate=0.1)
    # Burst transactions use fresh devices and high amounts.
    bursts = [t for t in txns if t.device_id.startswith("device-new-")]
    assert len(bursts) > 0
    assert all(t.amount_usd >= 800 for t in bursts)


def test_broker_partitions_by_key_and_tracks_offsets():
    broker = InMemoryBroker(partitions=3)
    p1, o1 = broker.produce("transactions", "card-001", {"a": 1})
    p2, o2 = broker.produce("transactions", "card-001", {"a": 2})
    assert p1 == p2  # same key -> same partition
    assert (o1, o2) == (0, 1)
    assert broker.consume("transactions", p1, 0) == [{"a": 1}, {"a": 2}]
    assert broker.consume("transactions", p1, 1) == [{"a": 2}]
    assert broker.offsets("transactions") == {p1: 2}


def test_broker_unknown_topic_is_empty():
    broker = InMemoryBroker()
    assert broker.consume("nope", 0, 0) == []
    assert broker.offsets("nope") == {}
