"""V4.5.4 买卖双方双向学习、俱乐部关系与可信度分层测试。"""

from __future__ import annotations

from collections import Counter
from datetime import date
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import (
    Club,
    ClubTransferRelationship,
    CurrencyConversion,
    FmSave,
    Player,
    PlayerInstance,
    PlayerSnapshot,
    Transfer,
    TransferClause,
)
from app.services import club_relationships as relationships
from app.services import transfer_learning as learning
from app.services.currency import engine
from app.utils import utcnow


def _club(db: Session, save: FmSave, *, uid: str, name: str) -> Club:
    club = Club(fm_save_id=save.id, uid=uid, name=name)
    db.add(club)
    db.commit()
    return club


def _player(db: Session, save: FmSave, *, uid: str, club: Club, age: int = 24) -> PlayerInstance:
    player = Player(full_name=f"Player {uid}", normalized_name=f"player {uid}")
    db.add(player)
    db.commit()
    instance = PlayerInstance(
        player_id=player.id, fm_save_id=save.id, save_local_uid=uid, club_id=club.id, position="ST"
    )
    db.add(instance)
    db.commit()
    snapshot = PlayerSnapshot(
        player_instance_id=instance.id,
        observed_at=utcnow(),
        game_date=date(2026, 6, 1),
        age=age,
        market_value=20_000_000,
        club_id=club.id,
        position="ST",
        source="fm27_live_reader",
    )
    db.add(snapshot)
    db.commit()
    instance.latest_snapshot_id = snapshot.id
    db.commit()
    return instance


def _transfer(
    db: Session,
    save: FmSave,
    *,
    record_id: str,
    instance: PlayerInstance,
    seller: Club,
    buyer: Club,
    fee: float,
    currency: str,
    day: date = date(2026, 6, 1),
    transfer_type: str = "permanent",
) -> Transfer:
    row = Transfer(
        fm_save_id=save.id,
        source_record_id=record_id,
        player_instance_id=instance.id,
        player_name=f"Player {instance.save_local_uid}",
        from_club_id=seller.id,
        to_club_id=buyer.id,
        from_club_name=seller.name,
        to_club_name=buyer.name,
        transfer_type=transfer_type,
        status="completed",
        transfer_date=day,
        currency=currency,
        currency_original=currency,
        base_fee=fee,
        fee_paid=fee,
        source="fm27_live_reader",
    )
    db.add(row)
    db.commit()
    return row


def _seed_rates(db: Session, day: date, usd: str = "1.1") -> None:
    engine.upsert_snapshot(
        db,
        rates={"EUR": "1", "USD": usd, "GBP": "0.8"},
        source="manual",
        effective_date=day,
        is_manual=True,
    )
    db.commit()


def test_buyer_and_seller_profiles_are_separate(save: FmSave, db: Session) -> None:
    _seed_rates(db, date(2026, 6, 1))
    seller = _club(db, save, uid="s1", name="Seller FC")
    buyer = _club(db, save, uid="b1", name="Buyer FC")
    player = _player(db, save, uid="p1", club=seller)
    _transfer(db, save, record_id="t1", instance=player, seller=seller, buyer=buyer, fee=10_000_000, currency="EUR")

    result = learning.process_incremental(db, save.id)
    assert result["events_created"] == 1

    buyer_profile = learning.club_profile(db, save.id, buyer.id)
    seller_profile = learning.club_profile(db, save.id, seller.id)
    assert buyer_profile["buying"]["completed"] == 1
    assert buyer_profile["selling"]["completed"] == 0
    assert seller_profile["selling"]["completed"] == 1
    assert seller_profile["buying"]["completed"] == 0
    assert buyer_profile["bidirectional"]["as_buyer"]["top_sellers"][0]["club_id"] == seller.id
    assert seller_profile["bidirectional"]["as_seller"]["top_buyers"][0]["club_id"] == buyer.id

    rows = relationships.list_relationships(db, save.id)["items"]
    assert len(rows) == 1
    assert rows[0]["buyer_club_id"] == buyer.id
    assert rows[0]["seller_club_id"] == seller.id
    assert rows[0]["sample_size"] == 1
    assert rows[0]["confidence"]["verdict"] == "INSUFFICIENT_SAMPLE"


def test_multi_currency_amounts_are_not_summed(save: FmSave, db: Session) -> None:
    _seed_rates(db, date(2026, 6, 1))
    seller_a = _club(db, save, uid="sa", name="Seller A")
    seller_b = _club(db, save, uid="sb", name="Seller B")
    buyer = _club(db, save, uid="bb", name="Buyer B")
    p1 = _player(db, save, uid="q1", club=seller_a)
    p2 = _player(db, save, uid="q2", club=seller_b)
    _transfer(db, save, record_id="m1", instance=p1, seller=seller_a, buyer=buyer, fee=10_000_000, currency="EUR")
    _transfer(db, save, record_id="m2", instance=p2, seller=seller_b, buyer=buyer, fee=9_000_000, currency="GBP")
    learning.process_incremental(db, save.id)

    rows = list(db.scalars(select(ClubTransferRelationship)))
    payloads = [relationships.relationship_payload(db, row) for row in rows]
    currencies = {currency for payload in payloads for currency in payload["by_currency"]}
    assert currencies == {"EUR", "GBP"}
    assert sum(payload["normalized_count"] for payload in payloads) == 2
    # GBP→EUR 使用 2026-06-01 快照 0.8，即 1 / 0.8 = 1.25；9M GBP → 11.25M EUR。
    total = sum(Decimal(str(payload["normalized_total"])) for payload in payloads)
    assert total == Decimal("21250000")


def test_normalization_uses_trade_date_rate(save: FmSave, db: Session) -> None:
    _seed_rates(db, date(2026, 1, 1), usd="1.2")
    _seed_rates(db, date(2026, 6, 1), usd="1.5")
    seller = _club(db, save, uid="sx", name="Seller X")
    buyer = _club(db, save, uid="bx", name="Buyer X")
    player = _player(db, save, uid="px", club=seller)
    _transfer(db, save, record_id="fx1", instance=player, seller=seller, buyer=buyer, fee=1_000_000, currency="GBP")
    learning.process_incremental(db, save.id)

    conversion = db.scalar(
        select(CurrencyConversion).where(CurrencyConversion.scope_type == "learning_event")
    )
    assert conversion is not None
    assert conversion.rate_date == date(2026, 6, 1)
    # 1 GBP = 1 / 0.8 EUR；使用交易日期（2026-06-01）的快照，而不是更早的 1.2。
    assert Decimal(str(conversion.rate)) == Decimal("1.25")
    assert Decimal(str(conversion.converted_amount)) == Decimal("1250000")


def test_predicted_data_is_separated_from_observed() -> None:
    predicted_only = relationships._credibility(5, Counter({"PREDICTED": 5}), predicted=5)
    assert predicted_only["level"] == "UNVERIFIED"
    assert predicted_only["observed_sample_size"] == 0
    verified = relationships._credibility(4, Counter({"VERIFIED": 4}))
    assert verified["level"] == "VERIFIED"
    partial = relationships._credibility(4, Counter({"PARTIALLY_VERIFIED": 4}))
    assert partial["level"] == "PARTIALLY_VERIFIED"
    assert partial["verdict"] == "OK"


def test_clause_combinations_only_use_real_clauses(save: FmSave, db: Session) -> None:
    _seed_rates(db, date(2026, 6, 1))
    seller = _club(db, save, uid="sc", name="Seller C")
    buyer = _club(db, save, uid="bc", name="Buyer C")
    player = _player(db, save, uid="pc", club=seller)
    transfer = _transfer(
        db, save, record_id="cc1", instance=player, seller=seller, buyer=buyer, fee=5_000_000, currency="EUR"
    )
    db.add_all(
        [
            TransferClause(
                fm_save_id=save.id,
                transfer_id=transfer.id,
                clause_type="APPEARANCE_BONUS",
                amount=500_000,
                currency="EUR",
                source="import",
                verification_status="IMPORTED",
                dedupe_key="k1",
            ),
            TransferClause(
                fm_save_id=save.id,
                transfer_id=transfer.id,
                clause_type="SELL_ON_PERCENTAGE",
                percentage=10,
                currency="EUR",
                source="import",
                verification_status="IMPORTED",
                dedupe_key="k2",
            ),
        ]
    )
    db.commit()
    blocks = relationships.profile_blocks(db, save.id, buyer.id)
    combos = blocks["clause_combinations"]["buyer"]
    assert combos["sample_size"] == 1
    assert combos["combinations"][0]["combination"] == "APPEARANCE_BONUS+SELL_ON_PERCENTAGE"

    empty = relationships.profile_blocks(db, save.id, seller.id)
    assert empty["clause_combinations"]["seller"]["status"] == "INSUFFICIENT_SAMPLE"
