"""Verify external USDT top-ups against finalized chain receipts."""
import hashlib
import hmac
import http.client
import html
import json
import os
import re
import secrets
import time
from decimal import Decimal, InvalidOperation
import urllib.parse
import urllib.request

BEP = "pay-bep"
TRON = "pay-tron"
NAMES = {BEP: "USDT · BEP-20", TRON: "USDT · TRC-20"}
ADDRESS_KEYS = {BEP: "PAYMENT_USDT_BEP20", TRON: "PAYMENT_USDT_TRC20"}
BINANCE_NETWORKS = {BEP: "BSC", TRON: "TRX"}
BSC_CONTRACT = "55d398326f99059ff775485246999027b3197955"
TRON_CONTRACT = "a614f803b6fd780986a42c78ec9c7f77e6ded13c"
TRANSFER = "ddf252ad1be2c89b69c2b068fc378daa952ba7f163c4a11628f55a4df523b3ef"
BASE58 = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"
TXID = re.compile(r"(?:0x)?([0-9a-f]{64})", re.I)
QUOTE_SECONDS = 30 * 60
SUBMIT_SECONDS = 24 * 60 * 60
CREDIT_NAMESPACE = 1_000_000_000_000


def tron_hex(address):
    if not re.fullmatch(r"T[1-9A-HJ-NP-Za-km-z]{33}", address):
        raise ValueError("Invalid TRON address")
    value = 0
    for character in address:
        value = value * 58 + BASE58.index(character)
    raw = value.to_bytes(25, "big")
    if raw[0] != 65 or raw[21:] != hashlib.sha256(hashlib.sha256(raw[:21]).digest()).digest()[:4]:
        raise ValueError("Invalid TRON address checksum")
    return raw[1:21].hex()


def binance_credentials():
    return os.getenv("BINANCE_API_KEY", "").strip(), os.getenv("BINANCE_API_SECRET", "").strip()


def configured_address(method):
    if (os.getenv("AUTO_CHAIN_TOPUPS") != "true" or method not in ADDRESS_KEYS
            or not all(binance_credentials())):
        return ""
    address = os.getenv(ADDRESS_KEYS[method], "").strip()
    if method == BEP and re.fullmatch(r"0x[0-9a-fA-F]{40}", address) and int(address, 16):
        return address
    if method == TRON:
        try:
            tron_hex(address)
        except ValueError:
            return ""
        return address
    return ""


def prepare(connection):
    connection.execute("""
        CREATE TABLE IF NOT EXISTS chain_topups (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            session TEXT NOT NULL UNIQUE, cid INTEGER NOT NULL,
            method TEXT NOT NULL, recipient TEXT NOT NULL, cents INTEGER NOT NULL,
            units INTEGER NOT NULL, created_ms INTEGER NOT NULL,
            txid TEXT, paid_ref TEXT, credited INTEGER NOT NULL DEFAULT 0,
            rejected INTEGER NOT NULL DEFAULT 0,
            retry_at INTEGER NOT NULL DEFAULT 0,
            UNIQUE(method, units), UNIQUE(method, paid_ref)
        )
    """)
    connection.execute("CREATE INDEX IF NOT EXISTS chain_topups_pending ON chain_topups(retry_at) WHERE txid IS NOT NULL AND credited=0")


def new_link(origin, cid, method, language):
    if not configured_address(method) or not origin.startswith("https://"):
        return ""
    # A per-customer capability. The customer ID is signed and never accepted from form input.
    session = f"{cid}.{method}.{language}.{int(time.time())}.{secrets.token_hex(16)}"
    key = os.environ["STOCK_NOTIFICATIONS_SECRET"].encode()
    signature = hmac.new(key, ("chain-topup:" + session).encode(), hashlib.sha256).hexdigest()
    return f"{origin}/external-topup/{session}.{signature}"


def validate_session(token):
    fields = token.split(".")
    if len(fields) != 6:
        return None
    cid, method, language, issued, nonce, signature = fields
    if (not re.fullmatch(r"[1-9][0-9]{0,17}", cid) or method not in NAMES
            or language not in ("ar", "en") or not re.fullmatch(r"[0-9]{10}", issued)
            or not re.fullmatch(r"[a-f0-9]{32}", nonce)
            or not re.fullmatch(r"[a-f0-9]{64}", signature)):
        return None
    key = os.getenv("STOCK_NOTIFICATIONS_SECRET", "").encode()
    if len(key) < 24:
        return None
    expected = hmac.new(key, ("chain-topup:" + token.rsplit(".", 1)[0]).encode(), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(signature, expected):
        return None
    age = int(time.time()) - int(issued)
    if not 0 <= age <= SUBMIT_SECONDS:
        return None
    return int(cid), method, language, age, nonce


def parse_cents(value):
    if not re.fullmatch(r"[0-9]{1,3}(?:\.[0-9]{1,2})?", value):
        return None
    dollars, _, fraction = value.partition(".")
    cents = int(dollars) * 100 + int(fraction.ljust(2, "0"))
    return cents if 300 <= cents <= 50000 else None


def create_quote(connection, session, cid, method, cents):
    address = configured_address(method)
    if not address:
        return None
    with connection:
        connection.execute("BEGIN IMMEDIATE")
        row = connection.execute("SELECT * FROM chain_topups WHERE session=?", (session,)).fetchone()
        if row:
            return row
        active = connection.execute(
            "SELECT count(*) FROM chain_topups WHERE cid=? AND created_ms>=?",
            (cid, int(time.time() * 1000) - QUOTE_SECONDS * 1000),
        ).fetchone()[0]
        if active >= 3:
            return None
        base = cents * 10_000
        previous = connection.execute(
            "SELECT max(units) FROM chain_topups WHERE method=? AND units>? AND units<?",
            (method, base, base + 10_000),
        ).fetchone()[0]
        units = (previous or base) + 1
        if units >= base + 10_000:
            return None
        connection.execute(
            "INSERT INTO chain_topups(session,cid,method,recipient,cents,units,created_ms) VALUES(?,?,?,?,?,?,?)",
            (session, cid, method, address, cents, units, int(time.time() * 1000)),
        )
        return connection.execute("SELECT * FROM chain_topups WHERE session=?", (session,)).fetchone()


def request_json(url, body, headers=None):
    request = urllib.request.Request(
        url, data=json.dumps(body).encode(),
        headers={"Content-Type": "application/json", **(headers or {})},
    )
    with urllib.request.urlopen(request, timeout=8) as response:
        result = json.loads(response.read(1_000_001))
    if not isinstance(result, dict):
        raise ValueError("Invalid provider response")
    return result


def rpc(method, *params):
    url = os.getenv("BSC_RPC_URL", "https://bsc-rpc.publicnode.com")
    result = request_json(url, {"jsonrpc": "2.0", "id": 1, "method": method, "params": params})
    if "error" in result or "result" not in result:
        raise ValueError("BSC RPC request failed")
    return result["result"]


def word(value):
    return str(value).lower().removeprefix("0x")


def matches_log(log, contract, recipient, units):
    topics = log.get("topics", [])
    data = word(log.get("data", ""))
    return (
        word(log.get("address", "")) == contract and len(topics) == 3
        and word(topics[0]) == TRANSFER and word(topics[2]) == recipient.rjust(64, "0")
        and re.fullmatch(r"[0-9a-f]{64}", data) is not None and int(data, 16) == units
        and not log.get("removed")
    )


def verify_chain(row):
    txid = row["txid"]
    if row["method"] == BEP:
        if int(rpc("eth_chainId"), 16) != 56:
            raise ValueError("Wrong BSC chain")
        receipt = rpc("eth_getTransactionReceipt", "0x" + txid)
        if not receipt:
            return "pending"
        if word(receipt.get("transactionHash")) != txid or receipt.get("status") != "0x1":
            return "rejected"
        block_hash = receipt["blockHash"]
        block = rpc("eth_getBlockByHash", block_hash, False)
        finalized = rpc("eth_getBlockByNumber", "finalized", False)
        if not block or not finalized or int(finalized["number"], 16) < int(block["number"], 16):
            return "pending"
        canonical = rpc("eth_getBlockByNumber", block["number"], False)
        if not canonical or canonical["hash"] != block_hash:
            return "pending"
        stamp = int(block["timestamp"], 16) * 1000
        logs = receipt["logs"]
        contract, recipient = BSC_CONTRACT, word(row["recipient"])
        units = row["units"] * 10**12
    else:
        url = os.getenv("TRON_API_URL", "https://api.trongrid.io").rstrip("/")
        key = os.getenv("TRONGRID_API_KEY", "")
        receipt = request_json(
            url + "/walletsolidity/gettransactioninfobyid", {"value": txid},
            {"TRON-PRO-API-KEY": key} if key else {},
        )
        if "Error" in receipt:
            raise ValueError("TRON RPC request failed")
        if not receipt:
            return "pending"
        if (word(receipt.get("id")) != txid or receipt.get("result") == "FAILED"
                or receipt.get("receipt", {}).get("result") != "SUCCESS"):
            return "rejected"
        stamp = receipt["blockTimeStamp"]
        logs = receipt.get("log", [])
        contract, recipient = TRON_CONTRACT, tron_hex(row["recipient"])
        units = row["units"]
    # BSC block timestamps have one-second precision.
    if not row["created_ms"] // 1000 * 1000 <= stamp <= row["created_ms"] + QUOTE_SECONDS * 1000:
        return "rejected"
    if sum(matches_log(log, contract, recipient, units) for log in logs) != 1:
        return "rejected"
    return "verified"


def binance_deposit_history(method, txid, created_ms):
    api_key, secret = binance_credentials()
    if not api_key or not secret:
        raise ValueError("Binance deposit history credentials are missing")
    query = urllib.parse.urlencode({
        "coin": "USDT", "txId": "0x" + txid if method == BEP else txid,
        "startTime": created_ms // 1000 * 1000, "timestamp": int(time.time() * 1000),
        "recvWindow": 5000,
    })
    signature = hmac.new(secret.encode(), query.encode(), hashlib.sha256).hexdigest()
    connection = http.client.HTTPSConnection("api.binance.com", timeout=8)
    try:
        connection.request(
            "GET", f"/sapi/v1/capital/deposit/hisrec?{query}&signature={signature}",
            headers={"X-MBX-APIKEY": api_key, "Accept": "application/json"},
        )
        response = connection.getresponse()
        if response.status != 200:
            raise ValueError(f"Binance deposit history returned HTTP {response.status}")
        records = json.loads(response.read(1_000_001))
    finally:
        connection.close()
    if not isinstance(records, list) or any(not isinstance(record, dict) for record in records):
        raise ValueError("Invalid Binance deposit history")
    return records


def verify_binance_deposit(row):
    records = binance_deposit_history(row["method"], row["txid"], row["created_ms"])
    recipient = row["recipient"]
    for record in records:
        address = str(record.get("address", ""))
        address_matches = address.lower() == recipient.lower() if row["method"] == BEP else address == recipient
        if (word(record.get("txId")) != row["txid"] or record.get("coin") != "USDT"
                or record.get("network") != BINANCE_NETWORKS[row["method"]] or not address_matches):
            continue
        try:
            exact_amount = Decimal(str(record.get("amount"))) == Decimal(row["units"]).scaleb(-6)
        except InvalidOperation:
            continue
        if (exact_amount and record.get("status") == 1
                and record.get("travelRuleStatus", 0) == 0):
            return "verified"
    return "pending"


def verify(row):
    chain_result = verify_chain(row)
    return verify_binance_deposit(row) if chain_result == "verified" else chain_result


def tick(db, credit, notify=None):
    now = int(time.time())
    with db() as connection:
        connection.execute("BEGIN IMMEDIATE")
        row = connection.execute(
            "SELECT * FROM chain_topups WHERE txid IS NOT NULL AND credited=0 AND retry_at<=? "
            "ORDER BY retry_at,id LIMIT 1", (now,),
        ).fetchone()
        if not row:
            return False
        connection.execute("UPDATE chain_topups SET retry_at=? WHERE id=?", (now + 90, row["id"]))
    if not row["paid_ref"]:
        try:
            result = verify(row)
        except (OSError, http.client.HTTPException, KeyError, ValueError, TypeError):
            return True
        if result == "pending" and now * 1000 <= row["created_ms"] + SUBMIT_SECONDS * 1000:
            return True
        with db() as connection:
            connection.execute("BEGIN IMMEDIATE")
            already_paid = connection.execute(
                "SELECT 1 FROM chain_topups WHERE method=? AND paid_ref=?", (row["method"], row["txid"]),
            ).fetchone()
            if result != "verified" or already_paid:
                connection.execute("UPDATE chain_topups SET txid=NULL,rejected=1 WHERE id=? AND txid=? AND paid_ref IS NULL",
                                   (row["id"], row["txid"]))
                return True
            changed = connection.execute(
                "UPDATE chain_topups SET paid_ref=? WHERE id=? AND txid=? AND paid_ref IS NULL",
                (row["txid"], row["id"], row["txid"]),
            ).rowcount
            if not changed:
                return True
    receipt_id = str(CREDIT_NAMESPACE + row["id"])
    status, details = credit("/internal/wallet/credit", {
        "receipt_id": receipt_id, "telegram_id": str(row["cid"]), "cents": row["cents"],
    })
    if (status == 200 and details.get("receipt_id") == receipt_id and details.get("cents") == row["cents"]
            and type(details.get("balance_cents")) is int):
        with db() as connection:
            changed = connection.execute("UPDATE chain_topups SET credited=1 WHERE id=? AND credited=0", (row["id"],)).rowcount
        if changed and notify:
            notify(row["cid"], row["cents"], details["balance_cents"])
    return True


def page(title, content, ar=False):
    direction = 'lang="ar" dir="rtl"' if ar else 'lang="en"'
    return f"""<!doctype html><html {direction}><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>{title}</title>
<style>body{{background:#10131b;color:#f4f5fb;font:17px system-ui;margin:0;padding:24px}}
main{{max-width:33rem;margin:4vh auto}}p{{line-height:1.6}}code{{display:block;overflow-wrap:anywhere;
background:#202636;padding:12px;border-radius:8px;direction:ltr;text-align:left}}
input,button{{box-sizing:border-box;width:100%;padding:12px;margin:8px 0;border-radius:8px;
font:inherit}}button{{background:#a6f2b5;border:0;color:#132419}}a{{color:#a6f2b5}}</style></head>
<body><main><h1>{title}</h1>{content}</main></body></html>"""


def handle(db, token, fields=None):
    session = validate_session(token)
    if not session:
        return 403, page("Link expired · انتهت صلاحية الرابط", "<p>Open a new link from Ramzoon. افتح رابطًا جديدًا من رمزون.</p>")
    cid, method, language, age, nonce = session
    ar = language == "ar"
    tr = lambda arabic, english: arabic if ar else english
    title = NAMES[method]
    with db() as connection:
        row = connection.execute("SELECT * FROM chain_topups WHERE session=?", (nonce,)).fetchone()
        if not row:
            if age > QUOTE_SECONDS or not configured_address(method):
                return 410, page(title, tr("<p>افتح رابط دفع جديد من رمزون.</p>", "<p>Open a new payment link from Ramzoon.</p>"), ar)
            if fields is not None:
                cents = parse_cents(fields.get("amount", ""))
                if cents is None:
                    return 400, page(title, tr("<p>اختر مبلغًا بين 3 و500 دولار.</p>", "<p>Choose an amount between $3 and $500.</p>"), ar)
                row = create_quote(connection, nonce, cid, method, cents)
                if not row:
                    return 409, page(title, tr("<p>تعذر إنشاء طلب جديد. استخدم طلبك السابق أو حاول لاحقًا.</p>", "<p>Use your previous payment request or try again later.</p>"), ar)
            else:
                label = tr("مبلغ آخر بالدولار", "Custom amount in USD")
                create = tr("إنشاء طلب", "Create payment request")
                content = (
                    '<form method="post"><button name="amount" value="3">$3</button>'
                    '<button name="amount" value="6">$6</button></form>'
                    f'<form method="post"><label>{label}<input name="amount" type="number" '
                    'inputmode="decimal" min="3" max="500" step="0.01" required></label>'
                    f'<button>{create}</button></form>'
                )
                return 200, page(title, content, ar)
        if row["credited"]:
            return 200, page(title, tr("<p>تمت إضافة الرصيد لمحفظتك.</p>", "<p>Your balance has been credited.</p>"), ar)
        if fields is not None and "txid" in fields and not row["txid"]:
            match = TXID.fullmatch(fields.get("txid", "").strip())
            if not match:
                return 400, page(title, tr("<p>أدخل معرّف التحويل الصحيح ثم حاول مرة أخرى.</p>", "<p>Enter the full transaction ID and try again.</p>"), ar)
            with connection:
                connection.execute(
                    "UPDATE chain_topups SET txid=?,retry_at=0,rejected=0 WHERE id=? AND txid IS NULL AND credited=0",
                    (match[1].lower(), row["id"]),
                )
            row = connection.execute("SELECT * FROM chain_topups WHERE id=?", (row["id"],)).fetchone()
        if row["txid"]:
            message = ("وصل معرّف التحويل. جاري التحقق وإضافة الرصيد بعد التأكيد."
                       if not row["paid_ref"] else "تم التحقق من التحويل. جاري إضافة الرصيد.")
            en = ("Transaction submitted. We will credit your wallet after confirmation."
                  if not row["paid_ref"] else "Transfer verified. Your wallet credit is pending.")
            return 200, page(title, f'<p>{tr(message, en)}</p><p><a href="">{tr("تحديث الحالة", "Refresh status")}</a></p>', ar)
    whole, fraction = divmod(row["units"], 1_000_000)
    address = html.escape(row["recipient"])
    if time.time() * 1000 > row["created_ms"] + QUOTE_SECONDS * 1000:
        instructions = tr("انتهت مهلة التحويل. إذا دفعت قبل انتهائها، أرسل معرّف العملية للتحقق.",
                          "The transfer window has ended. If you paid before it ended, submit the transaction ID.")
    else:
        instructions = tr("أرسل المبلغ كاملًا بالأرقام الستة خلال 30 دقيقة على الشبكة الموضحة، ثم أدخل معرّف التحويل.",
                          "Send the exact amount, including all six decimal digits, on this network within 30 minutes. Then enter the transaction ID.")
        instructions += f"<code>{whole}.{fraction:06d} USDT</code><code>{address}</code>"
    if row["rejected"]:
        instructions = tr(
            "تعذر مطابقة التحويل السابق. إذا كانت بيانات التحويل صحيحة، تواصل مع الدعم قبل إرسال أي مبلغ آخر.",
            "The previous transfer could not be matched. If your transfer details are correct, contact support before sending more funds.",
        ) + "<br>" + instructions
    submit = tr("التحقق من التحويل", "Verify transfer")
    content = f'<p>{instructions}</p><form method="post"><label>TXID<input name="txid" maxlength="66" required></label><button>{submit}</button></form>'
    return 200, page(title, content, ar)
