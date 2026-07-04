from flask import Blueprint, render_template, redirect, url_for, flash, abort, request
from flask_login import login_required, current_user
from models import db, User, Bill, AuditLog, LoginLog, BillSplit

# Blueprint defining restricted administrative routes and system-wide monitoring tools
admin_bp = Blueprint('admin', __name__)

# Security helper enforcing Role-Based Access Control (RBAC) to protect administrative endpoints
def check_admin():
    if not current_user.is_authenticated or not current_user.is_admin:
        abort(403)

@admin_bp.route('/admin')
@login_required
def admin_dashboard():
    check_admin()
    
    # Aggregates system-wide metrics, active debts, and security audit trails for the Superuser
    users = User.query.all()
    bills = Bill.query.order_by(Bill.created_at.desc()).all()
    recent_logins = LoginLog.query.order_by(LoginLog.timestamp.desc()).limit(50).all()
    audit_trail = AuditLog.query.order_by(AuditLog.timestamp.desc()).limit(50).all()
    
    user_stats = []
    for u in users:
        bills_created = Bill.query.filter_by(owner_id=u.id).count()
        splits_owed = BillSplit.query.filter_by(user_id=u.id, is_paid=False).all()
        amount_owed = sum(s.amount_owed for s in splits_owed)
        
        user_stats.append({
            'user': u,
            'bills_created': bills_created,
            'amount_owed': amount_owed
        })
    
    return render_template('admin.html', 
                           user_stats=user_stats, 
                           bills=bills, 
                           recent_logins=recent_logins,
                           audit_trail=audit_trail)

@admin_bp.route('/admin/delete_user/<int:user_id>', methods=['POST'])
@login_required
def delete_user(user_id):
    check_admin()
    user_to_delete = User.query.get_or_404(user_id)
    
    if user_to_delete.is_admin:
        flash("Cannot delete an Admin account.", "danger")
        return redirect(url_for('admin.admin_dashboard'))

    # Executes a safe cascading deletion of a user and all associated financial records to prevent orphaned data
    BillSplit.query.filter_by(user_id=user_to_delete.id).delete()

    owned_bills = Bill.query.filter_by(owner_id=user_to_delete.id).all()
    for bill in owned_bills:
        BillSplit.query.filter_by(bill_id=bill.id).delete()
        db.session.delete(bill)

    LoginLog.query.filter_by(user_id=user_to_delete.id).delete()
    AuditLog.query.filter_by(user_id=user_to_delete.id).delete()

    log = AuditLog(action="User Deleted", details=f"Admin deleted user '{user_to_delete.name}'.", user_id=current_user.id)
    db.session.add(log)

    db.session.delete(user_to_delete)
    db.session.commit()
    
    flash(f"User {user_to_delete.name} and all associated data deleted.", "success")
    return redirect(url_for('admin.admin_dashboard'))

@admin_bp.route('/admin/clear/<string:target>', methods=['POST'])
@login_required
def clear_data(target):
    check_admin()
    
    # Administrative utility for bulk clearing server logs and resetting application state
    if target == 'audit':
        db.session.query(AuditLog).delete()
        flash('Audit Trail cleared.', 'success')
    elif target == 'logins':
        db.session.query(LoginLog).delete()
        flash('Login history cleared.', 'success')
    elif target == 'bills':
        try:
            db.session.query(BillSplit).delete()
            db.session.query(Bill).delete()
            db.session.commit()
            flash('All bills and payment history deleted successfully.', 'success')
        except Exception as e:
            db.session.rollback()
            flash(f'Error cleaning database: {e}', 'danger')
    else:
        flash('Invalid target.', 'danger')
        
    db.session.commit()
    return redirect(url_for('admin.admin_dashboard'))