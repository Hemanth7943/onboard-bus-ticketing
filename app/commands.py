"""Custom CLI commands for database operations, seeding, and user provisioning."""

import click
from app.extensions import db
from app.services.user_service import UserService


def register_commands(app):
    """Register custom CLI commands on the Flask application instance."""

    @app.cli.command("init-db")
    def init_db_command():
        """Initialize database tables and create demo BMTC 401M schema."""
        db.create_all()
        click.echo("Database tables initialized successfully.")

    @app.cli.command("create-admin")
    @click.option("--username", prompt=True, help="Administrator username")
    @click.option("--email", prompt=True, help="Administrator email address")
    @click.option("--full-name", default="System Administrator", prompt=True, help="Full display name")
    @click.option(
        "--password",
        prompt=True,
        hide_input=True,
        confirmation_prompt=True,
        help="Administrator password (never hardcoded)",
    )
    def create_admin_command(username, email, full_name, password):
        """Create or update a system administrator account without hardcoded credentials."""
        try:
            admin = UserService.create_admin_user(
                username=username,
                email=email,
                password=password,
                full_name=full_name,
            )
            click.secho(
                f"Administrator '{admin.username}' ({admin.email}) created/updated successfully.",
                fg="green",
            )
        except Exception as exc:
            click.secho(f"Failed to create administrator: {exc}", fg="red")
            raise click.Abort()

    @app.cli.command("seed-data")
    @click.option("--config", default=None, help="Path to custom JSON route configuration file")
    def seed_data_command(config):
        """Seed demo Route 401M and illustrative sample routes idempotently."""
        from seed_demo_data import seed_demo_data

        try:
            result = seed_demo_data(app=app, config_path=config)
            click.secho(
                f"Seeding completed successfully! Route: {result['route_code']}, "
                f"Demo Bus: {result['demo_bus']}, Stops: {result['stops_seeded']}",
                fg="green",
            )
            click.echo(f"Added {result['sample_routes_added']} sample route(s); total routes: {result['total_routes']}.")
        except Exception as exc:
            click.secho(f"Failed to seed demo data: {exc}", fg="red")
            raise click.Abort()

    @app.cli.command("expire-tickets")
    def expire_tickets_command():
        """Persist any ticket whose destination arrival grace period has elapsed."""
        from app.services.expiry_service import ExpiryService
        count = ExpiryService.expire_due()
        click.echo(f"Expired {count} ticket(s).")
