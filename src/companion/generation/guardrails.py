"""Mod-compatibility and template-existence guardrails.

Deny-list and allow-list are deliberately data, not inline logic, so the user
can extend them later (e.g. for other installed mods) without touching
generation code.

Guardrail 3 (template existence) exists because Milestone 1's audit found
this install is a fan "BT2DC" AIO patch, not vanilla - at least one template
name (MoriarGoblinLair) already differs from what plain vanilla docs would
suggest. A generation pipeline that silently no-ops on a missing template is
worse than one that fails loudly, so this is checked before generation runs,
not after.
"""

# Never write any per-map camera/zoom override property - full stop, so a
# camera-zoom mod the user has installed keeps working on generated maps.
DENIED_PROPERTY_KEYS = {
    'cameraMaxHeight', 'cameraPitchAngle', 'cameraYawAngle', 'cameraScrollSpeedScalar',
    'cameraGroundMinHeight', 'cameraGroundMaxHeight', 'cameraMapHeightSmoothnessScalar',
}

# Only place a faction's starting fortress from its exact stock canonical
# template name - confirmed present in this install via `mw find fortress`
# (Milestone 1). Extend per-faction as more factions are wired up.
FORTRESS_ALLOW_LIST = {
    'Men': 'MenFortress',
    'Mordor': 'MordorFortress',
}


class GuardrailViolation(Exception):
    pass


def check_denied_properties(properties):
    """properties: iterable of (key, type, value) triples, as mapkit/blank.py
    writes them. Raises if any denied camera/zoom key is present."""
    for key, *_ in properties:
        if key in DENIED_PROPERTY_KEYS:
            raise GuardrailViolation(f'Denied property written: {key!r} (camera/zoom overrides are never allowed)')


def check_templates_exist(template_names, assets=None):
    """Hard-fail (not silent skip) if any template we intend to place doesn't
    exist in this install's actual GameAssets. `assets`: a GameAssets
    instance; defaults to GameAssets.shared() against the installed game."""
    if assets is None:
        from mapworkshop.assets.library import GameAssets
        assets = GameAssets.shared()
    missing = [name for name in template_names if name.lower() not in assets.templates]
    if missing:
        raise GuardrailViolation(f'Templates not found in this install: {", ".join(missing)}')


def check_fortress_allowed(faction, template_name):
    allowed = FORTRESS_ALLOW_LIST.get(faction)
    if allowed is None:
        raise GuardrailViolation(f'No allow-listed fortress template for faction {faction!r}')
    if template_name != allowed:
        raise GuardrailViolation(
            f'Fortress template {template_name!r} is not the allow-listed one for {faction!r} ({allowed!r})')
