"""Application error handlers module."""

from flask import render_template, request, jsonify


def wants_json_response() -> bool:
    """Check if the requesting client expects a JSON response."""
    return (
        request.path.startswith("/api/")
        or request.accept_mimetypes.best_match(["application/json", "text/html"])
        == "application/json"
    )


def register_error_handlers(app):
    """Register custom HTTP error handlers on the Flask application."""

    @app.errorhandler(400)
    def bad_request(error):
        if wants_json_response():
            return (
                jsonify({
                    "error": "Bad Request",
                    "status_code": 400,
                    "message": getattr(error, "description", "The request was invalid or malformed."),
                }),
                400,
            )
        return render_template("errors/400.html", error=error), 400

    @app.errorhandler(403)
    def forbidden(error):
        if wants_json_response():
            return (
                jsonify({
                    "error": "Forbidden",
                    "status_code": 403,
                    "message": getattr(error, "description", "You do not have permission to access this resource."),
                }),
                403,
            )
        return render_template("errors/403.html", error=error), 403

    @app.errorhandler(404)
    def not_found(error):
        if wants_json_response():
            return (
                jsonify({
                    "error": "Not Found",
                    "status_code": 404,
                    "message": getattr(error, "description", "The requested resource could not be found."),
                }),
                404,
            )
        return render_template("errors/404.html", error=error), 404

    @app.errorhandler(500)
    def internal_server_error(error):
        if wants_json_response():
            return (
                jsonify({
                    "error": "Internal Server Error",
                    "status_code": 500,
                    "message": "An unexpected server error occurred. Please try again later.",
                }),
                500,
            )
        return render_template("errors/500.html", error=error), 500
