"""Approved rules only: customer fee, business date, due date, config checks."""
from datetime import date, datetime, timedelta, timezone
from decimal import ROUND_CEILING, Decimal

DOUALA = timezone(timedelta(hours=1))  # Africa/Douala is UTC+1 all year
UTC_FORMAT = "%Y-%m-%dT%H:%M:%SZ"
KEYS = ("seed", "total_sales", "start_date", "generation_days", "as_of_date", "merchant_id",
        "provider_id", "channel", "currency", "customer_fee_rate",
        "customer_fee_settlement_treatment", "settlement_delay_days")


def ceil_xaf(value: Decimal) -> Decimal:
    return value.quantize(Decimal("1"), rounding=ROUND_CEILING)


def customer_fee(sale_amount, rate: Decimal) -> Decimal:
    return ceil_xaf(Decimal(sale_amount) * rate)


def provider_settlement(customer_total, fee):
    """The provider keeps the customer fee as its charge and pays out the rest."""
    return customer_total - fee


def business_date(utc_text: str) -> date:
    moment = datetime.strptime(utc_text, UTC_FORMAT).replace(tzinfo=timezone.utc)
    return moment.astimezone(DOUALA).date()


def due_date(txn_utc: str, delay_days: int) -> date:
    return business_date(txn_utc) + timedelta(days=delay_days)


def is_overdue(txn_utc: str, delay_days: int, as_of: date) -> bool:
    """A payment is still pending on its due date and overdue from the next day."""
    return as_of > due_date(txn_utc, delay_days)


def validate_config(config: dict) -> None:
    missing = [k for k in KEYS if k not in config]
    if missing:
        raise ValueError(f"Missing config keys: {', '.join(missing)}")
    for key, low in (("seed", 0), ("total_sales", 11), ("generation_days", 20), ("settlement_delay_days", 0)):
        if type(config[key]) is not int or config[key] < low:
            raise ValueError(f"{key} must be an integer of at least {low}")
    if date.fromisoformat(config["as_of_date"]) < date.fromisoformat(config["start_date"]):
        raise ValueError("as_of_date is before start_date")
    for key, only in (("currency", "XAF"), ("channel", "mobile_money"),
                      ("customer_fee_settlement_treatment", "pays_provider_fee")):
        if config[key] != only:
            raise ValueError(f"{key} must be '{only}' in this slice")
    if not isinstance(config["customer_fee_rate"], str) or not 0 <= Decimal(config["customer_fee_rate"]) < 1:
        raise ValueError("customer_fee_rate must be a decimal string from 0 up to 1")
