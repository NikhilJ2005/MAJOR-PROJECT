"""Deterministic half of code generation: file planning and template rendering.

Templates give every project a known-good skeleton for its framework (see
stacks.py). In LLM mode the model rewrites the per-entity files, but the
rendered templates are kept as the reference contract and as the last-resort
repair source for self-healing.
"""

from __future__ import annotations

import json
import pprint
from pathlib import Path
from typing import Any

from jinja2 import Environment, FileSystemLoader, StrictUndefined

from .demodata import demo_document
from .flows import governed
from .stacks import Stack, get_stack
from .state import FEATURES, ActionSpec, EntitySpec, FieldSpec, ProjectSpec, pluralize, to_snake

TEMPLATE_ROOT = Path(__file__).parent / "templates"

# --------------------------------------------------------------------------- field types per library

_PYDANTIC = {"str": "str", "text": "str", "int": "int", "float": "float", "decimal": "float",
             "bool": "bool", "date": "date", "datetime": "datetime", "json": "dict | list"}
_SQLALCHEMY = {"str": "String(255)", "text": "Text", "int": "Integer", "float": "Float",
               "decimal": "Numeric(12, 2, asdecimal=False)", "bool": "Boolean", "date": "Date",
               "datetime": "DateTime(timezone=True)", "json": "JSON"}
_DJANGO = {"str": "CharField", "text": "TextField", "int": "IntegerField", "float": "FloatField",
           "decimal": "DecimalField", "bool": "BooleanField", "date": "DateField", "datetime": "DateTimeField",
           "json": "JSONField"}
_ON_DELETE_SQL = {"cascade": "CASCADE", "restrict": "RESTRICT", "set_null": "SET NULL"}
_ON_DELETE_DJANGO = {"cascade": "models.CASCADE", "restrict": "models.RESTRICT", "set_null": "models.SET_NULL"}
_SAMPLES: dict[str, Any] = {"int": 7, "float": 1.5, "decimal": 9.99, "bool": True,
                            "date": "2026-01-01", "datetime": "2026-01-01T00:00:00", "json": {"key": "value"}}
_WRONG: dict[str, Any] = {"str": {"not": "text"}, "text": {"not": "text"}, "bool": "maybe", "json": "not-a-json-object"}


def pydantic_type(f: FieldSpec) -> str:
    if f.choices:
        return "Literal[" + ", ".join(json.dumps(c) for c in f.choices) + "]"
    return _PYDANTIC[f.type]


def constraints(f: FieldSpec) -> str:
    """Pydantic Field(...) arguments that enforce the spec's rules."""
    args = []
    if f.type == "str" and not f.choices:
        args.append("max_length=255")
    if f.is_number and f.min is not None:
        args.append(f"ge={f.min:g}")
    if f.is_number and f.max is not None:
        args.append(f"le={f.max:g}")
    return ", ".join(args)


def input_decl(f: FieldSpec, optional: bool) -> str:
    """Type and default of a field in a Create/Update schema."""
    t, args = pydantic_type(f), constraints(f)
    if optional:
        return f"{t} | None = Field(default=None, {args})" if args else f"{t} | None = None"
    return f"{t} = Field({args})" if args else t


def read_type(f: FieldSpec) -> str:
    return "str" if f.choices else _PYDANTIC[f.type]


def transition_fields(e: EntitySpec) -> list[FieldSpec]:
    """Fields that are state machines (their allowed changes are checked on update)."""
    return [f for f in e.fields if f.transitions]


def sa_py_type(f: FieldSpec) -> str:
    return {"date": "date", "datetime": "datetime", "bool": "bool", "int": "int",
            "float": "float", "decimal": "float", "json": "dict"}.get(f.type, "str")


def sa_column_args(f: FieldSpec) -> str:
    """Everything after the column type in a SQLAlchemy mapped_column(...)."""
    args = []
    if f.references:
        target = f"{table_of(f.references)}.id"
        args += [f'ForeignKey("{target}", ondelete="{_ON_DELETE_SQL[f.on_delete or "restrict"]}")', "index=True"]
    elif f.index:
        args.append("index=True")
    if f.unique:
        args.append("unique=True")
    args.append(f"nullable={not f.required}")
    return ", ".join(args)


def django_field(f: FieldSpec) -> str:
    """The models.<Field>(...) expression for a Django model."""
    optional = [] if f.required else ["null=True", "blank=True"]
    if f.references:
        on_delete = _ON_DELETE_DJANGO[f.on_delete or "restrict"]
        args = [f'"{f.references}"', f"on_delete={on_delete}", 'related_name="+"', *optional]
        return f"models.ForeignKey({', '.join(args)})"
    args = {"str": ["max_length=255"], "decimal": ["max_digits=12", "decimal_places=2"]}.get(f.type, [])
    if f.unique:
        args.append("unique=True")
    if f.index:
        args.append("db_index=True")
    return f"models.{_DJANGO[f.type]}({', '.join(args + optional)})"


def table_of(name: str) -> str:
    return pluralize(to_snake(name))


def search_field(e: EntitySpec) -> str | None:
    for f in e.fields:
        if f.type in ("str", "text") and not f.references and not f.choices:
            return f.name
    return None


def filter_fields(e: EntitySpec) -> list[FieldSpec]:
    """Fields with choices (status, category) that a list can be filtered by, besides its foreign keys."""
    taken = {"skip", "limit", "q", "sort", "db", "user", "response"}
    return [f for f in e.fields if f.choices and f.name not in taken]


def sort_fields(e: EntitySpec) -> list[str]:
    return ["id", "created_at", *(f.name for f in e.fields if f.type not in ("text", "json"))]


def staff_roles(spec: ProjectSpec, e: EntitySpec, action: ActionSpec | None = None) -> tuple[str, ...]:
    """Staff roles that work with other users' private rows: those an action on the table (or this one) names.

    E.g. an instructor marks a member's booking as attended, or door staff check in a ticket by its code. Only roles an admin assigns count: a role anyone
    can pick at sign-up never opens other users' rows."""
    if not e.owned or not spec.roles:
        return ()
    staff = {r.name for r in spec.roles if not r.self_signup}
    actions = [action] if action else spec.actions_for(e)
    named = {r for a in actions for r in a.roles}
    if action:
        return tuple(sorted(named & staff))
    named |= set(e.write_roles)
    # Whoever works with an appointment also sees whose it is: rows a private row belongs to are readable too
    # (not changeable, see staff_writers).
    seen, queue = {e.name}, [e.name]
    while queue:
        above = queue.pop()
        for child in spec.entities:
            if child.owned and child.name not in seen and any(f.references == above for f in child.fields):
                seen.add(child.name)
                queue.append(child.name)
                named |= set(child.write_roles) | {r for a in spec.actions_for(child) for r in a.roles}
    return tuple(sorted(named & staff))


def staff_writers(spec: ProjectSpec, e: EntitySpec) -> tuple[str, ...]:
    """Staff roles that may change any private row of a table: the ones its write_roles name."""
    return tuple(r for r in staff_roles(spec, e) if r in e.write_roles)


def private_links(spec: ProjectSpec, e: EntitySpec) -> list[dict[str, Any]]:
    """Links to private rows. A new row may only point at one the user may see, and when it is private
    itself it belongs to the same person: the invoice a receptionist writes is the patient's."""
    if not spec.auth:
        return []
    known = {x.name: x for x in spec.entities}
    return [{"field": f.name, "model": f.references, "module": known[f.references].module,
             "staff": staff_roles(spec, known[f.references])}
            for f in e.foreign_keys if f.references in known and known[f.references].owned and f.references != e.name]


def flow_tables(spec: ProjectSpec) -> dict[str, Any]:
    """What the flow steps need to know about each table (app/actions.py)."""
    return {e.name: {
        "label": to_snake(e.name).replace("_", " "), "table": e.table, "owned": e.owned and spec.auth, "live": e.realtime,
        "staff": list(staff_roles(spec, e)),
        "inputs": {f.name: f.references for a in spec.actions_for(e) for f in a.inputs if f.references},
        "fields": {f.name: {"type": f.type, "min": f.min, "max": f.max, "references": f.references,
                            "transitions": f.transitions, "first": f.choices[0] if f.choices else None} for f in e.fields},
    } for e in spec.entities}


def access_text(e: EntitySpec, auth: bool) -> str:
    if e.write_access == "owner":
        return "the owner, admins, and staff roles with an action on these rows (other users get 404)"
    if e.write_access == "admin":
        return "admins only (everyone can read)"
    if e.write_roles:
        return f"users with the role {' or '.join(e.write_roles)}, and admins (everyone can read)"
    return "any logged-in user (everyone can read)" if auth else "anyone"


# --------------------------------------------------------------------------- rendering

_envs: dict[str, Environment] = {}

# The demo account every generated app with logins starts with in dev and the live preview (app/seed.py).
# One place for it: the templates, the preview sandbox and the platform UI's "how to log in" guide use these.
DEMO_EMAIL = "admin@vibestack.dev"
DEMO_PASSWORD = "demo-pass-123"


def _env(stack: Stack) -> Environment:
    if stack.name not in _envs:
        env = Environment(
            loader=FileSystemLoader([TEMPLATE_ROOT / d for d in stack.template_dirs]),
            undefined=StrictUndefined,
            trim_blocks=True,
            lstrip_blocks=True,
            keep_trailing_newline=True,
        )
        env.globals.update(
            input_decl=input_decl, read_type=read_type, transition_fields=transition_fields, tojson=json.dumps, sa_type=lambda f: _SQLALCHEMY[f.type],
            sa_py_type=sa_py_type, sa_column_args=sa_column_args, django_field=django_field, table_of=table_of,
            demo_email=DEMO_EMAIL, demo_password=DEMO_PASSWORD,
        )
        _envs[stack.name] = env
    return _envs[stack.name]


def _context(spec: ProjectSpec, stack: Stack, **extra: Any) -> dict[str, Any]:
    return {
        "spec": spec,
        "stack": stack,
        "access_text": lambda e: access_text(e, spec.auth),
        "governed": lambda e: governed(spec, e),
        "private_links": lambda e: private_links(spec, e),
        "staff_writers": lambda e: staff_writers(spec, e),
        "flows_literal": pprint.pformat({f"{a.entity}.{a.name}": [s.model_dump() for s in a.steps]
                                         for a in spec.actions if a.kind == "flow"}, width=110, sort_dicts=False),
        "flow_tables_literal": pprint.pformat(flow_tables(spec), width=110, sort_dicts=False),
        "filter_fields": filter_fields,
        "sort_fields": sort_fields,
        "staff_roles": lambda e, action=None: staff_roles(spec, e, action),
        "entities_json": pprint.pformat(smoke_cases(spec), width=96),
        "edges_json": pprint.pformat(edge_cases(spec), width=96),
        "delete_rules_json": pprint.pformat(delete_rules(spec), width=96),
        "role_actions_json": pprint.pformat(role_actions(spec), width=96),
        "features_known": FEATURES,
        "has_rule_tests": False,
        "has_edge_tests": False,
        **extra,
    }


def plan_files(spec: ProjectSpec) -> list[dict[str, str]]:
    """Ordered file plan: (path, owner agent, purpose). Order = dependency order."""
    stack = get_stack(spec.stack)
    entity_paths = {p for e in spec.entities for p in _entity_paths(e)}
    return [
        {"path": path, "owner": "entity" if path in entity_paths else "template", "purpose": purpose}
        for path, _, purpose in stack.files(spec)
    ]


def _entity_paths(e: EntitySpec) -> list[str]:
    return [f"app/{kind}/{e.module}.py" for kind in ("models", "schemas", "services", "routers")]


def render_entity(spec: ProjectSpec, e: EntitySpec) -> dict[str, str]:
    """The four reference files of one entity."""
    stack = get_stack(spec.stack)
    env = _env(stack)
    ctx = _context(spec, stack, e=e, actions=spec.actions_for(e), search_field=search_field(e))
    names = {"models": "model.py.j2", "schemas": "schema.py.j2", "services": "service.py.j2", "routers": "router.py.j2"}
    return {f"app/{kind}/{e.module}.py": env.get_template(t).render(**ctx) for kind, t in names.items()}


def render_project(spec: ProjectSpec, **extra: Any) -> dict[str, str]:
    """Render every planned file from templates (the deterministic baseline)."""
    stack = get_stack(spec.stack)
    env = _env(stack)
    ctx = _context(spec, stack, **extra)
    files: dict[str, str] = {}
    for e in spec.entities:
        files.update(render_entity(spec, e))
    for path, template, _ in stack.files(spec):
        if path in files:
            continue
        if template is None:
            files[path] = ""
        elif template.startswith("@static:"):
            files[path] = (TEMPLATE_ROOT / "frontend" / template[8:]).read_text()
        elif template.startswith("@frontend:"):
            from .frontend import frontend_files

            files.update(frontend_files(spec))
        elif template == "@seed":
            files[path] = json.dumps(demo_document(spec), indent=1) + "\n"
        elif template == "@openapi":
            files[path] = json.dumps(openapi_document(spec), indent=1) + "\n"
        else:
            files[path] = env.get_template(template).render(**ctx)
    return files


# --------------------------------------------------------------------------- contract test data


def _sample_value(e: EntitySpec, f: FieldSpec) -> Any:
    if f.references:
        return f"@ref:{f.references}"
    if f.choices:
        return f.choices[0]
    if f.type in ("str", "text"):
        return f"sample {e.module} {f.name}"
    value = _SAMPLES[f.type]
    if f.is_number:
        if f.min is not None and value < f.min:
            value = f.min if f.type != "int" else int(f.min)
        if f.max is not None and value > f.max:
            value = f.max if f.type != "int" else int(f.max)
    return value


def _invalid_payload(e: EntitySpec) -> dict[str, Any] | None:
    """A body that must be rejected with 422: the first field with a value of the wrong type."""
    for f in e.fields:
        if f.choices:
            return {f.name: "not-one-of-the-choices"}
        if f.is_number and f.min is not None:
            return {f.name: f.min - 1}
        return {f.name: _WRONG.get(f.type, "not-valid")}
    return None


def _transition_case(spec: ProjectSpec, e: EntitySpec) -> dict[str, Any] | None:
    """One allowed and one forbidden change of the first state machine, from its starting state."""
    for f in transition_fields(e):
        start = f.choices[0]
        by_action = governed(spec, e).get(f.name, {})
        reachable = f.transitions.get(start, [])
        allowed = [c for c in reachable if c not in by_action]
        forbidden = [c for c in f.choices if c != start and c not in reachable]
        if reachable and forbidden:
            return {"field": f.name, "allowed": allowed[0] if allowed else None, "forbidden": forbidden[0],
                    "by_action": next((c for c in reachable if c in by_action), None)}
    return None


def _made_by_admin(spec: ProjectSpec, e: EntitySpec) -> bool:
    """Do the tests create this row as the admin? Yes when some roles are needed, or when it hangs on a
    private row that the admin made (an ordinary user could not see that one)."""
    known = {x.name: x for x in spec.entities}
    return e.write_access == "admin" or bool(e.write_roles) or any(
        _made_by_admin(spec, known[link["model"]]) for link in private_links(spec, e))


def smoke_cases(spec: ProjectSpec) -> list[dict[str, Any]]:
    cases = []
    for e in spec.entities:
        payload = {f.name: _sample_value(e, f) for f in e.fields}
        update: dict[str, Any] = {}
        sf = search_field(e)
        if sf:
            update[sf] = f"updated {e.module} {sf}"
        cases.append({"name": e.name, "table": e.table, "access": e.write_access, "payload": payload,
                      "update": update, "invalid": _invalid_payload(e), "transition": _transition_case(spec, e),
                      "realtime": e.realtime, "roles": e.write_roles, "by_admin": _made_by_admin(spec, e),
                      "filters": [f.name for f in filter_fields(e) if payload.get(f.name) is not None]})
    return cases


def _bad_values(e: EntitySpec, base: dict[str, Any]) -> list[dict[str, Any]]:
    """Payloads that break one rule of the design each; every one must be rejected with 422."""
    bad = []
    for f in e.fields:
        if f.choices:
            bad.append({"why": f"{f.name} not in its choices", "payload": {**base, f.name: "not-a-valid-choice"}})
        if f.is_number and f.min is not None:
            bad.append({"why": f"{f.name} below {f.min:g}", "payload": {**base, f.name: f.min - 1}})
        if f.is_number and f.max is not None:
            bad.append({"why": f"{f.name} above {f.max:g}", "payload": {**base, f.name: f.max + 1}})
        if f.type == "str" and not f.choices and not f.references:
            bad.append({"why": f"{f.name} longer than 255 characters", "payload": {**base, f.name: "x" * 300}})
        if f.type == "json":
            bad.append({"why": f"{f.name} is not a JSON object or list", "payload": {**base, f.name: "not json"}})
    return bad


def edge_cases(spec: ProjectSpec) -> list[dict[str, Any]]:
    """Edge cases derived from the design (no AI): what a careless or hostile client would send."""
    cases = []
    for e in spec.entities:
        # Unknown ids everywhere: validation passes, the database must refuse it (409 or 422, never 500).
        base = {k: (999999 if isinstance(v, str) and v.startswith("@ref:") else v)
                for k, v in smoke_cases_for(spec, e)["payload"].items()}
        cases.append({"name": e.name, "table": e.table, "access": e.write_access, "roles": e.write_roles, "by_admin": _made_by_admin(spec, e),
                      "fk_payload": base if e.foreign_keys else None, "bad": _bad_values(e, base)})
    return cases


def role_actions(spec: ProjectSpec) -> list[dict[str, Any]]:
    """Actions limited to some roles: another role calling them must get 403 (checked before the row is read)."""
    return [{"name": f"{a.entity}.{a.name}", "method": a.method, "roles": a.roles,
             "url": f"/{spec.entity(a.entity).table}{a.path.replace('{item_id}', '999999')}"}
            for a in spec.actions if a.roles]


def smoke_cases_for(spec: ProjectSpec, e: EntitySpec) -> dict[str, Any]:
    return next(c for c in smoke_cases(spec) if c["name"] == e.name)


def delete_rules(spec: ProjectSpec) -> list[dict[str, Any]]:
    """What must happen when a parent row is deleted while a child still points at it."""
    children: dict[str, list[tuple[EntitySpec, FieldSpec]]] = {}
    for e in spec.entities:
        for f in e.foreign_keys:
            if f.references != "User":
                children.setdefault(f.references, []).append((e, f))

    def blocked(name: str, seen: frozenset[str] = frozenset()) -> bool:
        """Deleting a row of `name` fails (409) when a child restricts it, also further down a cascade chain."""
        if name in seen:
            return False
        kids = children.get(name, [])
        return any(f.on_delete == "restrict" or (f.on_delete == "cascade" and blocked(c.name, seen | {name}))
                   for c, f in kids)

    rules = []
    for parent, kids in children.items():
        for child, f in kids:
            # A cascade/set_null check deletes the parent, so only when nothing else blocks it.
            if f.on_delete != "restrict" and (blocked(parent) or len(kids) > 1):
                continue
            rules.append({"parent": parent, "parent_table": table_of(parent), "child": child.name,
                          "child_table": child.table, "field": f.name, "on_delete": f.on_delete})
    return rules


# --------------------------------------------------------------------------- OpenAPI for Flask / Django


def _schema(e: EntitySpec, read: bool) -> dict[str, Any]:
    kinds = {"str": "string", "text": "string", "int": "integer", "float": "number", "decimal": "number",
             "bool": "boolean", "date": "string", "datetime": "string", "json": "object"}
    props: dict[str, Any] = {f.name: {"type": kinds[f.type], **({"enum": f.choices} if f.choices else {})}
                             for f in e.fields}
    if read:
        props = {"id": {"type": "integer"}, **props, "created_at": {"type": "string"}}
    required = [f.name for f in e.fields if f.required and not read]
    return {"type": "object", "properties": props, **({"required": required} if required else {})}


def openapi_document(spec: ProjectSpec) -> dict[str, Any]:
    """A small OpenAPI 3 description, so Flask and Django projects get /docs like FastAPI does."""
    def body(ref: str) -> dict[str, Any]:
        return {"required": True, "content": {"application/json": {"schema": {"$ref": f"#/components/schemas/{ref}"}}}}

    def ok(code: str, desc: str) -> dict[str, Any]:
        return {code: {"description": desc}}

    item = [{"name": "item_id", "in": "path", "required": True, "schema": {"type": "integer"}}]
    paths: dict[str, Any] = {"/health": {"get": {"tags": ["meta"], "responses": ok("200", "ok")}}}
    schemas: dict[str, Any] = {}
    security = [{"bearer": []}] if spec.auth else []
    if spec.auth:
        schemas["Credentials"] = {"type": "object", "required": ["email", "password"],
                                  "properties": {"email": {"type": "string"}, "password": {"type": "string"}}}
        paths["/auth/register"] = {"post": {"tags": ["auth"], "requestBody": body("Credentials"), "responses": ok("201", "created")}}
        paths["/auth/login"] = {"post": {"tags": ["auth"], "requestBody": body("Credentials"), "responses": ok("200", "token")}}
        paths["/auth/me"] = {"get": {"tags": ["auth"], "security": security, "responses": ok("200", "current user")}}
        paths["/auth/people"] = {"get": {"tags": ["auth"], "security": security, "responses": ok("200", "names for user ids")}}
        if spec.has("refresh_tokens"):
            schemas["Refresh"] = {"type": "object", "required": ["refresh_token"], "properties": {"refresh_token": {"type": "string"}}}
            paths["/auth/refresh"] = {"post": {"tags": ["auth"], "requestBody": body("Refresh"), "responses": ok("200", "new token pair")}}
            paths["/auth/logout"] = {"post": {"tags": ["auth"], "requestBody": body("Refresh"), "responses": ok("204", "logged out")}}
        if spec.roles:
            paths["/auth/roles"] = {"get": {"tags": ["auth"], "responses": ok("200", "the roles")}}
            paths["/auth/users"] = {"get": {"tags": ["auth"], "security": security, "responses": ok("200", "users (admins)")}}
            paths["/auth/users/{user_id}/role"] = {"patch": {
                "tags": ["auth"], "security": security, "responses": ok("200", "role changed (admins)"),
                "parameters": [{"name": "user_id", "in": "path", "required": True, "schema": {"type": "integer"}}]}}
        if spec.has("audit_log"):
            paths["/audit_logs/"] = {"get": {"tags": ["audit"], "security": security, "responses": ok("200", "audit entries (admins)")}}
    for e in spec.entities:
        schemas[f"{e.name}Create"] = _schema(e, read=False)
        tag = [e.name]
        paths[f"/{e.table}/"] = {
            "get": {"tags": tag, "responses": ok("200", f"list of {e.name}")},
            "post": {"tags": tag, "security": security, "requestBody": body(f"{e.name}Create"), "responses": ok("201", "created")},
        }
        paths[f"/{e.table}/{{item_id}}"] = {
            "get": {"tags": tag, "parameters": item, "responses": ok("200", e.name)},
            "patch": {"tags": tag, "parameters": item, "security": security, "requestBody": body(f"{e.name}Create"), "responses": ok("200", "updated")},
            "delete": {"tags": tag, "parameters": item, "security": security, "responses": ok("204", "deleted")},
        }
        for a in spec.actions_for(e):
            op = {"tags": tag, "summary": a.description, "security": security, "responses": ok("200", "; ".join(a.rules) or "done")}
            if a.on_item:
                op["parameters"] = item
            paths.setdefault(f"/{e.table}{a.path}", {})[a.method.lower()] = op
    doc: dict[str, Any] = {
        "openapi": "3.0.3",
        "info": {"title": spec.project_name, "description": spec.description, "version": "0.1.0"},
        "servers": [{"url": "."}],
        "paths": paths,
        "components": {"schemas": schemas},
    }
    if spec.auth:
        doc["components"]["securitySchemes"] = {"bearer": {"type": "http", "scheme": "bearer"}}
    return doc
