from flask_sqlalchemy import SQLAlchemy
from flask_mail import Mail
from datetime import datetime

# Instantiate core extensions without binding to allow for the Flask application factory pattern
db = SQLAlchemy()
mail = Mail()

# System-wide audit trail for tracking critical user actions and maintaining data integrity
class AuditLog(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    action = db.Column(db.String(100), nullable=False)
    details = db.Column(db.Text)
    timestamp = db.Column(db.DateTime, default=datetime.utcnow)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'))

    user = db.relationship('User', backref='audit_logs')

# Security model logging authentication events and IP addresses for administrative monitoring
class LoginLog(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    timestamp = db.Column(db.DateTime, default=datetime.utcnow)
    ip_address = db.Column(db.String(50))
    user = db.relationship('User', backref='logins')

# Association model managing the many-to-many relationship between Users and Bills, tracking granular transaction states
class BillSplit(db.Model):
    __tablename__ = 'bill_split'
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    bill_id = db.Column(db.Integer, db.ForeignKey('bill.id'), nullable=False)
    
    amount_owed = db.Column(db.Float, nullable=False)
    is_paid = db.Column(db.Boolean, default=False)
    paid_date = db.Column(db.DateTime, nullable=True)
    
    # Secures payment verification receipts directly in the database as binary blobs to maintain a clean local filesystem
    payment_proof = db.Column(db.LargeBinary)
    payment_mimetype = db.Column(db.String(50))
    
    is_verified = db.Column(db.Boolean, default=False)

    # Enforces strict referential integrity; deletes orphaned splits if the parent user or bill is removed
    user = db.relationship('User', backref=db.backref('bill_splits', cascade="all, delete-orphan"))
    bill = db.relationship('Bill', backref=db.backref('splits', cascade="all, delete-orphan"))

# Core authentication model implementing required properties for Flask-Login session management
class User(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False)
    email = db.Column(db.String(120), unique=True, nullable=False)
    password_hash = db.Column(db.String(128), nullable=False)
    is_admin = db.Column(db.Boolean, default=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    
    bills_created = db.relationship('Bill', backref='owner', lazy=True)
    
    @property
    def is_authenticated(self): return True
    @property
    def is_active(self): return True
    @property
    def is_anonymous(self): return False
    def get_id(self): return str(self.id)
    def __repr__(self): return f'<User {self.name}>'

# Primary financial entity storing aggregated totals, metadata, and original receipt images
class Bill(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    title = db.Column(db.String(200), nullable=False)
    description = db.Column(db.Text, nullable=True)
    total_amount = db.Column(db.Float, nullable=False)
    due_date = db.Column(db.DateTime, nullable=False)
    
    # Categorical tag utilized for dynamic ledger grouping and frontend chart generation
    category = db.Column(db.String(50), default='General')
    
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    status = db.Column(db.String(20), default='Pending') 
    
    proof_image = db.Column(db.LargeBinary)
    image_mimetype = db.Column(db.String(50)) 
    owner_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)