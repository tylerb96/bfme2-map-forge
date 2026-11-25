"""Template-existence guardrail.

Installs differ: fan patches such as the "BT2DC" all-in-one rename some
templates (MoriarGoblinLair is not what vanilla docs suggest). A map that
silently lacks a lair is worse than a clear error, so every template is
checked before generation places it.
"""


class GuardrailViolation(Exception):
    pass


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
