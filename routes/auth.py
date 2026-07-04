import os
from flask import Blueprint, render_template, redirect, url_for, flash, request, current_app
from flask_login import login_user, logout_user, login_required, current_user
from werkzeug.security import generate_password_hash, check_password_hash
from forms import RegistrationForm, LoginForm
from models import db, User, LoginLog, mail
from itsdangerous import URLSafeTimedSerializer
from flask_mail import Message

# Authentication blueprint handling secure user registration, session tracking, and password recovery
auth_bp = Blueprint('auth', __name__)

@auth_bp.route('/register', methods=['GET', 'POST'])
def register():
    if current_user.is_authenticated:
        return redirect(url_for('main.dashboard'))
    form = RegistrationForm()
    if form.validate_on_submit():
        # Registers new users with securely hashed passwords and prevents duplicate account creation
        hashed_password = generate_password_hash(form.password.data)
        user = User(name=form.name.data, email=form.email.data, password_hash=hashed_password)
        try:
            db.session.add(user)
            db.session.commit()
            flash('Account created! You can now log in.', 'success')
            return redirect(url_for('auth.login'))
        except:
            flash('Email already exists.', 'danger')
    return render_template('register.html', form=form)

@auth_bp.route('/login', methods=['GET', 'POST'])
def login():
    if current_user.is_authenticated:
        if current_user.is_admin:
            return redirect(url_for('admin.admin_dashboard'))
        return redirect(url_for('main.dashboard'))

    form = LoginForm()
    if form.validate_on_submit():
        # Authenticates users, validates cryptographic hashes, and dynamically routes based on RBAC roles
        user = User.query.filter_by(email=form.email.data).first()
        if user and check_password_hash(user.password_hash, form.password.data):
            login_user(user)
            
            # Logs connection IP addresses to establish a security audit trail
            log = LoginLog(user_id=user.id, ip_address=request.remote_addr)
            db.session.add(log)
            db.session.commit()
            
            if user.is_admin:
                return redirect(url_for('admin.admin_dashboard'))
            return redirect(url_for('main.dashboard'))
        else:
            flash('Login Unsuccessful. Check email and password', 'danger')
    return render_template('login.html', form=form)

@auth_bp.route('/logout')
@login_required
def logout():
    # Terminates the active user session and safely clears authentication cookies
    logout_user()
    return redirect(url_for('main.index'))

@auth_bp.route('/forgot_password', methods=['GET', 'POST'])
def forgot_password():
    if current_user.is_authenticated:
        return redirect(url_for('main.dashboard'))
    
    if request.method == 'POST':
        email = request.form.get('email')
        user = User.query.filter_by(email=email).first()
        
        if user:
            # Generates a cryptographically secure, URL-safe token to safely facilitate password resets
            s = URLSafeTimedSerializer(current_app.config['SECRET_KEY'])
            token = s.dumps(user.email, salt='password-reset-salt')
            reset_url = url_for('auth.reset_token', token=token, _external=True)
            
            try:
                sender_email = f"{os.getlogin()}@dcs.warwick.ac.uk"
                msg = Message("Password Reset Request", 
                              sender=("BillSplitter Security", sender_email), 
                              recipients=[user.email])
                msg.body = f"Hi {user.name},\n\nTo reset your password, visit the following link:\n{reset_url}\n\nIf you did not make this request, simply ignore this email."
                mail.send(msg)
                
                if current_app.config.get('MAIL_SUPPRESS_SEND'):
                    print(f"\n[SUPPRESSED PASSWORD RESET EMAIL]\nLink: {reset_url}\n")
            except Exception as e:
                print(f"Email failed: {e}")
                
        flash('If an account with that email exists, a password reset link has been sent.', 'success')
        return redirect(url_for('auth.login'))
        
    return render_template('forgot_password.html')

@auth_bp.route('/reset_password/<token>', methods=['GET', 'POST'])
def reset_token(token):
    if current_user.is_authenticated:
        return redirect(url_for('main.dashboard'))
        
    s = URLSafeTimedSerializer(current_app.config['SECRET_KEY'])
    try:
        # Validates the timed URL token (strictly enforcing a 1-hour expiry) to prevent replay attacks
        email = s.loads(token, salt='password-reset-salt', max_age=3600)
    except:
        flash('The password reset link is invalid or has expired.', 'danger')
        return redirect(url_for('auth.forgot_password'))
        
    if request.method == 'POST':
        # Safely applies the new password hash upon successful token verification
        user = User.query.filter_by(email=email).first()
        if user:
            new_password = request.form.get('password')
            user.password_hash = generate_password_hash(new_password)
            db.session.commit()
            flash('Your password has been updated! You can now log in.', 'success')
            return redirect(url_for('auth.login'))
            
    return render_template('reset_password.html')