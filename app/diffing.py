import re

REVISION_PATTERN = re.compile(r"^(?P<family>.+)-(?P<revision>\d+)$")


def parameter_map(component):
    parameters = (component.get("details") or {}).get("parameters", [])
    mapped = {}
    for parameter in parameters:
        key = parameter.get("name")
        if key:
            mapped[key] = {
                "type": parameter.get("type"),
                "value": parameter.get("value"),
            }
    return mapped


def get_component_family(component):
    name = component.get("name") or ""
    match = REVISION_PATTERN.match(name)
    return match.group("family") if match else None


def get_revision_number(component):
    name = component.get("name") or ""
    match = REVISION_PATTERN.match(name)
    return int(match.group("revision")) if match else None


def build_update_change(before, after, family=None):
    field_changes = []
    for field_name in ("name", "comment", "description"):
        before_value = before.get(field_name)
        after_value = after.get(field_name)
        if before_value != after_value:
            field_changes.append(
                {
                    "field": field_name,
                    "before": before_value,
                    "after": after_value,
                }
            )

    before_folder = ((before.get("folder") or {}).get("name"))
    after_folder = ((after.get("folder") or {}).get("name"))
    if before_folder != after_folder:
        field_changes.append(
            {
                "field": "folder.name",
                "before": before_folder,
                "after": after_folder,
            }
        )

    before_parameters = parameter_map(before)
    after_parameters = parameter_map(after)
    parameter_changes = []

    for parameter_name in sorted(set(before_parameters) | set(after_parameters)):
        before_parameter = before_parameters.get(parameter_name)
        after_parameter = after_parameters.get(parameter_name)
        if before_parameter != after_parameter:
            if before_parameter is None:
                change_kind = "added"
            elif after_parameter is None:
                change_kind = "removed"
            else:
                change_kind = "updated"

            parameter_changes.append(
                {
                    "kind": change_kind,
                    "name": parameter_name,
                    "before": before_parameter,
                    "after": after_parameter,
                }
            )

    return {
        "before": before,
        "after": after,
        "family": family,
        "field_changes": field_changes,
        "parameter_changes": parameter_changes,
    }


def diff_components(previous_components, current_components):
    previous_ids = set(previous_components)
    current_ids = set(current_components)

    added = [current_components[component_id] for component_id in sorted(current_ids - previous_ids)]
    removed = [previous_components[component_id] for component_id in sorted(previous_ids - current_ids)]

    updated = []
    for component_id in sorted(previous_ids & current_ids):
        change = build_update_change(previous_components[component_id], current_components[component_id])
        if change["field_changes"] or change["parameter_changes"]:
            updated.append(change)

    return added, removed, updated


def detect_revision_changes(added, removed):
    added_by_family = {}
    removed_by_family = {}

    for component in added:
        family = get_component_family(component)
        if family:
            added_by_family.setdefault(family, []).append(component)

    for component in removed:
        family = get_component_family(component)
        if family:
            removed_by_family.setdefault(family, []).append(component)

    revision_changes = []
    matched_added_ids = set()
    matched_removed_ids = set()

    for family in sorted(set(added_by_family) & set(removed_by_family)):
        family_added = sorted(
            added_by_family[family],
            key=lambda component: ((get_revision_number(component) or -1), component.get("id") or ""),
            reverse=True,
        )
        family_removed = sorted(
            removed_by_family[family],
            key=lambda component: ((get_revision_number(component) or -1), component.get("id") or ""),
            reverse=True,
        )

        unmatched_added = family_added[:]
        for before in family_removed:
            if not unmatched_added:
                break

            before_revision = get_revision_number(before)
            after = min(
                unmatched_added,
                key=lambda component: (
                    abs((get_revision_number(component) or -1) - (before_revision or -1)),
                    -((get_revision_number(component) or -1)),
                    component.get("id") or "",
                ),
            )
            revision_changes.append(build_update_change(before, after, family=family))
            matched_added_ids.add(after["id"])
            matched_removed_ids.add(before["id"])
            unmatched_added.remove(after)

    remaining_added = [component for component in added if component["id"] not in matched_added_ids]
    remaining_removed = [component for component in removed if component["id"] not in matched_removed_ids]
    return remaining_added, remaining_removed, revision_changes
