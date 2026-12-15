"""Every endpoint declares an access rule (F-01-T04, TR-BE-05). A route without one fails here."""

from fastapi.routing import APIRoute

from app.core.permissions import ACCESS_ATTR, PERMISSIONS
from app.main import create_app

# The file content route is checked by its signed, expiring token instead of a sign-in header.
PUBLIC_ALLOWED = {
    "/api/v1/health",
    "/api/v1/auth/login",
    "/api/v1/auth/refresh",
    "/api/v1/files/content/{token}",
}


def _rules(dependant) -> list[tuple[str, str | None]]:
    found = []
    for dep in dependant.dependencies:
        rule = getattr(dep.call, ACCESS_ATTR, None)
        if rule:
            found.append(rule)
        found.extend(_rules(dep))
    return found


def test_every_route_declares_exactly_one_access_rule():
    missing, several = [], []
    for route in create_app().routes:
        if not isinstance(route, APIRoute):
            continue
        rules = _rules(route.dependant)
        top = [r for r in rules]
        if not top:
            missing.append(route.path)
        elif len({r[0] for r in top}) > 1:
            several.append(route.path)
    assert not missing, f"Routes without require()/signed_in()/public(): {missing}"
    assert not several, f"Routes with conflicting access rules: {several}"


def test_public_routes_are_only_the_known_ones():
    public = {
        route.path
        for route in create_app().routes
        if isinstance(route, APIRoute) and ("public", None) in _rules(route.dependant)
    }
    assert public <= PUBLIC_ALLOWED, f"Unexpected public routes: {public - PUBLIC_ALLOWED}"


def test_permission_codes_are_namespaced():
    for code, (module, description) in PERMISSIONS.items():
        assert code.split(".")[0] == module and description
