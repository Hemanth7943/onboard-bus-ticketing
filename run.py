"""Application entry point for running the On-Board Digital Bus Ticketing System."""

import os
from app import create_app
from app.extensions import db
from app.models import (
    User,
    Route,
    Stop,
    RouteStop,
    Bus,
    BusLocationEvent,
    Ticket,
    Payment,
)

# Create application using current environment
app = create_app(os.getenv("FLASK_ENV", "development"))


@app.shell_context_processor
def make_shell_context():
    """Make database and models available in the interactive Flask shell."""
    return {
        "db": db,
        "User": User,
        "Route": Route,
        "Stop": Stop,
        "RouteStop": RouteStop,
        "Bus": Bus,
        "BusLocationEvent": BusLocationEvent,
        "Ticket": Ticket,
        "Payment": Payment,
    }


if __name__ == "__main__":
    host = os.getenv("HOST", "0.0.0.0")
    port = int(os.getenv("PORT", 5000))
    debug = app.config.get("DEBUG", False)

    print("=" * 70)
    print(" ON-BOARD DIGITAL BUS TICKETING SYSTEM - BMTC 401M PROTOTYPE")
    print(f" Environment : {os.getenv('FLASK_ENV', 'development')}")
    print(f" Listening on: http://127.0.0.1:{port}")
    print("=" * 70)

    app.run(host=host, port=port, debug=debug)
