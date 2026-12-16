"""Every endpoint declares an access rule (F-01-T04, TR-BE-05). A route without one fails here."""

from fastapi.routing import APIRoute, iter_route_contexts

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


def _api_routes() -> list[tuple[str, APIRoute]]:
    """(full path, route) for every API route. FastAPI 0.166 nests included routers, so
    ``app.routes`` alone holds no APIRoute of an included router."""
    found = [
        (ctx.path, ctx.original_route)
        for ctx in iter_route_contexts(create_app().routes)
        if isinstance(ctx.original_route, APIRoute)
    ]
    assert len(found) > 10, "route discovery found too few routes"
    return found


def test_every_route_declares_exactly_one_access_rule():
    missing, several = [], []
    for path, route in _api_routes():
        rules = _rules(route.dependant)
        top = [r for r in rules]
        if not top:
            missing.append(path)
        elif len({r[0] for r in top}) > 1:
            several.append(path)
    assert not missing, f"Routes without require()/signed_in()/public(): {missing}"
    assert not several, f"Routes with conflicting access rules: {several}"


def test_public_routes_are_only_the_known_ones():
    public = {path for path, route in _api_routes() if ("public", None) in _rules(route.dependant)}
    assert public <= PUBLIC_ALLOWED, f"Unexpected public routes: {public - PUBLIC_ALLOWED}"


def test_permission_codes_are_namespaced():
    for code, (module, description) in PERMISSIONS.items():
        assert code.split(".")[0] == module and description
