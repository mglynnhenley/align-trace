"""AlignTrace HTTP application (`gunicorn 'app:app'`) and command line (`python app.py ...`)."""

import sys

from flask import Flask, abort, jsonify, request
from werkzeug.exceptions import HTTPException

import cli
import store
from routes import BLUEPRINTS
from routes.common import close_db

CONTENT_SECURITY_POLICY = (
    "default-src 'self'; script-src 'self'; style-src 'self' https://fonts.googleapis.com; "
    "font-src 'self' https://fonts.gstatic.com; object-src 'none'; base-uri 'none'; form-action 'self'"
)

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = 160 * 1024
app.teardown_appcontext(close_db)
for blueprint in BLUEPRINTS:
    app.register_blueprint(blueprint)


def is_api_request():
    return request.path.startswith("/api/")


@app.before_request
def require_json():
    if is_api_request() and request.method in {"POST", "PATCH"}:
        if request.headers.get("Sec-Fetch-Site") == "cross-site":
            abort(403)
        if not request.is_json:
            abort(415, description="Expected JSON.")


@app.after_request
def protect(response):
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["Content-Security-Policy"] = CONTENT_SECURITY_POLICY
    if is_api_request():
        response.headers["Cache-Control"] = "no-store"
    return response


@app.errorhandler(HTTPException)
def http_error(error):
    if is_api_request():
        return jsonify(error=error.description), error.code
    return error


@app.errorhandler(store.WorkbookNotImported)
def workbook_setup_required(error):
    return jsonify(error=str(error), code="workbook_not_imported"), 503


if __name__ == "__main__":
    raise SystemExit(cli.main(app, sys.argv[1:]))
