"""Integrates Conductor and Driver portals into the main TransitOS server (one file = one job).

Mounts:
- Conductor Module UI & APIs (/conductor, /login, /dashboard, /trips, /scanner, /tickets/..., /api/...)
- Driver Module Blueprint   (/driver/login, /driver/dashboard-page, /driver/..., /driver/api/v1/...)
"""

import importlib.util
import os
from pathlib import Path
import sys

from flask import abort, request, send_from_directory
from jinja2 import ChoiceLoader, FileSystemLoader

ROOT_DIR = Path(__file__).resolve().parent
ROOT_STATIC_DIR = ROOT_DIR / "static"
CONDUCTOR_DIR = ROOT_DIR / "conductor_module"
CONDUCTOR_STATIC_DIR = CONDUCTOR_DIR / "static"
CONDUCTOR_REFERRER_PATHS = (
    "/conductor",
    "/dashboard",
    "/trips",
    "/scanner",
    "/tickets",
    "/passenger/ticket",
    "/login",
)


def load_conductor_app(secret_key):
    """Import conductor_module/app.py cleanly without colliding with root app.py or assistant.py."""
    saved_assistant = sys.modules.pop("assistant", None)
    saved_database = sys.modules.pop("database", None)
    conductor_path = str(CONDUCTOR_DIR)
    sys.path.insert(0, conductor_path)
    try:
        spec = importlib.util.spec_from_file_location(
            "conductor_wsgi_module",
            str(CONDUCTOR_DIR / "app.py"),
        )
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        module.app.secret_key = secret_key
        return module.app
    finally:
        if sys.path and sys.path[0] == conductor_path:
            sys.path.pop(0)
        sys.modules.pop("assistant", None)
        sys.modules.pop("database", None)
        if saved_assistant is not None:
            sys.modules["assistant"] = saved_assistant
        if saved_database is not None:
            sys.modules["database"] = saved_database


def is_conductor_referrer():
    ref = request.referrer or ""
    return any(f"://{request.host}{p}" in ref or ref.endswith(p) for p in CONDUCTOR_REFERRER_PATHS)


def register_integrated_modules(main_app):
    """Attach Conductor & Driver portals, templates, and static assets onto main_app."""
    main_app.secret_key = os.environ["SECRET_KEY"]

    # Include Driver and Conductor template folders cleanly alongside root templates.
    loaders = []
    if main_app.jinja_loader is not None:
        loaders.append(main_app.jinja_loader)
    loaders.append(FileSystemLoader(str(ROOT_DIR / "driver_module" / "templates")))
    loaders.append(FileSystemLoader(str(CONDUCTOR_DIR / "templates")))
    main_app.jinja_loader = ChoiceLoader(loaders)

    # Register Driver blueprint (/driver/...).
    from driver_module.app import driver_bp
    if "driver" not in main_app.blueprints:
        main_app.register_blueprint(driver_bp)

    # Register Conductor routes (move Conductor home '/' to '/conductor' so '/' stays Admin/Passenger).
    cond_app = load_conductor_app(main_app.secret_key)
    for rule in cond_app.url_map.iter_rules():
        if rule.endpoint == "static" or rule.rule == "/api/v1/assistant/ask":
            continue
        view_fn = cond_app.view_functions[rule.endpoint]
        methods = [m for m in rule.methods if m not in ("HEAD", "OPTIONS")]
        if rule.rule == "/":
            main_app.add_url_rule("/conductor", endpoint="home", view_func=view_fn, methods=methods)
            main_app.add_url_rule("/conductor/login", endpoint="conductor_login_page", view_func=view_fn, methods=methods)
            continue
        target_endpoint = rule.endpoint
        if target_endpoint in main_app.view_functions:
            target_endpoint = f"conductor_{rule.endpoint}"
        main_app.add_url_rule(rule.rule, endpoint=target_endpoint, view_func=view_fn, methods=methods)

    # Serve both root static/ and conductor_module/static/ cleanly.
    def serve_integrated_static(filename):
        if filename == "assistant_ui.js" and is_conductor_referrer():
            return send_from_directory(str(CONDUCTOR_STATIC_DIR), filename)
        if (ROOT_STATIC_DIR / filename).is_file():
            return send_from_directory(str(ROOT_STATIC_DIR), filename)
        if (CONDUCTOR_STATIC_DIR / filename).is_file():
            return send_from_directory(str(CONDUCTOR_STATIC_DIR), filename)
        abort(404)

    main_app.view_functions["static"] = serve_integrated_static
