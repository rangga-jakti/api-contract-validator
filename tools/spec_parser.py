"""
Spec parser.

Extracts a structured contract from an OpenAPI 3.0 YAML/JSON document
using only PyYAML and the standard library. Local ``$ref`` references
(``#/components/...``) are resolved; external file references are not.
"""

import yaml


HTTP_METHODS = ["get", "post", "put", "patch", "delete", "options", "head"]


def parse_spec(spec_content: str) -> dict:
    """
    Parse an OpenAPI 3.0 YAML spec and return a structured contract dict.

    The result always has ``endpoints`` and ``endpoint_paths`` keys. On a
    parse problem it also has an ``error`` message and empty endpoints,
    so callers never have to guess which shape they got.
    """
    try:
        spec = yaml.safe_load(spec_content)
    except yaml.YAMLError as exc:
        return _error_result(f"Failed to parse YAML: {exc}")

    if spec is None:
        return _error_result("Spec is empty.")
    if not isinstance(spec, dict):
        return _error_result("Spec must be a YAML mapping at the top level.")

    paths = spec.get("paths") or {}
    if not isinstance(paths, dict):
        return _error_result("Spec 'paths' must be a mapping.")

    endpoints = []
    for path, path_item in paths.items():
        if not isinstance(path_item, dict):
            continue
        shared_params = path_item.get("parameters") or []
        for method in HTTP_METHODS:
            operation = path_item.get(method)
            if not isinstance(operation, dict):
                continue
            endpoints.append(
                _parse_operation(spec, method, path, operation, shared_params)
            )

    return {
        "endpoints": endpoints,
        "raw": spec,
        "endpoint_paths": [f"{e['method']} {e['path']}" for e in endpoints],
    }


def _error_result(message: str) -> dict:
    return {"error": message, "endpoints": [], "endpoint_paths": [], "raw": None}


def _parse_operation(spec, method, path, operation, shared_params) -> dict:
    endpoint = {
        "method": method.upper(),
        "path": path,
        "summary": operation.get("summary", ""),
        "request_body": None,
        "path_params": [],
        "query_params": [],
        "header_params": [],
        "responses": {},
    }

    params = list(shared_params) + list(operation.get("parameters") or [])
    for param in params:
        param = _resolve_ref(spec, param)
        if not isinstance(param, dict):
            continue
        param_info = {
            "name": param.get("name", ""),
            "required": bool(param.get("required", False)),
            "type": _extract_type(_resolve_ref(spec, param.get("schema") or {})),
        }
        location = param.get("in", "")
        if location == "path":
            endpoint["path_params"].append(param_info)
        elif location == "query":
            endpoint["query_params"].append(param_info)
        elif location == "header":
            endpoint["header_params"].append(param_info)

    request_body = _resolve_ref(spec, operation.get("requestBody") or {})
    if isinstance(request_body, dict) and request_body:
        schema = _json_schema(spec, request_body.get("content") or {})
        required_fields = list(schema.get("required") or [])
        properties = schema.get("properties") or {}
        endpoint["request_body"] = {
            "required": bool(request_body.get("required", False)),
            "required_fields": required_fields,
            "optional_fields": [f for f in properties if f not in required_fields],
            "all_fields": {
                name: {"type": _extract_type(_resolve_ref(spec, prop))}
                for name, prop in properties.items()
            },
        }

    responses = operation.get("responses") or {}
    if isinstance(responses, dict):
        for status_code, response_obj in responses.items():
            response_obj = _resolve_ref(spec, response_obj or {})
            if not isinstance(response_obj, dict):
                continue
            schema = _json_schema(spec, response_obj.get("content") or {})
            endpoint["responses"][str(status_code)] = {
                "description": response_obj.get("description", ""),
                "fields": _extract_schema_fields(spec, schema),
            }

    return endpoint


def _json_schema(spec, content: dict) -> dict:
    """Return the JSON (or form) schema from an OpenAPI content mapping."""
    if not isinstance(content, dict):
        return {}
    for media_type in ("application/json", "application/x-www-form-urlencoded"):
        media = content.get(media_type)
        if isinstance(media, dict) and media.get("schema"):
            schema = _resolve_ref(spec, media["schema"])
            return schema if isinstance(schema, dict) else {}
    return {}


def _resolve_ref(spec, node, _seen=None):
    """Resolve a local ``$ref`` such as ``#/components/schemas/User``."""
    if not isinstance(node, dict) or "$ref" not in node:
        return node
    ref = node.get("$ref", "")
    if not isinstance(ref, str) or not ref.startswith("#/"):
        return node
    seen = _seen or set()
    if ref in seen:
        return {}
    seen.add(ref)
    target = spec
    for part in ref[2:].split("/"):
        part = part.replace("~1", "/").replace("~0", "~")
        if not isinstance(target, dict) or part not in target:
            return {}
        target = target[part]
    return _resolve_ref(spec, target, seen)


def _extract_type(schema) -> str:
    """Extract a human-readable type string from a schema object."""
    if not isinstance(schema, dict) or not schema:
        return "unknown"
    schema_type = schema.get("type", "")
    fmt = schema.get("format", "")
    if fmt:
        return f"{schema_type}({fmt})"
    if schema_type == "array":
        return f"array[{_extract_type(schema.get('items') or {})}]"
    return schema_type or "unknown"


def _extract_schema_fields(spec, schema, prefix: str = "") -> dict:
    """
    Flatten response fields to ``{dotted.path: {"type": ..., "path": ...}}``.

    Nested objects use dot notation, array items use a ``[]`` suffix on
    the parent segment, for example ``permissions.resources[].access_level``.
    """
    fields = {}
    schema = _resolve_ref(spec, schema or {})
    if not isinstance(schema, dict) or not schema:
        return fields

    schema_type = schema.get("type", "object")
    if schema_type == "object":
        properties = schema.get("properties") or {}
        for field_name, field_schema in properties.items():
            field_schema = _resolve_ref(spec, field_schema or {})
            full_key = f"{prefix}.{field_name}" if prefix else field_name
            fields[full_key] = {
                "type": _extract_type(field_schema),
                "path": full_key,
            }
            if isinstance(field_schema, dict) and field_schema.get("type") == "object":
                fields.update(_extract_schema_fields(spec, field_schema, full_key))
            elif isinstance(field_schema, dict) and field_schema.get("type") == "array":
                items = _resolve_ref(spec, field_schema.get("items") or {})
                if isinstance(items, dict) and items.get("type") == "object":
                    fields.update(
                        _extract_schema_fields(spec, items, f"{full_key}[]")
                    )
    elif schema_type == "array":
        items = _resolve_ref(spec, schema.get("items") or {})
        if isinstance(items, dict) and items.get("type") == "object":
            fields.update(_extract_schema_fields(spec, items, prefix))

    return fields


def format_contract_summary(parsed: dict) -> str:
    """Format the parsed contract as plain text for reports and prompts."""
    if parsed.get("error"):
        return f"Spec error: {parsed['error']}"
    lines = []
    for ep in parsed["endpoints"]:
        lines.append(f"\nENDPOINT: {ep['method']} {ep['path']}")
        for label, key in (
            ("Path params", "path_params"),
            ("Query params", "query_params"),
            ("Header params", "header_params"),
        ):
            if ep[key]:
                lines.append(
                    f"  {label}: "
                    + ", ".join(
                        f"{p['name']}({'required' if p['required'] else 'optional'}, {p['type']})"
                        for p in ep[key]
                    )
                )
        if ep["request_body"]:
            rb = ep["request_body"]
            lines.append(f"  Request body: required={rb['required']}")
            if rb["required_fields"]:
                lines.append(f"    Required fields: {rb['required_fields']}")
            if rb["optional_fields"]:
                lines.append(f"    Optional fields: {rb['optional_fields']}")
            for fname, finfo in rb["all_fields"].items():
                lines.append(f"    Field '{fname}': type={finfo['type']}")
        for code, resp in ep["responses"].items():
            lines.append(f"  Response {code}: {resp['description']}")
            for fname, finfo in resp["fields"].items():
                lines.append(f"    Field '{fname}': type={finfo['type']}")
    return "\n".join(lines)
