from collections import Counter
from json import dumps
from math import sqrt
from pathlib import Path
import random
import time
from typing import Collection
import datetime
import os
import uuid
from pptx import Presentation
import requests
import pytesseract
pytesseract.pytesseract.tesseract_cmd = r'C:\Program Files\Tesseract-OCR'
from sklearn.metrics.pairwise import cosine_similarity
#import spacy
import smtplib
from PIL import Image
from flask_mail import Mail, Message
from email.mime.text import MIMEText
from pymongo import DESCENDING
from fuzzywuzzy import process
import fitz
from datetime import datetime, timedelta
import pytz
from werkzeug.utils import secure_filename
from bson import ObjectId
from flask import Flask, flash, get_flashed_messages, request, jsonify, render_template, redirect, send_file, send_from_directory, url_for, session
from flask_bcrypt import Bcrypt
from flask_jwt_extended import JWTManager, create_access_token, current_user, jwt_required, get_jwt_identity
from flask_pymongo import PyMongo,  MongoClient
from flask_cors import CORS
from flask_socketio import SocketIO, join_room, leave_room, send,emit
from sklearn.feature_extraction.text import TfidfVectorizer
from scipy.stats import norm
import numpy as np
import nltk
from nltk.tokenize import word_tokenize
from nltk.corpus import stopwords
import textstat
import re


ALLOWED_EXTENSIONS = {'pdf', 'ppt', 'pptx', 'png', 'jpg', 'jpeg'} 

app = Flask(__name__)
socketio = SocketIO(app, cors_allowed_origins="*")
app.config['SECRET_KEY'] = 'SRMS_2025'  # Replace with a strong secret key
app.config['MONGO_URI'] = 'mongodb://localhost:27017/scholarsync'
app.config['MAIL_SERVER'] = 'smtp.gmail.com'
app.config['MAIL_PORT'] = 465
app.config['MAIL_USERNAME'] = 'srmsminiproject@gmail.com'
app.config['MAIL_PASSWORD'] = 'jwrztupytvicwnub'
app.config['MAIL_USE_TLS'] = False
app.config['MAIL_USE_SSL'] = True
mail = Mail(app)
mongo = PyMongo(app)
bcrypt = Bcrypt(app)
jwt = JWTManager(app)
CORS(app)
# Routes

UPLOAD_FOLDER = 'static/uploads/'
app.config['UPLOAD_FOLDER'] = UPLOAD_FOLDER


@app.context_processor
def inject_flash_messages():
    """Retrieve and remove flash messages before rendering."""
    if request.endpoint == 'clear_flashed_messages':
        return {}  # Skip for AJAX requests

    # Fetch and remove flash messages before rendering
    flash_messages = get_flashed_messages(with_categories=True)
    
    return {'flash_messages': [{'category': cat, 'message': msg} for cat, msg in flash_messages]}

@app.route('/clear_flashed_messages', methods=['POST'])
def clear_flashed_messages():
    # Clear the flashed messages from the session
    session.pop('_flashes', None)
    return '', 204  # Return empty response with "No Content" status code


otp_store = {}
def generate_otp():
    return str(random.randint(100000, 999999))


def send_otp_email(email, otp):
    try:
        subject = "ScholarSync Password Reset OTP"
        body = f"""
                Your OTP for password reset is: {otp}\nThis OTP is valid for 5 minutes.
                """
        send_email(email, subject, body)
        return True
    except Exception as e:
        print(f"Error sending email: {e}")
        return False


@app.route('/send-otp', methods=['POST'])
def send_otp():
    data = request.json
    email = data.get('email')
    
    user = mongo.db.users.find_one({"email": email})
    if not user:
        return jsonify({"success": False, "message": "Email not found"}), 404
    
    otp = generate_otp()
    otp_store[email] = {
        "otp": otp,
        "expires_at": time.time() + 300  # 5 minutes from now
    }
    
    if send_otp_email(email, otp):
        return jsonify({"success": True, "message": "OTP sent successfully"})
    else:
        return jsonify({"success": False, "message": "Failed to send OTP"}), 500

@app.route('/reset-password', methods=['POST'])
def reset_password():
    data = request.json
    email = data.get('email')
    otp = data.get('otp')
    new_password = data.get('newPassword')
    
    stored_otp = otp_store.get(email)
    if not stored_otp or stored_otp['expires_at'] < time.time():
        print("invalid otp")
        return jsonify({"success": False, "message": "Invalid or expired OTP"}), 400
    
    if stored_otp['otp'] != otp:
        print("invalid")
        return jsonify({"success": False, "message": "Invalid OTP"}), 400
    
    user = mongo.db.users.find_one({"email": email})
    if user:
        hashed_password = bcrypt.generate_password_hash(new_password).decode('utf-8')  # Hashing using Flask-Bcrypt
        mongo.db.users.update_one({"email": email}, {"$set": {"password": hashed_password}})
    
    del otp_store[email]
    
    return jsonify({"success": True, "message": "Password reset successfully"})

@app.route('/')
def home():
    # Check if an admin exists in the database
    admin_exists = mongo.db.users.find_one({'role': 'admin'})

    if not admin_exists:
        return redirect(url_for('first_admin_setup'))  # Redirect to first admin setup page
    
    return render_template('guest_home.html')  # Normal login page

    

@app.route('/submit', methods=['GET', 'POST'])
def login():
    data = request.form
    if 'username' not in data or 'password' not in data:
        flash("Username or password missing", "error")
        return render_template('login_page.html')
        
    user = mongo.db.users.find_one({'username': data['username'], 'role': {'$ne': 'admin'}})

    if user and bcrypt.check_password_hash(user['password'], data['password']):
        # Check if password matches admission number (assuming admissionno is stored in user document)
        if user.get('admission_no') and bcrypt.check_password_hash(user['password'], user['admission_no']):
            session['user_id'] = str(user['_id']) 
            session['temp_user'] = str(user['_id'])
            session['username'] = str(user['username'])
            session['role'] = user['role'] # Store temporarily for password change
            flash("Please change your default password", "message")
            return redirect(url_for('change_password'))
            
        session['username'] = user['username']
        session['user_id'] = str(user['_id'])
        session['role'] = user['role']
        flash("Login success", "message")
        return redirect(url_for('log_home'))
    
    flash("Invalid credentials", "message")
    return render_template('login_page.html')



@app.route('/change_password', methods=['GET', 'POST'])
def change_password():
    # Check if user is authorized to change password
    if 'temp_user' not in session:
        return redirect(url_for('login'))
    
    # Handle POST request (form submission)
    if request.method == 'POST':
        # Handle cancel action
        if request.form.get('action') == 'cancel':
            session.pop('temp_user', None)
            return redirect(url_for('login'))
            
        # Get form data
        new_password = request.form.get('new_password')
        confirm_password = request.form.get('confirm_password')
        
        # Validate passwords
        if new_password != confirm_password:
            flash("Passwords don't match", "error")
            return render_template('change_password.html')
            
        if len(new_password) < 8:
            flash("Password must be at least 8 characters", "error")
            return render_template('change_password.html')
            
        # Update password in database
        user_id = session['temp_user']
        hashed_pw = bcrypt.generate_password_hash(new_password).decode('utf-8')
        mongo.db.users.update_one(
            {'_id': ObjectId(user_id)},
            {'$set': {'password': hashed_pw}}
        )
        
        # Complete the login process
        user = mongo.db.users.find_one({'_id': ObjectId(user_id)})
        session.pop('temp_user', None)
        session['username'] = user['username']
        session['user_id'] = user_id
        session['role'] = user['role']
        flash("Password changed successfully", "success")
        return redirect(url_for('log_home'))
    
    # Handle GET request (show the form)
    return render_template('change_password.html')
    

@app.route('/login_admin', methods=['GET', 'POST'])
def login_admin():
    data = request.form
    username = data.get('username')  # ✅ Prevent KeyError
    password = data.get('password')
    user = mongo.db.users.find_one({'username': username, 'role': 'admin'})

    if not username or not password:
        return render_template('login_admin.html')

    if user and bcrypt.check_password_hash(user['password'], password):
        session['admin'] = user['username']
        print("Login successful! Redirecting...")  # Debugging line
        return redirect(url_for('admin_dashboard'))
    else:
        print("Invalid credentials") 
        error="invalid credentials" # Debugging line
        flash("Invalid credentials",error)
    #return jsonify({"msg": "Invalid credentials!"}), 200
    return render_template('login_admin.html') 

def send_email(to_email, subject, body):
    msg = Message(
        subject=subject,
        sender="srmsminiproject@gmail.com",  # Your Gmail address
        recipients=[to_email]  # Recipient's email
    )
    msg.body = body
    try:
        mail.send(msg)
        print(f"Email sent to {to_email}")
        return "Message sent!"
    except Exception as e:
        print("Error:", e)
        return "Error sending message"


@app.route("/register_request", methods=["POST"])
def register_request():
    """Handles registration with ID card barcode validation."""
    # Get form data
    admission_no = request.form.get("admission_no")
    name = request.form.get("name")
    email = request.form.get("email")
    semester = request.form.get("semester")
    department = request.form.get("department")
    role=request.form.get("role")
	
    default_password = str(admission_no)
    hashed_password = bcrypt.generate_password_hash(default_password).decode('utf-8')
    # Check if ID card file was uploaded
    if 'id_card' not in request.files:
        flash("ID card is required", "error")
        return render_template('user_signup.html'), 400

    file = request.files['id_card']
    if file.filename == '':
        flash("No selected file", "error")
        return render_template('user_signup.html'), 400
    
    if file and allowed_file(file.filename):
        filename = secure_filename(file.filename)
        file_path = os.path.join(app.config['UPLOAD_FOLDER'], filename)
        file.save(file_path)
        # Extract barcode from ID card
        
        new_request = {
                "admission_no": admission_no,
                "name": name,
                "email": email,
                "semester": semester,
                "department": department,
                "status": "pending",
		        "role":role,
                "id_card_path": file_path
                }
        mongo.db.registration_requests.insert_one(new_request)

            # Notify admins
        admin_emails = [admin["email"] for admin in mongo.db.users.find({"role": "admin"})]
        subject = "Pending Registration (Barcode Mismatch)"
        body = f"""
                Admission No (User Input): {admission_no}
                Name: {name}
                Department: {department}
                """
        for admin_email in admin_emails:
            send_email(admin_email, subject, body)

        flash("Request sent for admin approval", "message")
        return render_template('login_page.html'), 200
    else:
        flash("Invalid file type", "error")
        return render_template('user_signup.html'), 400

    

@app.route('/admin_requests')
def admin_requests():
    if 'admin' not in session:
        return redirect(url_for('login_admin'))
    
    requests = list(mongo.db.registration_requests.find({'status': "pending"}))  # Convert cursor to list
    notification_count = mongo.db.registration_requests.count_documents({'status': "pending"})
    
    return render_template('admin_dashboard.html', requests=requests, notification_count=notification_count)

# Admin Approval


@app.route('/approve_request/<request_id>')
def approve_request(request_id):
    if 'admin' not in session:
        return redirect(url_for('login_admin'))
    
    try:
        request_data = mongo.db.registration_requests.find_one({'_id': ObjectId(request_id)})
        print(f"Request_acc: {request_data}")  # Debugging
        
        if request_data:
            # Set the default password as the admission number
            default_password = str(request_data['admission_no'])
            hashed_password = bcrypt.generate_password_hash(default_password).decode('utf-8')
            
            user = {
                'admission_no': request_data['admission_no'],
                'username': request_data['name'],
                'email': request_data['email'],
                'semester': request_data['semester'],
                'department': request_data['department'],
                'password': hashed_password,  # Store hashed admission number
                'role': request_data['role'],
                'registered_at': datetime.utcnow()
            }
            
            mongo.db.users.insert_one(user)  # Insert into 'users' collection
            
            # Update request status to 'approved'
            mongo.db.registration_requests.update_one(
                {'_id': ObjectId(request_id)}, {'$set': {'status': 'approved'}}
            )
            
            # Send email notification with login credentials
            email_body = f"""
            Dear {request_data['name']},

            Your registration has been approved. You can now log in using your admission number as your password.

            Login Details:
            - **Email:** {request_data['email']}
            - **Password:** {default_password}

            Please change your password after logging in.

            Regards,
            Admin Team
            """
            send_email(request_data['email'], "Registration Approved", email_body)
    
    except Exception as e:
        print(f"Error approving request: {e}")
    
    return redirect(url_for('admin_requests'))  # Redirect to requests page


# Admin Reject Request
@app.route('/reject_request/<request_id>')
def reject_request(request_id):
    if 'admin' not in session:
        return redirect(url_for('login_admin'))
    try:
        request_data = mongo.db.registration_requests.find_one({'_id': ObjectId(request_id)})
        mongo.db.registration_requests.update_one(
                {'_id': ObjectId(request_id)}, {'$set': {'status': 'rejected'}}
            )
        
        email_body = f"""
            Dear {request_data['name']},

            Your registration has been rejected.

     
            Regards,
            Admin Team
            """
        send_email(request_data['email'], "Registration Declined", email_body)
    except Exception as e:
        print(f"Error approving request: {e}")
    return redirect(url_for('admin_requests'))

# Admin Edit User Details
@app.route('/edit_user', methods=['POST'])
def edit_user():
    if 'admin' not in session:
        return redirect(url_for('login_admin'))
    data = request.form
    mongo.db.users.update_one({'admission_no': data['admission_no']}, {'$set': {
        'name': data['name'],
        'email': data['email'],
        'semester': data['semester'],
        'department': data['department']
    }})
    return redirect(url_for('admin_dashboard'))



# Route to display the add syllabus form
@app.route('/add_syllabus_page')
def add_syllabus_page():
    return render_template('add_syllabus.html')

# Route to handle the syllabus submission
@app.route('/add_syllabus', methods=['POST'])
def add_syllabus():
    if request.method == 'POST':
        # Get form data
        department = request.form.get('department')
        semester = request.form.get('semester')
        course_code = request.form.get('course_code')
        course_name = request.form.get('course_name')
        description = request.form.get('description')
        
        # Check if a file was uploaded
        if 'syllabus_file' not in request.files:
            # Flash an error message if needed
            return redirect(request.url)
        
        file = request.files['syllabus_file']
        
        # If no file is selected
        if file.filename == '':
            # Flash an error message if needed
            return redirect(request.url)
        
        # If file is valid and has an allowed extension
        if file and allowed_file(file.filename):
            # Secure the filename to prevent security issues
            filename = secure_filename(file.filename)
            
            # Generate a unique filename to avoid overwriting
            unique_filename = f"{department}{semester}{course_code}_{filename}"
            
            # Save the file to the upload folder
            file_path = os.path.join(UPLOAD_FOLDER, unique_filename)
            file.save(file_path)
            
            # Save the syllabus information to your database
            # This will depend on your database structure
            syllabus_data = {
                'department': department,
                'semester': semester,
                'course_code': course_code,
                'course_name': course_name,
                'file_path': file_path,
                'description': description,
                'uploaded_at': datetime.now()
            }
            
            # Insert the data into your database
            # Example for MongoDB:
            mongo.db.syllabus.insert_one(syllabus_data)
            
            # Redirect to a success page or back to the dashboard
            return redirect(url_for('admin_dashboard'))
        
    # If there was an error or the request was not POST
    return redirect(url_for('add_syllabus_page'))

@app.route("/add_answer")
def add_answer():
    """Renders the add answer page with a given question_id."""
    question_id = request.args.get("question_id")
    return render_template("add_answer.html", question_id=question_id)

def is_valid_format(answer):
    """Check if the answer meets basic formatting requirements"""
    if not answer or not answer.strip():
        return False, "Answer cannot be empty."
    
    words = answer.split()
    if len(words) < 5:
        return False, "Answer is too short. Please provide more details."
    
    if len(words) > 500:
        return False, "Answer exceeds the maximum length allowed."

    return True, "Valid format"

def similar(question, answer):
    """Calculate similarity between the question and answer using TF-IDF"""
    vectorizer = TfidfVectorizer(stop_words="english")  # Removes common words
    tfidf_matrix = vectorizer.fit_transform([question, answer])
    return cosine_similarity(tfidf_matrix)[0, 1]

def is_meaningful(question, answer):
    """Check if the answer is meaningful relative to the question"""
    similarity_score = similar(question, answer)
    print(f"Similarity Score: {similarity_score}")  # Debugging output

    if similarity_score < 0.3:  # Increased threshold to reject random text
        return False, "Answer doesn't sufficiently address the question."
    
    return True, "Answer is meaningful."

def validate_answer(question, answer):
    """Validate the answer before submission"""
    format_valid, format_message = is_valid_format(answer)
    if not format_valid:
        return False, format_message

    meaningful, meaning_message = is_meaningful(question, answer)
    if not meaningful:
        return False, meaning_message

    return True, "Valid answer"

@app.route("/submit_answer", methods=["POST","GET"])
def submit_answer():
    """Verifies and stores an answer based on a unique question_id."""
    question_id = request.form.get("question_id")
    answer_text = request.form.get("answer")

    if not question_id or not answer_text:
        flash("Question ID and answer text are required!", "error")
        return redirect(url_for("q_and_a"))

    # Retrieve the question from the database
    question_data = mongo.db.questions.find_one({"_id": ObjectId(question_id)})
    if not question_data:
        flash("Invalid question ID!", "error")
        return redirect(url_for("q_and_a"))

    question_text = question_data["description"]

    # ✅ Validate answer **before** submitting
    is_valid, message = validate_answer(question_text, answer_text)
    if not is_valid:
        flash(message, "error")  # Show validation message
        return redirect(url_for("q_and_a"))

    # ✅ If validation passes, insert into the database
    mongo.db.answers.insert_one({
        "question_id": ObjectId(question_id),
        "answer_text": answer_text,
        "created_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    })

    flash("Answer added successfully!", "success")
    return redirect(url_for("q_and_a"))
    


@app.route('/home')
def log_home():
    return render_template('home.html')


@app.route('/user_signup')
def user_signup():
    return render_template('user_signup.html')

@app.route('/add_user')
def add_user():
    return render_template('add_user.html')


@app.route('/notes')
def notes():
    return render_template('notes.html')

@app.route('/q_and_a')
def q_and_a():
    return render_template('q_and_a.html')


@app.route('/q_a_guest')
def q_a_guest():
    return render_template('q_a_guest.html')

@app.route('/contact')
def contact():
    return render_template('contact.html')

@app.route('/login_page')
def login_page():
    return render_template('login_page.html')



''' @app.route('/admin_login', methods=['GET', 'POST'])
def admin_login():
    """ Admin login and session handling """
    if request.method == 'GET':
        return render_template('admin_login.html')  # Show login page
    
    data = request.form
    username = data.get('username')  # ✅ Prevent KeyError
    password = data.get('password')

    if not username or not password:
        return render_template('admin_login.html', error="Missing credentials")  # Show error message

    user = mongo.db.users.find_one({'username': username, 'role': 'admin'})

    if user and bcrypt.check_password_hash(user['password'], password):
        session['admin'] = user[username]  # Store admin session
        return redirect(url_for('/admin_dashboard'))  # Redirect to admin dashboard
    flash("Invalid credentials","error")
    return render_template('admin_login.html')  '''



@app.route('/admin_dashboard')
def admin_dashboard():
    if 'admin' not in session:
        return redirect(url_for('login_admin'))
    
    # Get pending requests
    requests = list(mongo.db.registration_requests.find({'status': "pending"}))  # Convert cursor to list
    notification_count = len(requests)  # Get count

    return render_template('admin_dashboard.html', requests=requests, notification_count=notification_count)



@app.route('/guest_home')
def guest_home():
    return render_template('guest_home.html')


@app.route('/admin_register_page')
def admin_register_page():
    return render_template('admin_register.html')


@app.route('/delete_user_page')
def delete_user_page():
    if 'admin' not in session:
        return redirect(url_for('login_admin'))
    
    # Fetch all users from the database
    users = list(mongo.db.users.find({}, {'_id': 0}))
    
    # Get search parameter if it exists
    search_query = request.args.get('search', '')
    
    # If search query exists, filter the users
    if search_query:
        users = [user for user in users if search_query.lower() in user.get('admission_no', '').lower()]
    
    return render_template('delete_user_page.html', users=users, search_query=search_query)

@app.route('/delete_user/<admission_no>', methods=['POST'])
def delete_user(admission_no):
    if 'admin' not in session:
        return redirect(url_for('login_admin'))
    
    mongo.db.users.delete_one({'admission_no': admission_no})
    flash('User deleted successfully', 'success')
    return redirect(url_for('delete_user_page'))

@app.route('/delete_user_search', methods=['POST'])
def delete_user_search():            
    if 'admin' not in session:
        return redirect(url_for('login_admin'))
    
    admission_no = request.form.get('ad_no')
    return redirect(url_for('delete_user_page', search=admission_no))


@app.route('/admin_register', methods=['GET', 'POST'])
def admin_register():
    """Only an existing admin can register a new admin."""
    
    # Check if an admin is logged in (only an admin can create another admin)
    if 'admin' not in session:
        return jsonify({'message': 'Unauthorized. Only admins can create new admins.'}), 403

    data = request.form
    existing_admin = mongo.db.users.find_one({'username': data['username']})

    if existing_admin:
        return jsonify({'message': 'Admin already exists'}), 400

    hashed_password = bcrypt.generate_password_hash(data['password']).decode('utf-8')

    admin = {
        'username': data['username'],
        'email': data['email'],
        'password': hashed_password,
        'role': 'admin',
        'registration_date': datetime.utcnow()
    }

    mongo.db.users.insert_one(admin)
    jsonify({'message': 'New admin registered successfully'}), 201
    return redirect(url_for('admin_dashboard'))


@app.route('/first_admin_setup', methods=['GET', 'POST'])
def first_admin_setup():
    """GUI-based first admin setup when database is empty"""

    # Check if an admin already exists
    admin_exists = mongo.db.users.find_one({'role': 'admin'})

    if admin_exists:
        return redirect(url_for('home'))  # Redirect if admin is already created

    if request.method == 'POST':
        data = request.form
        hashed_password = bcrypt.generate_password_hash(data['password']).decode('utf-8')

        first_admin = {
            'username': data['username'],
            'email': data['email'],
            'password': hashed_password,
            'role': 'admin',
            'registration_date': datetime.utcnow()
        }

        mongo.db.users.insert_one(first_admin)
        return redirect(url_for('home'))  # Redirect to login after successful setup

    return render_template('first_admin_setup.html')  # Show setup form



@app.route('/login_success')
def login_success():
    return jsonify({'message': 'User registered successfully'})

'''@app.route('/register', methods=['POST'])
def register():
    data = request.form
    hashed_password = bcrypt.generate_password_hash(data['password']).decode('utf-8')
    mongo.db.users.insert_one({'username': data['username'], 'email': data['email'], 'password': hashed_password})
    return jsonify({'message': 'User registered successfully'})'''

@app.route("/user_register", methods=["POST"])
def user_register():
    name = request.form.get("name")
    uni_id = request.form.get("uni_id")
    role = request.form.get("role")
    email = request.form.get("email")

    if not name or not uni_id or not role or not email:
        flash("All fields are required!", "error")
        return redirect(url_for("admin_dashboard"))

    users_collection = mongo.db.users

    # Check if the email or university ID is already registered
    if users_collection.find_one({"$or": [{"email": email}, {"uni_id": uni_id}]}):
        flash("User already exists!", "error")
        return redirect(url_for("admin_dashboard"))

    # Insert user into the database
    users_collection.insert_one({
        "name": name,
        "uni_id": uni_id,
        "role": role,
        "email": email
    })

    flash("User registered successfully!","success")
    return redirect(url_for("admin_dashboard"))


@app.route('/logout')
def logout():
    session.pop('username', None)  # Remove user from session
    session.pop('user_id',None)
    return redirect(url_for('guest_home'))

@app.route('/admin_logout')
def admin_logout():
    session.pop('username', None)
    session.pop('user_id',None)  # Remove user from session
    return redirect(url_for('guest_home'))



@app.route('/api/recommendations', methods=['GET'])
def get_recommendations():
    user_id = session.get('user_id')
    
    if user_id:
        notes = list(mongo.db.notes.find().sort('date_added', -1).limit(1))
        groups = list(mongo.db.groups.find().sort('date_created', -1).limit(1))
        qa = list(mongo.db.questions.find().sort('date_posted', -1).limit(1))
        user_id_obj = ObjectId(user_id)
        user_groups = list(mongo.db.group_members.find({"user_id": user_id_obj}))
        group_ids = [ObjectId(group['_id']) for group in groups]
                
        if group_ids:
                    # Find recent assignments in these groups
                    assignments = list(mongo.db.assignments.find({
                        "group_id": {"$in": group_ids},
                        "due_date": {"$gt": datetime.now()}  # Only upcoming assignments
                    }).sort("due_date", 1).limit(1))  # Sort by closest due date
                    
                        
        recommendations = [
        {'title': "New note added", 'description': note.get('description', ''),'action' :"/notes"} for note in notes
    ] + [
        {'title': "Go check out! Your new environment", 'description': group.get('description', ''),'action' :"/group"} for group in groups
    ] + [
        {'title': "Brain yourself", 'description': qa_item.get('description', ''),'action' :"/q_and_a"} for qa_item in qa
    ] + [
        {'title': "You have an upcoming due", 'description': ass.get('description', ''),'action' :f"/group/{ass.get('group_id', '')}"} for ass in assignments
    ]
    else:
        notes = list(mongo.db.notes.find().sort('date_added', -1).limit(1))
        groups = list(mongo.db.groups.find().sort('date_created', -1).limit(1))
        qa = list(mongo.db.questions.find().sort('date_posted', -1).limit(1))
    
        recommendations = [
        {'title': "New note added", 'description': note.get('description', ''),'action' :"/notes"} for note in notes
    ] + [
        {'title': "Go check out! Your new environment", 'description': group.get('description', ''),'action' :"/login_page" } for group in groups
    ] + [
        {'title': "Brain yourself", 'description': qa_item.get('description', ''), 'action' :"/q_a_guest"} for qa_item in qa
    ]

    return jsonify(recommendations)

@app.route('/api/mark_notification_read', methods=['POST'])
@jwt_required()
def mark_notification_read():
    current_user = get_jwt_identity()
    user_id_obj = ObjectId(current_user)
    data = request.json
    
    try:
        # Group Chat Messages
        if data['type'] == 'group-chat' and 'group_id' in data:
            mongo.db.group_messages.update_many(
                {
                    "group_id": ObjectId(data['group_id']),
                    "read_by": {"$ne": user_id_obj}
                },
                {"$addToSet": {"read_by": user_id_obj}}
            )
        
        # Notes
        elif data['type'] == 'new-note' and 'note_id' in data:
            mongo.db.user_preferences.update_one(
                {"user_id": user_id_obj},
                {"$addToSet": {"read_notes": ObjectId(data['note_id'])}},
                upsert=True
            )
        
        # Question Answers
        elif data['type'] == 'answer' and 'question_id' in data and 'answer_id' in data:
            mongo.db.questions.update_one(
                {
                    "_id": ObjectId(data['question_id']),
                    "answers._id": ObjectId(data['answer_id'])
                },
                {"$addToSet": {"answers.$.read_by": user_id_obj}}
            )
        
        # Assignments
        elif data['type'] == 'assignment' and 'assignment_id' in data:
            mongo.db.user_preferences.update_one(
                {"user_id": user_id_obj},
                {"$addToSet": {"read_assignments": ObjectId(data['assignment_id'])}},
                upsert=True
            )
        
        return jsonify({"success": True}), 200
    
    except Exception as e:
        return jsonify({"error": str(e)}), 400
    

@app.route('/api/mark_all_read', methods=['POST'])
@jwt_required()
def mark_all_read():
    current_user = get_jwt_identity()
    user_id_obj = ObjectId(current_user)
    now = datetime.utcnow()
    
    try:
        # Update last read timestamp
        mongo.db.user_preferences.update_one(
            {"user_id": user_id_obj},
            {"$set": {"last_notification_read": now}},
            upsert=True
        )
        
        return jsonify({
            "success": True,
            "message": "All notifications marked as read",
            "timestamp": now.isoformat()
        }), 200
    
    except Exception as e:
        return jsonify({"error": str(e)}), 500
    

@app.route('/api/unread_count', methods=['GET'])
@jwt_required()
def get_unread_count():
    current_user = get_jwt_identity()
    user_id_obj = ObjectId(current_user)
    
    try:
        user_prefs = mongo.db.user_preferences.find_one(
            {"user_id": user_id_obj},
            {"last_notification_read": 1}
        )
        last_read = user_prefs.get('last_notification_read', datetime.min)
        
        # Count unread group messages
        user_groups = list(mongo.db.group_members.find(
            {"user_id": user_id_obj},
            {"group_id": 1}
        ))
        group_ids = [ObjectId(g['group_id']) for g in user_groups]
        
        unread_counts = {
            "messages": mongo.db.group_messages.count_documents({
                "group_id": {"$in": group_ids},
                "timestamp": {"$gt": last_read},
                "read_by": {"$ne": user_id_obj}
            }),
            "notes": mongo.db.notes.count_documents({
                "subject": {"$in": mongo.db.users.find_one(
                    {"_id": user_id_obj},
                    {"subjects": 1}
                ).get('subjects', [])},
                "upload_date": {"$gt": last_read},
                "_id": {"$nin": user_prefs.get('read_notes', [])}
            }),
            "answers": mongo.db.questions.count_documents({
                "user_id": current_user,
                "answers.answer_date": {"$gt": last_read},
                "answers.read_by": {"$ne": user_id_obj}
            })
        }
        
        total_unread = sum(unread_counts.values())
        
        return jsonify({
            "success": True,
            "count": total_unread,
            "breakdown": unread_counts
        }), 200
    
    except Exception as e:
        return jsonify({"error": str(e)}), 500


from flask_jwt_extended import jwt_required, get_jwt_identity


@app.route("/add_question_page")
def add_question_page():
    return render_template("add_question_page.html")


@app.route("/add_question", methods=["POST"])
def add_question():
    if 'username' not in session:  # ✅ Ensure user is logged in
        return jsonify({"msg": "Unauthorized"}), 401

    user_id = session["username"] 
    data = request.json
    title = data.get("title", "").strip()
    description = data.get("description", "").strip()
    tags = data.get("tags", [])  # Tags should be a list

    # 🔹 Input validation
    if not title or not description:
        return jsonify({"error": "Title and description are required"}), 400
    if not isinstance(tags, list):
        return jsonify({"error": "Tags must be a list"}), 400

    question_data = {

        "title": title,
        "description": description,
        "tags": tags,
        "user_id": user_id,
        "created_at": datetime.utcnow()
         # Store timestamp
    }

    result = mongo.db.questions.insert_one(question_data)
    return jsonify({"message": "Question added successfully", "question_id": str(result.inserted_id)}), 201
'''

@app.route("/search_question", methods=["GET"])
def search_question():
    query = request.args.get("query", "").strip()

    if not query:
        return jsonify({"error": "Query parameter is required"}), 400

    try:
        # Search for the question in the database
        results = mongo.db.questions.find({
            "$or": [
                {"title": {"$regex": query, "$options": "i"}},
                {"description": {"$regex": query, "$options": "i"}},
                {"tags": {"$regex": query, "$options": "i"}}
            ]
        }).sort("created_at", -1)

        results_list = []

        for doc in results:
            question_id = doc["_id"]

            # Fetch answers related to this question
            answers_cursor = mongo.db.answers.find({"question_id": question_id})
            answers = [answer["answer_text"] for answer in answers_cursor]  # Extracting answer texts

            results_list.append({
                "_id": str(question_id),
                "title": doc["title"],
                "description": doc["description"],
                "tags": doc.get("tags", []),
                "answers": answers if answers else ["No answers yet"],  # Include answer list
                "created_at": doc["created_at"].isoformat()
            })

        # If no results found, return a message for the frontend
        if not results_list:
            return jsonify({"message": "No questions found", "show_add_button": True}), 404

        return jsonify(results_list)

    except Exception as e:
        return jsonify({"error": str(e)}), 500

'''

# Wilson Score Calculation
def wilson_score_que(upvotes, downvotes):
    n = upvotes + downvotes
    if n == 0:
        return 0
    z = 1.96  # Confidence level for 95%
    p = upvotes / n
    return (p + z * z / (2 * n) - z * sqrt((p * (1 - p) + z * z / (4 * n)) / n) / (1 + z * z / n))

# Routes

# Search Questions
'''
@app.route("/search_question", methods=["GET"])
def search_question():
    query = request.args.get("query", "").strip()
    if not query:
        return jsonify({"error": "Query parameter is required"}), 400

    # Perform a case-insensitive search on the question title
    results = list(mongo.db.questions.find({"title": {"$regex": query, "$options": "i"}}, {"_id": 1, "title": 1,"description":1}))
    print(results)
    return jsonify(results)
'''
@app.route("/search_question", methods=["GET"])
def search_question():
    query = request.args.get("query", "").strip()
    if not query:
        return jsonify({"error": "Query parameter is required"}), 400

    # Perform a case-insensitive search on the question title
    results = list(mongo.db.questions.find(
        {"title": {"$regex": query, "$options": "i"}},
        {"_id": 1, "title": 1, "description": 1}
    ))

    # Convert ObjectId to string for each result
    for result in results:
        result["_id"] = str(result["_id"])

    # Debugging: Print the results to the console
    return jsonify(results)

# Get Question Details

@app.route("/question")
def que_page():
    """Renders the add answer page with a given question_id."""
    question_id = request.args.get("question_id")
    print(question_id)
    return render_template("question.html", question_id=question_id)
'''
@app.route("/question/<question_id>", methods=["GET"])
def get_question(question_id):
    try:
        # Fetch the question
        
        print(question_id)
        question = mongo.db.questions.find_one({"_id": ObjectId(question_id)})
        if not question:
            return jsonify({"error": "Question not found"}), 404

        # Fetch answers for the question and sort by Wilson score
        answers = list(mongo.db.answers.find({"question_id": ObjectId(question_id)}))
        answers = sorted(
            answers,
            key=lambda x: wilson_score_que(x.get("upvotes", 0), x.get("downvotes", 0)),
            reverse=True
        )

        # Add answers to the question object
        question["answers"] = answers
        return jsonify(question)
    except Exception as e:
        return jsonify({"error": str(e)}), 400
'''

@app.route("/question/<question_id>", methods=["GET"])
def get_question(question_id):
    try:
        # Fetch the question
        print(question_id)
        question = mongo.db.questions.find_one({"_id": ObjectId(question_id)})
        if not question:
            return jsonify({"error": "Question not found"}), 404

        # Convert the question's ObjectId to string
        question["_id"] = str(question["_id"])

        # Fetch answers for the question and sort by Wilson score
        answers = list(mongo.db.answers.find({"question_id": ObjectId(question_id)}))
        answers = sorted(
            answers,
            key=lambda x: wilson_score_que(x.get("upvotes", 0), x.get("downvotes", 0)),
            reverse=True
        )

        # Convert all ObjectIds in the answers to strings
        for answer in answers:
            answer["_id"] = str(answer["_id"])
            # Also convert any other ObjectIds that might be in the answer
            if "user_id" in answer:
                answer["user_id"] = str(answer["user_id"])
            if "question_id" in answer:
                answer["question_id"] = str(answer["question_id"])

        # Add answers to the question object
        question["answers"] = answers
        return jsonify(question)
    except Exception as e:
        return jsonify({"error": str(e)}), 400
        
# Add Answer to a Question
@app.route("/question/<question_id>/add_answer", methods=["POST"])
def add_answer_que(question_id):
    try:
        data = request.get_json()
        answer_text = data.get("answer", "").strip()
        if not answer_text:
            return jsonify({"error": "Answer text is required"}), 400

        # Check if the question exists
        question = mongo.db.questions.find_one({"_id": ObjectId(question_id)})
        if not question:
            return jsonify({"error": "Question not found"}), 404

        # Insert the answer into the answers collection
        answer = {
            "question_id": ObjectId(question_id),
            "answer_text": answer_text,
            "created_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "upvotes": 0,
            "downvotes": 0
        }
        mongo.db.answers.insert_one(answer)
        return jsonify({"success": True})
    except Exception as e:
        return jsonify({"error": str(e)}), 400

# Vote on an Answer
'''
@app.route("/answer/<answer_id>/vote", methods=["POST"])
def vote_answer(answer_id):
    try:
        data = request.get_json()
        vote_type = data.get("voteType", "").strip().lower()
        if vote_type not in ["upvote", "downvote"]:
            return jsonify({"error": "Invalid vote type"}), 400
        print(answer_id)
        # Find the answer
        answer = mongo.db.answers.find_one({"_id": ObjectId(answer_id)})
        if not answer:
            print("errorrrr")
            return jsonify({"error": "Answer not found"}), 404

        # Ensure a user can only vote once (you can implement user authentication for this)
        # For now, we assume the user can vote multiple times

        if vote_type == "upvote":
            mongo.db.answers.update_one(
                {"_id": ObjectId(answer_id)},
                {"$inc": {"upvotes": 1}}
            )
        elif vote_type == "downvote":
            mongo.db.answers.update_one(
                {"_id": ObjectId(answer_id)},
                {"$inc": {"downvotes": 1}}
            )

        return jsonify({"success": True})
    except Exception as e:
        return jsonify({"error": str(e)}), 400
'''

@app.route("/answer/<answer_id>/vote", methods=["POST"])
def vote_answer(answer_id):
    try:
        # First, log what you're receiving
        print(f"Received answer_id: {answer_id}, type: {type(answer_id)}")
        
        # Get vote data from request
        data = request.get_json()
        vote_type = data.get("voteType", "").strip().lower()
        
        # Validate vote type
        if vote_type not in ["upvote", "downvote"]:
            return jsonify({"error": "Invalid vote type"}), 400
        
        # Ensure answer_id is a valid string before converting to ObjectId
        if not answer_id or not isinstance(answer_id, str):
            return jsonify({"error": "Invalid answer ID format"}), 400
            
        # Find the answer - make sure to properly convert string to ObjectId
        try:
            answer_object_id = ObjectId(answer_id)
            answer = mongo.db.answers.find_one({"_id": answer_object_id})
        except Exception as e:
            print(f"Error converting ObjectId: {str(e)}")
            return jsonify({"error": "Invalid answer ID format"}), 400
            
        if not answer:
            print(f"Answer not found for ID: {answer_id}")
            return jsonify({"error": "Answer not found"}), 404

        # Update the vote count
        if vote_type == "upvote":
            mongo.db.answers.update_one(
                {"_id": answer_object_id},
                {"$inc": {"upvotes": 1}}
            )
        elif vote_type == "downvote":
            mongo.db.answers.update_one(
                {"_id": answer_object_id},
                {"$inc": {"downvotes": 1}}
            )

        return jsonify({"success": True})
    except Exception as e:
        print(f"Error in vote_answer: {str(e)}")
        return jsonify({"error": str(e)}), 400
@app.route("/notes")
def upload_notes():
    return render_template("notes.html")


@app.route("/upload_note_page")
def upload_note_page():
    if 'user_id' not in session:
        return render_template("login_page.html")
    else:
        return render_template("upload_notes.html")


@app.route("/access_note_page")
def access_note_page():
    return render_template("search_notes.html")

def extract_text_from_pdf(pdf_path):
    text = ""
    try:
        with fitz.open(pdf_path) as doc:
            for page in doc:
                text += page.get_text()
    except Exception as e:
        print(f"Error extracting text: {e}")
    return text

def extract_text_from_pptx(filepath):
    try:
        prs = Presentation(filepath)
        text = "\n".join([paragraph.text for slide in prs.slides for shape in slide.shapes if hasattr(shape, "text") for paragraph in shape.text_frame.paragraphs])
        return text if text else "No text found in the presentation."
    except Exception as e:
        return f"Error extracting text: {str(e)}"


def wilson_score(upvotes, downvotes, confidence=1.96):
    n = upvotes + downvotes
    if n == 0:
        return 0
    p_hat = upvotes / n
    return (p_hat + (confidence**2) / (2 * n) - confidence * np.sqrt((p_hat * (1 - p_hat) + (confidence**2) / (4 * n)) / n)) / (1 + (confidence**2) / n)

# Function to calculate TF-IDF relevance


def calculate_tfidf(note_text, syllabus_text):
    vectorizer = TfidfVectorizer()
    vectors = vectorizer.fit_transform([note_text, syllabus_text])
    # Convert the sparse matrix to a dense matrix using .toarray() and compute cosine similarity
    cosine_sim = (vectors * vectors.T).toarray()[0, 1]
    return cosine_sim

# Function to calculate readability score
def calculate_quality_score(note_text):
    return textstat.flesch_reading_ease(note_text)

# Function to calculate final ranking score
def calculate_final_rank(wilson, relevance, quality, trust=0.5):
    return (wilson * 0.4) + (relevance * 0.3) + (quality * 0.2) + (trust * 0.1)



def allowed_file(filename):
    return '.' in filename and filename.rsplit('.', 1)[1].lower() in ALLOWED_EXTENSIONS


# API to upload a new note with file support
@app.route("/upload_note", methods=["POST"])
def upload_note():
    # Check if a file is part of the request
    if 'file' not in request.files:
        return jsonify({"message": "No file part"}), 400
    file = request.files['file']
    
    # If no file is selected
    if file.filename == '':
        return jsonify({"message": "No selected file"}), 400
    
    # If file type is not allowed
    if file and allowed_file(file.filename):
        if not os.path.exists(UPLOAD_FOLDER):
            os.makedirs(UPLOAD_FOLDER)
            
        # Secure the filename and save the file
        filename = secure_filename(file.filename)
        file_path = os.path.join(app.config['UPLOAD_FOLDER'], filename)
        os.makedirs(os.path.dirname(file_path), exist_ok=True)
        file.save(file_path)

        # Determine file type and extract text accordingly
        file_extension = os.path.splitext(filename)[1].lower()
        if file_extension == ".pdf":
            note_text = extract_text_from_pdf(file_path)
        elif file_extension in [".ppt", ".pptx"]:
            note_text = extract_text_from_pptx(file_path)
        else:
            return jsonify({"message": "Unsupported file type"}), 400

        # Store file metadata in the database
        file_data = {
            "filename": filename,
            "file_path": file_path
        }
        
        # Get other form data
        data = request.form
        subject = data.get("subject")
        department = data.get("department")
        semester = data.get("semester")

        # Retrieve syllabus data for relevance calculation
        syllabus = mongo.db.syllabus.find_one({"subject": subject})
        syllabus_text = syllabus["content"] if syllabus else ""
        
        # Compute scores
        wilson = wilson_score(0, 0)
        relevance = calculate_tfidf(note_text, syllabus_text)
        quality = calculate_quality_score(note_text)
        final_rank = calculate_final_rank(wilson, relevance, quality)
        
        # Store note along with file data in DB
        note_id = mongo.db.notes.insert_one({
            "subject": subject,
            "department": department,
            "semester": semester,
            "wilson_score": wilson,
            "relevance_score": relevance,
            "quality_score": quality,
            "final_rank_score": final_rank,
            "file_data": file_data
        }).inserted_id
        
        return jsonify({"message": "Note uploaded successfully", "note_id": str(note_id), "rank": final_rank}), 200
    else:
        return jsonify({"message": "Invalid file type"}), 400


@app.route("/get_notes", methods=["GET"])
def get_notes():
    subject_input = request.args.get("subject", "").strip()

    if not subject_input:
        return jsonify({"message": "Please enter a subject to search"}), 400

    # Case-insensitive exact match search
    query = {"subject": {"$regex": f"^{subject_input}$", "$options": "i"}}

    notes = list(mongo.db.notes.find(query, {
        "_id": 1, "subject": 1, "file_data.filename": 1, "file_data.file_path": 1,
        "upvotes": 1, "downvotes": 1, "final_rank_score": 1
    }))

    if not notes:
        return jsonify({"message": "No notes found for the entered subject"}), 404

    # Convert ObjectId to string and sort by stored final_rank_score
    for note in notes:
        note["_id"] = str(note["_id"])

    sorted_notes = sorted(notes, key=lambda x: x["final_rank_score"], reverse=True)

    # Assign rank numbers based on final_rank_score
    for idx, note in enumerate(sorted_notes, start=1):
        note["rank"] = idx

    return jsonify(sorted_notes)

@app.route("/vote_note/<note_id>", methods=["POST"])
def vote_note(note_id):
    vote_type = request.args.get("type")

    # Fetch the current note
    note = mongo.db.notes.find_one({"_id": ObjectId(note_id)})
    if not note:
        return jsonify({"error": "Note not found"}), 404

    # Increment upvotes or downvotes
    upvotes = note.get("upvotes", 0) + (1 if vote_type == "up" else 0)
    downvotes = note.get("downvotes", 0) + (1 if vote_type == "down" else 0)


    wilson_score_value = wilson_score(upvotes, downvotes)
    relevance = note.get("relevance_score", 0)
    quality = note.get("quality_score", 0)
    # Determine final_score (e.g., Wilson score itself, or weighted ranking)
    final_score = calculate_final_rank(wilson_score_value,relevance,quality) # You can modify this formula if needed

    # Update the database
    mongo.db.notes.find_one_and_update(
        {"_id": ObjectId(note_id)},
        {"$set": {"upvotes": upvotes, "downvotes": downvotes, "wilson_score": wilson_score_value, "final_score": final_score}}
    )

    return jsonify({
        "message": "Vote recorded successfully",
        "upvotes": upvotes,
        "downvotes": downvotes,
        "wilson_score": wilson_score_value,
        "final_rank_  score": final_score
    })



@app.route("/view_note/<note_id>")
def view_note(note_id):
    note = mongo.db.notes.find_one({"_id": ObjectId(note_id)})
    if note and "file_data" in note:
        file_path = note["file_data"]["file_path"]
        return send_file(file_path, as_attachment=False)
    return "File not found", 404


# Store search queries for tracking popular searches
@app.route('/log_search', methods=['POST'])
def log_search():
    data = request.json
    query = data.get("query", "").strip().lower()
    
    if query:
        mongo.db.search_logs.insert_one({"query": query})
    
    return jsonify({"message": "Search logged successfully"}), 200

# Retrieve popular searches
@app.route('/popular_searches', methods=['GET'])
def popular_searches():
    searches = mongo.db.search_logs.find()
    unique_searches = [search['query'] for search in searches]

    related_questions = []
    for search_query in unique_searches:
        if search_query.strip():  # Ensure the search query is not empty
            escaped_query = re.escape(search_query)  # Escape special characters
            matching_questions = mongo.db.questions.find(
                {"title": {"$regex": escaped_query, "$options": "i"}}
            )
            for question in matching_questions:
                related_questions.append(question["title"])

    return jsonify({"popular_searches": list(set(related_questions))})

@app.route("/group")
def group():
    
    requests = list(mongo.db.join_requests.find({'status': "pending",'admin_id':session['user_id']}))  # Convert cursor to list  # Get count
    
    return render_template('group_select.html', requests=requests)

@app.route("/create-group-page")
def create_group_page():
    return render_template("create_group.html")

@app.route("/create-group", methods=["POST"])
def create_group():
    data = request.json
    group_name = data.get("name")
    description = data.get("description")

    # ✅ Get current logged-in user (Modify based on your auth system)
    if "username" in session:  # If using Flask session
        admin_name = session["username"]
        admin_id = session["user_id"]
    elif hasattr(current_user, "username"):  # If using Flask-Login
        admin_name = current_user.username
        admin_id = current_user.get_id()
    else:
        return jsonify({"success": False, "message": "User not authenticated."}), 401

    if not group_name or not description:
        return render_template('create_group.html')

    group_id = str(uuid.uuid4())  # Generate unique ID
    creation_date = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    new_group = {
        "id": group_id,
        "name": group_name,
        "description": description,
        "admin_id": admin_id,
        "admin_name": admin_name,
        "created_at": creation_date
    }

    # ✅ Insert into MongoDB `groups` collection
    mongo.db.groups.insert_one(new_group)

    # ✅ Insert admin into `group_members` collection as the first member
    admin_member = {
        "group_id": group_id,
        "user_id": admin_id,
        "username": admin_name,
        "role": "admin",  # Define role explicitly
        "joined_at": creation_date
    }
    mongo.db.group_members.insert_one(admin_member)

    return jsonify({"success": True, "message": "Group created successfully"})


@app.route('/search', methods=['GET'])  #search groups
def searchGroups():
    query = request.args.get('query', '').strip()

    if not query:
        return jsonify({'error': 'Query parameter is missing'}), 400

    # ✅ Use Flask-PyMongo's `mongo.db.groups`
    groups = list(mongo.db.groups.find(
        {"name": {"$regex": query, "$options": "i"}},
        {"_id": 1, "name": 1, "description": 1, "admin_id": 1}  # Include 'admin_id'
    ))

    # Convert `_id` (ObjectId) to string for JSON response
    for group in groups:
        group["_id"] = str(group["_id"])

    return jsonify({"groups": groups})

@app.route("/send-join-request", methods=["POST"])  #send a join request
def send_join_request():
    if "user_id" not in session:
        return jsonify({"success": False, "message": "User not logged in."}), 401
    
    data = request.json
    group_id = data.get("group_id")

  

    if not group_id:
        return jsonify({"success": False, "message": "Invalid request."}), 400

    # ✅ Retrieve the admin_id from the groups collection
    group = mongo.db.groups.find_one({"_id": ObjectId(group_id)}, {"admin_id": 1})
    
    if not group:
        return jsonify({"success": False, "message": "Group not found."}), 404

    admin_id = group["admin_id"]
    user_id = session["user_id"]  # The user making the request

    # ✅ Check if request already exists
    existing_request = mongo.db.join_requests.find_one({"group_id": group_id, "user_id": user_id})
    if existing_request:
        #flash("Request already sent.","info")
        return jsonify({"success": False, "message": "Request already sent."}), 400

    # ✅ Insert join request
    mongo.db.join_requests.insert_one({
        "group_id": group_id,
        "admin_id": admin_id,
        "user_id": user_id,
        "username":session['username'],
        "status": "pending"
    })

    return jsonify({"success": True, "message": "Request sent."}), 400

    # ✅ Send notification to admin


@app.route('/approve_join_request/<request_id>')
def approve_join_request(request_id):
    
    try:
        request_data = mongo.db.join_requests.find_one({'_id': ObjectId(request_id)})
        print(f"Request_acc: {request_data}") 
        print(request_data) # Debugging
        
        if request_data:
            user_id = ObjectId(request_data['user_id'])
            group_id = ObjectId(request_data['group_id'])

    # Add user to the group's members array
            mongo.db.groups.update_one(
            {"_id": group_id},
        {"$addToSet": {"members": user_id}}  # Ensures no duplicate members
    )

            
            # Update request status to 'approved'
            mongo.db.join_requests.update_one(
                {'_id': ObjectId(request_id)}, {'$set': {'status': 'approved'}}
            )
            
    except Exception as e:
        print(f"Error approving request: {e}")
    
    return redirect(url_for('group'))  # Redirect to requests page


# Admin Reject Request
@app.route('/reject_join_request/<request_id>')
def reject_join_request(request_id):
    try:
        mongo.db.join_requests.update_one(
                {'_id': ObjectId(request_id)}, {'$set': {'status': 'rejected'}}
            )
        
    except Exception as e:
        print(f"Error approving request: {e}")
    return redirect(url_for('group'))


@app.route('/user-groups', methods=['GET'])  #list the groups in which the person is member of
def get_user_groups():
    if 'user_id' not in session:
        return jsonify({"error": "User not logged in"}), 401

    user_id = session['user_id']  # ✅ Get the logged-in user's ID
    user_groups = list(mongo.db.groups.find({
        "$or": [
            {"admin_id": user_id},
            {"members": user_id}
        ]
    }, {"_id": 1, "name": 1, "admin_id": 1}))

    for group in user_groups:
        group["_id"] = str(group["_id"])  # Convert ObjectId to string

    return jsonify({"groups": user_groups}), 200


@app.route('/get_group_members', methods=['GET'])
def get_group_members():
    group_id = request.args.get('group_id')
    members = list(mongo.db.group_members.find({"group_id": group_id}))
    for member in members:
        member["_id"] = str(member["_id"])
    return jsonify(members)


@app.route('/manage_requests', methods=['POST'])
def manage_requests():
    data = request.json
    group_id = data.get('group_id')
    request_id = data.get('request_id')
    action = data.get('action')  # "accept" or "reject"

    if not group_id or not request_id or not action:
        return jsonify({"success": False, "error": "Missing required fields"}), 400

    # Check if the user is the admin of the group
    group = mongo.db.groups.find_one({"_id": ObjectId(group_id)})
    if not group or group['admin_id'] != session.get('user_id'):
        return jsonify({"success": False, "error": "Unauthorized"}), 403

    # Find the join request
    join_request = mongo.db.join_requests.find_one({
        "_id": ObjectId(request_id),
        "group_id": group_id
    })
    if not join_request:
        return jsonify({"success": False, "error": "Join request not found"}), 404

    if action == "accept":
        # Add the user to the group_members collection
        mongo.db.group_members.insert_one({
            "group_id": ObjectId(group_id),
            "username": join_request['username'],
            "user_id": join_request['user_id'],
            "role": "Member",
            "joined_at": datetime.now()
        })

        # Update the groups collection by adding the user to the "members" array
        mongo.db.groups.update_one(
            {"_id": ObjectId(group_id)},
            {"$push": {"members": join_request['user_id'],
            }}
        )

    # Remove the join request
    mongo.db.join_requests.delete_one({"_id": ObjectId(request_id)})

    return jsonify({"success": True})


@app.route('/group_chat')
def group_chat():
    group_id = request.args.get('group_id')
    group = mongo.db.groups.find_one({"_id": ObjectId(group_id)})
    if not group:
        return "Group not found", 404

    # Fetch assignments
    assignments = list(mongo.db.assignments.find({"group_id": ObjectId(group_id)}))

    # Fetch members
    group_members = list(mongo.db.group_members.find({"group_id": ObjectId(group_id)}))

    # Fetch join requests (admin-only)
    join_requests = []
    if group['admin_id'] == session.get('user_id'):
        join_requests = list(mongo.db.join_requests.find({"group_id": ObjectId(group_id)}))

    return render_template('group_chat.html',
                           group=group,
                           assignments=assignments,
                           members=group_members,
                           join_requests=join_requests,
                           member_count=len(group_members))

@app.route('/group/<group_id>/assignments')
def get_assignments(group_id):
    assignments = list(mongo.db.assignments.find({"group_id": ObjectId(group_id)}))
    for assignment in assignments:
        assignment['_id'] = str(assignment['_id'])
        assignment['group_id'] = str(assignment['group_id'])
    return jsonify({"success": True, "assignments": assignments})

@app.route('/group/<group_id>/members')
def get_members(group_id):
    members = list(mongo.db.group_members.find({"group_id": ObjectId(group_id)}))
    for member in members:
        member['_id'] = str(member['_id'])
        member['group_id'] = str(member['group_id'])
    return jsonify({"success": True, "members": members})

@app.route('/group/<group_id>/join_requests')
def get_join_requests(group_id):
    join_requests = list(mongo.db.join_requests.find({"group_id": group_id}))
    for request in join_requests:
        request['_id'] = str(request['_id'])
        request['group_id'] = str(request['group_id'])
    return jsonify({"success": True, "join_requests": join_requests})

@app.route('/add_assignment', methods=['POST'])
def add_assignment():
    data = request.json
    group_id = data.get('group_id')
    title = data.get('title')
    due_date = data.get('due_date')
    
    if not group_id or not title or not due_date:
        return jsonify({"success": False, "error": "Missing required fields"}), 400
    
    # Check if the user is a teacher
    user = mongo.db.users.find_one({"_id": ObjectId(session.get('user_id'))})
    if not user or user.get('role') != 'teacher':
        return jsonify({"success": False, "error": "Unauthorized: Only teachers can add assignments"}), 403
    
    # Insert the new assignment
    assignment = {
        "group_id": ObjectId(group_id),
        "title": title,
        "due_date": due_date,
        "created_at": datetime.now(),
        "uploaded_by": user['_id']
    }
    mongo.db.assignments.insert_one(assignment)
    
    return jsonify({"success": True, "assignment": assignment})



@app.route('/upload_answer', methods=['POST'])
def upload_answer():
    file = request.files.get('file')
    assignment_id = request.form.get('assignment_id')
    user_id = request.form.get('user_id')

    if not file or not assignment_id or not user_id:
        return jsonify({'success': False, 'error': 'Missing required fields'}), 400

    filename = secure_filename(file.filename)
    file_path = os.path.join(app.config['UPLOAD_FOLDER'], filename)
    file.save(file_path)

    # Insert submission into MongoDB
    submission = {
        'assignment_id': assignment_id,
        'user_id': user_id,
        'file_url': file_path,
        'submitted_at': datetime.now()
    }
    result = mongo.db.submissions.insert_one(submission)

    if result.inserted_id:
        return jsonify({'success': True, 'submission_id': str(result.inserted_id)}), 201
    else:
        return jsonify({'success': False, 'error': 'Failed to save submission'}), 500
    

from flask import jsonify, session

@app.route('/assignment/<assignment_id>/submissions', methods=['GET'])
def get_submissions(assignment_id):
    # Retrieve submissions for the given assignment_id from MongoDB
    submissions = list(mongo.db.submissions.find({'assignment_id': assignment_id}))

    for submission in submissions:
        submission['_id'] = str(submission['_id'])  # Convert ObjectId to string
        user_id = submission.get('user_id')  # Retrieve user_id from submission

        # Fetch the username from the users collection using user_id
        user = mongo.db.users.find_one({'_id': ObjectId(user_id)}, {'username': 1})
        submission['username'] = user['username'] if user else "Unknown"

    return jsonify({
        'success': True,
        'submissions': submissions
    }), 200

@app.route('/group/<group_id>/msg')
def group_msg(group_id):
    group = mongo.db.groups.find_one({"_id": ObjectId(group_id)})
    if not group:
        return "Group not found", 404

    # Fetch messages
    messages = list(mongo.db.messages.find({"group_id": ObjectId(group_id)}).sort("timestamp", 1))

    # Fetch members
    members = list(mongo.db.group_members.find({"group_id": ObjectId(group_id)}))

    return render_template('room1.html', group=group, messages=messages, members=members)


@app.route('/group/<group_id>/send_message', methods=['POST'])
def send_message(group_id):
    user_id = session.get('user_id')
    username = session.get('username')
    content = request.form.get('content')
    attachments = request.files.getlist('attachments')

    if not user_id or not username:
        return jsonify({"success": False, "error": "Invalid request: Missing user ID or username"})

    if not content and not attachments:
        return jsonify({"success": False, "error": "Invalid request: Message or attachment required"})

    # Create uploads directory if it doesn't exist
    if not os.path.exists('uploads'):
        os.makedirs('uploads')

    message = {
        "group_id": ObjectId(group_id),
        "user_id": ObjectId(user_id),
        "username": username,
        "content": content,
        "timestamp": datetime.utcnow(),
        "attachments": []
    }

    # Handle file attachments
    for attachment in attachments:
        if attachment.filename == '':  # Skip if no file selected
            continue
            
        filename = secure_filename(attachment.filename)
        unique_filename = f"{uuid.uuid4().hex}_{filename}"
        filepath = os.path.join('uploads', unique_filename)
        
        try:
            attachment.save(filepath)
            file_size = os.path.getsize(filepath)
            
            # Determine file type
            if attachment.content_type.startswith('image/'):
                file_type = 'image'
            else:
                file_type = 'file'
            
            message['attachments'].append({
                "name": filename,
                "url": url_for('uploaded_file', filename=unique_filename, _external=True),
                "type": file_type,
                "contentType": attachment.content_type,
                "size": f"{round(file_size/1024, 1)} KB" if file_size < 1024*1024 else f"{round(file_size/(1024*1024), 1)} MB"
            })
        except Exception as e:
            print(f"Error saving attachment: {str(e)}")
            continue

    # Save message to MongoDB
    try:
        result = mongo.db.messages.insert_one(message)
        message["_id"] = str(result.inserted_id)
        message["group_id"] = str(message["group_id"])
        message["user_id"] = str(message["user_id"])
        message["timestamp"] = message["timestamp"].isoformat()

        # Convert attachments for proper JSON serialization
        serialized_message = {
            "_id": message["_id"],
            "group_id": message["group_id"],
            "user_id": message["user_id"],
            "username": message["username"],
            "content": message["content"],
            "timestamp": message["timestamp"],
            "attachments": message["attachments"]
        }

        # Emit the message to the group via Socket.IO
        socketio.emit('message', serialized_message, room=group_id)
        return jsonify({"success": True})
    except Exception as e:
        print(f"Error saving message: {str(e)}")
        return jsonify({"success": False, "error": "Failed to save message"})
    
    
# Add this route to serve uploaded files
@app.route('/uploads/<filename>')
def uploaded_file(filename):
    return send_from_directory('uploads', filename)


@app.route('/group/<group_id>/delete_message/<message_id>', methods=['DELETE'])
def delete_message(group_id, message_id):
    try:
        # Verify user is authenticated
        if 'user_id' not in session:
            return jsonify({'success': False, 'message': 'Unauthorized'}), 401
            
        user_id = str(session['user_id'])
        
        # Find the message in database
        message = mongo.db.messages.find_one({
            '_id': ObjectId(message_id),
            'group_id': ObjectId(group_id)
        })
        
        if not message:
            return jsonify({'success': False, 'message': 'Message not found'}), 404
            
        # Check if user is the sender
        '''
        print(user_id)
        print(message['user_id'])
        
        if message['user_id'] != user_id:
            return jsonify({'success': False, 'message': 'You can only delete your own messages'}), 403
          '''  
        # Delete the message
        mongo.db.messages.delete_one({'_id': ObjectId(message_id)})
        
        # Notify all group members via Socket.IO
        socketio.emit('message_deleted', {
            'group_id': group_id,
            'message_id': message_id
        }, room=group_id)
        
        return jsonify({'success': True})
        
    except Exception as e:
        return jsonify({'success': False, 'message': str(e)}), 500

@socketio.on('join')
def on_join(data):
    group_id = data.get('group_id')
    if group_id:
        join_room(group_id)
        print(f"User joined group: {group_id}")

@socketio.on('leave')
def on_leave(data):
    group_id = data.get('group_id')
    if group_id:
        leave_room(group_id)
        print(f"User left group: {group_id}")


if __name__ == "__main__":
    socketio.run(app, host="0.0.0.0", debug=True)