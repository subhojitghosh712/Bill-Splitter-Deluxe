import os
from flask import Flask
from flask_sqlalchemy import SQLAlchemy
from flask_login import LoginManager
from werkzeug.security import generate_password_hash

from models import db, mail, User

def create_app():
    # Factory function to instantiate and configure the Flask application
    app = Flask(__name__)

    # Configure University of Warwick SMTP server (suppressed for offline sandbox compliance)
    app.config['MAIL_SERVER'] = 'mail.dcs.warwick.ac.uk' 
    app.config['MAIL_PORT'] = 25
    app.config['MAIL_USE_TLS'] = False
    app.config['MAIL_USE_SSL'] = False
    app.config['MAIL_SUPPRESS_SEND'] = True 

    # Cryptographic key used to secure session cookies and protect WTForms against Cross-Site Request Forgery (CSRF) attacks.
    # It attempts to load from the environment first for production security, falling back to a hardcoded string for local testing.
    app.config['SECRET_KEY'] = os.environ.get('SECRET_KEY', 'cs139-fallback-csrf-secret-key-2026')

    # Initialize local SQLite database
    app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///billsplitter.db'
    app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False

    # Bind extensions to the application instance
    db.init_app(app)
    mail.init_app(app)
    
    # Setup session management and define the default login route
    login_manager = LoginManager()
    login_manager.login_view = 'auth.login'
    login_manager.init_app(app)

    @login_manager.user_loader
    def load_user(user_id):
        return User.query.get(int(user_id))

    # Import and register modular routing blueprints to maintain clean architecture
    from routes.auth import auth_bp
    from routes.main import main_bp
    from routes.bills import bills_bp
    from routes.admin import admin_bp

    app.register_blueprint(auth_bp)
    app.register_blueprint(main_bp)
    app.register_blueprint(bills_bp)
    app.register_blueprint(admin_bp)

    # Bootstrap the database and seed a default Superuser account on initial startup
    with app.app_context():
        db.create_all()
        if not User.query.filter_by(email='admin@warwick.ac.uk').first():
            admin = User(
                name='Super Admin', 
                email='admin@warwick.ac.uk', 
                password_hash=generate_password_hash('admin123'), 
                is_admin=True
            )
            db.session.add(admin)
            db.session.commit()

    return app

app = create_app()

if __name__ == '__main__':
    # Launch the local development server
    app.run(debug=True)