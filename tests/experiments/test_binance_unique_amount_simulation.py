"""Offline-only proof of concept. No production imports, keys, network, or wallets."""
import re
import secrets
import sqlite3
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

SCALE = 1_000_000
SUBCENT = 10_000
RECIPIENT = "SYNTHETIC-MERCHANT"
DB_SCHEMA = """
CREATE TABLE invoices (
  invoice_id TEXT PRIMARY KEY, user_id TEXT NOT NULL,
  expected_units INTEGER NOT NULL UNIQUE,
  created INTEGER NOT NULL, expires INTEGER NOT NULL,
  status TEXT NOT NULL DEFAULT 'pending'
);
CREATE TABLE mock_credits (
  tx_id TEXT PRIMARY KEY, invoice_id TEXT NOT NULL UNIQUE,
  user_id TEXT NOT NULL, units INTEGER NOT NULL
);
"""

def units(value):
    """Strict decimal parser, no floats or rounding; extra nonzero precision fails."""
    if not isinstance(value, str) or not re.fullmatch(r"[0-9]{1,9}(?:\.[0-9]{1,8})?", value):
        return None
    whole, _, fractional = value.partition(".")
    if any(c != "0" for c in fractional[6:]):
        return None
    return int(whole) * SCALE + int((fractional[:6] + "000000")[:6])

def connect(path):
    return sqlite3.connect(path, timeout=5, isolation_level=None)

def reserve(db, invoice_id, user_id, base, created, ttl=900, draw=None):
    """Amount is never reused in this experimental DB, even after expiry."""
    base_units = units(base)
    if base_units is None or base_units < SCALE or base_units % SUBCENT or ttl <= 0:
        raise ValueError("invalid base")
    draw = draw or (lambda: secrets.randbelow(SUBCENT - 1) + 1)
    db.execute("BEGIN IMMEDIATE")
    try:
        for _ in range(64):
            suffix = draw()
            if not 1 <= suffix < SUBCENT:
                raise ValueError("invalid suffix")
            expected = base_units + suffix
            if db.execute("SELECT 1 FROM invoices WHERE expected_units=?", (expected,)).fetchone():
                continue
            db.execute("INSERT INTO invoices(invoice_id,user_id,expected_units,created,expires) VALUES (?,?,?,?,?)",
                       (invoice_id,user_id,expected,created,created+ttl))
            db.commit()
            return expected
        raise ValueError("no unused amount available")
    except BaseException:
        db.rollback()
        raise

def parse_event(row):
    if not isinstance(row, dict): return None
    tx = row.get("transactionId")
    receiver, payer = row.get("receiverInfo"), row.get("payerInfo")
    amount, ts = units(row.get("amount")), row.get("transactionTime")
    if not isinstance(tx, str) or not re.fullmatch(r"[A-Za-z0-9_-]{4,128}", tx): return None
    if not isinstance(receiver, dict) or receiver.get("binanceId") != RECIPIENT: return None
    if isinstance(payer, dict) and payer.get("binanceId") == RECIPIENT: return None
    if row.get("orderType") not in {"C2C", "PAY"} or row.get("currency") != "USDT": return None
    if amount is None or amount <= 0 or type(ts) is not int: return None
    return tx.upper(), amount, ts

def reconcile(db, provider_response, now):
    """SIMULATION: only writes to mock_credits; no DTHub ledger or network."""
    if not isinstance(provider_response, dict) or provider_response.get("success") is not True:
        return []
    rows = provider_response.get("data")
    if not isinstance(rows, list) or len(rows) >= 100:
        return []  # incomplete history must not be acted on
    parsed = [p for raw in rows if (p := parse_event(raw)) is not None]
    # Treat conflicting ID/amount entries or two payments for a single amount as ambiguous.
    id_counts = Counter(p[0] for p in parsed)
    amount_counts = Counter(p[1] for p in parsed)
    credited = []
    db.execute("BEGIN IMMEDIATE")
    try:
        for tx, amount, ts in parsed:
            if id_counts[tx] != 1 or amount_counts[amount] != 1 or ts > now:
                continue
            if db.execute("SELECT 1 FROM mock_credits WHERE tx_id=?", (tx,)).fetchone(): continue
            invoice = db.execute(
                "SELECT invoice_id,user_id FROM invoices WHERE expected_units=? AND status='pending' AND created<=? AND expires>=?",
                (amount,ts,ts)).fetchone()
            if not invoice: continue
            invoice_id, uid = invoice
            db.execute("INSERT INTO mock_credits VALUES (?,?,?,?)",(tx,invoice_id,uid,amount))
            changed = db.execute("UPDATE invoices SET status='credited' WHERE invoice_id=? AND status='pending'", (invoice_id,)).rowcount
            if changed != 1: raise RuntimeError("concurrent invoice change")
            credited.append((uid, amount))
        db.commit()
        return credited
    except BaseException:
        db.rollback()
        raise

def payment(tx="TEST-1", amount="5.012347", ts=120, **updates):
    return {"transactionId":tx,"amount":amount,"transactionTime":ts,
            "receiverInfo":{"binanceId":RECIPIENT},"payerInfo":{"name":"Synthetic"},
            "orderType":"C2C","currency":"USDT",**updates}

def response(*rows):
    return {"success":True,"data":list(rows)}

class UniqueAmountSimulation(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.path = Path(self.temp.name) / "test-only.db"
        self.db = connect(self.path)
        self.db.executescript(DB_SCHEMA)
        reserve(self.db, "invoice-a", "customer-a", "5.01",100, draw=lambda:2347)
    def tearDown(self):
        self.db.close()
        self.temp.cleanup()
    def check(self, *rows, now=150):
        return reconcile(self.db, response(*rows), now)
    def test_exact_auto_mock_credit(self):
        self.assertEqual(self.check(payment()), [("customer-a", 5012347)])
    def test_two_customers_same_base_different_amounts(self):
        draws = iter([2347,4567])
        self.assertEqual(reserve(self.db,"invoice-b","customer-b","5.01",100,draw=lambda:next(draws)),5014567)
        self.assertEqual(self.check(payment(),payment("TEST-2","5.014567")), [("customer-a",5012347),("customer-b",5014567)])
    def test_duplicate_scans(self):
        self.check(payment())
        self.assertEqual(self.check(payment()), [])
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM mock_credits").fetchone()[0],1)
    def test_duplicate_transaction_id_casefold(self):
        self.check(payment())
        reserve(self.db,"invoice-b","customer-b","5.01",100,draw=lambda:4567)
        self.assertEqual(self.check(payment("test-1","5.014567")),[])
    def test_two_transfers_for_one_amount(self):
        self.assertEqual(self.check(payment(),payment("TEST-2")),[])
    def test_duplicate_id_in_response(self):
        self.assertEqual(self.check(payment(),payment()),[])
    def test_wrong_recipient(self):
        self.assertEqual(self.check(payment(receiverInfo={"binanceId":"WRONG"})),[])
    def test_negative_and_zero(self):
        self.assertEqual(self.check(payment(amount="-5.012347"),payment("TEST-2","0")),[])
    def test_rounded_and_inexact(self):
        self.assertEqual(self.check(payment(amount="5.0123"),payment("TEST-2","5.01234701")),[])
    def test_trailing_zero_exact(self):
        self.assertEqual(self.check(payment(amount="5.01234700")), [("customer-a",5012347)])
    def test_other_asset(self):
        self.assertEqual(self.check(payment(currency="BNB")),[])
    def test_refund(self):
        self.assertEqual(self.check(payment(orderType="PAY_REFUND")),[])
    def test_late_or_before_invoice(self):
        self.assertEqual(self.check(payment(ts=99),payment("TEST-2",ts=1001),now=1100),[])
    def test_future(self):
        self.assertEqual(self.check(payment(ts=151)),[])
    def test_self_transfer(self):
        self.assertEqual(self.check(payment(payerInfo={"binanceId":RECIPIENT})),[])
    def test_ambiguous_history_is_blocked(self):
        rows=[payment(f"TEST-{i}") for i in range(100)]
        self.assertEqual(self.check(*rows),[])
    def test_failed_provider_is_blocked(self):
        self.assertEqual(reconcile(self.db,{"success":False,"data":[payment()]},150),[])
    def test_never_reuse_expired_amount(self):
        draws=iter([2347,4567])
        self.assertEqual(reserve(self.db,"invoice-b","customer-b","5.01",1200,draw=lambda:next(draws)),5014567)
        self.assertEqual(self.check(payment(ts=1201),now=1202),[])
    def test_reservation_exhaustion_fails_closed(self):
        with self.assertRaises(ValueError):
            reserve(self.db,"invoice-b","customer-b","5.01",100,draw=lambda:2347)
    def test_concurrent_scans(self):
        def worker(_):
            with closing(connect(self.path)) as db:
                return reconcile(db,response(payment()),150)
        with ThreadPoolExecutor(max_workers=8) as pool:
            results=list(pool.map(worker,range(8)))
        self.assertEqual(sum(len(x) for x in results),1)
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM mock_credits").fetchone()[0],1)
    def test_precision_parser(self):
        for value in (5.012347,"NaN","1e3","1,000"," 5.012347","5.01234701"):
            self.assertIsNone(units(value))
    def test_name_and_note_not_required_or_trusted(self):
        self.assertEqual(self.check(payment(payerInfo={"name":"wrong"},note="customer-b")), [("customer-a",5012347)])
    def test_known_residual_risk_wrong_sender_exact_amount(self):
        # Payment history cannot prove who was shown the exact amount; accidental or
        # malicious unrelated exact payment would still be attributed to the invoice.
        self.assertEqual(self.check(payment(payerInfo={"name":"Unrelated person"})), [("customer-a",5012347)])
        # This is a documented counterexample, NOT a safety PASS for production.

if __name__ == "__main__":
    unittest.main(verbosity=2)
