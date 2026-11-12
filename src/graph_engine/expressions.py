"""Bounded expression primitives. Missing and null stay distinct; no code evaluation."""

import ipaddress
import math
import re
import uuid
from datetime import date, datetime, timezone

MISSING = object()


class ValueFault(ValueError):
    pass


def lookup(value, path):
    for part in path.split("."):
        if value is MISSING or value is None:
            return MISSING
        if not isinstance(value, dict):
            raise ValueFault("Path traversal requires an object at each intermediate step")
        value = value.get(part, MISSING)
    return value


def utc(value):
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.utcoffset() is None:
        raise ValueFault("Datetime requires an explicit UTC offset")
    return parsed.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def transform(value, op):
    if value is MISSING or value is None:
        return value
    try:
        if op == "integer":
            if type(value) is int:
                return value
            if isinstance(value, str) and re.fullmatch(r"[+-]?[0-9]+", value):
                return int(value)
        elif op == "boolean":
            if type(value) is bool:
                return value
            if isinstance(value, str) and value.lower() in {"true", "false"}:
                return value.lower() == "true"
        elif isinstance(value, str):
            if op in {"trim", "lower", "upper"}:
                return getattr(value, {"trim": "strip"}.get(op, op))()
            if op == "uuid":
                return str(uuid.UUID(value))
            if op == "mac":
                patterns = (
                    r"[0-9a-fA-F]{12}",
                    r"(?:[0-9a-fA-F]{2}:){5}[0-9a-fA-F]{2}",
                    r"(?:[0-9a-fA-F]{2}-){5}[0-9a-fA-F]{2}",
                    r"(?:[0-9a-fA-F]{4}\.){2}[0-9a-fA-F]{4}",
                )
                if any(re.fullmatch(pattern, value) for pattern in patterns):
                    raw = re.sub(r"[:.\-]", "", value).lower()
                    return ":".join(raw[i : i + 2] for i in range(0, 12, 2))
            if op == "ip_host":
                # Zone identifiers have environment-local meaning; never merge them implicitly.
                if "%" not in value:
                    return str(ipaddress.ip_interface(value).ip)
            if op == "datetime_utc":
                return utc(value)
    except (ValueError, OverflowError, AttributeError) as exc:
        raise ValueFault(f"Invalid value for {op}") from exc
    raise ValueFault(f"Invalid value or type for {op}")


def evaluate(expression, context):
    value = lookup(context, expression["path"]) if "path" in expression else expression["literal"]
    for step in expression.get("transforms", []):
        value = transform(value, step["op"])
    return value


def property_value(value, descriptor):
    kind = descriptor["type"]
    if kind == "list":
        if not isinstance(value, list):
            raise ValueFault("Expected a flat list")
        return [property_value(item, {"type": descriptor["items"]}) for item in value]
    if kind == "string" and isinstance(value, str):
        try:
            value.encode("utf-8")
        except UnicodeEncodeError as exc:
            raise ValueFault("String must be valid UTF-8") from exc
        return value
    if kind == "integer" and type(value) is int and -(2**63) <= value < 2**63:
        return value
    if kind == "float" and type(value) in {int, float}:
        try:
            if math.isfinite(float(value)):
                return float(value) if value else 0.0
        except OverflowError:
            pass
    if kind == "boolean" and type(value) is bool:
        return value
    if isinstance(value, str):
        try:
            if kind == "date":
                if re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
                    return date.fromisoformat(value).isoformat()
            if kind == "datetime":
                return utc(value)
        except (ValueError, OverflowError) as exc:
            raise ValueFault(f"Invalid {kind}") from exc
    raise ValueFault(f"Expected valid {kind}")
