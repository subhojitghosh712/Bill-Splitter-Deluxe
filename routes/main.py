from datetime import datetime
import json
import csv
from io import StringIO
from flask import Blueprint, render_template, redirect, url_for, Response
from flask_login import login_required, current_user
from sqlalchemy import extract
from models import db, Bill, BillSplit

# Primary blueprint handling user dashboards, data aggregation, and CSV report generation
main_bp = Blueprint('main', __name__)

@main_bp.route('/')
def index():
    # Intelligent routing redirecting active sessions based on Role-Based Access Control (RBAC)
    if current_user.is_authenticated:
        if current_user.is_admin:
            return redirect(url_for('admin.admin_dashboard'))
        return redirect(url_for('main.dashboard'))
    return render_template('index.html')

@main_bp.route('/dashboard')
@login_required
def dashboard():
    if current_user.is_admin:
        return redirect(url_for('admin.admin_dashboard'))

    # Fetches relational ledger data, ordering by creation date for chronologically accurate feeds
    my_bills = Bill.query.filter_by(owner_id=current_user.id).order_by(Bill.created_at.desc()).all()
    owed_splits = BillSplit.query.filter_by(user_id=current_user.id).all()
    
    category_totals = {}
    
    # 1. Add expenses from bills the user OWES to others
    for split in owed_splits:
        cat = split.bill.category
        category_totals[cat] = category_totals.get(cat, 0) + split.amount_owed
        
    # 2. Add the user's personal share from bills THEY created
    for bill in my_bills:
        cat = bill.category
        # Calculate how much of this bill is being paid by housemates
        others_share = sum(split.amount_owed for split in bill.splits)
        # The owner's personal expense is the total minus what others owe them
        my_share = float(bill.total_amount) - others_share
        
        # Add the owner's share to the chart (if it's greater than zero)
        if my_share > 0.01:
            category_totals[cat] = category_totals.get(cat, 0) + my_share
            
    chart_labels = list(category_totals.keys())
    # Formats float values to 2 decimal places ensuring safe JSON serialization for Chart.js
    chart_data = [round(val, 2) for val in category_totals.values()]

    return render_template('dashboard.html', 
                           name=current_user.name,
                           my_bills=my_bills,
                           owed_splits=owed_splits,
                           chart_labels=json.dumps(chart_labels),
                           chart_data=json.dumps(chart_data),
                           today=datetime.utcnow().date())

@main_bp.route('/export_ledger')
@login_required
def export_ledger():
    # Dynamically generates an in-memory CSV ledger of the user's complete financial history without local disk I/O
    si = StringIO()
    cw = csv.writer(si)
    cw.writerow(['Date', 'Role', 'Bill Title', 'Category', 'Counterparty', 'Amount (GBP)', 'Status'])

    my_bills = Bill.query.filter_by(owner_id=current_user.id).order_by(Bill.created_at.desc()).all()
    for bill in my_bills:
        for split in bill.splits:
            status = "Verified" if split.is_verified else ("Paid" if split.is_paid else "Pending")
            cw.writerow([
                bill.created_at.strftime('%Y-%m-%d'),
                'Owner', bill.title, bill.category, split.user.name,
                f"{split.amount_owed:.2f}", status
            ])

    owed_splits = BillSplit.query.filter_by(user_id=current_user.id).all()
    for split in owed_splits:
        status = "Verified" if split.is_verified else ("Paid" if split.is_paid else "Pending")
        cw.writerow([
            split.bill.created_at.strftime('%Y-%m-%d'),
            'Debtor', split.bill.title, split.bill.category, split.bill.owner.name,
            f"{split.amount_owed:.2f}", status
        ])

    # Constructs the HTTP response directly from the memory buffer, triggering an automatic browser download
    output = Response(si.getvalue(), mimetype='text/csv')
    output.headers["Content-Disposition"] = f"attachment; filename=financial_ledger_{current_user.name}.csv"
    return output

@main_bp.route('/credits')
def credits_page():
    return render_template('credits.html')

@main_bp.route('/summary')
@login_required
def household_summary():
    # Aggregates household-wide annual data to generate monthly categorical spending breakdowns
    current_year = datetime.today().year
    all_bills = Bill.query.all() 
    
    annual_total = 0
    monthly_breakdown = {}
    
    for bill in all_bills:
        if bill.due_date.year == current_year:
            annual_total += bill.total_amount
            month_name = bill.due_date.strftime('%B')
            
            if month_name not in monthly_breakdown:
                monthly_breakdown[month_name] = {
                    'month_num': bill.due_date.month,
                    'total': 0,
                    'bill_count': 0,
                    'category_breakdown': {} # Track total amounts per category
                }
            
            monthly_breakdown[month_name]['total'] += bill.total_amount
            monthly_breakdown[month_name]['bill_count'] += 1
            
            # Aggregate the full bill amount into its respective category
            category = bill.category
            if category not in monthly_breakdown[month_name]['category_breakdown']:
                monthly_breakdown[month_name]['category_breakdown'][category] = 0
            monthly_breakdown[month_name]['category_breakdown'][category] += float(bill.total_amount)
            
    sorted_months = sorted(monthly_breakdown.items(), key=lambda x: x[1]['month_num'])
    
    return render_template('summary.html', 
                           annual_total=annual_total, 
                           monthly_breakdown=sorted_months, 
                           year=current_year)


@main_bp.route('/export_summary_csv')
@login_required
def export_summary_csv():
    # Iterates and formats complex nested dictionary data into a clean, administrative CSV report
    current_year = datetime.today().year
    all_bills = Bill.query.all()
    
    si = StringIO()
    cw = csv.writer(si)
    
    # Updated Headers for Category Breakdown
    cw.writerow(['Household Annual Summary', str(current_year)])
    cw.writerow([]) 
    cw.writerow(['Month', 'Total Bills Issued', 'Category Breakdown', 'Total Amount Billed (£)'])
    
    monthly_data = {}
    total_annual = 0
    for bill in all_bills:
        if bill.due_date.year == current_year:
            total_annual += bill.total_amount
            month = bill.due_date.strftime('%B')
            if month not in monthly_data:
                monthly_data[month] = {'count': 0, 'total': 0, 'num': bill.due_date.month, 'categories': {}}
            
            monthly_data[month]['count'] += 1
            monthly_data[month]['total'] += bill.total_amount
            
            cat = bill.category
            monthly_data[month]['categories'][cat] = monthly_data[month]['categories'].get(cat, 0) + float(bill.total_amount)
        
    sorted_months = sorted(monthly_data.items(), key=lambda x: x[1]['num'])
    
    # Write data rows
    for month, data in sorted_months:
        # Format the categories into a clean text string for the CSV cell
        breakdown_str = " | ".join([f"{cat}: £{amt:.2f}" for cat, amt in data['categories'].items()])
        cw.writerow([month, data['count'], breakdown_str, f"{data['total']:.2f}"])
        
    cw.writerow([]) 
    cw.writerow(['ANNUAL GRAND TOTAL', '', '', f"{total_annual:.2f}"])
    
    output = Response(si.getvalue(), mimetype='text/csv')
    output.headers["Content-Disposition"] = f"attachment; filename=Household_Summary_{current_year}.csv"
    return output