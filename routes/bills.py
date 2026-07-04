import os
from datetime import datetime
from io import BytesIO
from flask import Blueprint, render_template, redirect, url_for, flash, request, send_file, abort, jsonify, current_app
from flask_login import login_required, current_user
from models import db, mail, User, Bill, BillSplit, AuditLog
from forms import BillForm
from datetime import datetime

# Blueprint isolating all financial transaction logic and asynchronous API endpoints
bills_bp = Blueprint('bills', __name__)

def send_system_email(subject, body, recipients, event_label="AUTOMATED NOTIFICATION"):
    # Centralized notification dispatcher utilizing Flask-Mail, configured to securely print to terminal during sandbox evaluation
    try:
        sender_email = f"{os.getlogin()}@dcs.warwick.ac.uk"
        mail.send_message(
            sender=("BillSplitter Notification", sender_email),
            subject=subject,
            body=body,
            recipients=recipients
        )
        
        # The beautiful console log for your video demo
        if current_app.config.get('MAIL_SUPPRESS_SEND'):
            print("\n" + "="*60)
            print(f"📧 [MAIL SERVER] {event_label} DISPATCHED")
            print(f"To: {', '.join(recipients)}")
            print(f"Subject: {subject}")
            print(f"Body:\n{body}")
            print("="*60 + "\n")
            
    except Exception as e:
        print(f"Email failed to process: {e}")

@bills_bp.route('/bill/new', methods=['GET', 'POST'])
@login_required
def create_bill():
    if current_user.is_admin:
        return redirect(url_for('admin.admin_dashboard'))

    form = BillForm()
    # Dynamically populates the debtor dropdown while actively filtering out the current user and admin accounts
    form.debtors.choices = [(u.id, u.name) for u in User.query.filter(User.id != current_user.id, User.is_admin == False).all()]
    
    if form.validate_on_submit():
        selected_debtors = form.debtors.data
        split_type = request.form.get('split_type', 'equal')
        
        if not selected_debtors:
            flash("You must select at least one housemate.", "danger")
            return render_template('create_bill.html', form=form, legend="Create Invoice")

        custom_amounts = {}
        if split_type == 'custom':
            sum_splits = 0.0
            for user_id in selected_debtors:
                amt = request.form.get(f'amount_{user_id}')
                if not amt or float(amt) <= 0:
                    flash("Custom amounts cannot be empty or zero.", "danger")
                    return render_template('create_bill.html', form=form, legend="Create Invoice")
                
                amt_float = float(amt)
                custom_amounts[user_id] = amt_float
                sum_splits += amt_float
            
            # Validates custom allocations to ensure housemates are not collectively billed more than the total invoice amount
            if sum_splits > float(form.amount.data):
                flash(f"Error: The custom splits assigned (£{sum_splits:.2f}) cannot exceed the total bill (£{form.amount.data:.2f}).", "danger")
                return render_template('create_bill.html', form=form, legend="Create Invoice")

        bill = Bill(
            title=form.title.data, description=form.description.data,
            total_amount=form.amount.data, category=form.category.data,
            due_date=form.due_date.data, owner=current_user, created_at=datetime.utcnow()
        )
        
        # Ingests the uploaded receipt directly into memory and securely extracts its MIME type
        if form.proof.data:
            bill.proof_image = form.proof.data.read()
            bill.image_mimetype = form.proof.data.mimetype

        db.session.add(bill)
        # Flushes the session to acquire the parent bill's primary key before generating the associated relational splits
        db.session.flush() 
        
        if split_type == 'equal':
            split_amount = bill.total_amount / (len(selected_debtors) + 1) 
            for user_id in selected_debtors:
                db.session.add(BillSplit(user_id=user_id, bill_id=bill.id, amount_owed=split_amount, is_paid=False))
        else:
            for user_id in selected_debtors:
                db.session.add(BillSplit(user_id=user_id, bill_id=bill.id, amount_owed=custom_amounts[user_id], is_paid=False))
        
        db.session.add(AuditLog(action="Bill Created", details=f"Created bill '{bill.title}'", user_id=current_user.id))
        db.session.commit()
        
        # 1. NEW BILL EMAIL TRIGGER
        debtor_users = User.query.filter(User.id.in_(selected_debtors)).all()
        debtor_emails = [u.email for u in debtor_users]
        if debtor_emails:
            subject = f"New Bill Added: {bill.title}"
            body = f"Hi there,\n\n{current_user.name} has added a new household bill: '{bill.title}'.\n\nTotal Bill Amount: £{bill.total_amount:.2f}\nDue Date: {bill.due_date.strftime('%d %b %Y')}\n\nPlease log in to the dashboard to see your specific share and settle up.\n\nThanks,\nBillSplitter Deluxe System"
            send_system_email(subject, body, debtor_emails, event_label="NEW BILL NOTIFICATION")

        flash('Bill Created Successfully!', 'success')
        return redirect(url_for('main.dashboard'))
        
    return render_template('create_bill.html', form=form, legend="Create Invoice")

@bills_bp.route('/bill/<int:bill_id>/pay', methods=['POST'])
@login_required
def mark_paid(bill_id):
    split = BillSplit.query.filter_by(bill_id=bill_id, user_id=current_user.id).first_or_404()
    
    if not split.is_paid:
        # Processes binary remittance uploads and securely attaches them to the specific split record
        if 'payment_proof' in request.files:
            file = request.files['payment_proof']
            if file and file.filename != '':
                split.payment_proof = file.read()
                split.payment_mimetype = file.mimetype
        
        split.is_paid = True
        split.paid_date = datetime.utcnow()
        
        # Dynamically evaluates if this transaction settles the final outstanding debt for the parent bill
        all_splits = BillSplit.query.filter_by(bill_id=bill_id).all()
        if all(s.is_paid for s in all_splits):
            split.bill.status = 'Paid'
            status_msg = "\n\nNote: This was the final pending payment. The bill is now marked as fully settled!"
        else:
            status_msg = ""
            
        db.session.add(AuditLog(action="Payment Made", details=f"Paid £{split.amount_owed:.2f} for '{split.bill.title}'.", user_id=current_user.id))
        db.session.commit()
        
        # 3. PAYMENT SUBMITTED EMAIL TRIGGER
        owner_email = split.bill.owner.email
        subject = f"Payment Received: {split.bill.title}"
        body = f"Hi {split.bill.owner.name},\n\n{current_user.name} has submitted proof of payment for '{split.bill.title}' in the amount of £{split.amount_owed:.2f}.{status_msg}\n\nPlease log in to your dashboard to view the proof and VERIFY or REJECT the payment.\n\nThanks,\nBillSplitter Deluxe System"
        send_system_email(subject, body, [owner_email], event_label="PAYMENT NOTIFICATION")
            
        remaining_debts = BillSplit.query.filter_by(user_id=current_user.id, is_paid=False).count()
        if remaining_debts == 0:
            flash('Congratulations! You paid off all your bills! 🎉', 'success')
            return redirect(url_for('main.dashboard', show_confetti=1))
        else:
            flash(f'Payment recorded!', 'success')
            
    return redirect(url_for('main.dashboard'))

@bills_bp.route('/api/verify/<int:split_id>', methods=['POST'])
@login_required
def api_verify(split_id):
    # Secure REST API endpoint strictly restricted to the bill owner for verifying asynchronous payment submissions
    split = BillSplit.query.get_or_404(split_id)
    if split.bill.owner != current_user:
        return jsonify({'success': False, 'error': 'Unauthorized'}), 403
        
    split.is_verified = True
    db.session.commit()

    # 4A. VERIFICATION EMAIL TRIGGER
    subject = f"Payment Verified: {split.bill.title}"
    body = f"Hi {split.user.name},\n\nGreat news! {current_user.name} has verified your payment of £{split.amount_owed:.2f} for '{split.bill.title}'. Your balance for this bill is officially settled.\n\nThanks,\nBillSplitter Deluxe System"
    send_system_email(subject, body, [split.user.email], event_label="VERIFICATION NOTIFICATION")
    
    return jsonify({'success': True})

@bills_bp.route('/api/reject/<int:split_id>', methods=['POST'])
@login_required
def api_reject(split_id):
    split = BillSplit.query.get_or_404(split_id)
    if split.bill.owner != current_user:
        return jsonify({'success': False, 'error': 'Unauthorized'}), 403
        
    # Reverses the transaction state and forcefully clears invalid binary receipt data from the database
    split.payment_proof = None
    split.payment_mimetype = None
    split.is_paid = False
    split.is_verified = False
    split.paid_date = None
    split.bill.status = 'Pending'
    
    db.session.add(AuditLog(action="Payment Rejected", details=f"Rejected invalid proof from {split.user.name} for '{split.bill.title}'", user_id=current_user.id))
    db.session.commit()
    
    # 4B. REJECTION EMAIL TRIGGER
    subject = f"Action Required - Payment Rejected: {split.bill.title}"
    body = f"Hi {split.user.name},\n\nUnfortunately, {current_user.name} has REJECTED your payment proof for '{split.bill.title}' (£{split.amount_owed:.2f}).\n\nThis usually happens if the uploaded image is blurry, incorrect, or if the funds haven't cleared yet. The bill has been returned to your 'Pending' list.\n\nPlease check your bank and re-upload the remittance advice when ready.\n\nThanks,\nBillSplitter Deluxe System"
    send_system_email(subject, body, [split.user.email], event_label="REJECTION NOTIFICATION")
    
    return jsonify({'success': True})

@bills_bp.route('/api/nudge/<int:split_id>', methods=['POST'])
@login_required
def api_nudge(split_id):
    split = BillSplit.query.get_or_404(split_id)
    if split.bill.owner != current_user:
        return jsonify({'success': False, 'error': 'Unauthorized'}), 403

    # 2. REMINDER NUDGE EMAIL TRIGGER
    subject = f"Reminder: Payment due for {split.bill.title}"
    body = f"Hi {split.user.name},\n\nJust a friendly reminder from {current_user.name} that you owe £{split.amount_owed:.2f} for '{split.bill.title}'.\n\nPlease log in and settle up when you get a chance!\n\nThanks,\nBillSplitter Deluxe System"
    send_system_email(subject, body, [split.user.email], event_label="REMINDER NUDGE")
    
    return jsonify({'success': True, 'message': 'Email sent!'})

@bills_bp.route('/bill/<int:bill_id>/delete', methods=['POST'])
@login_required
def delete_bill(bill_id):
    # Enforces strict ownership checks before permitting destructive actions, allowing Admin overrides
    bill = Bill.query.get_or_404(bill_id)
    if bill.owner != current_user and not current_user.is_admin:
        flash('Permission denied.', 'danger')
        return redirect(url_for('main.dashboard'))
    
    db.session.add(AuditLog(action="Bill Deleted", details=f"Deleted bill '{bill.title}'", user_id=current_user.id))
    BillSplit.query.filter_by(bill_id=bill.id).delete()
    db.session.delete(bill)
    db.session.commit()
    
    flash('Bill deleted successfully.', 'success')
    return redirect(url_for('admin.admin_dashboard') if current_user.is_admin else url_for('main.dashboard'))

@bills_bp.route('/bill_image/<int:bill_id>')
@login_required
def bill_image(bill_id):
    # Safely streams binary BLOB image data directly from the SQLite database to the frontend document viewer
    bill = Bill.query.get_or_404(bill_id)
    if bill.proof_image:
        return send_file(BytesIO(bill.proof_image), mimetype=bill.image_mimetype)
    return "No Image", 404

@bills_bp.route('/payment_proof/<int:split_id>')
@login_required
def payment_proof(split_id):
    # Ensures only the creditor, debtor, or an admin can view private remittance advice documents
    split = BillSplit.query.get_or_404(split_id)
    if current_user != split.bill.owner and current_user != split.user and not current_user.is_admin:
        abort(403)
    if split.payment_proof:
        return send_file(BytesIO(split.payment_proof), mimetype=split.payment_mimetype)
    return "No Proof Uploaded", 404

@bills_bp.route('/bill/<int:bill_id>/edit', methods=['GET', 'POST'])
@login_required
def edit_bill(bill_id):
    bill = Bill.query.get_or_404(bill_id)
    
    if bill.owner_id != current_user.id:
        flash("You can only edit bills that you created.", "danger")
        return redirect(url_for('main.dashboard'))
        
    if request.method == 'POST':
        # Safely mutates metadata properties without altering the underlying financial ledger or associated splits
        bill.title = request.form.get('title')
        bill.description = request.form.get('description')
        bill.category = request.form.get('category')
        
        date_str = request.form.get('due_date')
        if date_str:
            bill.due_date = datetime.strptime(date_str, '%Y-%m-%d')
            
        db.session.add(AuditLog(action="Bill Edited", details=f"Edited metadata for '{bill.title}'", user_id=current_user.id))
        db.session.commit()
        
        flash("Bill details updated successfully.", "success")
        return redirect(url_for('main.dashboard'))
        
    return render_template('edit_bill.html', bill=bill)