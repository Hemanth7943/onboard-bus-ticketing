"""Flask extensions initialization module.

Keeps extensions decoupled from the application instance to prevent circular imports.
"""

from flask_sqlalchemy import SQLAlchemy
from flask_migrate import Migrate
from flask_login import LoginManager
from flask_wtf.csrf import CSRFProtect

# SQLAlchemy ORM extension
db = SQLAlchemy()

# Database migration extension
migrate = Migrate()

# User session authentication manager
login_manager = LoginManager()
login_manager.login_view = "auth.login"
login_manager.login_message = "Please sign in to access your digital transit account."
login_manager.login_message_category = "info"

# Cross-Site Request Forgery (CSRF) protection
csrf = CSRFProtect()
