#!/usr/bin/env python3
"""Explicitly import positive local wallet balances into the central SOQID wallet."""
import argparse
import sqlite3
import os
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path

import sync_client
import storefront


def read_opening_balances(path):
    uri = Path(path).resolve().as_uri() + "?mode=ro"
    with sqlite3.connect(uri, uri=True) as conn:
        rows = conn.execute(
            "SELECT cid,balance_sar FROM wallets ORDER BY cid"
        ).fetchall()
    return [
        (int(cid), Decimal(str(balance)))
        for cid, balance in rows
        if Decimal(str(balance)) > 0
    ]


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--apply",
        action="store_true",
        help="Send idempotent opening-balance credits (dry-run is the default).",
    )
    args = parser.parse_args(argv)
    db_path = Path(os.environ.get("STORE_STATE_PATH", "/data/storefront.sqlite3"))
    if not db_path.is_file():
        parser.error("SQLite database does not exist at STORE_STATE_PATH.")
    try:
        balances = read_opening_balances(db_path)
    except sqlite3.Error:
        parser.error("Could not read the wallets table from the configured SQLite database.")

    rate = storefront.RATE
    total_sar = sum((amount for _, amount in balances), Decimal("0"))
    total_usd = (total_sar / rate).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    print(f"Positive local wallets: {len(balances)}")
    print(f"Opening total: {total_sar:.2f} SAR = {total_usd:.2f} USD at {rate} SAR/USD")
    if not args.apply:
        print("Dry-run only; no balances were sent.")
        return 0

    client = sync_client.SyncClient()
    if not client.enabled:
        parser.error(
            "--apply requires SOQID_SYNC_ENABLED=1 and a valid SOQID_SYNC_SECRET."
        )

    applied = failed = 0
    for tg_user_id, amount_sar in balances:
        amount_usd = (amount_sar / rate).quantize(
            Decimal("0.01"), rounding=ROUND_HALF_UP)
        if amount_usd <= 0:
            failed += 1
            print(f"Skipped Telegram user {tg_user_id}: balance is below USD precision.")
            continue
        try:
            client.apply_wallet(
                tg_user_id,
                amount_usd,
                "opening_balance",
                f"opening:sau2030_bot:{tg_user_id}",
                reference=f"opening:sau2030_bot:{tg_user_id}",
            )
            applied += 1
        except Exception as exc:
            failed += 1
            print(f"Import failed for Telegram user {tg_user_id}: {type(exc).__name__}")
    print(f"Applied or already present: {applied}; failed or skipped: {failed}")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
