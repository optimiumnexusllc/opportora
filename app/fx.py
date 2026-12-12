"""Conversion approximative des monnaies africaines en dollars US, pour comparer des montants entre pays.

Les taux sont indicatifs (ordre de grandeur, décembre 2026) : ils servent seulement au filtrage par
tranche de montant. Mettez-les à jour avec SIKA_FX_URL (API de taux) ou en éditant ce tableau.
"""
USD_PER_UNIT = {
    "USD": 1.0, "EUR": 1.08, "XOF": 0.00165, "XAF": 0.00165, "NGN": 0.00065, "GHS": 0.065, "KES": 0.0077,
    "ZAR": 0.055, "MAD": 0.10, "TND": 0.32, "DZD": 0.0075, "EGP": 0.020, "ETB": 0.0070, "TZS": 0.00037,
    "UGX": 0.00027, "RWF": 0.00070, "BIF": 0.00034, "CDF": 0.00035, "GNF": 0.000116, "MGA": 0.00021,
    "MUR": 0.021, "SCR": 0.070, "BWP": 0.073, "NAD": 0.055, "LSL": 0.055, "SZL": 0.055, "MZN": 0.0156,
    "MWK": 0.00058, "ZMW": 0.037, "ZWG": 0.037, "AOA": 0.0011, "CVE": 0.0098, "GMD": 0.014, "LRD": 0.0051,
    "SLE": 0.044, "MRU": 0.025, "STN": 0.044, "SSP": 0.00025, "SOS": 0.00175, "ERN": 0.067, "DJF": 0.0056,
    "SDG": 0.00166, "KMF": 0.0022, "LYD": 0.18,
    # devises des partenaires étrangers
    "GBP": 1.27, "CHF": 1.13, "CAD": 0.73, "CNY": 0.14, "INR": 0.0118, "TRY": 0.026, "AED": 0.272, "JPY": 0.0066,
    "BRL": 0.18, "SAR": 0.267, "QAR": 0.275, "KRW": 0.00072,
}


def to_usd(amount: float | None, currency: str) -> float | None:
    if amount is None:
        return None
    rate = USD_PER_UNIT.get((currency or "").upper())
    return amount * rate if rate else None


def convert(amount: float, src: str, dst: str) -> float | None:
    usd = to_usd(amount, src)
    rate = USD_PER_UNIT.get(dst.upper())
    return usd / rate if usd is not None and rate else None
