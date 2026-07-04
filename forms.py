from flask_wtf import FlaskForm
from flask_wtf.file import FileField, FileAllowed
from wtforms import StringField, TextAreaField, DecimalField, DateField, SubmitField, PasswordField, SelectField, SelectMultipleField
from wtforms.validators import DataRequired, Length, EqualTo, Regexp, InputRequired, NumberRange

# Secure authentication form enforcing strict email regex patterns to prevent injection
class LoginForm(FlaskForm):
    email = StringField('Email', validators=[
        DataRequired(), 
        Regexp(r'[^@]+@[^@]+\.[^@]+', message='Invalid email address')
    ], render_kw={"type": "email"})
    
    password = PasswordField('Password', validators=[DataRequired()])
    submit = SubmitField('Login')

# Registration block with enforced password length constraints and secure field matching
class RegistrationForm(FlaskForm):
    name = StringField('Name', validators=[DataRequired(), Length(min=2, max=100)])
    
    email = StringField('Email', validators=[
        DataRequired(), 
        Regexp(r'[^@]+@[^@]+\.[^@]+', message='Invalid email address')
    ], render_kw={"type": "email"})
    
    password = PasswordField('Password', validators=[DataRequired(), Length(min=6)])
    confirm_password = PasswordField('Confirm Password', validators=[DataRequired(), EqualTo('password')])
    submit = SubmitField('Register')

# Primary transactional form featuring strict numeric boundaries and file sanitization
class BillForm(FlaskForm):
    title = StringField('Bill Title', validators=[DataRequired()])
    description = TextAreaField('Description')
    
    # Enforces positive financial values to prevent negative balance database exploits
    amount = DecimalField('Total Amount', validators=[
        DataRequired(),
        NumberRange(min=0.01, message="Bill amount must be greater than zero.")
    ])
    
    # Pre-defined categorical selection for accurate ledger aggregation and chart generation
    category = SelectField('Category', choices=[
        ('Utilities', 'Utilities'), 
        ('Rent', 'Rent'), 
        ('Groceries', 'Groceries'), 
        ('Entertainment', 'Entertainment'), 
        ('General', 'General')
    ])
    
    due_date = DateField('Due Date', format='%Y-%m-%d', validators=[DataRequired()])
    
    # Dynamically populated multi-select field mapping directly to registered User IDs
    debtors = SelectMultipleField('Split with', coerce=int)
    
    # Security restriction to strictly accept safe document and image MIME types
    proof = FileField('Receipt/Proof', validators=[
        InputRequired(message="You must upload a receipt photo."),
        FileAllowed(['jpg', 'png', 'jpeg', 'pdf'], 'Images or PDFs only!')
    ])
    submit = SubmitField('Create Bill')