import json
import re
from dataclasses import dataclass
from typing import Any

import yaml


@dataclass(frozen=True)
class Pointer:
    parts: list[str]

    @staticmethod
    def parse(ref: str) -> "Pointer":
        if not ref.startswith("#/" ):
            raise ValueError(f"Only local refs supported: {ref}")
        parts = [p for p in ref[2:].split("/") if p]
        return Pointer(parts=parts)


def _get_by_pointer(doc: dict[str, Any], pointer: Pointer) -> Any:
    cur: Any = doc
    for part in pointer.parts:
        if isinstance(cur, dict) and part in cur:
            cur = cur[part]
        else:
            raise KeyError(f"Pointer part not found: {part}")
    return cur


def _deep_merge(a: Any, b: Any) -> Any:
    if isinstance(a, dict) and isinstance(b, dict):
        merged = dict(a)
        for k, v in b.items():
            if k in merged:
                merged[k] = _deep_merge(merged[k], v)
            else:
                merged[k] = v
        return merged
    return b


def _string_sample(name_hint: str | None, schema: dict[str, Any]) -> str:
    if "example" in schema and schema["example"] is not None:
        return str(schema["example"])

    if "enum" in schema and schema["enum"]:
        return str(schema["enum"][0])

    fmt = schema.get("format")
    if fmt == "date-time":
        return "2026-01-11T12:00:00Z"
    if fmt == "date":
        return "2026-01-11"
    if fmt == "uuid":
        return "00000000-0000-0000-0000-000000000000"

    nh = (name_hint or "").lower()
    if "phone" in nh:
        return "+998900000001"
    if "password" in nh:
        return "coder777999"
    if nh in {"otp", "code", "otpcode", "mockcode"} or "otp" in nh:
        return "123456"
    if "email" in nh:
        return "user@example.com"
    if "device" in nh and "id" in nh:
        return "device-1"
    if "push" in nh and "token" in nh:
        return "expo-push-token-xxxx"
    if nh in {"locale", "lang", "language"}:
        return "uz"
    if "url" in nh:
        return "https://example.com"

    return "string"


def _number_sample(schema: dict[str, Any]) -> int | float:
    if "example" in schema and schema["example"] is not None:
        ex = schema["example"]
        if isinstance(ex, (int, float)):
            return ex
        try:
            return int(ex)
        except Exception:
            return 0

    if "minimum" in schema:
        try:
            return int(schema["minimum"])
        except Exception:
            return 0

    return 0


def sample_from_schema(
    schema: dict[str, Any],
    root: dict[str, Any],
    name_hint: str | None = None,
    depth: int = 0,
    seen_refs: set[str] | None = None,
) -> Any:
    if seen_refs is None:
        seen_refs = set()

    if depth > 5:
        return None

    if "$ref" in schema:
        ref = schema["$ref"]
        if ref in seen_refs:
            return None
        seen_refs.add(ref)
        target = _get_by_pointer(root, Pointer.parse(ref))
        return sample_from_schema(
            target if isinstance(target, dict) else {},
            root,
            name_hint=name_hint,
            depth=depth + 1,
            seen_refs=seen_refs,
        )

    if "allOf" in schema and isinstance(schema["allOf"], list):
        merged: dict[str, Any] = {}
        for part in schema["allOf"]:
            if isinstance(part, dict):
                merged = _deep_merge(merged, part)
        merged = _deep_merge(merged, {k: v for k, v in schema.items() if k != "allOf"})
        return sample_from_schema(merged, root, name_hint=name_hint, depth=depth + 1, seen_refs=seen_refs)

    for key in ("oneOf", "anyOf"):
        if key in schema and isinstance(schema[key], list) and schema[key]:
            first = schema[key][0]
            if isinstance(first, dict):
                return sample_from_schema(first, root, name_hint=name_hint, depth=depth + 1, seen_refs=seen_refs)

    t = schema.get("type")

    if t == "object" or (t is None and ("properties" in schema or "additionalProperties" in schema)):
        props: dict[str, Any] = schema.get("properties") or {}
        required: set[str] = set(schema.get("required") or [])
        result: dict[str, Any] = {}

        for prop_name, prop_schema in props.items():
            if not isinstance(prop_schema, dict):
                continue
            # include all fields to satisfy "examples everywhere" requirement
            result[prop_name] = sample_from_schema(
                prop_schema,
                root,
                name_hint=prop_name,
                depth=depth + 1,
                seen_refs=seen_refs,
            )

        # if nothing, try additionalProperties
        if not result and isinstance(schema.get("additionalProperties"), dict):
            result["key"] = sample_from_schema(
                schema["additionalProperties"],
                root,
                name_hint="key",
                depth=depth + 1,
                seen_refs=seen_refs,
            )

        # ensure required present (already included if in props)
        for r in required:
            result.setdefault(r, _string_sample(r, {}))

        return result

    if t == "array":
        items = schema.get("items")
        if isinstance(items, dict):
            return [sample_from_schema(items, root, name_hint=name_hint, depth=depth + 1, seen_refs=seen_refs)]
        return []

    if t == "boolean":
        return bool(schema.get("example", False))

    if t in {"integer", "number"}:
        return _number_sample(schema)

    # fallback to string
    return _string_sample(name_hint, schema)


def _postman_url(path_template: str, parameters: list[dict[str, Any]] | None) -> str:
    raw_path = path_template
    # convert {id} -> :id (Postman path variables)
    raw_path = re.sub(r"\{([A-Za-z0-9_]+)\}", r":\1", raw_path)

    query_kv: list[tuple[str, str]] = []
    if parameters:
        for p in parameters:
            if p.get("in") != "query":
                continue
            name = p.get("name")
            if not name:
                continue
            schema = p.get("schema") if isinstance(p.get("schema"), dict) else {}
            val = sample_from_schema(schema, {"components": {"schemas": {}}}, name_hint=name)
            query_kv.append((str(name), str(val)))

    raw = "{{baseUrl}}" + raw_path
    if query_kv:
        qs = "&".join(f"{k}={v}" for k, v in query_kv)
        raw = raw + "?" + qs

    return raw


def _pick_json_schema_for_request_body(operation: dict[str, Any]) -> dict[str, Any] | None:
    rb = operation.get("requestBody")
    if not isinstance(rb, dict):
        return None
    content = rb.get("content")
    if not isinstance(content, dict):
        return None

    # prefer application/json
    for ct in ("application/json", "application/*+json"):
        if ct in content and isinstance(content[ct], dict):
            schema = content[ct].get("schema")
            if isinstance(schema, dict):
                return schema

    # fallback: first content type with schema
    for v in content.values():
        if isinstance(v, dict) and isinstance(v.get("schema"), dict):
            return v["schema"]

    return None


def _pick_example_response(operation: dict[str, Any], root: dict[str, Any]) -> tuple[int, str] | None:
    responses = operation.get("responses")
    if not isinstance(responses, dict):
        return None

    preferred_codes = ["200", "201", "202", "204"]
    codes = preferred_codes + [c for c in responses.keys() if c not in preferred_codes]

    for code in codes:
        resp = responses.get(code)
        if not isinstance(resp, dict):
            continue
        content = resp.get("content")
        if not isinstance(content, dict):
            if str(code) == "204":
                return (204, "")
            continue

        for ct in ("application/json", "application/*+json"):
            if ct in content and isinstance(content[ct], dict):
                schema = content[ct].get("schema")
                if isinstance(schema, dict):
                    sample = sample_from_schema(schema, root)
                    return (int(code), json.dumps(sample, ensure_ascii=False, indent=2))

        for v in content.values():
            if isinstance(v, dict) and isinstance(v.get("schema"), dict):
                sample = sample_from_schema(v["schema"], root)
                return (int(code), json.dumps(sample, ensure_ascii=False, indent=2))

    return None


def _ensure_folder(root_items: list[dict[str, Any]], name: str) -> dict[str, Any]:
    for it in root_items:
        if it.get("name") == name and "item" in it:
            return it
    folder = {"name": name, "item": []}
    root_items.append(folder)
    return folder


AUTH_TOKEN_SETTER_JS = """
if (pm.response.code >= 200 && pm.response.code < 300) {
  let data = {};
  try { data = pm.response.json(); } catch (e) { data = {}; }

  const access = data.accessToken || data.access_token || data.access;
  const refresh = data.refreshToken || data.refresh_token || data.refresh;

  if (access) pm.collectionVariables.set('accessToken', access);
  if (refresh) pm.collectionVariables.set('refreshToken', refresh);
}
""".strip()

AUTH_TOKEN_CLEAR_JS = """
pm.collectionVariables.unset('accessToken');
pm.collectionVariables.unset('refreshToken');
""".strip()

COLLECTION_PREREQUEST_JS = """
const token = pm.collectionVariables.get('accessToken');
if (token) {
  pm.request.headers.upsert({ key: 'Authorization', value: `Bearer ${token}` });
} else {
  pm.request.headers.remove('Authorization');
}
""".strip()


def build_collection(openapi: dict[str, Any]) -> dict[str, Any]:
    info = openapi.get("info") if isinstance(openapi.get("info"), dict) else {}

    collection: dict[str, Any] = {
        "info": {
            "name": "Limify — All APIs",
            "description": (info.get("description") or "").strip(),
            "schema": "https://schema.getpostman.com/json/collection/v2.1.0/collection.json",
        },
        "variable": [
            {"key": "baseUrl", "value": "http://localhost:8001"},
            {"key": "accessToken", "value": ""},
            {"key": "refreshToken", "value": ""},
        ],
        "event": [
            {
                "listen": "prerequest",
                "script": {"type": "text/javascript", "exec": COLLECTION_PREREQUEST_JS.splitlines()},
            }
        ],
        "item": [],
    }

    root_items: list[dict[str, Any]] = collection["item"]

    paths = openapi.get("paths") if isinstance(openapi.get("paths"), dict) else {}

    for path, methods in paths.items():
        if not isinstance(methods, dict):
            continue
        for method, operation in methods.items():
            if method.lower() not in {"get", "post", "put", "patch", "delete", "head", "options"}:
                continue
            if not isinstance(operation, dict):
                continue

            tags = operation.get("tags") if isinstance(operation.get("tags"), list) else []
            tag1 = str(tags[0]) if tags else "Other"
            tag2 = str(tags[1]) if len(tags) > 1 else None

            folder = _ensure_folder(root_items, tag1)
            if tag2:
                folder = _ensure_folder(folder["item"], tag2)

            name = operation.get("summary") or operation.get("operationId") or f"{method.upper()} {path}"

            # parameters are at both path-item level and operation level in OpenAPI; YAML here has them per operation
            parameters = operation.get("parameters") if isinstance(operation.get("parameters"), list) else []

            request: dict[str, Any] = {
                "method": method.upper(),
                "header": [
                    {"key": "Accept", "value": "application/json"},
                ],
                "url": _postman_url(path, parameters),
            }

            body_schema = _pick_json_schema_for_request_body(operation)
            if body_schema is not None:
                sample_body = sample_from_schema(body_schema, openapi)
                request["header"].append({"key": "Content-Type", "value": "application/json"})
                request["body"] = {
                    "mode": "raw",
                    "raw": json.dumps(sample_body, ensure_ascii=False, indent=2),
                    "options": {"raw": {"language": "json"}},
                }

            item: dict[str, Any] = {
                "name": str(name),
                "request": request,
            }

            # Add example response
            picked = _pick_example_response(operation, openapi)
            if picked is not None:
                code, resp_body = picked
                item["response"] = [
                    {
                        "name": f"Example {code}",
                        "originalRequest": request,
                        "status": "OK" if code < 400 else "Error",
                        "code": code,
                        "header": [{"key": "Content-Type", "value": "application/json"}],
                        "body": resp_body,
                    }
                ]

            # auth token scripts on relevant endpoints
            p = str(path)
            if p in {"/v1/auth/login", "/v1/auth/signup/verify", "/v1/auth/token/refresh"}:
                item["event"] = [
                    {"listen": "test", "script": {"type": "text/javascript", "exec": AUTH_TOKEN_SETTER_JS.splitlines()}}
                ]
            elif p in {"/v1/auth/token/logout"}:
                item["event"] = [
                    {"listen": "test", "script": {"type": "text/javascript", "exec": AUTH_TOKEN_CLEAR_JS.splitlines()}}
                ]

            folder["item"].append(item)

    return collection


def build_environment() -> dict[str, Any]:
    return {
        "name": "Limify — Local (docker dev)",
        "values": [
            {"key": "baseUrl", "value": "http://localhost:8001", "enabled": True},
        ],
        "_postman_variable_scope": "environment",
        "_postman_exported_using": "Limify generator",
    }


def main() -> None:
    with open("openapi.yaml", "r", encoding="utf-8") as f:
        openapi = yaml.safe_load(f)

    collection = build_collection(openapi)
    env = build_environment()

    out_collection = "postman/Limify_All.postman_collection.json"
    out_env = "postman/Limify_Local.postman_environment.json"

    with open(out_collection, "w", encoding="utf-8") as f:
        json.dump(collection, f, ensure_ascii=False, indent=2)
        f.write("\n")

    with open(out_env, "w", encoding="utf-8") as f:
        json.dump(env, f, ensure_ascii=False, indent=2)
        f.write("\n")

    print(f"Wrote {out_collection} and {out_env}")


if __name__ == "__main__":
    main()
