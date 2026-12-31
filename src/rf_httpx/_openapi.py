"""Check a request and its response against an OpenAPI 3.0 or 3.1 description."""

from __future__ import annotations

import copy
import difflib
import fnmatch
import json
import re
from pathlib import Path
from typing import Any
from urllib.parse import parse_qsl, quote, unquote, urlsplit

import httpx2
import yaml
from jsonschema import Draft4Validator, Draft202012Validator, FormatChecker
from jsonschema.exceptions import best_match
from referencing import Registry, Resource
from referencing.jsonschema import DRAFT4, DRAFT202012

from ._match import show
from ._redaction import sensitive

METHODS = ("get", "put", "post", "delete", "options", "head", "patch", "trace")
LIMIT = 20
_PARAM = re.compile(r"\{([^}/]+)\}")


class SpecError(ValueError):
    """The description cannot be used (unreadable, unsupported version, external references)."""


def load_document(source: Any) -> tuple[dict, str]:
    """Return the parsed description and a short name for where it came from."""
    if isinstance(source, dict):
        return copy.deepcopy(source), "a dictionary"
    text = str(source)
    if text.lstrip().startswith(("{", "openapi", "swagger")) and ("\n" in text or "{" in text):
        return _parse(text), "text"
    if text.lower().startswith(("http://", "https://")):
        try:
            response = httpx2.get(text, timeout=30, follow_redirects=True)
            response.raise_for_status()
        except httpx2.HTTPError as exc:
            raise SpecError(
                f"Could not download the OpenAPI description from {text}: {exc}"
            ) from exc
        return _parse(response.text), text
    path = Path(text).expanduser()
    if not path.is_file():
        raise SpecError(f"OpenAPI description not found: {path}")
    return _parse(path.read_text(encoding="utf-8")), str(path)


def _text_keys(node: Any) -> Any:
    """YAML reads ``200:`` as the number 200; OpenAPI (and JSON) keys are always text."""
    if isinstance(node, dict):
        return {str(key): _text_keys(value) for key, value in node.items()}
    if isinstance(node, list):
        return [_text_keys(value) for value in node]
    return node


def _parse(text: str) -> dict:
    try:
        doc = json.loads(text)
    except ValueError:
        try:
            doc = yaml.safe_load(text)
        except yaml.YAMLError as exc:
            raise SpecError(f"The OpenAPI description is neither JSON nor YAML ({exc}).") from exc
        doc = _text_keys(doc)
    if not isinstance(doc, dict):
        raise SpecError("The OpenAPI description must be an object at the top level.")
    return doc


def _external_refs(node: Any) -> str | None:
    if isinstance(node, dict):
        ref = node.get("$ref")
        if isinstance(ref, str) and not ref.startswith("#"):
            return ref
        for value in node.values():
            found = _external_refs(value)
            if found:
                return found
    elif isinstance(node, list):
        for value in node:
            found = _external_refs(value)
            if found:
                return found
    return None


def _nullable(node: Any) -> None:
    """OpenAPI 3.0 ``nullable: true`` becomes a ``null`` type, which JSON Schema understands."""
    if isinstance(node, dict):
        flag = node.pop("nullable", None) if not isinstance(node.get("nullable"), dict) else None
        if flag is True:
            kind = node.get("type")
            if isinstance(kind, str):
                node["type"] = [kind, "null"]
            elif isinstance(kind, list) and "null" not in kind:
                node["type"] = [*kind, "null"]
            if isinstance(node.get("enum"), list) and None not in node["enum"]:
                node["enum"].append(None)
        for value in node.values():
            _nullable(value)
    elif isinstance(node, list):
        for value in node:
            _nullable(value)


def pointer(*parts: str) -> str:
    return "/" + "/".join(quote(p.replace("~", "~0").replace("/", "~1"), safe="") for p in parts)


class OpenAPISpec:
    def __init__(self, doc: dict, origin: str, name: str) -> None:
        version = str(doc.get("openapi", ""))
        if str(doc.get("swagger", "")).startswith("2"):
            raise SpecError(
                "Swagger 2.0 is not supported. Convert the description to OpenAPI 3.0 or 3.1."
            )
        if not version.startswith(("3.0", "3.1")):
            raise SpecError(
                f"Expected an OpenAPI 3.0 or 3.1 description, found openapi: '{version}'."
            )
        if not isinstance(doc.get("paths"), dict):
            raise SpecError("The OpenAPI description has no 'paths'.")
        ref = _external_refs(doc)
        if ref:
            raise SpecError(
                f"The description refers to '{ref}' outside itself. Only references that start with "
                "'#/' are supported; bundle the files into one first."
            )
        self.name = name
        self.origin = origin
        self.version = version
        self.draft4 = version.startswith("3.0")
        if self.draft4:
            _nullable(doc)
        self.doc = doc
        self.uri = f"urn:rf-openapi:{name}"
        resource = Resource.from_contents(
            doc, default_specification=DRAFT4 if self.draft4 else DRAFT202012
        )
        self.registry = Registry().with_resource(self.uri, resource)
        self.bases = self._bases()
        self.routes = self._routes()

    # ── reading the description ───────────────────────────────────────────────

    @property
    def title(self) -> str:
        return str((self.doc.get("info") or {}).get("title", ""))

    def _bases(self) -> list[str]:
        bases = [""]
        for server in self.doc.get("servers") or []:
            url = str(server.get("url", ""))
            for key, var in (server.get("variables") or {}).items():
                url = url.replace("{" + key + "}", str(var.get("default", "")))
            base = urlsplit(url).path.rstrip("/")
            if base and base not in bases:
                bases.append(base)
        return bases

    def _routes(self) -> list[tuple[re.Pattern, list[str], str, dict]]:
        routes = []
        for template, item in self.doc["paths"].items():
            if not isinstance(item, dict):
                continue
            names = _PARAM.findall(template)
            pieces = re.split(r"(\{[^}/]+\})", template)
            regex = "".join("([^/]+)" if p.startswith("{") else re.escape(p) for p in pieces)
            routes.append((re.compile(f"^{regex}/?$"), names, template, item))
        return routes

    def operations(self, tag: str | None = None) -> list[dict[str, Any]]:
        found = []
        for template, item in self.doc["paths"].items():
            for method in METHODS:
                op = item.get(method) if isinstance(item, dict) else None
                if not isinstance(op, dict):
                    continue
                if tag and tag not in (op.get("tags") or []):
                    continue
                found.append(
                    {
                        "method": method.upper(),
                        "path": template,
                        "operation_id": op.get("operationId", ""),
                        "summary": op.get("summary", ""),
                        "tags": list(op.get("tags") or []),
                        "deprecated": bool(op.get("deprecated")),
                        "statuses": sorted(str(code) for code in (op.get("responses") or {})),
                    }
                )
        return found

    def _get(self, ref: str) -> Any:
        node: Any = self.doc
        for raw in ref.lstrip("#/").split("/"):
            if raw == "":
                continue
            token = unquote(raw).replace("~1", "/").replace("~0", "~")
            try:
                node = node[int(token)] if isinstance(node, list) else node[token]
            except (KeyError, IndexError, ValueError, TypeError) as exc:
                raise SpecError(f"The reference '{ref}' does not point at anything.") from exc
        return node

    def deref(self, node: Any, where: str) -> tuple[Any, str]:
        """Follow ``$ref`` links; ``where`` is the JSON pointer of ``node``."""
        for _ in range(20):
            if isinstance(node, dict) and isinstance(node.get("$ref"), str):
                where = node["$ref"][1:]
                node = self._get(node["$ref"])
            else:
                return node, where
        raise SpecError("Too many chained references.")

    # ── finding the operation ─────────────────────────────────────────────────

    def find(self, method: str, url: httpx2.URL) -> tuple[str, dict, str, dict[str, str]]:
        """Return the path template, the path item, its pointer and the path parameters."""
        # The raw path, so a value is decoded once and an encoded "/" stays inside its segment.
        raw = url.raw_path.split(b"?", 1)[0].decode("ascii", "replace") or "/"
        best: tuple[tuple[int, int], str, dict, dict[str, str]] | None = None
        for base in sorted(self.bases, key=len, reverse=True):
            if base and not (raw == base or raw.startswith(base + "/")):
                continue
            rest = raw[len(base) :] or "/"
            for regex, names, template, item in self.routes:
                found = regex.match(rest)
                if not found or not isinstance(item.get(method.lower()), dict):
                    continue
                rank = (len(names), -len(base))
                if best is None or rank < best[0]:
                    values = {n: unquote(v) for n, v in zip(names, found.groups(), strict=True)}
                    best = (rank, template, item, values)
        if best is None:
            known = sorted({f"{m['method']} {m['path']}" for m in self.operations()})
            close = difflib.get_close_matches(f"{method.upper()} {raw}", known, n=3, cutoff=0.4)
            hint = f" Closest in the description: {', '.join(close)}." if close else ""
            raise AssertionError(
                f"{method.upper()} {raw} is not in the OpenAPI description '{self.name}'.{hint}"
            )
        _, template, item, values = best
        return template, item, pointer("paths", template), values

    # ── validating ────────────────────────────────────────────────────────────

    def validator(self, schema_pointer: str):
        cls = Draft4Validator if self.draft4 else Draft202012Validator
        return cls(
            {"$ref": f"{self.uri}#{schema_pointer}"},
            registry=self.registry,
            format_checker=FormatChecker(),
        )

    def problems(
        self, value: Any, schema_pointer: str, where: str, *, secret: bool = False
    ) -> list[str]:
        out = []
        for error in sorted(
            self.validator(schema_pointer).iter_errors(value),
            key=lambda e: list(map(str, e.absolute_path)),
        ):
            path = tuple(error.absolute_path)
            if secret or any(isinstance(step, str) and sensitive(step) for step in path):
                text = "the value is not valid (masked because the name looks secret)"
            else:
                text = error.message
                if error.context:
                    inner = best_match(error.context)
                    if inner is not None:
                        text += f" (closest: {inner.message})"
                if len(text) > 240:
                    text = text[:237] + "..."
            place = show(path) if path or where.endswith("body") else ""
            out.append(f"{where} {place}: {text}" if place else f"{where}: {text}")
        return out

    def check(
        self, response: httpx2.Response, *, check_request: bool = True
    ) -> tuple[dict, list[str]]:
        request = response.request
        method = request.method
        template, item, item_ptr, path_values = self.find(method, request.url)
        op_ptr = f"{item_ptr}/{pointer(method.lower())[1:]}"
        op = item[method.lower()]
        info = {
            "method": method.upper(),
            "path": template,
            "operation_id": op.get("operationId", ""),
            "status": response.status_code,
        }
        errors: list[str] = []
        if check_request:
            errors += self._request(request, item, item_ptr, op, op_ptr, path_values)
        errors += self._response(response, op, op_ptr)
        return info, errors

    def _parameters(
        self, item: dict, item_ptr: str, op: dict, op_ptr: str
    ) -> list[tuple[dict, str]]:
        found: dict[tuple[str, str], tuple[dict, str]] = {}
        for owner, base in ((item, item_ptr), (op, op_ptr)):
            for i, raw in enumerate(owner.get("parameters") or []):
                param, ptr = self.deref(raw, f"{base}/parameters/{i}")
                found[(param.get("in", ""), param.get("name", ""))] = (param, ptr)
        return list(found.values())

    def _coerce(self, text: str, schema: Any) -> Any:
        """``text`` as the type the schema asks for (query and header values arrive as text)."""
        schema, _ = self.deref(schema or {}, "")
        if not isinstance(schema, dict):
            return text
        kinds = schema.get("type")
        for kind in kinds if isinstance(kinds, list) else [kinds]:
            try:
                if kind == "integer":
                    return int(text)
                if kind == "number":
                    return float(text)
                if kind == "boolean" and text.lower() in ("true", "false"):
                    return text.lower() == "true"
            except ValueError:
                continue
        for key in ("allOf", "anyOf", "oneOf"):
            for part in schema.get(key) or []:
                got = self._coerce(text, part)
                if not isinstance(got, str):
                    return got
        return text

    def _typed(self, values: list[str], param: dict) -> tuple[bool, Any]:
        """``(can_check, value)``: what was sent, shaped the way the parameter's schema says."""
        schema, _ = self.deref(param.get("schema") or {}, "")
        kinds = schema.get("type") if isinstance(schema, dict) else None
        if "array" in (kinds if isinstance(kinds, list) else [kinds]):
            # A query parameter repeats by default (?id=1&id=2); the others join with commas.
            explode = param.get("explode", param.get("in") == "query")
            parts = values if explode else [p for v in values for p in v.split(",")]
            return True, [self._coerce(p, schema.get("items")) for p in parts]
        if len(values) != 1:
            return False, None
        return True, self._coerce(values[0], schema)

    def _request(self, request, item, item_ptr, op, op_ptr, path_values) -> list[str]:
        errors: list[str] = []
        query = parse_qsl(request.url.query.decode(), keep_blank_values=True)
        for param, ptr in self._parameters(item, item_ptr, op, op_ptr):
            name, where = param.get("name", ""), param.get("in", "")
            if where == "query":
                values = [v for k, v in query if k == name]
            elif where == "header":
                values = request.headers.get_list(name)
            elif where == "path":
                values = [path_values[name]] if name in path_values else []
            else:
                continue
            if not values:
                if param.get("required") or where == "path":
                    errors.append(
                        f"request {where} parameter '{name}' is required but was not sent"
                    )
                continue
            can_check, typed = self._typed(values, param) if "schema" in param else (False, None)
            if can_check:
                errors += self.problems(
                    typed,
                    f"{ptr}/schema",
                    f"request {where} '{name}'",
                    secret=sensitive(name),
                )
        body, ptr = self.deref(op.get("requestBody") or {}, f"{op_ptr}/requestBody")
        content = body.get("content") if isinstance(body, dict) else None
        sent = request.content
        if not content:
            return errors
        if not sent:
            if body.get("required"):
                errors.append("the request has no body, but the description requires one")
            return errors
        media = _media(request.headers.get("content-type", ""))
        match = _pick(content, media)
        if match is None:
            errors.append(
                f"request content type '{media or 'none'}' is not documented "
                f"(documented: {', '.join(content)})"
            )
            return errors
        schema = content[match].get("schema")
        if schema is not None and (_is_json(match) or _is_json(media)):
            try:
                value = json.loads(sent)
            except ValueError:
                errors.append("request body is not valid JSON")
            else:
                errors += self.problems(
                    value, f"{ptr}/content/{pointer(match)[1:]}/schema", "request body"
                )
        return errors

    def _response(self, response: httpx2.Response, op: dict, op_ptr: str) -> list[str]:
        responses = op.get("responses") or {}
        code = str(response.status_code)
        key = next(
            (k for k in (code, f"{code[0]}XX", f"{code[0]}xx", "default") if k in responses), None
        )
        if key is None:
            return [
                f"status {code} is not documented for {response.request.method} "
                f"(documented: {', '.join(sorted(map(str, responses))) or 'none'})"
            ]
        spec, ptr = self.deref(responses[key], f"{op_ptr}/responses/{pointer(str(key))[1:]}")
        errors: list[str] = []
        for name, raw in (spec.get("headers") or {}).items():
            header, hptr = self.deref(raw, f"{ptr}/headers/{pointer(name)[1:]}")
            values = response.headers.get_list(name)
            if not values:
                if header.get("required"):
                    errors.append(f"response header '{name}' is required but missing")
            elif "schema" in header and (checked := self._typed(values, header))[0]:
                errors += self.problems(
                    checked[1],
                    f"{hptr}/schema",
                    f"response header '{name}'",
                    secret=sensitive(name),
                )
        content = spec.get("content")
        body = response.content
        if not content:
            if body:
                errors.append(
                    f"response {code} has a body, but the description documents none "
                    f"(content type: {response.headers.get('content-type', 'unknown')})"
                )
            return errors
        if not body:
            if response.status_code not in (204, 304) and response.request.method != "HEAD":
                errors.append(
                    f"response {code} has no body, but the description documents one "
                    f"({', '.join(content)})"
                )
            return errors
        media = _media(response.headers.get("content-type", ""))
        match = _pick(content, media)
        if match is None:
            errors.append(
                f"response content type '{media or 'none'}' is not documented for {code} "
                f"(documented: {', '.join(content)})"
            )
            return errors
        if content[match].get("schema") is not None and (_is_json(match) or _is_json(media)):
            try:
                value = response.json()
            except ValueError:
                errors.append(f"response body is not valid JSON, but the content type is '{media}'")
            else:
                errors += self.problems(
                    value, f"{ptr}/content/{pointer(match)[1:]}/schema", "response body"
                )
        return errors


def _media(header: str) -> str:
    return header.split(";")[0].strip().lower()


def _is_json(media: str) -> bool:
    return media.endswith("json") or "+json" in media


def _pick(content: dict, media: str) -> str | None:
    if media in content:
        return media
    lowered = {key.lower(): key for key in content}
    if media in lowered:
        return lowered[media]
    for key in sorted(lowered, key=lambda k: k.count("*")):
        if "*" in key and fnmatch.fnmatch(media, key):
            return lowered[key]
    return None


def describe(problems: list[str], info: dict) -> str:
    count = len(problems)
    noun = "problem" if count == 1 else "problems"
    head = (
        f"{info['method']} {info['path']} ({info['status']}) does not match the OpenAPI "
        f"description ({count} {noun}):"
    )
    shown = "\n".join(f"  - {line}" for line in problems[:LIMIT])
    more = f"\n  ... and {count - LIMIT} more" if count > LIMIT else ""
    return f"{head}\n{shown}{more}"
