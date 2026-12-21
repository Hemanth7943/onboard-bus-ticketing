"""User management service handling admin provisioning, credentials, and roles."""

from app.models.user import User
from app.extensions import db


class UserService:
    """Service encapsulating user authentication and account creation."""

    @classmethod
    def create_admin_user(
        cls,
        username: str,
        email: str,
        password: str,
        full_name: str = "System Administrator",
        phone_number: str | None = None,
    ) -> User:
        """Create or update an administrator user with validated credentials.

        Raises:
            ValueError: If credentials are empty or insufficient length.
        """
        if not username or len(username.strip()) < 3:
            raise ValueError("Username must be at least 3 characters.")
        if not email or "@" not in email:
            raise ValueError("A valid email address is required.")
        if not password or len(password) < 8:
            raise ValueError("Password must be at least 8 characters long.")

        user = User.query.filter((User.username == username) | (User.email == email)).first()

        if user:
            # Update existing user to admin
            user.role = "admin"
            user.full_name = full_name
            user.email = email
            user.set_password(password)
            if phone_number:
                user.phone_number = phone_number
        else:
            user = User(
                username=username,
                email=email,
                full_name=full_name,
                role="admin",
                phone_number=phone_number,
                is_active_account=True,
            )
            user.set_password(password)
            db.session.add(user)

        db.session.commit()
        return user
