"""Reading synthesized templates: resources by type, policies by role, ARNs as plain text."""

from __future__ import annotations

from aws_cdk.assertions import Template


def resources(template: Template, type_: str) -> dict[str, dict]:
    """Logical ID -> resource, for every resource of ``type_``."""
    return {
        logical_id: res
        for logical_id, res in template.to_json().get("Resources", {}).items()
        if res["Type"] == type_
    }


def only(template: Template, type_: str) -> tuple[str, dict]:
    found = resources(template, type_)
    assert len(found) == 1, f"expected one {type_}, found {sorted(found)}"
    return next(iter(found.items()))


def flat(value) -> str:
    """A CloudFormation string as text: ``Fn::Join`` joined, ``Ref`` as ``${Name}``,
    ``Fn::GetAtt`` as ``${Name.Attr}``. Enough to compare ARNs and scripts."""
    if isinstance(value, str):
        return value
    if isinstance(value, (int, float)):
        return str(value)
    if isinstance(value, dict) and len(value) == 1:
        ((fn, arg),) = value.items()
        if fn == "Fn::Join":
            sep, parts = arg
            return sep.join(flat(p) for p in parts)
        if fn == "Ref":
            return "${" + arg + "}"
        if fn == "Fn::GetAtt":
            return "${" + ".".join(arg) + "}"
        if fn == "Fn::Base64":
            return flat(arg)
    raise AssertionError(f"cannot read {value!r} as text")


def as_list(value) -> list:
    return value if isinstance(value, list) else [value]


def role_statements(template: Template, role_id: str) -> list[dict]:
    """Every statement in the inline policies (``AWS::IAM::Policy`` and ``Policies``) of a role."""
    statements = []
    role = template.to_json()["Resources"][role_id]
    for policy in role["Properties"].get("Policies", []):
        statements += policy["PolicyDocument"]["Statement"]
    for policy in resources(template, "AWS::IAM::Policy").values():
        if {"Ref": role_id} in policy["Properties"]["Roles"]:
            statements += policy["Properties"]["PolicyDocument"]["Statement"]
    return statements


def actions(statements: list[dict]) -> set[str]:
    return {a for s in statements for a in as_list(s["Action"])}


def tags_of(resource: dict) -> dict[str, str] | None:
    """A resource's tags as a dict, from ``Tags`` or ``ResourceTags``; None if it has neither."""
    props = resource.get("Properties", {})
    for key in ("Tags", "ResourceTags"):
        if key in props:
            return {t["Key"]: t["Value"] for t in props[key]}
    return None
